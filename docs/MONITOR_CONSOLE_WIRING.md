# PayGuard Physical Monitoring & Emergency-Control Console — Wiring & Setup Guide

> **Security Disclosure (Read First)**
> This console is a **non-authorising** monitoring and emergency-control companion.
> - It holds **no signing keys** and **never approves, signs, or authorises payments**.
> - All payment decisions, policy checks, and Emergency STOP enforcement live exclusively in the **Raspberry Pi 5 (`PayGuardService`) backend** and persist in SQLite even if USB disconnects.
> - The physical **Resume** button (Button 2) **cannot** clear or bypass an active Emergency STOP. Stop must first be cleared through PayGuard's authorised recovery flow.
> - This hardware setup is **not claimed to be tamper-proof or cryptographically secure**. It is intended for local monitoring and emergency-stop control with simulated funds only.

---

## 1. Hardware Bill of Materials

- **Raspberry Pi 5 (8 GB)** running the main PayGuard backend (`payguard/`)
- **ESP32 DevKit V1** (DOIT classic 30/38-pin ESP32 — **separate** from any `PG2` signing-key ESP32 A if both are attached)
- **1.96-inch 4-pin I2C OLED display** (`VCC`, `GND`, `SDA`, `SCL`, 128×64; typically `SSD1306`, `SH1106`, or `SSD1309` controller)
- **4 momentary tactile push buttons** (normally open)
- **USB data cable** (USB-A on Pi 5 → Micro-USB / USB-C on ESP32 DevKit V1 — **must carry data**, not charge-only)
- Breadboard and jumper wires

---

## 2. Exact Wiring Instructions

### Power Safety Check
- **Use `3.3V` (3V3) for the OLED `VCC` pin**, never `5V`, unless your specific display breakout explicitly marks a 5V regulator.
- All four push buttons use the ESP32's internal pull-up resistors (`INPUT_PULLUP`), so **no external resistors are required**; wire one leg of each button to its GPIO pin and the other leg to `GND`.
- Share a common `GND` between the ESP32, the OLED, and all four push buttons.

### Pin Mapping Table

| Component | Pin on Component | ESP32 DevKit V1 Pin | Notes |
| --- | --- | --- | --- |
| 1.96" I2C OLED | `VCC` | `3V3` | Check module silkscreen before applying power |
| 1.96" I2C OLED | `GND` | `GND` | Common ground |
| 1.96" I2C OLED | `SDA` | `GPIO 21` | Hardware I2C SDA (`PG_PIN_SDA`) |
| 1.96" I2C OLED | `SCL` | `GPIO 22` | Hardware I2C SCL (`PG_PIN_SCL`) |
| Button 1 — **Emergency STOP** | Pin A / Pin B | `GPIO 25` → `GND` | Active LOW, `INPUT_PULLUP` (`PG_MON_PIN_STOP`) |
| Button 2 — **Resume** | Pin A / Pin B | `GPIO 18` → `GND` | Active LOW, `INPUT_PULLUP` (`PG_MON_PIN_RESUME`) |
| Button 3 — **Next alert** | Pin A / Pin B | `GPIO 19` → `GND` | Active LOW, `INPUT_PULLUP` (`PG_MON_PIN_NEXT`) |
| Button 4 — **Previous alert** | Pin A / Pin B | `GPIO 26` → `GND` | Active LOW, `INPUT_PULLUP` (`PG_MON_PIN_PREV`) |
| Host Link | USB port | Pi 5 USB port | Serial `115200 8N1` (`/dev/ttyUSB0` or `/dev/ttyACM0`) |

### Wiring Schematic (ASCII)

```text
+-----------------------+              USB Data Cable (115200 8N1)              +------------------------+
|   Raspberry Pi 5      | <===================================================> |    ESP32 DevKit V1     |
|   (PayGuard Backend)  |             PGMON1 ASCII line protocol                |    (Monitor Console)   |
+-----------------------+                                                       |                        |
                                                                                |  3V3  -------+         |
  1.96" I2C OLED (4-pin)                                                        |  GND  -----+ |         |
  +--------------------+                                                        |  GPIO21 ---|-|-> SDA   |
  | VCC | GND |SDA|SCL | <-----------------------------------------------------+  GPIO22 ---|-|-> SCL   |
  +--------------------+           VCC<-3V3, GND<-GND, SDA<-21, SCL<-22         |            | |         |
                                                                                |  GPIO25 ---[BTN1 STOP]--GND
                                                                                |  GPIO18 ---[BTN2 RSM]---GND
                                                                                |  GPIO19 ---[BTN3 NEXT]--GND
                                                                                |  GPIO26 ---[BTN4 PREV]--GND
                                                                                +------------------------+
```

> **OLED Controller Selection:** In [`firmware/platformio.ini`](../firmware/platformio.ini) under `[env:monitor_console]`:
> - `PG_OLED_CONTROLLER=1` for `SSD1306` (default)
> - `PG_OLED_CONTROLLER=2` for `SH1106`
> - `PG_OLED_CONTROLLER=3` for `SSD1309`
> - `PG_OLED_ADDR_7BIT=0x3C` (change to `0x3D` if your module scans at `0x3D` via `[env:diagnostics]`).

---

## 3. Protocol Summary (`PGMON1`, Printable ASCII, `115200 8N1`)

All incoming frames are length-capped (`<= 200 bytes` on Pi, `<= 220 bytes` on ESP32), validated against strict printable-ASCII regexes, deduplicated by monotonic `seq` per `boot_id`, and debounced with both 50 ms firmware switch debounce and 350 ms cooldown.

- **ESP32 → Pi:**
  - `HELLO|<fw_version>|<boot_id>`
  - `PONG|<boot_id>`
  - `BTN|<seq>|<STOP|RESUME|NEXT|PREV>|<boot_id>`
- **Pi → ESP32:**
  - `STATE|<MONITORING|ALERT|STOPPED>|<active>|<suspicious>|<idx>|<total>|<agent>|<seller>|<amount>|<category>|<reason>`
  - `ACK|<seq>|<cmd>|<result>`
  - `PING|<unix_ts>`

If the host heartbeat stops for > 6 seconds, the OLED displays `USB/PI OFFLINE` / `CHECK PI USB CABLE` while keeping any latched `STOPPED` indicator visible until the Pi explicitly reports a non-`STOPPED` state.

---

## 4. Flashing the ESP32 Monitor Console Firmware

From `firmware/`:

```bash
# 1. Verify OLED controller & address first (optional but recommended)
pio run -e diagnostics -t upload
pio device monitor -b 115200

# 2. Build and flash the monitor console firmware (separate from signing key envs!)
pio run -e monitor_console
pio run -e monitor_console -t upload
```

Note: `pio run -e monitor_console` does **not** touch or replace `diagnostics`, `terminal`, or `identity_test`.

---

## 5. Running the Raspberry Pi 5 Serial Link

First confirm the serial device name after plugging in the ESP32:

```bash
ls -l /dev/ttyUSB* /dev/ttyACM* /dev/serial/by-id/
sudo usermod -aG dialout "$USER"   # log out/in once so non-root can open the USB port
```

You have **two supported ways** to connect the console to PayGuard. Pick **one** (do not attach both processes to the same serial port).

### Option A — In-Process (Simplest)

Set `PG_MONITOR_PORT` on the existing PayGuard server; `api.py` automatically launches `MonitorSerialBridge` in a resilient background thread with reconnect backoff (`1s → 5s`):

```bash
export PG_MONITOR_PORT=/dev/ttyUSB0
export PG_MONITOR_BAUD=115200
export PG_DEMO_MODE=true
export SIGNER_MODE=simulator   # or serial if ESP32 A signing key is also connected
uvicorn payguard.api:app --host 127.0.0.1 --port 8000
```

### Option B — Standalone `systemd` Serial Service

Use [`scripts/monitor_serial_service.py`](../scripts/monitor_serial_service.py) with [`deploy/payguard-monitor.service`](../deploy/payguard-monitor.service):

```bash
# Interactive test (read PG_OWNER_TOKEN from your protected credentials store; do not hardcode)
export PG_OWNER_TOKEN="<your-owner-token>"
python3 scripts/monitor_serial_service.py --port /dev/ttyUSB0 --baud 115200 --api-url http://127.0.0.1:8000

# Or install as a systemd service on Raspberry Pi 5
sudo cp deploy/payguard-monitor.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now payguard-monitor.service
sudo journalctl -u payguard-monitor.service -f
```

> On the standalone daemon, pressing Button 2 (`RESUME`) checks `GET /api/monitor/status` first and refuses to resume (`RECOVERY_REQUIRED`) while `stopped` is `true`, matching Option A's security invariant.

---

## 6. Software Demonstration (No Hardware Required)

Run the end-to-end 8-step simulated demo against an isolated temporary SQLite database:

```powershell
# Windows PowerShell
.\.venv\Scripts\python.exe scripts\demo_multi_agent_monitor.py
```

```bash
# Raspberry Pi / Linux
python3 scripts/demo_multi_agent_monitor.py
```

Steps executed:
1. Four simulated AI agents submit payment requests concurrently (`agent_travel_alpha`, `agent_budget_beta`, `agent_promo_gamma`, `agent_fees_delta`).
2. PayGuard's existing policy engine independently approves, rejects, or flags suspicious requests.
3. OLED `STATE|...` frames mirror agent, amount, seller, status, and suspicious count.
4. `NEXT` (Button 3) and `PREV` (Button 4) cycle through alerts.
5. Physical `STOP` (Button 1) durably latches Emergency STOP and revokes active permissions.
6. USB disconnects — subsequent multi-agent payment requests remain `BLOCKED` (`STOPPED`).
7. Physical `RESUME` (Button 2) is denied (`RECOVERY_REQUIRED`) while Stop is latched.
8. Authorised PayGuard recovery clears Stop; Button 2 then reports `RESUMED`.

---

## 7. Current Verification Scope & Honest Limitations

- Automated tests (`tests/test_monitor_console.py`), `demo_multi_agent_monitor.py`, PlatformIO firmware compilation (`pio run -e monitor_console`), and browser E2E (`tests_e2e/verify_app.py`) run purely on software/simulator.
- Physical bench tests with an attached Raspberry Pi 5, ESP32 DevKit V1, 1.96" OLED, and wired push buttons are **not run** in the CI/Windows build environment and must be verified on real hardware before field use.
- **Not tamper-proof:** An attacker with physical access to the USB cable, breadboard, or ESP32 can spoof serial buttons (`BTN|...|STOP`) or disconnect the display. Because the ESP32 cannot approve payments, the worst physical console failure is a denial-of-service (`STOP`) or stale display — never an unauthorised debit.
