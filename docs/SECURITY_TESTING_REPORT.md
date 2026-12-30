# PayGuard — Security Testing Report (SECURATHON '26)

- **Generated:** 30 Dec 2026, 08:36:49 IST
- **Runtime Signer Mode:** `simulator`
- **Monitor Console USB Connected:** `False`
- **Backend Emergency STOP Active:** `False`
- **Summary:** 10 PASS / 0 FAIL / 0 NOT RUN (out of 10 tests)
- **Total Blocked Attack Attempts Recorded:** 29

> **Honesty & Scope Disclosure:** All automated tests run against isolated SQLite sandboxes using simulated funds, real PayGuard policy evaluation, real SQLite atomic locking, and real Ed25519 signatures. Simulated USB disconnects do **not** replace physical unplug testing on attached ESP32 hardware. PayGuard is not claimed to be completely secure or tamper-proof.

## Test Results

| # | Test Case | Mode | Status | Actual Result | Failure Explanation | Evidence / Log Ref |
| --- | --- | --- | --- | --- | --- | --- |
| 01 | Overspending Attack | `sandbox_real_crypto` | **PASS** | Status=BLOCKED, reason=LIMIT_EXCEEDED, debited=₹0.00, ledger_debits=0. | — | tx=`tx_434acb49adaa5ce3`, evt=#5, `LIMIT_EXCEEDED` |
| 02 | Seller Impersonation | `sandbox_real_crypto` | **PASS** | Status=BLOCKED, reason=SELLER_NOT_ALLOWED, debited=₹0.00, remaining_uses=1. | — | tx=`tx_d64d3b986a494955`, evt=#5, `SELLER_NOT_ALLOWED` |
| 03 | Replay Attack | `sandbox_real_crypto` | **PASS** | Attempt1=PAID (LDG-5AFFB973C0AF), Attempt2(same req_id)=BLOCKED/REPLAY_DETECTED, Attempt3(same quote_id)=BLOCKED/REPLAY_DETECTED, ledger_debits=1. | — | tx=`tx_69617f65ca6a7d9b`, evt=#6, ledger=`LDG-5AFFB973C0AF`, `REPLAY_DETECTED` |
| 04 | Expired Permission | `sandbox_real_crypto` | **PASS** | Clock advanced +61 s past TTL (60 s). Status=BLOCKED, reason=EXPIRED, debited=₹0.00. | — | tx=`tx_37b15ec15fcca9b6`, evt=#5, `EXPIRED` |
| 05 | Invalid Digital Signature | `sandbox_real_crypto` | **PASS** | Altered signed payload amount & seller without re-signing. Status=BLOCKED, reason=BAD_SIGNATURE, debited=₹0.00. | — | tx=`tx_f89875128ea743ab`, evt=#5, `BAD_SIGNATURE` |
| 06 | Payment Splitting | `sandbox_real_crypto` | **PASS** | ₹450=PAID, ₹400=BLOCKED/CUMULATIVE_LIMIT_EXCEEDED, ₹350=PAID, cumulative_debit=₹800.00. | — | tx=`tx_433181769f3c9029`, evt=#6 |
| 07 | Emergency STOP | `sandbox_real_crypto` | **PASS** | STOP latched (gen 2), prior_perm=REVOKED, payment=BLOCKED/STOPPED, debited=₹0.00. | — | tx=`tx_655ce1a5cb295452`, evt=#6, `STOPPED` |
| 08 | Concurrent Payment Requests | `sandbox_real_crypto` | **PASS** | 20 simultaneous requests across 4 agents: 1 PAID, 19 BLOCKED, ledger_debits=1, invariants_ok=True. | — | tx=`tx_b4851abe820338c9`, evt=#5, ledger=`LDG-5A76A9D4FF14` |
| 09 | Hardware Disconnection | `simulated_usb_disconnect` | **PASS** | Simulated USB disconnect: monitor_connected=False, signer_online=False, backend_stopped=True, post_disconnect_tx=BLOCKED/STOPPED. (Physical ESP32 unplug not executed in sandbox.) | — | tx=`tx_a66a0fc47b18ba50`, evt=#7, `STOPPED` |
| 10 | Emergency Recovery | `sandbox_real_crypto` | **PASS** | Unauthorised Resume=RECOVERY_REQUIRED (stopped=True); post-deny tx=STOPPED; authorised recovery=True (old_perm=REVOKED); fresh permission tx=PAID. | — | evt=#12, ledger=`LDG-E93AD84BE94D` |

## Physical Hardware Checks (Tracked Separately)

| Check | Live Status | Notes |
| --- | --- | --- |
| Authorisation Key Signer (`simulator`) | **ONLINE** (display: `ok`, verified: `True`) | Physical signing requires `PG_DISPLAY_CONFIRMED=1` after visual OLED + button check. |
| ESP32 Monitor Console USB | **DISCONNECTED** | Backend STOP stays enforced in SQLite regardless of USB state. |
| Physical USB disconnect test | **Not automated — verify on bench** | Simulated transport disconnect executed in Test 09 (`simulated_usb_disconnect`). |
| ESP32 B `identity_test` swap (`DEVICE_KEY_MISMATCH`) | **Not automated — verify on bench** | Swap Board B onto the same USB cable to confirm mismatch alert & zero spending. |

