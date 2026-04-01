"""
Storage Manager — models enterprise SAN/NAS/cloud storage provisioning,
capacity planning, tiering policies, and health monitoring.
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class StorageType(Enum):
    SAN = "SAN"                   # Storage Area Network (block storage)
    NAS = "NAS"                   # Network Attached Storage (file storage)
    AZURE_FILES = "AZURE_FILES"   # Azure Files share (hybrid)
    AZURE_BLOB = "AZURE_BLOB"     # Azure Blob Storage (object)
    LOCAL = "LOCAL"               # Direct-attached storage


class StorageTier(Enum):
    PERFORMANCE = "PERFORMANCE"   # NVMe/SSD — high IOPS
    STANDARD = "STANDARD"         # HDD — general workloads
    COOL = "COOL"                 # Infrequent access
    ARCHIVE = "ARCHIVE"           # Long-term retention


class StorageProtocol(Enum):
    ISCSI = "ISCSI"       # SAN block protocol
    FC = "FC"             # Fibre Channel
    NFS = "NFS"           # NAS file protocol (Linux)
    SMB = "SMB"           # NAS file protocol (Windows)
    HTTPS = "HTTPS"       # Cloud storage


class AllocationStatus(Enum):
    AVAILABLE = "AVAILABLE"
    IN_USE = "IN_USE"
    RESERVED = "RESERVED"
    DECOMMISSIONING = "DECOMMISSIONING"


@dataclass
class StorageVolume:
    volume_id: str
    storage_type: StorageType
    tier: StorageTier
    protocol: StorageProtocol
    capacity_gb: float
    allocated_to: Optional[str] = None   # hostname or service
    status: AllocationStatus = AllocationStatus.AVAILABLE
    iops_provisioned: int = 0
    latency_ms: float = 0.0

    @property
    def is_available(self) -> bool:
        return self.status == AllocationStatus.AVAILABLE

    def allocate(self, target: str) -> bool:
        if not self.is_available:
            return False
        self.allocated_to = target
        self.status = AllocationStatus.IN_USE
        return True

    def release(self) -> bool:
        if self.status != AllocationStatus.IN_USE:
            return False
        self.allocated_to = None
        self.status = AllocationStatus.AVAILABLE
        return True

    def has_high_latency(self, threshold_ms: float = 5.0) -> bool:
        return self.latency_ms > threshold_ms


@dataclass
class StoragePool:
    pool_name: str
    storage_type: StorageType
    total_capacity_gb: float
    volumes: list[StorageVolume] = field(default_factory=list)

    def used_capacity_gb(self) -> float:
        return sum(v.capacity_gb for v in self.volumes if v.status == AllocationStatus.IN_USE)

    def free_capacity_gb(self) -> float:
        return self.total_capacity_gb - self.used_capacity_gb()

    def utilisation_pct(self) -> float:
        if self.total_capacity_gb == 0:
            return 0.0
        return round(self.used_capacity_gb() / self.total_capacity_gb * 100, 2)

    def is_near_capacity(self, threshold_pct: float = 80.0) -> bool:
        return self.utilisation_pct() >= threshold_pct

    def available_volumes(self) -> list[StorageVolume]:
        return [v for v in self.volumes if v.is_available]

    def volumes_by_tier(self, tier: StorageTier) -> list[StorageVolume]:
        return [v for v in self.volumes if v.tier == tier]

    def high_latency_volumes(self, threshold_ms: float = 5.0) -> list[StorageVolume]:
        return [v for v in self.volumes if v.has_high_latency(threshold_ms)]

    def add_volume(self, volume: StorageVolume) -> None:
        self.volumes.append(volume)

    def provision_volume(self, capacity_gb: float, tier: StorageTier, target: str) -> Optional[StorageVolume]:
        """Find an available volume matching capacity and tier, allocate it."""
        candidates = [
            v for v in self.available_volumes()
            if v.tier == tier and v.capacity_gb >= capacity_gb
        ]
        if not candidates:
            return None
        # Pick smallest suitable volume (best fit)
        candidates.sort(key=lambda v: v.capacity_gb)
        volume = candidates[0]
        volume.allocate(target)
        return volume


class StorageManager:
    def __init__(self):
        self._pools: dict[str, StoragePool] = {}

    def register_pool(self, pool: StoragePool) -> None:
        self._pools[pool.pool_name] = pool

    def get_pool(self, pool_name: str) -> Optional[StoragePool]:
        return self._pools.get(pool_name)

    def all_pools(self) -> list[StoragePool]:
        return list(self._pools.values())

    def all_volumes(self) -> list[StorageVolume]:
        return [v for pool in self._pools.values() for v in pool.volumes]

    def total_capacity_gb(self) -> float:
        return sum(p.total_capacity_gb for p in self._pools.values())

    def total_used_gb(self) -> float:
        return sum(p.used_capacity_gb() for p in self._pools.values())

    def overall_utilisation_pct(self) -> float:
        total = self.total_capacity_gb()
        if total == 0:
            return 0.0
        return round(self.total_used_gb() / total * 100, 2)

    def near_capacity_pools(self, threshold_pct: float = 80.0) -> list[StoragePool]:
        return [p for p in self._pools.values() if p.is_near_capacity(threshold_pct)]

    def high_latency_volumes(self, threshold_ms: float = 5.0) -> list[StorageVolume]:
        return [v for v in self.all_volumes() if v.has_high_latency(threshold_ms)]

    def volumes_by_type(self, storage_type: StorageType) -> list[StorageVolume]:
        return [v for v in self.all_volumes() if v.storage_type == storage_type]

    def capacity_summary(self) -> dict:
        return {
            "total_capacity_gb": self.total_capacity_gb(),
            "used_capacity_gb": round(self.total_used_gb(), 2),
            "free_capacity_gb": round(self.total_capacity_gb() - self.total_used_gb(), 2),
            "utilisation_pct": self.overall_utilisation_pct(),
            "near_capacity_pools": len(self.near_capacity_pools()),
            "high_latency_volumes": len(self.high_latency_volumes()),
            "total_volumes": len(self.all_volumes()),
        }
