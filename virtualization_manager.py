"""
Virtualization Manager — models Hyper-V/VMware virtual machine lifecycle,
live migration, snapshot management, and host capacity planning.
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class HypervisorPlatform(Enum):
    HYPER_V = "HYPER_V"
    VMWARE = "VMWARE"
    KVM = "KVM"


class VMState(Enum):
    RUNNING = "RUNNING"
    STOPPED = "STOPPED"
    PAUSED = "PAUSED"
    SAVED = "SAVED"
    MIGRATING = "MIGRATING"
    CREATING = "CREATING"


class SnapshotType(Enum):
    STANDARD = "STANDARD"       # Crash-consistent
    PRODUCTION = "PRODUCTION"   # App-consistent (VSS)
    CHECKPOINT = "CHECKPOINT"   # Hyper-V checkpoint


class MigrationResult(Enum):
    SUCCESS = "SUCCESS"
    FAILED_CAPACITY = "FAILED_CAPACITY"
    FAILED_NETWORK = "FAILED_NETWORK"
    FAILED_STATE = "FAILED_STATE"


@dataclass
class VMSnapshot:
    snapshot_id: str
    snapshot_type: SnapshotType
    description: str = ""
    size_gb: float = 0.0
    age_days: int = 0

    def is_stale(self, max_age_days: int = 30) -> bool:
        return self.age_days > max_age_days


@dataclass
class VirtualMachine:
    vm_name: str
    platform: HypervisorPlatform
    host_server: str
    vcpu_count: int
    memory_gb: float
    disk_gb: float
    network_adapter: str = "default"

    state: VMState = VMState.STOPPED
    cpu_usage_pct: float = 0.0
    memory_usage_pct: float = 0.0
    snapshots: list[VMSnapshot] = field(default_factory=list)
    tags: dict = field(default_factory=dict)

    def is_running(self) -> bool:
        return self.state == VMState.RUNNING

    def can_migrate(self) -> bool:
        """VM can live-migrate only if running and not already migrating."""
        return self.state in (VMState.RUNNING, VMState.PAUSED)

    def is_over_provisioned(self, cpu_threshold: float = 10.0, mem_threshold: float = 20.0) -> bool:
        """True if CPU and memory usage are both well below threshold."""
        return self.cpu_usage_pct < cpu_threshold and self.memory_usage_pct < mem_threshold

    def stale_snapshots(self, max_age_days: int = 30) -> list[VMSnapshot]:
        return [s for s in self.snapshots if s.is_stale(max_age_days)]

    def total_snapshot_size_gb(self) -> float:
        return round(sum(s.size_gb for s in self.snapshots), 2)

    def add_snapshot(self, snapshot: VMSnapshot) -> None:
        self.snapshots.append(snapshot)

    def remove_snapshot(self, snapshot_id: str) -> bool:
        before = len(self.snapshots)
        self.snapshots = [s for s in self.snapshots if s.snapshot_id != snapshot_id]
        return len(self.snapshots) < before


@dataclass
class HypervisorHost:
    hostname: str
    platform: HypervisorPlatform
    total_vcpu: int
    total_memory_gb: float
    total_disk_gb: float

    vms: list[VirtualMachine] = field(default_factory=list)

    def running_vms(self) -> list[VirtualMachine]:
        return [v for v in self.vms if v.is_running()]

    def allocated_vcpu(self) -> int:
        return sum(v.vcpu_count for v in self.vms)

    def allocated_memory_gb(self) -> float:
        return sum(v.memory_gb for v in self.vms)

    def allocated_disk_gb(self) -> float:
        return sum(v.disk_gb for v in self.vms)

    def cpu_utilisation_pct(self) -> float:
        if self.total_vcpu == 0:
            return 0.0
        return round(self.allocated_vcpu() / self.total_vcpu * 100, 2)

    def memory_utilisation_pct(self) -> float:
        if self.total_memory_gb == 0:
            return 0.0
        return round(self.allocated_memory_gb() / self.total_memory_gb * 100, 2)

    def has_capacity_for(self, vm: VirtualMachine) -> bool:
        cpu_ok = (self.allocated_vcpu() + vm.vcpu_count) <= self.total_vcpu
        mem_ok = (self.allocated_memory_gb() + vm.memory_gb) <= self.total_memory_gb
        disk_ok = (self.allocated_disk_gb() + vm.disk_gb) <= self.total_disk_gb
        return cpu_ok and mem_ok and disk_ok

    def is_overloaded(self, threshold_pct: float = 90.0) -> bool:
        return (
            self.cpu_utilisation_pct() > threshold_pct
            or self.memory_utilisation_pct() > threshold_pct
        )


class VirtualizationManager:
    def __init__(self):
        self._hosts: dict[str, HypervisorHost] = {}

    def register_host(self, host: HypervisorHost) -> None:
        self._hosts[host.hostname] = host

    def get_host(self, hostname: str) -> Optional[HypervisorHost]:
        return self._hosts.get(hostname)

    def all_hosts(self) -> list[HypervisorHost]:
        return list(self._hosts.values())

    def all_vms(self) -> list[VirtualMachine]:
        return [vm for host in self._hosts.values() for vm in host.vms]

    def vms_on_host(self, hostname: str) -> list[VirtualMachine]:
        host = self._hosts.get(hostname)
        return host.vms if host else []

    def find_vm(self, vm_name: str) -> Optional[tuple[VirtualMachine, HypervisorHost]]:
        for host in self._hosts.values():
            for vm in host.vms:
                if vm.vm_name == vm_name:
                    return vm, host
        return None

    def migrate_vm(self, vm_name: str, target_hostname: str) -> MigrationResult:
        result = self.find_vm(vm_name)
        if result is None:
            return MigrationResult.FAILED_STATE

        vm, source_host = result
        if not vm.can_migrate():
            return MigrationResult.FAILED_STATE

        target_host = self._hosts.get(target_hostname)
        if target_host is None:
            return MigrationResult.FAILED_NETWORK

        if not target_host.has_capacity_for(vm):
            return MigrationResult.FAILED_CAPACITY

        # Perform migration
        source_host.vms.remove(vm)
        vm.host_server = target_hostname
        target_host.vms.append(vm)
        return MigrationResult.SUCCESS

    def overloaded_hosts(self, threshold_pct: float = 90.0) -> list[HypervisorHost]:
        return [h for h in self._hosts.values() if h.is_overloaded(threshold_pct)]

    def over_provisioned_vms(self) -> list[VirtualMachine]:
        return [vm for vm in self.all_vms() if vm.is_over_provisioned()]

    def vms_with_stale_snapshots(self, max_age_days: int = 30) -> list[VirtualMachine]:
        return [vm for vm in self.all_vms() if vm.stale_snapshots(max_age_days)]

    def capacity_summary(self) -> dict:
        hosts = self.all_hosts()
        if not hosts:
            return {}
        return {
            "total_hosts": len(hosts),
            "overloaded_hosts": len(self.overloaded_hosts()),
            "total_vms": len(self.all_vms()),
            "running_vms": sum(len(h.running_vms()) for h in hosts),
            "over_provisioned_vms": len(self.over_provisioned_vms()),
            "vms_with_stale_snapshots": len(self.vms_with_stale_snapshots()),
        }
