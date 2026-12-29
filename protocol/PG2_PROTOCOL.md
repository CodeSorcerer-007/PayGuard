# PayGuard Local Wire Protocol — PG2 Specification

PayGuard uses **PG2**, a compact, bounded ASCII line-oriented serial protocol between the host bridge (Raspberry Pi 5 or development laptop) and the physical PayGuard Key (ESP32 A) or identity-only test board (ESP32 B).

- **Transport:** USB serial, **115200 baud, 8N1**, no flow control.
- **Ownership:** Exactly one host process owns the serial port.
- **Framing:** Printable ASCII (`0x20..0x7E`), lines terminated by LF (`\n`). CRLF (`\r\n`) is tolerated **only** at the frame boundary.
- **Maximum frame length:** **1024 bytes** excluding the line terminator. Oversized frames, embedded CR/NUL/control bytes, or non-ASCII bytes are discarded and rejected with `PG2 ERR FRAME_INVALID`.
- **Resilience:** Partial reads are buffered up to 1024 bytes. Boot logs, ROM messages, or arbitrary noise lines that do not start with `PG2 ` are ignored and never treated as signing requests.
- **Legacy protection:** The host waits for a positive `PG2 READY ...` announcement before sending any PG2 command. It never probes unknown or legacy v1 hardware with PG2 frames.

## 1. Frame Grammar

All frames follow:

```text
PG2 <VERB> [field1 field2 ...]\n
```

Token fields must not contain whitespace, `|`, or control bytes unless explicitly noted as a structured `|`-delimited payload. Hex values (SHA-256 digests, Ed25519 public keys, signatures, random IDs/nonces) are **lowercase hex**.

### Device → Host Frames

| Frame | Format | Meaning |
| --- | --- | --- |
| `READY` | `PG2 READY proto=PG2 role=<terminal\|identity_test\|simulator> fw=<ver> pubkey=<64hex> fp=<64hex> stopped=<0\|1> display=<ok\|unverified\|fault\|none> boot=<id>` | Repeated every 1000 ms until `HELLO` completes. Announces role, firmware version, raw 32-byte Ed25519 pubkey, its SHA-256 fingerprint, latched stop state, display health, and boot session ID. |
| `IDENTITY` | `PG2 IDENTITY challenge=<32hex> role=<role> fw=<ver> fp=<64hex> stopped=<0\|1> display=<state> boot=<id> sig=<128hex>` | Signed response to `HELLO`. Signature is over the domain-separated identity record below. |
| `DISPLAYED` | `PG2 DISPLAYED id=<id> digest=<64hex> pages=<n> pages_viewed=<m>` | Reports completed OLED render attempt (not consent). |
| `SIGNED` | `PG2 SIGNED id=<id> digest=<64hex> sig=<128hex>` | Physical Approve after reviewing required pages; detached 64-byte Ed25519 signature over exact payload bytes. |
| `REJECTED` | `PG2 REJECTED id=<id> digest=<64hex> reason=<USER_REJECT\|BUSY\|UNVERIFIED_DISPLAY\|INVALID_PAYLOAD\|KEY_MISMATCH\|STOPPED>` | Explicit rejection or local refusal; clears pending prompt. |
| `EXPIRED` | `PG2 EXPIRED id=<id> digest=<64hex>` | Local monotonic review deadline elapsed before Approve. |
| `STOPPED` | `PG2 STOPPED event_id=<id> gen=<uint> latched=<1> source=<device\|host>` | Idempotent acknowledgement after persisting Stop latch to NVS. Emitted periodically until host acknowledges with `STOP_ACK` or `STOP`. |
| `RECOVERED` | `PG2 RECOVERED nonce=<32hex> gen=<uint> fp=<64hex> sig=<128hex>` | Emitted only after a fresh 2-second Details hold on the recovery screen. Signature covers the domain-separated recovery record. |
| `PONG` | `PG2 PONG seq=<uint> stopped=<0\|1> display=<state> state=<state>` | Heartbeat reply (1 s probe interval, 3 s stale threshold). |
| `ERR` | `PG2 ERR code=<code> detail=<safe_ascii_token>` | Non-authoritative error notification. |

### Host → Device Frames

| Frame | Format | Meaning |
| --- | --- | --- |
| `HELLO` | `PG2 HELLO challenge=<32hex> server_time=<utc_epoch>` | Initiates mutual liveness & identity challenge with server UTC time (used to derive a conservative board monotonic review countdown). |
| `PRESENT` | `PG2 PRESENT <23-field-payload>` | Presents an immutable `LIMIT` or `EXACT` signing challenge. Device refuses if busy, stopped, display unverified/faulted, or identity-only role. |
| `CANCEL` | `PG2 CANCEL id=<id> digest=<64hex>` | Clears a matching pending prompt (timeout, owner revoke, or Stop). |
| `RESULT` | `PG2 RESULT id=<id> tx_id=<tx_id\|-> outcome=<PAID\|LIMIT_ACTIVE\|BLOCKED\|REJECTED\|EXPIRED\|CANCELLED> debit_paise=<uint> reason=<code>` | Returns committed bank/policy result so the OLED shows accurate state (`Paid` only when `outcome=PAID`). |
| `STOP` | `PG2 STOP event_id=<id> gen=<uint>` | Latches global Stop on device (persisted in NVS). Device replies `STOPPED`. |
| `STOP_ACK` | `PG2 STOP_ACK event_id=<id>` | Acknowledges a device-initiated `STOPPED` event so device stops retransmitting it. |
| `RECOVER` | `PG2 RECOVER nonce=<32hex> gen=<uint>` | Requests physical recovery screen (valid only when idle and stopped). |
| `PING` | `PG2 PING seq=<uint> server_time=<utc_epoch>` | Heartbeat probe sent every 1 second. |

## 2. Domain-Separated Signed Records

Every signature uses Ed25519 over exact UTF-8/ASCII bytes **with no trailing LF or transport prefix**.

### 2.1 Payment / Limit Payload (23 pipe-delimited fields)

```text
PG2|mode|environment|key_fingerprint|owner|agent|id|nonce|generation|purpose|seller|destination_ref|origin|destination|travel_date|passengers|currency|amount_paise|uses|quote_sha256|issued_at|review_by|expires_at
```

| # | Field | Validation |
| --- | --- | --- |
| 1 | `PG2` | Literal `"PG2"` |
| 2 | `mode` | `LIMIT` or `EXACT` |
| 3 | `environment` | `demo` (or allowlisted `[a-z0-9_-]{1,16}`) |
| 4 | `key_fingerprint` | Lowercase 64-hex SHA-256 of raw 32-byte Ed25519 public key |
| 5 | `owner` | Allowlisted ASCII `[A-Za-z0-9_-]{1,32}` |
| 6 | `agent` | Allowlisted ASCII `[A-Za-z0-9_-]{1,32}` |
| 7 | `id` | Grant ID (`LIMIT`) or transaction ID (`EXACT`), >=128-bit random (32 hex chars in new requests) |
| 8 | `nonce` | Unique challenge nonce, >=128-bit random (32 hex chars) |
| 9 | `generation` | Canonical unsigned integer (`1`, `2`, ...) matching current owner auth generation |
| 10 | `purpose` | Uppercase code (`BUS`) |
| 11 | `seller` | Trusted registry seller ID (e.g. `redbus_demo`) |
| 12 | `destination_ref` | Versioned destination reference (e.g. `abc_v1`) |
| 13 | `origin` | Uppercase station code (`CHE`) |
| 14 | `destination` | Uppercase station code (`BLR`) |
| 15 | `travel_date` | `YYYYMMDD` (valid calendar date) |
| 16 | `passengers` | Canonical unsigned integer `>= 1` |
| 17 | `currency` | `INR` |
| 18 | `amount_paise` | Canonical unsigned integer `> 0` (ceiling for `LIMIT`, exact total including fees for `EXACT`) |
| 19 | `uses` | Canonical unsigned integer `>= 1` (must be `1` for `EXACT`) |
| 20 | `quote_sha256` | Exactly `-` for `LIMIT`; lowercase 64-hex SHA-256 of canonical signed quote body for `EXACT` |
| 21 | `issued_at` | UTC epoch seconds (canonical unsigned integer) |
| 22 | `review_by` | UTC epoch seconds; `review_by >= issued_at` |
| 23 | `expires_at` | UTC epoch seconds; `expires_at >= review_by`; expired when `now >= expires_at` |

### 2.2 Identity Record (`HELLO` / `IDENTITY`)

```text
PG2_ID|<role>|<fw>|<key_fingerprint>|<stopped_0_or_1>|<display_state>|<boot_id>|<challenge_hex>
```

### 2.3 Recovery Record (`RECOVER` / `RECOVERED`)

```text
PG2_REC|<key_fingerprint>|<generation>|<nonce_hex>
```

A recovery handler can **never** sign a `PG2|...` payment/limit payload. An identity handler can **never** sign a `PG2|...` or `PG2_REC|...` payload.

## 3. Known-Answer Test Vectors

### 3.1 PG2 `LIMIT` Vector (Verification Only — Do Not Enrol)

```json
{
  "message_ascii": "PG2|LIMIT|demo|d7a079419cca1d7f56840c57c0a45a7c6b9ec7417866b75f2356a468908ec8c2|owner01|agent01|f1a960e7a64b4af79b3214e3fe157932|22d43d58d1fbf4239ea28e5d646d191b|1|BUS|redbus_demo|abc_v1|CHE|BLR|20261230|1|INR|79999|1|-|1798536600|1798536660|1798536900",
  "sha256_hex": "736185e3e2d1f587558b5dd8255b2baea367303c3eaf164976c48c5f342fec90",
  "public_key_hex": "6b96256518c8e0ae6ef0b1c15f3bb683de8889d9c539191934d9e3f25763cc8d",
  "signature_hex": "6f33063db4a7c64b246b5b240f6758de9c5d93f1c866226927f92298da7f9125b5b7d2e4d7862325d77c3629dbf642a750f0229cb4074e6317370218666b6705"
}
```

### 3.2 Legacy `v1` Vector (7-field Regression Only)

```json
{
  "message_ascii": "v1|m001|BUS|80000|redbus_demo|1|1798655399",
  "public_key_hex": "fce816b46edd48c1202d95a6817a379ccf9db339d1d5746cbfba5fdc185916ac",
  "signature_hex": "e2d6d3a035f5a819951685d654e4348522b81b3a5a84012e383d4a864685de44d176791c0cf4c77d31c7b488240cbde6081dbad1a6afe41a80ff505eb9259207"
}
```

## 4. Example Transcript (Redacted)

```text
<-- PG2 READY proto=PG2 role=terminal fw=0.1.0 pubkey=<64hex> fp=<64hex> stopped=0 display=ok boot=b01a9c
--> PG2 HELLO challenge=<32hex> server_time=1798536600
<-- PG2 IDENTITY challenge=<32hex> role=terminal fw=0.1.0 fp=<64hex> stopped=0 display=ok boot=b01a9c sig=<128hex>
--> PG2 PRESENT PG2|LIMIT|demo|<fp>|owner01|agent01|<grant_id>|<nonce>|1|BUS|redbus_demo|abc_v1|CHE|BLR|20261230|1|INR|79999|1|-|1798536600|1798536660|1798536900
<-- PG2 DISPLAYED id=<grant_id> digest=<64hex> pages=3 pages_viewed=1
<-- PG2 DISPLAYED id=<grant_id> digest=<64hex> pages=3 pages_viewed=3
<-- PG2 SIGNED id=<grant_id> digest=<64hex> sig=<128hex>
--> PG2 RESULT id=<grant_id> tx_id=- outcome=LIMIT_ACTIVE debit_paise=0 reason=OK
--> PG2 PING seq=1 server_time=1798536612
<-- PG2 PONG seq=1 stopped=0 display=ok state=ready
```
