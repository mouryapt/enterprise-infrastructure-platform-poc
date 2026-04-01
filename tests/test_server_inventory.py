"""Tests for ServerInventory — server tracking, health, patch compliance."""

import pytest
from server_inventory import (
    Server, ServerInventory, ServerType, FormFactor, ServerStatus,
    PatchStatus, ServerMetrics, ResourceThresholds
)


@pytest.fixture
def windows_server():
    return Server(
        hostname="WIN-DC01",
        server_type=ServerType.WINDOWS,
        form_factor=FormFactor.VIRTUAL,
        os_version="Windows Server 2022",
        ip_address="10.0.1.10",
        environment="PROD",
        owner_team="infrastructure",
        roles=["AD_DS", "DNS", "DHCP"],
        patch_status=PatchStatus.COMPLIANT,
    )


@pytest.fixture
def linux_server():
    return Server(
        hostname="LNX-WEB01",
        server_type=ServerType.LINUX,
        form_factor=FormFactor.CLOUD,
        os_version="RHEL 9",
        ip_address="10.0.2.20",
        environment="PROD",
        owner_team="web",
        patch_status=PatchStatus.OVERDUE,
    )


@pytest.fixture
def inventory(windows_server, linux_server):
    inv = ServerInventory()
    inv.register(windows_server)
    inv.register(linux_server)
    return inv


# --- Server properties ---

class TestServer:
    def test_is_windows(self, windows_server):
        assert windows_server.is_windows() is True
        assert windows_server.is_linux() is False

    def test_is_linux(self, linux_server):
        assert linux_server.is_linux() is True
        assert linux_server.is_windows() is False

    def test_is_virtual(self, windows_server):
        assert windows_server.is_virtual() is True
        assert windows_server.is_cloud() is False

    def test_is_cloud(self, linux_server):
        assert linux_server.is_cloud() is True
        assert linux_server.is_virtual() is False

    def test_is_available_when_running(self, windows_server):
        assert windows_server.is_available() is True

    def test_not_available_when_stopped(self, windows_server):
        windows_server.status = ServerStatus.STOPPED
        assert windows_server.is_available() is False

    def test_has_role(self, windows_server):
        assert windows_server.has_role("AD_DS") is True
        assert windows_server.has_role("IIS") is False

    def test_patch_compliant(self, windows_server):
        assert windows_server.patch_compliant() is True

    def test_patch_not_compliant_overdue(self, linux_server):
        assert linux_server.patch_compliant() is False


# --- Health alerts ---

class TestServerHealth:
    def test_no_cpu_alert_low_usage(self, windows_server):
        windows_server.metrics.cpu_pct = 40.0
        assert windows_server.cpu_alert_level() is None

    def test_cpu_warning(self, windows_server):
        windows_server.metrics.cpu_pct = 85.0
        assert windows_server.cpu_alert_level() == "WARNING"

    def test_cpu_critical(self, windows_server):
        windows_server.metrics.cpu_pct = 96.0
        assert windows_server.cpu_alert_level() == "CRITICAL"

    def test_memory_warning(self, windows_server):
        windows_server.metrics.memory_pct = 87.0
        assert windows_server.memory_alert_level() == "WARNING"

    def test_memory_critical(self, windows_server):
        windows_server.metrics.memory_pct = 96.0
        assert windows_server.memory_alert_level() == "CRITICAL"

    def test_disk_warning(self, windows_server):
        windows_server.metrics.disk_pct = 82.0
        assert windows_server.disk_alert_level() == "WARNING"

    def test_disk_critical(self, windows_server):
        windows_server.metrics.disk_pct = 91.0
        assert windows_server.disk_alert_level() == "CRITICAL"

    def test_health_status_healthy(self, windows_server):
        windows_server.metrics = ServerMetrics(cpu_pct=30, memory_pct=40, disk_pct=50)
        assert windows_server.health_status() == "HEALTHY"

    def test_health_status_warning(self, windows_server):
        windows_server.metrics = ServerMetrics(cpu_pct=82, memory_pct=40, disk_pct=50)
        assert windows_server.health_status() == "WARNING"

    def test_health_status_critical(self, windows_server):
        windows_server.metrics = ServerMetrics(cpu_pct=97, memory_pct=40, disk_pct=50)
        assert windows_server.health_status() == "CRITICAL"

    def test_health_status_offline(self, windows_server):
        windows_server.status = ServerStatus.STOPPED
        assert windows_server.health_status() == "OFFLINE"


# --- ServerInventory ---

class TestServerInventory:
    def test_register_and_get(self, inventory, windows_server):
        assert inventory.get("WIN-DC01") is windows_server

    def test_by_type_windows(self, inventory):
        win = inventory.by_type(ServerType.WINDOWS)
        assert len(win) == 1
        assert win[0].hostname == "WIN-DC01"

    def test_by_type_linux(self, inventory):
        lnx = inventory.by_type(ServerType.LINUX)
        assert len(lnx) == 1

    def test_by_form_factor_virtual(self, inventory):
        virtual = inventory.by_form_factor(FormFactor.VIRTUAL)
        assert len(virtual) == 1

    def test_by_environment(self, inventory):
        prod = inventory.by_environment("PROD")
        assert len(prod) == 2

    def test_with_role(self, inventory):
        dc = inventory.with_role("AD_DS")
        assert len(dc) == 1
        assert dc[0].hostname == "WIN-DC01"

    def test_patch_compliance_pct_partial(self, inventory):
        # 1 compliant, 1 overdue = 50%
        pct = inventory.patch_compliance_pct()
        assert pct == 50.0

    def test_overdue_patches(self, inventory):
        overdue = inventory.overdue_patches()
        assert len(overdue) == 1
        assert overdue[0].hostname == "LNX-WEB01"

    def test_unhealthy_servers(self, inventory, windows_server):
        windows_server.metrics.cpu_pct = 97.0
        unhealthy = inventory.unhealthy_servers()
        assert any(s.hostname == "WIN-DC01" for s in unhealthy)

    def test_critical_servers(self, inventory, linux_server):
        linux_server.metrics.disk_pct = 92.0
        critical = inventory.critical_servers()
        assert any(s.hostname == "LNX-WEB01" for s in critical)

    def test_summary_structure(self, inventory):
        summary = inventory.summary()
        assert "total" in summary
        assert "running" in summary
        assert "patch_compliance_pct" in summary

    def test_patch_compliance_100_all_compliant(self):
        inv = ServerInventory()
        s = Server("HOST1", ServerType.WINDOWS, FormFactor.PHYSICAL, "Win2022",
                   "10.0.0.1", "PROD", "team", patch_status=PatchStatus.COMPLIANT)
        inv.register(s)
        assert inv.patch_compliance_pct() == 100.0

    def test_empty_inventory_100_pct_compliance(self):
        inv = ServerInventory()
        assert inv.patch_compliance_pct() == 100.0
