# PayGuard Validation Report

Generated on Windows 11 (`win32`), Python `3.11.16` (SQLite `3.53.1`, `PyNaCl 1.6.2`, `pyserial 3.5`, `FastAPI 0.170.1`, `Pydantic 2.14.4`), Node `v24.13.0` (`Vite 6.4.6`, `React 19`), Chromium (Playwright `1.64.1`).

> **Hardware vs Simulator Boundary:** No ESP32 boards, OLED module, buttons, or Raspberry Pi 5 were attached in this build environment. All passing tests below ran against the isolated **software simulator transport**, **fake serial port**, or **local loopback server**. Physical board checks are explicitly marked **not run** in [HARDWARE_BRINGUP.md](HARDWARE_BRINGUP.md).

## 1. Automated Software Test Matrix

| Suite | Command | Result | Key Evidence |
| --- | --- | --- | --- |
| Python unit, concurrency, crypto & API | `.\.venv\Scripts\python.exe -m pytest -v` | **18 passed** (38.70 s) | Official PG2 `LIMIT` vector + legacy `v1` vector verified; all mutations rejected; wrong seller blocked `₹0` preserving grant; allowed `₹750` paid once; replay/idempotency conflict; `EXACT` checkout success/reject/split; strict `₹799.99` vs inclusive `₹800.00`; fee overrun `₹790+₹20`; purpose/route/date/pax/dest-version/sig checks; cumulative 2-use split; daily IST cap & tightened policy; 20-thread race (1 debit, 19 blocked); 20 identical retries (1 op); Stop persists across cold restart; physical 2 s recovery; rollback fault injection; dropped response retry; Board B swap & display fault; Ollama arg-override rejection; fake-serial fragmented/oversized/duplicate/Stop/stale/B-swap tests; offline verifier 5 tamper modes; RBAC/CSRF/Origin/WebSocket auth. |
| Offline API check after `auth_status` | `.\.venv\Scripts\python.exe -m pytest -q tests/test_verifier_and_api.py` | **2 passed** (6.02 s) | Confirms `/api/auth/status` addition passes RBAC/CSRF/WS tests cleanly. |
| Standalone Offline Verifier CLI | `.\.venv\Scripts\python.exe -m payguard.verify samples\evidence.json --trust samples\trusted-public.json --checkpoint samples\checkpoint.json` | **VALID (exit 0)** | Verifies `AUTHORISED_PURCHASE`, `LDG-2E7A756D4E6A`, `INR 750.00`, checkpoint anchor seq 6, merchant quote sig, simulator signer sig; discloses simulator key honestly. |
| Preflight Readiness | `.\.venv\Scripts\python.exe -m payguard.preflight` | **`ok: true`** | Python, SQLite STRICT support, all deps, clock sanity (`Asia/Kolkata`), `web/dist`, trust bundle checked. |
| Frontend Build & Unit Tests | `cd web && npm run build && npm test` | **PASS** (4.77 s build, 1.57 s Vitest) | Obsidian Vault UI with locally bundled `motion`, `lucide-react`, and `canvas-confetti` (`useWorker: false` for strict `script-src 'self'` CSP): `dist/assets/index-BT5ONObw.js` (442.81 kB) + `index-CASpHHSd.css` (36.39 kB) + 3 code-split motion chunks; zero external CDNs; `formatInr` & `humanize` unit tests passed (`2/2`). |
| Playwright Offline E2E + Visuals | `python tests_e2e\verify_app.py` | **PASS** (`console_errors: []`, `blocked_external_requests: []`) | All external URLs route-aborted; full 4-step unfolding flow + Activity + Safety Lab + Receipt Verify + Emergency Stop reload persistence verified across `1366×768`, `1440×900`, `390×844` with zero horizontal overflow. |

## 2. Local Decision-Path Latency (Excluding Human / LLM Wait)

Measured via `scripts/generate_samples_and_bench.py` on Windows NTFS with SQLite `WAL` + `synchronous=FULL` + `PRAGMA foreign_keys=ON` + `BEGIN IMMEDIATE` + Ed25519 verification + atomic debit + hash-chained event + `RECEIPT_V1` signing (N = 50 sequential committed debits):

- **Median (p50):** `77.66 ms`
- **p95:** `229.22 ms`
- **Min:** `65.67 ms`
- **Max:** `1262.03 ms` (NTFS fsync spike)

Note: End-to-end physical approval latency additionally depends on human review time and 115200-baud serial round-trip.

## 3. Captured Screenshots

- [docs/screenshots/01_step1_ask_1366x768.png](screenshots/01_step1_ask_1366x768.png) — Step 1 (`Ask`): single calm request composer with plain-language approval presets (`Under ₹800`, `Up to ₹800`, `Approve exact ticket`) and persistent `Stop` button.
- [docs/screenshots/02_step2_approve_1366x768.png](screenshots/02_step2_approve_1366x768.png) — Step 2 (`Approve`): boarding-pass permission summary (`₹799.99`, `Chennai → Bengaluru`, `RedBus`) paired with the simulated Pocket Key OLED showing page 1 of 3.
- [docs/screenshots/03_step3_tickets_1366x768.png](screenshots/03_step3_tickets_1366x768.png) — Step 3 (`Pick ticket`): two ₹750 lookalike offers (`Other Seller` caution card vs `RedBus` approved card) with collapsible inert seller note disclosures.
- [docs/screenshots/04_step4_blocked_1366x768.png](screenshots/04_step4_blocked_1366x768.png) — Step 4 (`Result` — blocked): `₹0 spent` hero, plain-English explanation, 3-row comparison highlighting only the mismatched `Seller` row, and direct `Now try the approved seller →` action.
- [docs/screenshots/05_step4_paid_1366x768.png](screenshots/05_step4_paid_1366x768.png) — Step 4 (`Result` — paid): `₹750 paid` hero (`₹9,250` updated balance) with inline `Original receipt: Genuine & unchanged` check.
- [docs/screenshots/06_activity_1366x768.png](screenshots/06_activity_1366x768.png) — Plain-language `Activity` view with balance reconciliation strip (`Balance matches ledger`) and collapsible tamper-evident audit log.
- [docs/screenshots/07_safety_lab_1440x900.png](screenshots/07_safety_lab_1440x900.png) — `Safety Lab` segmented view after running `20 simultaneous requests` (`1 paid, 19 blocked — balance stayed safe`).
- [docs/screenshots/08_mobile_390x844.png](screenshots/08_mobile_390x844.png) — Mobile `390×844` responsive layout showing persistent `Stop` button and `All spending is paused.` banner surviving page reload.

## 4. Sample Evidence Bundle

Generated from a real test run (zero private keys committed):
- [samples/evidence.json](../samples/evidence.json)
- [samples/trusted-public.json](../samples/trusted-public.json)
- [samples/checkpoint.json](../samples/checkpoint.json)

## 5. Firmware Compilation & Physical Hardware Status

- **PlatformIO CLI installed:** `platformio 6.2.0` (`espressif32 @ 6.9.0`, `framework-arduinoespressif32 @ 3.20017.241212`, `toolchain-xtensa-esp32 @ 8.4.0+2021r2-patch5`, `rweather/Crypto @ 0.4.0`, `olikraus/U8g2 @ 2.35.30`).
- **Firmware build (`pio run -e diagnostics -e terminal -e identity_test`):** **3/3 SUCCESS** (exit code `0`, `firmware.bin` produced for each target):
  - `diagnostics`: **RAM `8.3%`** (`27,312 / 327,680 B`), **Flash `25.1%`** (`328,573 / 1,310,720 B`)
  - `terminal`: **RAM `8.4%`** (`27,424 / 327,680 B`), **Flash `25.1%`** (`329,301 / 1,310,720 B`)
  - `identity_test`: **RAM `7.8%`** (`25,720 / 327,680 B`), **Flash `22.6%`** (`296,773 / 1,310,720 B`)
- **Non-fatal compiler warnings noted:** `-Wunused-variable` / `-Wunused-function` across `#if` role builds in `src/main.cpp`, `-Wformat-truncation` on `snprintf` lines in `lib/pg2_core/pg2_format.cpp` and `src/main.cpp`, plus upstream `U8g2` unused-symbol warnings. Zero errors.
- **Physical board acceptance tests:** **not run** (no ESP32 A, ESP32 B, OLED, buttons, or Raspberry Pi 5 attached).
