# PayGuard Build & Verification Checklist

Legend: `[x]` passed/verified, `[ ]` pending, `[~]` partial / in progress / awaiting hardware.

## Architecture & Core Modules
- [x] PG2 protocol specification (`protocol/PG2_PROTOCOL.md`) and shared test vectors
- [x] RFC 8785 canonical JSON, strict duplicate-key parser, integer paise helpers, IST/UTC clock
- [x] Ed25519 crypto helpers (PyNaCl), PG2 23-field vector verification, legacy v1 7-field vector verification
- [x] SQLite WAL/STRICT/FK schema migrations (`migrations/001_initial.sql`)
- [x] Pure policy engine (LIMIT strict `<` & inclusive `<=`, EXACT quote binding, daily IST cap, tighter-policy override)
- [x] Trusted seller registry (`redbus_demo`, `other_demo`) & signed catalogue-backed offers
- [x] Private atomic mock bank ledger with balance invariant & rollback hook
- [x] Hash-chained audit log, server receipt key, signed checkpoint, evidence exporter
- [x] Standalone offline verifier (`python -m payguard.verify`)

## Transport, Agent & API
- [x] Serial signer transport (pySerial 115200 8N1, READY/HELLO/IDENTITY, pinning, PING/PONG, PRESENT/SIGNED/REJECTED/EXPIRED, CANCEL, RESULT, STOP/STOPPED, RECOVER/RECOVERED)
- [x] Simulator signer transport (isolated key, same PG2 contract, explicit local action, CLI `python -m payguard.simulator`)
- [x] Agent module (`Scripted agent`, `Simulated compromised agent`, optional `Live model` Ollama adapter) with 2 typed tools
- [x] Role-separated auth (`owner`, `agent`, `viewer`), CSRF protection, Host/Origin validation, authenticated WebSocket `/ws/dashboard`
- [x] FastAPI routes + OpenAPI + single-origin static serving of `web/dist`
- [x] Preflight CLI (`python -m payguard.preflight`) & isolated workspace initializer (`python -m payguard.workspace`)

## Firmware (`firmware/`)
- [x] Locked `platformio.ini` with `diagnostics`, `terminal`, `identity_test` environments
- [x] Shared hardware-independent `pg2_core` library (protocol parser, formatter, state machine, button debounce/priority)
- [x] Display driver (selectable SSD1306/SH1106/SSD1309, `addr7 << 1`, corner/row/long-seller/`INR 799.99` diagnostic pattern, I2C fault check)
- [x] Keystore (`Preferences`/NVS, Espressif hardware RNG, never prints/exports seed, locks on storage error)
- [x] Host unit test source written (`firmware/test/test_pg2_core.cpp`; no host g++ installed in env)
- [x] PlatformIO compile check for `diagnostics`, `terminal`, `identity_test` (3/3 SUCCESS)

## Frontend (`web/`)
- [x] Design system tokens (off-white, charcoal, deep blue, semantic green/amber/red, tabular numerals, ₹ glyph)
- [x] Main Console (editable prompt -> plain-language permission, LIMIT vs EXACT, strict vs inclusive, two ₹750 offers + inert hidden text inspector, aligned row comparison, decision & balance banner, OLED reconstruction preview, persistent Stop)
- [x] Attack Lab (editable scenarios hitting real API/policy/ledger)
- [x] History & Security Events + Detail drawer (signatures, rule trace, receipt, Verify original / Alter copy)
- [x] Device & Pairing panel (A/B fingerprint, redacted observed events, recovery workflow)
- [x] Receipt Verification view & Settings view
- [x] Frontend component tests (Vitest)
- [x] Production build (`web/dist`) with zero external CDNs

## Automated Validation & Rehearsal
- [x] pytest suite covering all 18 PS3 verification matrix rows + fake-serial framing tests + latency benchmark (18/18 PASS)
- [x] Offline verifier CLI tests (valid, +₹1 tamper, deleted interior event, truncated tail vs checkpoint, untrusted key)
- [x] Playwright E2E + responsive screenshots (`1366x768`, `1440x900`, `390x844`) with offline internet check (PASS, 0 console errors)
- [x] Generated real sample evidence bundle in `samples/`
- [x] Pi deployment scripts, systemd unit, wiring/bring-up/demo/threat-model/troubleshooting/API/validation docs

## Physical Hardware Acceptance (requires attached ESP32 A, ESP32 B, OLED, buttons, Pi 5)
- [ ] Board silkscreen & OLED supply voltage inspection (not run)
- [ ] OLED I2C scan & visual confirmation of border/corners/rows/long seller/`INR 799.99` (not run)
- [ ] 4-button diagnostic press/release test (GPIO18/19/25/26) (not run)
- [ ] Flash & enrol ESP32 A (`terminal`), verify live signature on Pi (not run)
- [ ] Physical LIMIT approval + wrong-seller block + allowed ₹750 debit + OLED/browser parity (not run)
- [ ] Physical EXACT approval + GPIO25 Stop during review + cold reboot persistence (not run)
- [ ] Deliberate 2-second Details hold recovery (not run)
- [ ] Swap ESP32 B (`identity_test`) into A's cable -> `DEVICE_KEY_MISMATCH` logged & spending refused (not run)
- [ ] USB disconnect mid-review + reconnect reconciliation (not run)
- [ ] Pi 5 cold boot offline systemd service startup (not run)
