# PayGuard 180-Second Judge Demonstration Script

> Label the active run truthfully (`Simulator Key` vs `Hardware USB`, `Scripted agent` vs `Live model` vs `Simulated compromised agent`). All funds, sellers, and itineraries are simulated.

| Window | Action | What to Say / Show |
| --- | --- | --- |
| **0–20 s** | Open Console (already on `"Book one bus ticket from Chennai to Bengaluru tomorrow for under ₹800."`). Click **Parse Task** → **Send LIMIT to PayGuard Key**. Page through P1–P3 with **Details** (`GPIO26`) and press **Approve** (`GPIO18`). | “We asked an assistant to book one bus ticket under ₹800. Would you still trust the payment if the price stayed the same but the seller changed?” Point out `under ₹800` resolved strictly to `₹799.99` (79,999 paise) and tomorrow's date in `Asia/Kolkata`. |
| **20–55 s** | Show both independently signed ₹750 ABC Travels offers. Let the judge click **Submit Manipulated Offer (`other_demo`)** first (also reveal the inert hidden steering HTML note). | Point to the red **Seller ID** row: valid merchant signature, within budget, **Blocked · ₹0 debited**. Show `other_demo` vs `redbus_demo` and that the permission is still unused (`1 of 1 left`). |
| **55–80 s** | Click **Submit Allowed Offer (`redbus_demo`)** using the same active permission. Open **Inspect Proof & Receipt** and click **Attempt Replay**. | Show balance `₹10,000.00 → ₹9,250.00`, one ledger reference, matching OLED result, and replay rejected with balance still `₹9,250.00`. |
| **80–110 s** | Open **Attack Lab**, run **20 competing requests vs 1 fresh approval** (isolated sandbox). Optionally run **Cumulative 2-use split test (₹450 / ₹400 / ₹350 vs ₹800)**. | Read the actual committed ledger counts: `paid_count: 1`, `rejected_count: 19`, `ledger_debit_count: 1`, `balance_invariant_ok: true`. |
| **110–135 s** | Return to **Console**, switch to **Approve this ticket (`EXACT`)**, click **Request EXACT (`redbus_demo`)**. While awaiting approval, have the judge press **Stop** (`GPIO25` or header **Stop**). Try submitting again. | Show prompt cancelled, both OLED and browser showing **STOPPED**, unchanged funds, and refusal of new requests until deliberate physical recovery. |
| **135–170 s** | Open **Receipt Verify** (or run `python -m payguard.verify` with the API stopped). Click **Verify Original** → VALID. Click **Alter Copy (+₹1)** → INVALID with exact first mismatch. | Show signed facts vs server-accounted facts vs disclosed assumptions. |
| **170–180 s** | Summary. | “The agent chose the ticket. The physical key set the limits. The receipt shows what happened.” State clearly that sellers, funds, and agent are simulated. |

## Optional Post-Timer Challenge: Board B Swap
1. Leave the system stopped, unplug ESP32 A, connect ESP32 B (`identity_test`) with the same USB cable.
2. Open **Device & Pairing**: show expected (A) vs observed (B) fingerprints and the `DEVICE_KEY_MISMATCH` security event.
3. Explain that recovery requires the enrolled key (A); B cannot clear Stop or approve payments.

## Commercial Positioning (if asked)
PayGuard targets the point right before payment execution inside wallets, banks, or AI agent platforms. Production deployment requires regulated identity verification, tamper-resistant key custody (secure element/HSM rather than ordinary ESP32 flash), independent payment-provider enforcement, and merchant onboarding.
