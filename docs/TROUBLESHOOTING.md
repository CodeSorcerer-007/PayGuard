# Operator Troubleshooting Guide

| Symptom | Likely Cause | Fix |
| --- | --- | --- |
| No COM / `/dev/ttyUSB*` port detected | Charge-only USB cable or missing CP2102/CH340 driver | Swap to a known **data** USB cable. On Windows check Device Manager → Ports; on Linux check `dmesg \| tail` and `ls -l /dev/serial/by-id/`. |
| `Permission denied` opening `/dev/ttyUSB0` | User not in `dialout` group | `sudo usermod -aG dialout $USER`, then log out/in (or add `SupplementaryGroups=dialout` in systemd). |
| `Resource busy` / upload fails | Host bridge or serial monitor holds port | Stop `payguard.service` (`sudo systemctl stop payguard`) or close `pio device monitor` before flashing. Only one process may own the port. |
| Board resets on serial open | DTR/RTS auto-reset circuit on DevKit V1 | Expected on connect; `SerialSignerTransport` waits for fresh `PG2 READY` and runs `HELLO`/`IDENTITY` before marking online. |
| Display blank or shifted 2 px | Wrong I²C address or SH1106 vs SSD1306 controller | Run `diagnostics` firmware, read the 7-bit address from serial monitor, set `PG_OLED_CONTROLLER=2` for SH1106 or `3` for SSD1309. Ensure `addr7 << 1` is used by U8g2 (handled automatically). |
| Signing disabled (`DISPLAY_UNVERIFIED`) | `PG_DISPLAY_CONFIRMED=0` or I²C fault | Pass visual diagnostic check on the physical OLED first, then set `PG_DISPLAY_CONFIRMED=1` in `[env:terminal]` and reflash A. |
| `DEVICE_KEY_MISMATCH` after plugging in board | ESP32 B attached, or board swapped | Expected safety behavior! Pin for A is preserved. Reattach A. To legitimately replace A with a spare, move hardware with power off, flash `terminal`, repeat diagnostics, and deliberately re-enrol in a new workspace. |
| `clock_sanity` fails on offline Pi | Pi 5 lacks battery RTC time after cold boot | Run `timedatectl status`, sync once over NTP/local router or set UTC time manually (`sudo date -u -s "YYYY-MM-DD HH:MM:SS"`) before launching. |
| Do **not** erase flash/NVS to fix pairing | Destroys enrolled Ed25519 identity | Create a fresh isolated workspace via `python -m payguard.workspace init --dir data/run2` instead of wiping hardware keys. |
