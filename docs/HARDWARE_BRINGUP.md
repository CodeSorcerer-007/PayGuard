# Hardware Bring-Up & Physical Acceptance Checklist

> **Honesty rule:** Never mark a physical board check as passed from a simulator or compile test. Update each status below strictly after observing the real hardware.

## Bring-Up Procedure

### 1. Build and Inspect (no board required)
```sh
cd firmware
pio device list
pio run -e diagnostics -e terminal -e identity_test
```

### 2. Test ESP32 A (`diagnostics` → `terminal`)
1. Wire per [WIRING.md](WIRING.md) with USB unplugged.
2. Flash diagnostics (close monitors and stop the host bridge first):
   ```sh
   pio run -e diagnostics -t upload --upload-port PORT_A
   ```
3. Visually verify corners, alternating rows, long seller ID, `INR 799.99`, and all 4 buttons.
4. Edit `firmware/platformio.ini` `[env:terminal]` with the confirmed `PG_OLED_CONTROLLER`, `PG_OLED_ADDR_7BIT`, and `PG_DISPLAY_CONFIRMED=1`.
5. Flash ESP32 A:
   ```sh
   pio run -e terminal -t upload --upload-port PORT_A
   ```

### 3. Flash ESP32 B (`identity_test` only)
1. Unplug A, connect B with the **same data cable**.
2. Flash B (no OLED or buttons needed):
   ```sh
   pio run -e identity_test -t upload --upload-port PORT_B
   ```
3. Physically label both boards **A (PayGuard Key)** and **B (Identity Test / Spare)**. Never copy A's key to B. Never erase flash/NVS as a troubleshooting shortcut.

### 4. Prepare Raspberry Pi 5
```bash
bash deploy/install_pi.sh
sudo useradd --system --home /var/lib/payguard --create-home payguard || true
sudo usermod -aG dialout payguard
sudo mkdir -p /etc/payguard && sudo cp deploy/payguard.env.example /etc/payguard/payguard.env
sudo chmod 600 /etc/payguard/payguard.env
ls -l /dev/serial/by-id/
# Put A's /dev/serial/by-id/... path into /etc/payguard/payguard.env
timedatectl status   # Confirm plausible UTC clock (offline Pi boot check)
sudo cp deploy/payguard.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now payguard
```

### 5. Pair & Exercise Controls
1. Open the dashboard via loopback or SSH tunnel (`ssh -L 8000:127.0.0.1:8000 pi@<pi-ip>`).
2. Compare the 64-hex fingerprint shown on ESP32 A's OLED (press Details when idle) with the `Device & Pairing` tab. Pair explicitly.
3. Run Details and Reject before approving a new `LIMIT` challenge.
4. Execute the ₹750 wrong-seller (`other_demo`) block, then allowed (`redbus_demo`) debit. Verify OLED and browser show the same amount and reference.
5. Press physical Stop (`GPIO25`) during a pending `EXACT` challenge. Power-cycle A and restart `payguard.service`; confirm Stop persists and old permission cannot spend.
6. Swap in B using the same cable; confirm `DEVICE_KEY_MISMATCH` in audit log and zero spending. Reattach A, request owner recovery, hold Details (`GPIO26`) for 2 seconds, and confirm latch clears without reactivating old permissions.

## Physical Acceptance Record

| Check | Board / FW | Port | Display Profile | Expected Result | Observed Result | Status |
| --- | --- | --- | --- | --- | --- | --- |
| Silkscreen & 3.3 V OLED check | — | — | — | DevKit V1 confirmed, 3.3 V safe | No hardware attached in build env | **not run** |
| OLED I²C scan & pixel pattern | `diagnostics` | — | TBD | 7-bit addr printed, corners/rows/`INR 799.99` legible | No hardware attached in build env | **not run** |
| 4-button press/release test | `diagnostics` | — | TBD | GPIO18/19/25/26 clean events, no bounce/cross-talk | No hardware attached in build env | **not run** |
| Enrol A & live `PG2 IDENTITY` | `terminal` | — | TBD | Fingerprint matches OLED & Pi, key pinned | No hardware attached in build env | **not run** |
| Physical `LIMIT` + wrong seller + ₹750 debit | `terminal` | — | TBD | `other_demo` blocked ₹0; `redbus_demo` pays ₹750 | No hardware attached in build env | **not run** |
| Physical `EXACT` + GPIO25 Stop + reboot | `terminal` | — | TBD | Stop latches across ESP32 & Pi restart | No hardware attached in build env | **not run** |
| 2 s Details hold physical recovery | `terminal` | — | TBD | Latch clears; old grants remain revoked | No hardware attached in build env | **not run** |
| Swap ESP32 B in A's cable | `identity_test` | — | none | `DEVICE_KEY_MISMATCH` logged; spending blocked | No hardware attached in build env | **not run** |
| USB disconnect mid-review | `terminal` | — | TBD | Link stale <=3 s, spending blocked, no simulator fallback | No hardware attached in build env | **not run** |
| Pi 5 cold boot offline systemd start | Pi 5 8 GB | — | TBD | Service up, balance/audit/stop preserved | No Pi attached in build env | **not run** |
