# enterprise-infrastructure-platform-poc

A Python POC demonstrating enterprise infrastructure management capabilities: Windows/Linux server inventory with health monitoring, Hyper-V/VMware virtualisation lifecycle management, and SAN/NAS storage provisioning with tiering policies.

## Domain Coverage

| Module | Concepts Demonstrated |
|--------|----------------------|
| `server_inventory.py` | Server tracking, patch compliance, CPU/memory/disk alerting |
| `virtualization_manager.py` | VM lifecycle, live migration, snapshot management, host capacity |
| `storage_manager.py` | SAN/NAS provisioning, storage tiering, capacity planning |

## Key Features

- **Server Inventory** — tracks Windows/Linux servers across physical, virtual, and cloud form factors; health alerting at WARNING/CRITICAL thresholds; patch compliance reporting
- **Virtualisation Manager** — Hyper-V/VMware/KVM hypervisor host modelling; live VM migration with capacity and state validation; snapshot lifecycle; over-provisioning detection
- **Storage Manager** — SAN/NAS volume allocation with best-fit provisioning; multi-tier storage (PERFORMANCE/STANDARD/COOL/ARCHIVE); near-capacity alerting; high-latency volume detection

## Tech Stack

- Python 3.11 — dataclasses, enums, type hints
- pytest — 90 unit tests, zero external dependencies

## Running Tests

```bash
python -m pytest tests/ -v --tb=short
```

## Test Coverage

```
tests/test_server_inventory.py      — 30 tests (Server, ServerInventory, health alerts)
tests/test_virtualization_manager.py — 30 tests (VirtualMachine, HypervisorHost, VirtualizationManager)
tests/test_storage_manager.py       — 30 tests (StorageVolume, StoragePool, StorageManager)
```

## Project Structure

```
enterprise-infrastructure-platform-poc/
├── server_inventory.py          # Server tracking & health monitoring
├── virtualization_manager.py    # VM lifecycle & migration
├── storage_manager.py           # Storage provisioning & tiering
└── tests/
    ├── test_server_inventory.py
    ├── test_virtualization_manager.py
    └── test_storage_manager.py
```
