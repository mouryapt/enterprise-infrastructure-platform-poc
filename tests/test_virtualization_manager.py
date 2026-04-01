"""Tests for VirtualizationManager — VM lifecycle, migration, snapshots, capacity."""

import pytest
from virtualization_manager import (
    VirtualizationManager, HypervisorHost, VirtualMachine, VMSnapshot,
    HypervisorPlatform, VMState, SnapshotType, MigrationResult
)


@pytest.fixture
def hyperv_host():
    host = HypervisorHost(
        hostname="HV-HOST01",
        platform=HypervisorPlatform.HYPER_V,
        total_vcpu=32,
        total_memory_gb=256.0,
        total_disk_gb=10000.0,
    )
    return host


@pytest.fixture
def target_host():
    return HypervisorHost(
        hostname="HV-HOST02",
        platform=HypervisorPlatform.HYPER_V,
        total_vcpu=32,
        total_memory_gb=256.0,
        total_disk_gb=10000.0,
    )


@pytest.fixture
def running_vm():
    return VirtualMachine(
        vm_name="VM-APP01",
        platform=HypervisorPlatform.HYPER_V,
        host_server="HV-HOST01",
        vcpu_count=4,
        memory_gb=16.0,
        disk_gb=200.0,
        state=VMState.RUNNING,
        cpu_usage_pct=35.0,
        memory_usage_pct=55.0,
    )


@pytest.fixture
def idle_vm():
    return VirtualMachine(
        vm_name="VM-IDLE01",
        platform=HypervisorPlatform.HYPER_V,
        host_server="HV-HOST01",
        vcpu_count=8,
        memory_gb=32.0,
        disk_gb=500.0,
        state=VMState.RUNNING,
        cpu_usage_pct=2.0,
        memory_usage_pct=8.0,
    )


# --- VirtualMachine ---

class TestVirtualMachine:
    def test_is_running(self, running_vm):
        assert running_vm.is_running() is True

    def test_stopped_not_running(self, running_vm):
        running_vm.state = VMState.STOPPED
        assert running_vm.is_running() is False

    def test_can_migrate_running(self, running_vm):
        assert running_vm.can_migrate() is True

    def test_can_migrate_paused(self, running_vm):
        running_vm.state = VMState.PAUSED
        assert running_vm.can_migrate() is True

    def test_cannot_migrate_stopped(self, running_vm):
        running_vm.state = VMState.STOPPED
        assert running_vm.can_migrate() is False

    def test_cannot_migrate_creating(self, running_vm):
        running_vm.state = VMState.CREATING
        assert running_vm.can_migrate() is False

    def test_over_provisioned_idle_vm(self, idle_vm):
        assert idle_vm.is_over_provisioned() is True

    def test_not_over_provisioned_active_vm(self, running_vm):
        assert running_vm.is_over_provisioned() is False

    def test_add_and_count_snapshots(self, running_vm):
        snap = VMSnapshot("SNAP-001", SnapshotType.PRODUCTION, "Pre-patch", size_gb=5.0, age_days=10)
        running_vm.add_snapshot(snap)
        assert len(running_vm.snapshots) == 1

    def test_stale_snapshots(self, running_vm):
        old = VMSnapshot("SNAP-001", SnapshotType.STANDARD, "old", age_days=45)
        fresh = VMSnapshot("SNAP-002", SnapshotType.STANDARD, "fresh", age_days=5)
        running_vm.add_snapshot(old)
        running_vm.add_snapshot(fresh)
        stale = running_vm.stale_snapshots(max_age_days=30)
        assert len(stale) == 1
        assert stale[0].snapshot_id == "SNAP-001"

    def test_remove_snapshot(self, running_vm):
        snap = VMSnapshot("SNAP-001", SnapshotType.STANDARD)
        running_vm.add_snapshot(snap)
        result = running_vm.remove_snapshot("SNAP-001")
        assert result is True
        assert len(running_vm.snapshots) == 0

    def test_remove_nonexistent_snapshot(self, running_vm):
        result = running_vm.remove_snapshot("NONEXISTENT")
        assert result is False

    def test_total_snapshot_size(self, running_vm):
        running_vm.add_snapshot(VMSnapshot("S1", SnapshotType.STANDARD, size_gb=10.0))
        running_vm.add_snapshot(VMSnapshot("S2", SnapshotType.STANDARD, size_gb=5.5))
        assert running_vm.total_snapshot_size_gb() == pytest.approx(15.5, abs=0.01)


# --- HypervisorHost ---

class TestHypervisorHost:
    def test_allocated_vcpu(self, hyperv_host, running_vm, idle_vm):
        hyperv_host.vms = [running_vm, idle_vm]
        assert hyperv_host.allocated_vcpu() == 12

    def test_allocated_memory(self, hyperv_host, running_vm):
        hyperv_host.vms = [running_vm]
        assert hyperv_host.allocated_memory_gb() == 16.0

    def test_cpu_utilisation_pct(self, hyperv_host, running_vm):
        hyperv_host.vms = [running_vm]
        pct = hyperv_host.cpu_utilisation_pct()
        assert pct == pytest.approx(4 / 32 * 100, abs=0.01)

    def test_has_capacity_for_small_vm(self, hyperv_host):
        small_vm = VirtualMachine("SMALL", HypervisorPlatform.HYPER_V, "h", 2, 8.0, 100.0)
        assert hyperv_host.has_capacity_for(small_vm) is True

    def test_no_capacity_exceeds_memory(self, hyperv_host):
        big_vm = VirtualMachine("BIG", HypervisorPlatform.HYPER_V, "h", 4, 300.0, 100.0)
        assert hyperv_host.has_capacity_for(big_vm) is False

    def test_is_overloaded_cpu(self, hyperv_host):
        # Fill CPU beyond 90%
        hyperv_host.vms = [
            VirtualMachine(f"VM{i}", HypervisorPlatform.HYPER_V, "h", 4, 1.0, 10.0)
            for i in range(8)  # 32 vCPUs = 100% allocated
        ]
        assert hyperv_host.is_overloaded() is True

    def test_not_overloaded(self, hyperv_host, running_vm):
        hyperv_host.vms = [running_vm]
        assert hyperv_host.is_overloaded() is False


# --- VirtualizationManager ---

class TestVirtualizationManager:
    def test_register_and_get_host(self, hyperv_host):
        mgr = VirtualizationManager()
        mgr.register_host(hyperv_host)
        assert mgr.get_host("HV-HOST01") is hyperv_host

    def test_all_vms_across_hosts(self, hyperv_host, target_host, running_vm, idle_vm):
        hyperv_host.vms = [running_vm]
        target_host.vms = [idle_vm]
        mgr = VirtualizationManager()
        mgr.register_host(hyperv_host)
        mgr.register_host(target_host)
        assert len(mgr.all_vms()) == 2

    def test_find_vm(self, hyperv_host, running_vm):
        hyperv_host.vms = [running_vm]
        mgr = VirtualizationManager()
        mgr.register_host(hyperv_host)
        result = mgr.find_vm("VM-APP01")
        assert result is not None
        vm, host = result
        assert vm.vm_name == "VM-APP01"

    def test_find_vm_not_found(self):
        mgr = VirtualizationManager()
        assert mgr.find_vm("NONEXISTENT") is None

    def test_migrate_vm_success(self, hyperv_host, target_host, running_vm):
        hyperv_host.vms = [running_vm]
        mgr = VirtualizationManager()
        mgr.register_host(hyperv_host)
        mgr.register_host(target_host)
        result = mgr.migrate_vm("VM-APP01", "HV-HOST02")
        assert result == MigrationResult.SUCCESS
        assert running_vm.host_server == "HV-HOST02"
        assert len(hyperv_host.vms) == 0
        assert len(target_host.vms) == 1

    def test_migrate_vm_failed_state_stopped(self, hyperv_host, running_vm, target_host):
        running_vm.state = VMState.STOPPED
        hyperv_host.vms = [running_vm]
        mgr = VirtualizationManager()
        mgr.register_host(hyperv_host)
        mgr.register_host(target_host)
        result = mgr.migrate_vm("VM-APP01", "HV-HOST02")
        assert result == MigrationResult.FAILED_STATE

    def test_migrate_vm_failed_capacity(self, hyperv_host, running_vm):
        small_host = HypervisorHost("SMALL-HOST", HypervisorPlatform.HYPER_V, 2, 4.0, 100.0)
        hyperv_host.vms = [running_vm]
        mgr = VirtualizationManager()
        mgr.register_host(hyperv_host)
        mgr.register_host(small_host)
        result = mgr.migrate_vm("VM-APP01", "SMALL-HOST")
        assert result == MigrationResult.FAILED_CAPACITY

    def test_migrate_vm_not_found(self, hyperv_host):
        mgr = VirtualizationManager()
        mgr.register_host(hyperv_host)
        result = mgr.migrate_vm("GHOST-VM", "HV-HOST01")
        assert result == MigrationResult.FAILED_STATE

    def test_over_provisioned_vms(self, hyperv_host, idle_vm, running_vm):
        hyperv_host.vms = [idle_vm, running_vm]
        mgr = VirtualizationManager()
        mgr.register_host(hyperv_host)
        over = mgr.over_provisioned_vms()
        assert len(over) == 1
        assert over[0].vm_name == "VM-IDLE01"

    def test_capacity_summary_structure(self, hyperv_host, running_vm):
        hyperv_host.vms = [running_vm]
        mgr = VirtualizationManager()
        mgr.register_host(hyperv_host)
        summary = mgr.capacity_summary()
        assert "total_hosts" in summary
        assert "total_vms" in summary
        assert "running_vms" in summary
