"""Tests for StorageManager — SAN/NAS provisioning, capacity, tiering."""

import pytest
from storage_manager import (
    StorageManager, StoragePool, StorageVolume, StorageType,
    StorageTier, StorageProtocol, AllocationStatus
)


@pytest.fixture
def san_pool():
    pool = StoragePool(
        pool_name="SAN-PROD-01",
        storage_type=StorageType.SAN,
        total_capacity_gb=50000.0,
    )
    pool.add_volume(StorageVolume("VOL-001", StorageType.SAN, StorageTier.PERFORMANCE, StorageProtocol.ISCSI, 500.0))
    pool.add_volume(StorageVolume("VOL-002", StorageType.SAN, StorageTier.STANDARD, StorageProtocol.ISCSI, 2000.0))
    pool.add_volume(StorageVolume("VOL-003", StorageType.SAN, StorageTier.PERFORMANCE, StorageProtocol.FC, 1000.0))
    return pool


@pytest.fixture
def nas_pool():
    pool = StoragePool(
        pool_name="NAS-FILE-01",
        storage_type=StorageType.NAS,
        total_capacity_gb=20000.0,
    )
    pool.add_volume(StorageVolume("NAS-001", StorageType.NAS, StorageTier.STANDARD, StorageProtocol.SMB, 5000.0))
    pool.add_volume(StorageVolume("NAS-002", StorageType.NAS, StorageTier.STANDARD, StorageProtocol.NFS, 5000.0))
    return pool


@pytest.fixture
def manager(san_pool, nas_pool):
    mgr = StorageManager()
    mgr.register_pool(san_pool)
    mgr.register_pool(nas_pool)
    return mgr


# --- StorageVolume ---

class TestStorageVolume:
    def test_is_available_by_default(self):
        v = StorageVolume("V1", StorageType.SAN, StorageTier.PERFORMANCE, StorageProtocol.ISCSI, 500.0)
        assert v.is_available is True

    def test_allocate_success(self):
        v = StorageVolume("V1", StorageType.SAN, StorageTier.PERFORMANCE, StorageProtocol.ISCSI, 500.0)
        result = v.allocate("WIN-SQL01")
        assert result is True
        assert v.status == AllocationStatus.IN_USE
        assert v.allocated_to == "WIN-SQL01"

    def test_allocate_fails_when_in_use(self):
        v = StorageVolume("V1", StorageType.SAN, StorageTier.PERFORMANCE, StorageProtocol.ISCSI, 500.0)
        v.allocate("HOST-A")
        result = v.allocate("HOST-B")
        assert result is False
        assert v.allocated_to == "HOST-A"

    def test_release_success(self):
        v = StorageVolume("V1", StorageType.SAN, StorageTier.PERFORMANCE, StorageProtocol.ISCSI, 500.0)
        v.allocate("HOST-A")
        result = v.release()
        assert result is True
        assert v.is_available is True
        assert v.allocated_to is None

    def test_release_fails_when_not_in_use(self):
        v = StorageVolume("V1", StorageType.SAN, StorageTier.PERFORMANCE, StorageProtocol.ISCSI, 500.0)
        result = v.release()
        assert result is False

    def test_high_latency_detection(self):
        v = StorageVolume("V1", StorageType.SAN, StorageTier.PERFORMANCE, StorageProtocol.ISCSI, 500.0, latency_ms=8.0)
        assert v.has_high_latency() is True

    def test_no_high_latency_normal(self):
        v = StorageVolume("V1", StorageType.SAN, StorageTier.PERFORMANCE, StorageProtocol.ISCSI, 500.0, latency_ms=2.0)
        assert v.has_high_latency() is False


# --- StoragePool ---

class TestStoragePool:
    def test_used_capacity_when_empty(self, san_pool):
        assert san_pool.used_capacity_gb() == 0.0

    def test_used_capacity_after_allocation(self, san_pool):
        san_pool.volumes[0].allocate("HOST-A")
        assert san_pool.used_capacity_gb() == pytest.approx(500.0, abs=0.01)

    def test_utilisation_pct_zero(self, san_pool):
        assert san_pool.utilisation_pct() == 0.0

    def test_utilisation_pct_partial(self, san_pool):
        san_pool.volumes[0].allocate("HOST-A")  # 500 of 50000
        pct = san_pool.utilisation_pct()
        assert pct == pytest.approx(1.0, abs=0.01)

    def test_is_near_capacity(self):
        pool = StoragePool("FULL", StorageType.SAN, 100.0)
        v = StorageVolume("V1", StorageType.SAN, StorageTier.STANDARD, StorageProtocol.ISCSI, 85.0)
        v.allocate("HOST")
        pool.add_volume(v)
        assert pool.is_near_capacity() is True

    def test_not_near_capacity(self, san_pool):
        assert san_pool.is_near_capacity() is False

    def test_available_volumes(self, san_pool):
        san_pool.volumes[0].allocate("HOST-A")
        avail = san_pool.available_volumes()
        assert len(avail) == 2

    def test_volumes_by_tier(self, san_pool):
        perf = san_pool.volumes_by_tier(StorageTier.PERFORMANCE)
        assert len(perf) == 2

    def test_provision_volume_success(self, san_pool):
        vol = san_pool.provision_volume(400.0, StorageTier.PERFORMANCE, "WIN-SQL01")
        assert vol is not None
        assert vol.status == AllocationStatus.IN_USE
        assert vol.allocated_to == "WIN-SQL01"

    def test_provision_volume_best_fit(self, san_pool):
        # Should pick the 500GB volume over the 1000GB one for a 400GB request
        vol = san_pool.provision_volume(400.0, StorageTier.PERFORMANCE, "HOST")
        assert vol.capacity_gb == 500.0

    def test_provision_volume_no_match(self, san_pool):
        vol = san_pool.provision_volume(999999.0, StorageTier.PERFORMANCE, "HOST")
        assert vol is None

    def test_provision_volume_no_tier_match(self, san_pool):
        vol = san_pool.provision_volume(100.0, StorageTier.ARCHIVE, "HOST")
        assert vol is None

    def test_high_latency_volumes(self, san_pool):
        san_pool.volumes[0].latency_ms = 10.0
        high = san_pool.high_latency_volumes()
        assert len(high) == 1


# --- StorageManager ---

class TestStorageManager:
    def test_total_capacity(self, manager):
        assert manager.total_capacity_gb() == 70000.0

    def test_total_used_initially_zero(self, manager):
        assert manager.total_used_gb() == 0.0

    def test_overall_utilisation_zero(self, manager):
        assert manager.overall_utilisation_pct() == 0.0

    def test_overall_utilisation_partial(self, manager, san_pool):
        san_pool.volumes[0].allocate("HOST-A")  # 500 of 70000
        pct = manager.overall_utilisation_pct()
        assert pct == pytest.approx(500 / 70000 * 100, abs=0.01)

    def test_near_capacity_pools(self, manager):
        # Make SAN pool near capacity
        big_vol = StorageVolume("BIG", StorageType.SAN, StorageTier.STANDARD, StorageProtocol.ISCSI, 45000.0)
        big_vol.allocate("HOST")
        manager.get_pool("SAN-PROD-01").add_volume(big_vol)
        near = manager.near_capacity_pools()
        assert any(p.pool_name == "SAN-PROD-01" for p in near)

    def test_high_latency_volumes_across_pools(self, manager, san_pool):
        san_pool.volumes[0].latency_ms = 8.0
        high = manager.high_latency_volumes()
        assert len(high) == 1

    def test_volumes_by_type_san(self, manager):
        san_vols = manager.volumes_by_type(StorageType.SAN)
        assert len(san_vols) == 3

    def test_volumes_by_type_nas(self, manager):
        nas_vols = manager.volumes_by_type(StorageType.NAS)
        assert len(nas_vols) == 2

    def test_capacity_summary_structure(self, manager):
        summary = manager.capacity_summary()
        assert "total_capacity_gb" in summary
        assert "utilisation_pct" in summary
        assert "near_capacity_pools" in summary
        assert "total_volumes" in summary

    def test_empty_manager_utilisation(self):
        mgr = StorageManager()
        assert mgr.overall_utilisation_pct() == 0.0
        assert mgr.total_capacity_gb() == 0.0
