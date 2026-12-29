# Threat Model, Disclosed Limits & Research Citations

## Trust Assumptions & Limitations

- **Prototype trust boundary:** The Raspberry Pi host and merchant registry are trusted components. A compromised host OS could alter displayed UI state or registry mappings; PayGuard mitigates post-facto tampering via the hash-chained audit log, external checkpoint, and offline verifier, but does not prevent a malicious host from lying to the user *before* signing without independent merchant PKI pinning.
- **Wall clock:** The host owns authoritative UTC wall clock (`issued_at`, `review_by`, `expires_at`, `Asia/Kolkata` day boundary). An offline Raspberry Pi without RTC requires clock sanity verification (`payguard.preflight`).
- **Flash storage:** An ordinary ESP32 stores the Ed25519 private seed in NVS flash without hardware tamper resistance or secure-element isolation. Production requires a certified secure element / TEE / HSM.
- **Legal identity:** A cryptographic signature identifies possession of an enrolled key, not the legal identity of a human.
- **Scope:** Zero real money, zero UPI/NPCI network calls, zero cardholder data. No claim of PCI/NPCI certification, universal prompt-injection prevention, or measured fraud-reduction percentages.
- **Valid seller signature ≠ fair price or delivery:** A valid `QUOTE_V1` signature proves origin from the registered seller key only.

## Primary Sources Applied

- [AP2 transaction flows](https://ap2-protocol.org/ap2/flows/) and [security considerations](https://ap2-protocol.org/ap2/security_and_privacy_considerations/) — Separate delegated constraints (`LIMIT`) from exact checkout approval (`EXACT`); treat the agent as potentially compromised and link offer, consent, and payment. PayGuard implements a minimal local protocol (`PG2`), not full AP2.
- [NPCI UPI Circle circular OC-201B (8 Oct 2025)](https://www.npci.org.in/uploads/UPI_OC_No_201_B_FY_2025_26_Addendum_to_NPCI_UPI_2024_25_OC_201_Introduction_of_Io_T_devices_software_on_UPI_Circle_09ec83c893.pdf) — Indian context for explicit user action on delegated IoT/software debits. PayGuard does **not** claim approved UPI integration.
- [OWASP Transaction Authorization](https://cheatsheetseries.owasp.org/cheatsheets/Transaction_Authorization_Cheat_Sheet.html) & [AI Agent Security](https://cheatsheetseries.owasp.org/cheatsheets/AI_Agent_Security_Cheat_Sheet.html) — Enforce final rules outside the LLM, restrict tool surface, display material terms before signing, prevent approval downgrades and replays.
- [RFC 8785 (JCS)](https://www.rfc-editor.org/rfc/rfc8785.html) & [PyNaCl Ed25519](https://pynacl.readthedocs.io/en/latest/signing/) — Canonical reproducible JSON bytes and detached Ed25519 signatures.
- [SQLite Transactions](https://www.sqlite.org/lang_transaction.html) & [Stripe Idempotent Requests](https://docs.stripe.com/api/idempotent_requests) — `BEGIN IMMEDIATE` write serialization, `WAL`, `STRICT`, `foreign_keys=ON`, and caller-scoped idempotency vs replay detection.
- [pySerial API](https://pyserial.readthedocs.io/en/latest/pyserial_api.html), [FastAPI WebSockets](https://fastapi.tiangolo.com/advanced/websockets/), and [OWASP WebSocket Security](https://cheatsheetseries.owasp.org/cheatsheets/WebSocket_Security_Cheat_Sheet.html) — Bounded frame reads, Origin checks, no secrets in URLs.
- [Espressif I²C](https://docs.espressif.com/projects/arduino-esp32/en/latest/api/i2c.html), [GPIO](https://docs.espressif.com/projects/esp-idf/en/stable/esp32/api-reference/peripherals/gpio.html), [ESP32 RNG](https://docs.espressif.com/projects/esp-idf/en/latest/esp32/api-reference/system/random.html), [Preferences](https://docs.espressif.com/projects/arduino-esp32/en/latest/api/preferences.html), [U8g2 setup](https://github.com/olikraus/u8g2/wiki/u8g2setupcpp), [Arduino Ed25519](https://rweather.github.io/arduinolibs/classEd25519.html).
