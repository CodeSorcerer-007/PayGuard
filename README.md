# PayGuard

> **“AI can request your money. Only you can authorise it.”**

PayGuard is an integrated hardware and software prototype for **FinTech & Fraud Intelligence (PS3)**: a physical ESP32 Ed25519 authorisation key, local USB bridge (`PG2` protocol), Raspberry Pi 5 host service, deterministic policy engine, atomic SQLite mock ledger, hash-chained audit log, standalone offline verifier, React console, and isolated software simulator.

**Synthetic funds only.** No real money, UPI calls, banking credentials, card data, cloud databases, paid API keys, or internet access are required after installation.

## Quick Start (Windows Development)

```powershell
# 1. Create venv & install locked deps (already prepared if using this workspace)
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.lock.txt
.\.venv\Scripts\pip install --no-deps -e .

# 2. Build offline frontend assets
cd web; npm ci; npm run build; cd ..

# 3. Preflight check
.\.venv\Scripts\python -m payguard.preflight

# 4. Dual-mode start (switch anytime in Safety Lab -> My Key & Device)

# 4a. Software-Only Mode (zero USB hardware: simulator Key + software OLED monitor)
.\deploy\start.ps1 -Mode software

# (Optional second window: explicit simulator hardware button CLI)
.\.venv\Scripts\python -m payguard.simulator

# 4b. Hybrid Mode (1 ESP32 attached — either Key OR Monitor Console)
.\deploy\start.ps1 -Mode hybrid -SerialPort COM5      # USB Key + software monitor
.\deploy\start.ps1 -Mode hybrid -MonitorPort COM6     # Simulator Key + USB monitor

# 4c. Hardware-Combined Mode (2 ESP32 boards simultaneously on distinct ports)
.\deploy\start.ps1 -Mode hardware -SerialPort COM5 -MonitorPort COM6

# Backward-compatible shortcut:
.\deploy\start.ps1 -SignerMode serial -SerialPort COM5

# Stop server
.\deploy\stop.ps1 -Port 8000
```

## Dual-Mode Operation

PayGuard runs full-fledged in three operating profiles, with live runtime switching inside **Safety Lab → My Key & Device** (`GET /api/hardware/ports`, `GET /api/runtime/mode`, `POST /api/runtime/mode`):

- **Software-Only (`software`)**: Isolated Ed25519 simulator signer + software OLED mirror. Full policy engine, ledger, proofs, and attack lab work with zero USB devices.
- **Hybrid (`hybrid`)**: Pairs a single ESP32 board (either the `PG2` PayGuard Key or the Monitor Console) with the software counterpart for the other role.
- **Hardware-Combined (`hardware`)**: Connects both the USB `PG2` PayGuard Key signer (`PG_SERIAL_PORT`) and the USB ESP32 Monitor Console (`PG_MONITOR_PORT`) simultaneously on distinct ports.

**Security invariants preserved across mode switches:** no silent fallback to simulator on hardware unplug or fault, pending challenges cancelled, active cross-mode permissions revoked (`MODE_SWITCH`), Emergency Stop remains latched across switches, separate pinned fingerprints stored for `simulator` vs `terminal` (`data_dir/mode_pins.json`), and assigning the same port to both Key and Monitor is rejected (`409`).

## Raspberry Pi 5 Launch

```bash
bash deploy/install_pi.sh
# Configure /etc/payguard/payguard.env with SIGNER_MODE=serial and /dev/serial/by-id/...
bash deploy/start_pi.sh
```

See [docs/HARDWARE_BRINGUP.md](docs/HARDWARE_BRINGUP.md) for systemd setup, serial group permissions, and offline clock checks.

## Key Commands

| Action | Command |
| --- | --- |
| Full automated validation | `.\deploy\test.ps1` (or `pytest -v`) |
| Isolated fresh demo workspace | `.\.venv\Scripts\python -m payguard.workspace init --dir data/run2` |
| Offline receipt verifier | `.\.venv\Scripts\python -m payguard.verify samples/evidence.json --trust samples/trusted-public.json --checkpoint samples/checkpoint.json` |
| Firmware build (no board needed) | `cd firmware && pio run -e diagnostics -e terminal -e identity_test` |
| Flash diagnostics to ESP32 A | `cd firmware && pio run -e diagnostics -t upload --upload-port PORT_A` |
| Flash terminal to ESP32 A | `cd firmware && pio run -e terminal -t upload --upload-port PORT_A` |
| Flash identity test to ESP32 B | `cd firmware && pio run -e identity_test -t upload --upload-port PORT_B` |

## Documentation Index

- [protocol/PG2_PROTOCOL.md](protocol/PG2_PROTOCOL.md) — Authoritative wire protocol, 23-field payload, test vectors, and redacted transcript
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — System architecture and trust boundaries
- [docs/WIRING.md](docs/WIRING.md) — Classic ESP32 DevKit V1 pin map, SVG/ASCII diagram, OLED identification, safety checks
- [docs/HARDWARE_BRINGUP.md](docs/HARDWARE_BRINGUP.md) — Step-by-step bring-up and physical acceptance checklist
- [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md) — 180-second judge demo script & optional Board B swap challenge
- [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md) — Security guarantees, disclosed limits, and primary source citations
- [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) — USB, CH340/CP2102, dialout, reset-on-open, clock drift, OLED fixes
- [docs/API.md](docs/API.md) — Protected API surfaces and examples
- [docs/VALIDATION_REPORT.md](docs/VALIDATION_REPORT.md) — Exact test commands, outcomes, race counts, latency metrics, hardware status
- [docs/checklist.md](docs/checklist.md) — Live implementation & verification checklist
- [android/README.md](android/README.md) — Native Kotlin + Jetpack Compose Android app (live host + on-device Ed25519 sandbox)
