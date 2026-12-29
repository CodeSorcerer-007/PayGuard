# PayGuard Native Android App

Native Kotlin + Jetpack Compose + Material 3 Android companion and standalone verification platform for **PayGuard** (*“AI can request your money. Only you can authorise it.”*).

**Synthetic funds only.** No real money, UPI calls, banking credentials, or internet access are required for the on-device sandbox or offline receipt verification.

## Features

- **Dual Operating Modes** (switch anytime via the connection indicator in the top bar):
  - **On-Device Sandbox**: Standalone deterministic PayGuard engine running on Android with real BouncyCastle Ed25519 keys, RFC 8785 (JCS) canonical JSON, SHA-256 hash-chained audit logs, Mutex-serialized atomic commits, synthetic `₹10,000` balance, and all 12 Attack Lab checks (including 20-way concurrent race and idempotent retry tests).
  - **Live PayGuard Host**: Connects to a Raspberry Pi 5 or desktop FastAPI backend over HTTP(S) + WebSocket (`/ws/dashboard`) using `Authorization: Bearer <token>` (tokens encrypted at rest with Android Keystore AES-256-GCM).
- **Guided 4-Step Approval Flow (`Home`)**:
  1. **Ask** — Prompt composer with `Under ₹800` (`79,999` paise strict), `Up to ₹800` (`80,000` paise inclusive), and `Exact ₹750` presets plus exact cutoff breakdown.
  2. **Approve** — Interactive matte obsidian **PayGuard Key** SSD1306 OLED mirror with 3-page review gating (`Next`/`Details` must cycle all 3 pages before `Approve` unlocks), countdown timer, haptic feedback, and raw digest/fingerprint inspection.
  3. **Pick Ticket** — Side-by-side comparison of matching quotes (`other_demo` vs `redbus_demo`) with expandable hidden seller note (prompt-injection defense demo).
  4. **Result** — Clear `PAID`/`BLOCKED` outcome, replay/split tests, and one-tap **Inspect & Verify Proof**.
- **Activity & Offline Cryptographic Proof (`Activity`)**:
  - Live balance invariant strip (`starting − debits == ending`, `permission_sync_ok`).
  - Active signed permissions with remaining uses/allowance and one-tap `Revoke`.
  - Searchable transaction list opening the **Proof Sheet**: full policy decision trace, **on-device offline Ed25519 verification** of `PAYGUARD_EVIDENCE_V1` bundles, one-tap **`Tamper +₹1`** test, clipboard copy, and Android Share Sheet export.
- **Safety Lab (`Safety Lab`)**:
  - **Test Defenses**: All 12 scenarios (`01–07` everyday checks + `08–12` stress/concurrency) plus the **Hardware Monitoring Console** (1.96" OLED preview, `Prev`/`Next`, `Run Multi-Agent Demo`, `Simulate STOP`, `Simulate Resume`).
  - **My Key & Device**: Runtime Profile (`software`, `hybrid`, `hardware`), device fingerprint & pairing, simulator fault injection (`Swap Board B`, `Disconnect`, `Display Fault`, `2s Recover Hold`), and native Android `UsbManager` **USB-OTG ESP32 bridge scanner** (CP210x `0x10C4`, CH340 `0x1A86`, FTDI `0x0403`, Espressif `0x303A`).
  - **Verify Receipt**: Standalone offline Ed25519 verifier for any recorded transaction with intact vs `+₹1` tamper check.
  - **Spending Rules**: Edit daily IST cap, single-transaction cap, and allowed sellers (tighter rules apply immediately).
- **Persistent Emergency Stop**: Always-visible red `Stop` pill button in the top bar that latches Emergency Stop (`POST /api/stop`), bumps `auth_generation`, revokes active grants, and requires step-1 resume + Key hold recovery.

## Security & Platform Notes

- **Encrypted Token Storage**: `SecureTokenStore` encrypts the bearer token using a hardware-backed (where available) **Android Keystore AES-256-GCM** key. Cloud backup and device transfer are disabled (`android:allowBackup="false"` and `data_extraction_rules.xml`).
- **Transport Security**: Release builds enforce HTTPS/WSS (`network_security_config.xml`) except explicit loopback/emulator hosts (`127.0.0.1`, `localhost`, `10.0.2.2`). Debug builds permit cleartext HTTP/WS for local LAN development against a Raspberry Pi or laptop.
- **No Secret Query Params**: WebSocket connections send `Authorization: Bearer <token>` in headers only, matching `payguard/auth.py`.
- **No Silent Hardware Fallback**: Switching to `hybrid`/`hardware` or disconnecting a Key never silently falls back to the software simulator.
- **USB-OTG Discovery**: Built on Android's native `UsbManager` API (no external serial driver dependency required) to detect attached ESP32 boards.

## Build & Test

A prebuilt debug APK is included at [releases/payguard-debug.apk](releases/payguard-debug.apk) (`21 MB`, SHA-256 `08acaf756c0b139f7792a22be40dce95e012f48da8187ab610dcf79bb3cfeaf0`).

Requires JDK 17+ (JDK 21 works) and Android SDK Platform 35 to build from source.

```bash
cd android

# Run unit tests + cross-platform Ed25519 vector checks against samples/*.json
./gradlew testDebugUnitTest

# Build debug APK
./gradlew assembleDebug
# Output: app/build/outputs/apk/debug/app-debug.apk

# Install onto a connected device/emulator
adb install -r app/build/outputs/apk/debug/app-debug.apk
```

## Connecting to a Live PayGuard Backend

1. Start PayGuard on your dev machine or Raspberry Pi 5 allowing the Android client's Host header:
   - **Android Emulator** (`http://10.0.2.2:8000`):
     ```bash
     PG_HOST=0.0.0.0 PG_ALLOWED_HOSTS="127.0.0.1,localhost,10.0.2.2,10.0.2.2:8000" python -m payguard
     ```
   - **Physical Phone on LAN** (recommended: place behind a local HTTPS/WSS reverse proxy for release builds, or use the debug APK):
     ```bash
     PG_HOST=0.0.0.0 PG_ALLOWED_HOSTS="127.0.0.1,localhost,<LAN_IP>,<LAN_IP>:8000" python -m payguard
     ```
2. Copy `owner_token` (or read-only `viewer_token`) from `<data_dir>/credentials.json`.
3. In the Android app, tap the connection indicator under **PayGuard** in the top bar, enter the Host URL and Bearer Token, and tap **Connect & Authenticate**.

## Cross-Platform Verification Tests

Unit tests in `app/src/test/java/com/payguard/android/` validate byte-for-byte parity with the Python backend:

- `CanonicalAndProtocolTest` — RFC 8785 JCS sorting, duplicate-key & float rejection, Indian INR paise formatting, PG2 23-field grammar, and 3-page OLED formatting.
- `EvidenceVerifierTest` — Verifies the real Python-generated `samples/evidence.json`, `samples/trusted-public.json`, and `samples/checkpoint.json` offline; detects `+₹1` tampering, untrusted server keys, and broken `prev_hash` links.
- `LocalSandboxRepositoryTest` — Exercises the 3-page review gate, seller substitution block, strict `₹799.99` allow / `₹800.00` reject, fee overrun, replay block, Emergency Stop + recovery hold, and 20-way concurrent race / retry invariants.
- `RemotePayGuardApiTest` — `MockWebServer` tests for `Authorization: Bearer`, `Idempotency-Key`, and FastAPI `reason_code`/`detail` error parsing.
