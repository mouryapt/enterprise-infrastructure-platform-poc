"""
Server Inventory — tracks enterprise server infrastructure across Windows, Linux,
physical, virtual, and cloud form factors with patch compliance and health monitoring.
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class ServerType(Enum):
    WINDOWS = "WINDOWS"
    LINUX = "LINUX"
    MIXED = "MIXED"


class FormFactor(Enum):
    PHYSICAL = "PHYSICAL"
    VIRTUAL = "VIRTUAL"
    CLOUD = "CLOUD"


class ServerStatus(Enum):
    RUNNING = "RUNNING"
    STOPPED = "STOPPED"
    MAINTENANCE = "MAINTENANCE"
    DECOMMISSIONED = "DECOMMISSIONED"
    PATCHING = "PATCHING"


class PatchStatus(Enum):
    COMPLIANT = "COMPLIANT"       # All critical patches applied
    PENDING = "PENDING"           # Patches available, not yet applied
    OVERDUE = "OVERDUE"           # Past patch deadline
    EXEMPT = "EXEMPT"             # Exemption approved


@dataclass
class ResourceThresholds:
    cpu_warn_pct: float = 80.0
    cpu_crit_pct: float = 95.0
    mem_warn_pct: float = 85.0
    mem_crit_pct: float = 95.0
    disk_warn_pct: float = 80.0
    disk_crit_pct: float = 90.0


@dataclass
class ServerMetrics:
    cpu_pct: float = 0.0
    memory_pct: float = 0.0
    disk_pct: float = 0.0
    uptime_hours: float = 0.0


@dataclass
class Server:
    hostname: str
    server_type: ServerType
    form_factor: FormFactor
    os_version: str
    ip_address: str
    environment: str  # PROD / UAT / DEV
    owner_team: str

    status: ServerStatus = ServerStatus.RUNNING
    patch_status: PatchStatus = PatchStatus.PENDING
    metrics: ServerMetrics = field(default_factory=ServerMetrics)
    thresholds: ResourceThresholds = field(default_factory=ResourceThresholds)
    roles: list[str] = field(default_factory=list)  # e.g. ["AD_DS", "DNS", "DHCP"]
    tags: dict = field(default_factory=dict)

    def is_windows(self) -> bool:
        return self.server_type == ServerType.WINDOWS

    def is_linux(self) -> bool:
        return self.server_type == ServerType.LINUX

    def is_virtual(self) -> bool:
        return self.form_factor == FormFactor.VIRTUAL

    def is_cloud(self) -> bool:
        return self.form_factor == FormFactor.CLOUD

    def is_available(self) -> bool:
        return self.status == ServerStatus.RUNNING

    def cpu_alert_level(self) -> Optional[str]:
        if self.metrics.cpu_pct >= self.thresholds.cpu_crit_pct:
            return "CRITICAL"
        if self.metrics.cpu_pct >= self.thresholds.cpu_warn_pct:
            return "WARNING"
        return None

    def memory_alert_level(self) -> Optional[str]:
        if self.metrics.memory_pct >= self.thresholds.mem_crit_pct:
            return "CRITICAL"
        if self.metrics.memory_pct >= self.thresholds.mem_warn_pct:
            return "WARNING"
        return None

    def disk_alert_level(self) -> Optional[str]:
        if self.metrics.disk_pct >= self.thresholds.disk_crit_pct:
            return "CRITICAL"
        if self.metrics.disk_pct >= self.thresholds.disk_warn_pct:
            return "WARNING"
        return None

    def health_status(self) -> str:
        if any([
            self.cpu_alert_level() == "CRITICAL",
            self.memory_alert_level() == "CRITICAL",
            self.disk_alert_level() == "CRITICAL",
        ]):
            return "CRITICAL"
        if any([
            self.cpu_alert_level() == "WARNING",
            self.memory_alert_level() == "WARNING",
            self.disk_alert_level() == "WARNING",
        ]):
            return "WARNING"
        if self.status != ServerStatus.RUNNING:
            return "OFFLINE"
        return "HEALTHY"

    def has_role(self, role: str) -> bool:
        return role in self.roles

    def patch_compliant(self) -> bool:
        return self.patch_status == PatchStatus.COMPLIANT


class ServerInventory:
    def __init__(self):
        self._servers: dict[str, Server] = {}

    def register(self, server: Server) -> None:
        self._servers[server.hostname] = server

    def get(self, hostname: str) -> Optional[Server]:
        return self._servers.get(hostname)

    def all_servers(self) -> list[Server]:
        return list(self._servers.values())

    def by_status(self, status: ServerStatus) -> list[Server]:
        return [s for s in self._servers.values() if s.status == status]

    def by_type(self, server_type: ServerType) -> list[Server]:
        return [s for s in self._servers.values() if s.server_type == server_type]

    def by_form_factor(self, form_factor: FormFactor) -> list[Server]:
        return [s for s in self._servers.values() if s.form_factor == form_factor]

    def by_environment(self, env: str) -> list[Server]:
        return [s for s in self._servers.values() if s.environment.upper() == env.upper()]

    def with_role(self, role: str) -> list[Server]:
        return [s for s in self._servers.values() if s.has_role(role)]

    def unhealthy_servers(self) -> list[Server]:
        return [s for s in self._servers.values() if s.health_status() in ("CRITICAL", "WARNING")]

    def critical_servers(self) -> list[Server]:
        return [s for s in self._servers.values() if s.health_status() == "CRITICAL"]

    def patch_compliance_pct(self) -> float:
        servers = self.all_servers()
        if not servers:
            return 100.0
        compliant = sum(1 for s in servers if s.patch_compliant())
        return round(compliant / len(servers) * 100, 2)

    def overdue_patches(self) -> list[Server]:
        return [s for s in self._servers.values() if s.patch_status == PatchStatus.OVERDUE]

    def summary(self) -> dict:
        servers = self.all_servers()
        return {
            "total": len(servers),
            "running": len(self.by_status(ServerStatus.RUNNING)),
            "windows": len(self.by_type(ServerType.WINDOWS)),
            "linux": len(self.by_type(ServerType.LINUX)),
            "virtual": len(self.by_form_factor(FormFactor.VIRTUAL)),
            "cloud": len(self.by_form_factor(FormFactor.CLOUD)),
            "critical": len(self.critical_servers()),
            "patch_compliance_pct": self.patch_compliance_pct(),
            "overdue_patches": len(self.overdue_patches()),
        }
