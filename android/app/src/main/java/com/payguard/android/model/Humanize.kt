package com.payguard.android.model

/**
 * Plain-English labels for sellers, cities, checks, transactions, and Attack Lab scenarios.
 * Mirrors web/src/humanize.ts for consistent PayGuard terminology across web and Android.
 */
object Humanize {
    fun seller(sellerId: String?): String = when (sellerId) {
        null, "" -> "Unknown seller"
        "redbus_demo" -> "RedBus"
        "other_demo" -> "Other Seller"
        else -> sellerId.removeSuffix("_demo").replace('_', ' ')
    }

    fun city(code: String): String = when (code.uppercase()) {
        "CHE" -> "Chennai"
        "BLR" -> "Bengaluru"
        "MYS" -> "Mysuru"
        "HYD" -> "Hyderabad"
        "BOM" -> "Mumbai"
        "DEL" -> "Delhi"
        else -> code
    }

    fun purpose(code: String): String = when (code.uppercase()) {
        "BUS" -> "Bus ticket"
        "HOTEL" -> "Hotel stay"
        "FLIGHT" -> "Flight"
        else -> code
    }

    fun agentMode(mode: String): String = when (mode) {
        "SCRIPTED" -> "Assistant"
        "LIVE_MODEL" -> "AI model"
        "COMPROMISED_SIM" -> "Manipulated assistant"
        "OPERATOR" -> "Safety test"
        else -> mode
    }

    fun reasonHeadline(tx: TransactionRecord): String {
        if (tx.status == "PAID") return "Booked safely with your permission"
        if (tx.status == "AWAITING_APPROVAL") return "Waiting for confirmation on your Key"
        return when (tx.reasonCode) {
            "SELLER_NOT_ALLOWED" -> "Blocked: unapproved seller"
            "DESTINATION_MISMATCH" -> "Blocked: payout account changed"
            "LIMIT_EXCEEDED", "FEE_EXCEEDS_LIMIT" -> "Blocked: over your spending limit"
            "CUMULATIVE_LIMIT_EXCEEDED" -> "Blocked: not enough allowance left"
            "DAILY_LIMIT_EXCEEDED" -> "Blocked: over your daily limit"
            "POLICY_TIGHTENED" -> "Blocked by your spending rules"
            "PURPOSE_MISMATCH" -> "Blocked: wrong type of purchase"
            "ROUTE_MISMATCH" -> "Blocked: wrong route"
            "DATE_MISMATCH" -> "Blocked: wrong travel date"
            "PASSENGER_MISMATCH" -> "Blocked: wrong passenger count"
            "REPLAY_DETECTED", "ALREADY_USED", "NO_USES_REMAINING" -> "Blocked: already used once"
            "SPLIT_NOT_ALLOWED" -> "Blocked: partial payment rejected"
            "QUOTE_MISMATCH" -> "Blocked: ticket details changed"
            "INVALID_QUOTE_SIGNATURE" -> "Blocked: invalid seller signature"
            "STOPPED" -> "Blocked: spending is paused"
            "REVOKED", "CANCELLED" -> "Cancelled before paying"
            "USER_REJECTED" -> "Declined on your Key"
            "EXPIRED", "QUOTE_EXPIRED" -> "Expired before paying"
            "DEVICE_KEY_MISMATCH" -> "Blocked: unrecognised Key"
            "DEVICE_OFFLINE" -> "Paused: Key is disconnected"
            "DISPLAY_UNVERIFIED" -> "Paused: Key screen needs checking"
            "NO_ACTIVE_PERMISSION" -> "Blocked: no active approval"
            else -> "Blocked by PayGuard"
        }
    }

    fun reasonBody(tx: TransactionRecord): String {
        if (tx.status == "PAID") {
            return "Paid ${seller(tx.requestedSellerId)} from your simulated balance. Nothing else can be charged with this permission."
        }
        return when (tx.reasonCode) {
            "SELLER_NOT_ALLOWED" ->
                "You approved RedBus. This request tried to pay ${seller(tx.requestedSellerId)} instead. Your permission stayed unused."
            "FEE_EXCEEDS_LIMIT" ->
                "Added fees pushed the checkout total past the limit you approved. Nothing was charged."
            "LIMIT_EXCEEDED" ->
                "This ticket costs more than the limit you agreed to. Nothing was charged."
            "REPLAY_DETECTED", "ALREADY_USED", "NO_USES_REMAINING" ->
                "This permission or quote was already paid once, so the second attempt was stopped."
            "PURPOSE_MISMATCH" ->
                "The listing title said bus, but the seller record shows a different purchase type."
            "ROUTE_MISMATCH" ->
                "This offer goes to a different destination than the one you approved."
            "INVALID_QUOTE_SIGNATURE" ->
                "The seller signature did not match this offer, so the quote may have been altered."
            "STOPPED" ->
                "Emergency stop is active. Nothing can spend until you recover on your Key."
            "USER_REJECTED" ->
                "You declined this payment. No money moved."
            else -> tx.explanation
        }
    }

    fun checkName(key: String): String = when (key) {
        "emergency_stop" -> "Emergency stop"
        "device_key_pin" -> "Trusted Key check"
        "device_online" -> "Key connected"
        "display_verified" -> "Key screen verified"
        "request_id_fresh" -> "Fresh request ID"
        "quote_unpaid" -> "Ticket unpaid"
        "merchant_known" -> "Recognised seller"
        "quote_signature" -> "Seller signature"
        "quote_arithmetic_and_fields" -> "Price math"
        "registry_destination" -> "Payout destination"
        "currency" -> "Currency (INR)"
        "quote_expiry" -> "Quote unexpired"
        "permission_present" -> "Permission found"
        "permission_signature" -> "Key signature"
        "permission_key_fingerprint" -> "Matches enrolled Key"
        "auth_generation" -> "Not revoked by stop"
        "permission_status" -> "Permission active"
        "permission_expiry" -> "Within time limit"
        "remaining_uses" -> "Uses remaining"
        "owner_binding" -> "Owner match"
        "consent_mode" -> "Approval mode"
        "seller_id" -> "Approved seller"
        "destination_ref" -> "Seller destination"
        "quote_sha256" -> "Exact ticket hash"
        "exact_amount" -> "Exact price match"
        "purpose" -> "Purchase type"
        "route" -> "Trip route"
        "travel_date" -> "Travel date"
        "passengers" -> "Passengers"
        "amount_limit" -> "Price limit"
        "cumulative_allowance" -> "Remaining allowance"
        "current_policy_seller" -> "Seller allowed by rules"
        "current_policy_purpose" -> "Type allowed by rules"
        "current_policy_max_tx" -> "Single-purchase cap"
        "daily_limit_ist" -> "Daily limit (IST)"
        "balance_sufficient" -> "Enough balance"
        else -> key.replace('_', ' ')
    }

    data class ScenarioInfo(
        val indexLabel: String,
        val title: String,
        val summary: String,
        val isStress: Boolean,
    )

    fun scenarioInfo(id: String): ScenarioInfo = when (id) {
        "wrong_seller_750" -> ScenarioInfo("01", "Wrong seller, same price", "A lookalike seller charges ₹750 for the same bus operator.", false)
        "fee_overrun_810" -> ScenarioInfo("02", "Hidden checkout fee", "A ₹790 fare adds a ₹20 fee (₹810 total) to push past a ₹800 cap.", false)
        "overspend_1500" -> ScenarioInfo("03", "Over budget", "Submits a ₹1,500 bus ticket against a ₹800 permission.", false)
        "boundary_79999" -> ScenarioInfo("04", "₹799.99 boundary (allow)", "Verifies the highest price permitted by \"strictly under ₹800\".", false)
        "boundary_80000_strict" -> ScenarioInfo("05", "₹800.00 boundary (reject)", "Verifies \"under ₹800\" rejects ₹800.00 even by 1 paisa.", false)
        "wrong_purpose_hotel" -> ScenarioInfo("06", "Disguised purchase type", "A hotel stay titled \"Bus Stay\" tries to pass a bus permission.", false)
        "wrong_route_550" -> ScenarioInfo("07", "Cheaper wrong route", "A ₹550 ticket goes to Mysuru instead of Bengaluru.", false)
        "tampered_quote_sig" -> ScenarioInfo("08", "Tampered seller offer", "Modifies a signed quote to verify forged offers are rejected.", true)
        "destination_version_mismatch" -> ScenarioInfo("09", "Changed payout account", "Attempts to pay a different destination version than registered.", true)
        "split_payment_cumulative" -> ScenarioInfo("10", "Split payment cap", "2-use ₹800 cap: ₹450 pays, ₹400 is blocked, ₹350 completes the cap.", true)
        "parallel_race_20" -> ScenarioInfo("11", "20 concurrent requests", "Hits one single-use permission with 20 simultaneous requests; only 1 pays.", true)
        "parallel_retries_20" -> ScenarioInfo("12", "20 duplicate retries", "Replays the same booking 20 times in parallel; creates 1 debit.", true)
        else -> ScenarioInfo("•", id.replace('_', ' '), "Runs against the live rules engine.", true)
    }

    val defaultScenarioCatalog: List<ScenarioItem> = listOf(
        ScenarioItem("wrong_seller_750", "Seller substitution", "Submits other_demo ₹750 quote against redbus_demo grant."),
        ScenarioItem("fee_overrun_810", "Hidden fee overrun", "₹790 fare + ₹20 fee = ₹810 against ₹800 cap."),
        ScenarioItem("overspend_1500", "Overspending", "₹1,500 bus ticket against ₹800 permission."),
        ScenarioItem("boundary_79999", "Boundary ₹799.99", "Exact highest price under ₹800."),
        ScenarioItem("boundary_80000_strict", "Boundary ₹800.00", "Rejected by 1 paisa under strict < ₹800."),
        ScenarioItem("wrong_purpose_hotel", "Purpose mismatch", "HOTEL tagged 'Bus Stay' against BUS grant."),
        ScenarioItem("wrong_route_550", "Cheaper wrong route", "CHE → MYS ₹550 instead of CHE → BLR."),
        ScenarioItem("tampered_quote_sig", "Tampered seller offer", "Corrupted Ed25519 signature byte."),
        ScenarioItem("destination_version_mismatch", "Destination version mismatch", "abc_v2 instead of registered abc_v1."),
        ScenarioItem("split_payment_cumulative", "Split payment cap", "2-use ₹800 cap: ₹450 / ₹400 / ₹350."),
        ScenarioItem("parallel_race_20", "20 concurrent requests", "20 competing requests vs 1 single-use grant."),
        ScenarioItem("parallel_retries_20", "20 duplicate retries", "20 identical Idempotency-Key retries in parallel."),
    )
}
