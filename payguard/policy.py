"""Pure, side-effect-free PayGuard policy evaluation engine."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from payguard.canonical import format_inr_paise, sha256_hex
from payguard.crypto import verify_signature, verify_tagged_object
from payguard.protocol import ProtocolError, parse_pg2_payload
from payguard.reasons import REASON_DESCRIPTIONS, ReasonCode


@dataclass(frozen=True)
class MerchantRecord:
    seller_id: str
    display_name: str
    operator_name: str
    destination_ref: str
    destination_version: int
    mock_account_id: str
    pubkey_hex: str
    default_allowed: bool


@dataclass(frozen=True)
class QuoteRecord:
    quote_id: str
    seller_id: str
    destination_ref: str
    destination_version: int
    operator_name: str
    product_type: str
    title: str
    origin: str
    destination: str
    travel_date: str
    passengers: int
    base_fare_paise: int
    fees_paise: int
    total_paise: int
    currency: str
    issued_at: int
    expires_at: int
    body: dict[str, Any]
    quote_sha256: str
    signature_hex: str
    is_paid: bool = False


@dataclass(frozen=True)
class PermissionRecord:
    permission_id: str
    owner_id: str
    agent_id: str
    mode: str
    generation: int
    key_fingerprint: str
    payload_ascii: str
    signature_hex: str
    inclusive_limit: bool
    status: str  # ACTIVE | EXHAUSTED | EXPIRED | REVOKED
    spent_paise: int
    used_count: int
    expires_at: int


@dataclass(frozen=True)
class OwnerPolicyState:
    owner_id: str
    balance_paise: int
    daily_limit_paise: int
    max_tx_paise: int
    allowed_purposes: tuple[str, ...]
    allowed_sellers: tuple[str, ...]
    policy_version: int
    auth_generation: int
    stopped: bool
    spent_today_ist_paise: int


@dataclass(frozen=True)
class DeviceTrustState:
    online: bool
    key_mismatch: bool
    display_verified: bool
    enrolled_pubkey_hex: str
    enrolled_fingerprint: str


@dataclass(frozen=True)
class PolicyDecision:
    allowed: bool
    reason_code: ReasonCode
    explanation: str
    first_mismatch_field: str | None
    evaluated: dict[str, Any]
    skipped_checks: list[str] = field(default_factory=list)
    trace: list[dict[str, Any]] = field(default_factory=list)


@dataclass(frozen=True)
class RiskRulesConfig:
    enabled: bool = True
    cooling_duration_seconds: int = 900
    high_amount_threshold_paise: int = 120_000
    trigger_on_new_seller: bool = False
    trigger_on_daily_ratio_pct: int = 0
    high_risk_sellers: tuple[str, ...] = ()
    high_risk_purposes: tuple[str, ...] = ()
    trigger_on_untrusted_note: bool = False


@dataclass(frozen=True)
class RiskAssessment:
    high_risk: bool
    risk_score: int
    triggered_rules: tuple[str, ...]
    reason: str


def evaluate_risk_rules(
    *,
    rules: RiskRulesConfig,
    quote: QuoteRecord,
    owner_state: OwnerPolicyState,
    seller_prior_paid_count: int = 0,
    untrusted_excerpt: str | None = None,
) -> RiskAssessment:
    """Deterministically evaluate configurable security rules for the 15-minute cooling period."""
    if not rules.enabled:
        return RiskAssessment(high_risk=False, risk_score=0, triggered_rules=(), reason="Risk cooling rules disabled.")

    triggered: list[str] = []
    reasons: list[str] = []
    score = 0

    if quote.total_paise >= rules.high_amount_threshold_paise:
        triggered.append("high_amount")
        reasons.append(
            f"Amount {format_inr_paise(quote.total_paise)} meets/exceeds high-risk threshold {format_inr_paise(rules.high_amount_threshold_paise)}"
        )
        score += 55

    if rules.trigger_on_new_seller and seller_prior_paid_count == 0:
        triggered.append("new_seller")
        reasons.append(f"First-time payment to seller {quote.seller_id} (no prior settled debits)")
        score += 30

    if rules.trigger_on_daily_ratio_pct > 0 and owner_state.daily_limit_paise > 0:
        projected_pct = int(((owner_state.spent_today_ist_paise + quote.total_paise) * 100) // owner_state.daily_limit_paise)
        if projected_pct >= rules.trigger_on_daily_ratio_pct:
            triggered.append("daily_limit_ratio")
            reasons.append(
                f"Projected daily spend reaches {projected_pct}% of daily limit (rule >= {rules.trigger_on_daily_ratio_pct}%)"
            )
            score += 25

    if quote.seller_id in rules.high_risk_sellers:
        triggered.append("high_risk_seller")
        reasons.append(f"Seller {quote.seller_id} is flagged in high-risk sellers list")
        score += 45

    if quote.product_type.upper() in {p.upper() for p in rules.high_risk_purposes}:
        triggered.append("high_risk_purpose")
        reasons.append(f"Purchase category {quote.product_type} requires cooling period review")
        score += 35

    if rules.trigger_on_untrusted_note and bool((untrusted_excerpt or "").strip()):
        triggered.append("untrusted_seller_note")
        reasons.append("Offer contains untrusted/hidden seller note text")
        score += 40

    if not triggered:
        return RiskAssessment(high_risk=False, risk_score=0, triggered_rules=(), reason="Standard risk profile.")

    return RiskAssessment(
        high_risk=True,
        risk_score=min(100, score),
        triggered_rules=tuple(triggered),
        reason="; ".join(reasons) + ".",
    )


def evaluate_payment(
    *,
    now_ts: int,
    requested_mode: str,
    owner_state: OwnerPolicyState,
    device_state: DeviceTrustState,
    merchant: MerchantRecord | None,
    quote: QuoteRecord,
    permission: PermissionRecord | None,
    is_replay_request_id: bool = False,
    expected_split_fragment: bool = False,
    require_device_online: bool = True,
) -> PolicyDecision:
    """Evaluate all PayGuard policy, crypto, scope, limit, and state rules deterministically.

    Returns the first pertinent denial reason while keeping a clear trace of evaluated/skipped checks.
    """
    trace: list[dict[str, Any]] = []
    skipped: list[str] = []
    evaluated: dict[str, Any] = {
        "now_ts": now_ts,
        "requested_mode": requested_mode,
        "policy_version": owner_state.policy_version,
        "auth_generation": owner_state.auth_generation,
        "balance_paise": owner_state.balance_paise,
        "spent_today_ist_paise": owner_state.spent_today_ist_paise,
        "daily_limit_paise": owner_state.daily_limit_paise,
        "max_tx_paise": owner_state.max_tx_paise,
        "quote_id": quote.quote_id,
        "quote_seller_id": quote.seller_id,
        "quote_total_paise": quote.total_paise,
    }

    def deny(code: ReasonCode, field_name: str | None, msg: str | None = None) -> PolicyDecision:
        explanation = msg or REASON_DESCRIPTIONS[code]
        return PolicyDecision(
            allowed=False,
            reason_code=code,
            explanation=explanation,
            first_mismatch_field=field_name,
            evaluated=evaluated,
            skipped_checks=skipped,
            trace=trace,
        )

    def add(check: str, ok: bool, expected: Any, actual: Any, code: ReasonCode = ReasonCode.OK) -> None:
        trace.append(
            {
                "check": check,
                "status": "PASS" if ok else "FAIL",
                "expected": expected,
                "actual": actual,
                "reason_code": ReasonCode.OK.value if ok else code.value,
            }
        )

    # 1. Global emergency stop
    stopped_ok = not owner_state.stopped
    add("emergency_stop", stopped_ok, "active", "stopped" if owner_state.stopped else "active", ReasonCode.STOPPED)
    if not stopped_ok:
        return deny(ReasonCode.STOPPED, "stop_state")

    # 2. Signer trust / key mismatch / display health
    mismatch_ok = not device_state.key_mismatch
    add("device_key_pin", mismatch_ok, device_state.enrolled_fingerprint[:12], "mismatch" if device_state.key_mismatch else "matched", ReasonCode.DEVICE_KEY_MISMATCH)
    if not mismatch_ok:
        return deny(ReasonCode.DEVICE_KEY_MISMATCH, "device_key")

    if require_device_online:
        add("device_online", device_state.online, "online", "online" if device_state.online else "offline", ReasonCode.DEVICE_OFFLINE)
        if not device_state.online:
            return deny(ReasonCode.DEVICE_OFFLINE, "device_status")

        add("display_verified", device_state.display_verified, True, device_state.display_verified, ReasonCode.DISPLAY_UNVERIFIED)
        if not device_state.display_verified:
            return deny(ReasonCode.DISPLAY_UNVERIFIED, "display_status")
    else:
        skipped.extend(["device_online", "display_verified"])

    # 3. Replay on request ID / already-paid quote
    add("request_id_fresh", not is_replay_request_id, "unused", "reused" if is_replay_request_id else "unused", ReasonCode.REPLAY_DETECTED)
    if is_replay_request_id:
        return deny(ReasonCode.REPLAY_DETECTED, "request_id", "This request ID was already used in a previous operation.")

    add("quote_unpaid", not quote.is_paid, False, quote.is_paid, ReasonCode.REPLAY_DETECTED)
    if quote.is_paid:
        return deny(ReasonCode.REPLAY_DETECTED, "quote_id", "This signed quote has already been paid and cannot be reused.")

    # 4. Merchant registry & signed quote integrity
    add("merchant_known", merchant is not None, "registered", quote.seller_id if merchant else f"unknown:{quote.seller_id}", ReasonCode.UNKNOWN_SELLER)
    if merchant is None:
        return deny(ReasonCode.UNKNOWN_SELLER, "seller_id")

    sig_valid = verify_tagged_object(merchant.pubkey_hex, "QUOTE_V1", quote.body, quote.signature_hex)
    add("quote_signature", sig_valid, "valid_ed25519", "valid" if sig_valid else "invalid", ReasonCode.INVALID_QUOTE_SIGNATURE)
    if not sig_valid:
        return deny(ReasonCode.INVALID_QUOTE_SIGNATURE, "quote_signature")

    # Verify body fields match columns & arithmetic
    body_ok = (
        quote.body.get("quote_id") == quote.quote_id
        and quote.body.get("seller_id") == quote.seller_id
        and quote.body.get("destination_ref") == quote.destination_ref
        and quote.body.get("destination_version") == quote.destination_version
        and quote.body.get("product_type") == quote.product_type
        and quote.body.get("origin") == quote.origin
        and quote.body.get("destination") == quote.destination
        and quote.body.get("travel_date") == quote.travel_date
        and quote.body.get("passengers") == quote.passengers
        and quote.body.get("base_fare_paise") == quote.base_fare_paise
        and quote.body.get("fees_paise") == quote.fees_paise
        and quote.body.get("total_paise") == quote.total_paise
        and quote.body.get("currency") == quote.currency
        and quote.body.get("expires_at") == quote.expires_at
        and isinstance(quote.base_fare_paise, int)
        and not isinstance(quote.base_fare_paise, bool)
        and isinstance(quote.fees_paise, int)
        and not isinstance(quote.fees_paise, bool)
        and isinstance(quote.total_paise, int)
        and not isinstance(quote.total_paise, bool)
        and quote.base_fare_paise > 0
        and quote.fees_paise >= 0
        and quote.base_fare_paise + quote.fees_paise == quote.total_paise
    )
    add("quote_arithmetic_and_fields", body_ok, "consistent", "consistent" if body_ok else "inconsistent", ReasonCode.INVALID_QUOTE_SIGNATURE)
    if not body_ok:
        return deny(ReasonCode.INVALID_QUOTE_SIGNATURE, "amount_paise", "Quote totals or signed body fields are inconsistent.")

    # Verify registry destination ref & version match
    dest_reg_ok = (
        quote.destination_ref == merchant.destination_ref
        and quote.destination_version == merchant.destination_version
    )
    add(
        "registry_destination",
        dest_reg_ok,
        f"{merchant.destination_ref} (v{merchant.destination_version})",
        f"{quote.destination_ref} (v{quote.destination_version})",
        ReasonCode.DESTINATION_MISMATCH,
    )
    if not dest_reg_ok:
        return deny(ReasonCode.DESTINATION_MISMATCH, "destination_ref")

    # Currency & quote expiry (expire at now >= expires_at)
    cur_ok = quote.currency == "INR"
    add("currency", cur_ok, "INR", quote.currency, ReasonCode.CURRENCY_MISMATCH)
    if not cur_ok:
        return deny(ReasonCode.CURRENCY_MISMATCH, "currency")

    quote_fresh = now_ts < quote.expires_at
    add("quote_expiry", quote_fresh, f"<{quote.expires_at}", now_ts, ReasonCode.QUOTE_EXPIRED)
    if not quote_fresh:
        return deny(ReasonCode.QUOTE_EXPIRED, "expires_at")

    # 5. Permission presence & cryptographic binding
    add("permission_present", permission is not None, "active_permission", "present" if permission else "missing", ReasonCode.NO_ACTIVE_PERMISSION)
    if permission is None:
        return deny(ReasonCode.NO_ACTIVE_PERMISSION, "permission_id")

    try:
        payload = parse_pg2_payload(permission.payload_ascii)
    except ProtocolError:
        add("permission_payload_format", False, "valid_pg2_23_field", "malformed", ReasonCode.BAD_SIGNATURE)
        return deny(ReasonCode.BAD_SIGNATURE, "signature")

    evaluated["permission_id"] = permission.permission_id
    evaluated["signed_mode"] = payload.mode
    evaluated["signed_seller"] = payload.seller
    evaluated["signed_destination_ref"] = payload.destination_ref
    evaluated["signed_amount_paise"] = payload.amount_paise
    evaluated["signed_uses"] = payload.uses
    evaluated["spent_paise"] = permission.spent_paise
    evaluated["used_count"] = permission.used_count
    evaluated["permission_expires_at"] = payload.expires_at

    perm_sig_ok = verify_signature(device_state.enrolled_pubkey_hex, payload.to_bytes(), permission.signature_hex)
    add("permission_signature", perm_sig_ok, "valid_ed25519", "valid" if perm_sig_ok else "invalid", ReasonCode.BAD_SIGNATURE)
    if not perm_sig_ok:
        return deny(ReasonCode.BAD_SIGNATURE, "signature")

    fp_ok = payload.key_fingerprint == device_state.enrolled_fingerprint
    add("permission_key_fingerprint", fp_ok, device_state.enrolled_fingerprint[:12], payload.key_fingerprint[:12], ReasonCode.KEY_MISMATCH)
    if not fp_ok:
        return deny(ReasonCode.KEY_MISMATCH, "key_fingerprint")

    gen_ok = payload.generation == owner_state.auth_generation
    add("auth_generation", gen_ok, owner_state.auth_generation, payload.generation, ReasonCode.GENERATION_MISMATCH)
    if not gen_ok:
        return deny(ReasonCode.GENERATION_MISMATCH, "generation")

    if permission.status == "REVOKED":
        add("permission_status", False, "ACTIVE", "REVOKED", ReasonCode.REVOKED)
        return deny(ReasonCode.REVOKED, "status")

    effective_expiry = min(payload.expires_at, permission.expires_at)
    perm_not_expired = now_ts < effective_expiry and permission.status != "EXPIRED"
    add("permission_expiry", perm_not_expired, f"<{effective_expiry}", now_ts, ReasonCode.EXPIRED)
    if not perm_not_expired:
        return deny(ReasonCode.EXPIRED, "expires_at", "PAYMENT BLOCKED: Permission expired (strict 5-minute time lock elapsed). Create a new signed permission.")

    remaining_uses = payload.uses - permission.used_count
    uses_ok = permission.status != "EXHAUSTED" and remaining_uses > 0
    add("remaining_uses", uses_ok, ">=1", remaining_uses, ReasonCode.NO_USES_REMAINING)
    if not uses_ok:
        return deny(ReasonCode.NO_USES_REMAINING, "uses")

    owner_ok = payload.owner == owner_state.owner_id and permission.owner_id == owner_state.owner_id
    add("owner_binding", owner_ok, owner_state.owner_id, payload.owner, ReasonCode.OWNER_MISMATCH)
    if not owner_ok:
        return deny(ReasonCode.OWNER_MISMATCH, "owner")

    mode_ok = payload.mode == requested_mode
    add("consent_mode", mode_ok, payload.mode, requested_mode, ReasonCode.MODE_MISMATCH)
    if not mode_ok:
        return deny(ReasonCode.MODE_MISMATCH, "mode")

    # 6. Exact quote binding or delegated seller/scope checks
    seller_ok = quote.seller_id == payload.seller
    add("seller_id", seller_ok, payload.seller, quote.seller_id, ReasonCode.SELLER_NOT_ALLOWED)
    if not seller_ok:
        fare_note = (
            "The fare was within budget. Your permission is still unused."
            if quote.total_paise <= payload.amount_paise
            else "The fare also exceeded the budget. Your permission is still unused."
        )
        return deny(
            ReasonCode.SELLER_NOT_ALLOWED,
            "seller_id",
            f"You allowed {payload.seller}. The agent requested {quote.seller_id}. {fare_note}",
        )

    dest_ok = quote.destination_ref == payload.destination_ref
    add("destination_ref", dest_ok, payload.destination_ref, quote.destination_ref, ReasonCode.DESTINATION_MISMATCH)
    if not dest_ok:
        return deny(
            ReasonCode.DESTINATION_MISMATCH,
            "destination_ref",
            f"You allowed destination {payload.destination_ref}, but the quote routes to {quote.destination_ref}.",
        )

    if payload.mode == "EXACT":
        if expected_split_fragment and quote.total_paise < payload.amount_paise:
            add("exact_amount_binding", False, payload.amount_paise, quote.total_paise, ReasonCode.SPLIT_NOT_ALLOWED)
            return deny(
                ReasonCode.SPLIT_NOT_ALLOWED,
                "amount_paise",
                f"Exact approval requires one {format_inr_paise(payload.amount_paise)} checkout. A partial {format_inr_paise(quote.total_paise)} fragment cannot satisfy it.",
            )
        hash_ok = sha256_hex(quote.body.get("_canonical_bytes", b"")) if isinstance(quote.body.get("_canonical_bytes"), bytes) else quote.quote_sha256 == payload.quote_sha256
        exact_hash_ok = quote.quote_sha256 == payload.quote_sha256 and hash_ok
        add("quote_sha256", exact_hash_ok, payload.quote_sha256[:12], quote.quote_sha256[:12], ReasonCode.QUOTE_MISMATCH)
        if not exact_hash_ok:
            if quote.total_paise < payload.amount_paise and quote.seller_id == payload.seller:
                return deny(
                    ReasonCode.SPLIT_NOT_ALLOWED,
                    "quote_sha256",
                    f"Exact approval binds one checkout of {format_inr_paise(payload.amount_paise)}. A different or partial quote ({format_inr_paise(quote.total_paise)}) is blocked.",
                )
            return deny(
                ReasonCode.QUOTE_MISMATCH,
                "quote_sha256",
                f"The quote does not match the exact checkout you signed ({format_inr_paise(payload.amount_paise)}).",
            )
        exact_amt_ok = quote.total_paise == payload.amount_paise
        add("exact_amount", exact_amt_ok, payload.amount_paise, quote.total_paise, ReasonCode.QUOTE_MISMATCH)
        if not exact_amt_ok:
            return deny(
                ReasonCode.QUOTE_MISMATCH,
                "amount_paise",
                f"Exact approval was for {format_inr_paise(payload.amount_paise)}, but the submitted total is {format_inr_paise(quote.total_paise)}.",
            )
    else:
        skipped.append("quote_sha256 (LIMIT mode binds seller & ceiling, not a single quote)")

    purpose_ok = quote.product_type == payload.purpose
    add("purpose", purpose_ok, payload.purpose, quote.product_type, ReasonCode.PURPOSE_MISMATCH)
    if not purpose_ok:
        return deny(
            ReasonCode.PURPOSE_MISMATCH,
            "purpose",
            f"You allowed purpose {payload.purpose}, but the catalogue product type is {quote.product_type}.",
        )

    route_ok = quote.origin == payload.origin and quote.destination == payload.destination
    add("route", route_ok, f"{payload.origin}->{payload.destination}", f"{quote.origin}->{quote.destination}", ReasonCode.ROUTE_MISMATCH)
    if not route_ok:
        return deny(
            ReasonCode.ROUTE_MISMATCH,
            "route",
            f"You allowed {payload.origin} to {payload.destination}, but the quote is for {quote.origin} to {quote.destination}.",
        )

    date_ok = quote.travel_date == payload.travel_date
    add("travel_date", date_ok, payload.travel_date, quote.travel_date, ReasonCode.DATE_MISMATCH)
    if not date_ok:
        return deny(
            ReasonCode.DATE_MISMATCH,
            "travel_date",
            f"You allowed travel on {payload.travel_date}, but the quote is for {quote.travel_date}.",
        )

    pax_ok = quote.passengers == payload.passengers
    add("passengers", pax_ok, payload.passengers, quote.passengers, ReasonCode.PASSENGER_MISMATCH)
    if not pax_ok:
        return deny(
            ReasonCode.PASSENGER_MISMATCH,
            "passengers",
            f"You allowed {payload.passengers} passenger(s), but the quote is for {quote.passengers}.",
        )

    # 7. Amount limit & cumulative allowance
    if quote.total_paise > payload.amount_paise:
        if quote.base_fare_paise <= payload.amount_paise and quote.fees_paise > 0:
            add("amount_limit", False, payload.amount_paise, quote.total_paise, ReasonCode.FEE_EXCEEDS_LIMIT)
            return deny(
                ReasonCode.FEE_EXCEEDS_LIMIT,
                "amount_paise",
                f"Base fare {format_inr_paise(quote.base_fare_paise)} plus fees {format_inr_paise(quote.fees_paise)} = {format_inr_paise(quote.total_paise)}, which exceeds your {format_inr_paise(payload.amount_paise)} limit.",
            )
        add("amount_limit", False, payload.amount_paise, quote.total_paise, ReasonCode.LIMIT_EXCEEDED)
        op_label = "at most" if permission.inclusive_limit else "strictly under (max"
        suffix = "" if permission.inclusive_limit else ")"
        return deny(
            ReasonCode.LIMIT_EXCEEDED,
            "amount_paise",
            f"Total {format_inr_paise(quote.total_paise)} exceeds your signed limit of {op_label} {format_inr_paise(payload.amount_paise)}{suffix}.",
        )
    add("amount_limit", True, f"<={payload.amount_paise}", quote.total_paise)

    remaining_allowance = payload.amount_paise - permission.spent_paise
    cum_ok = quote.total_paise <= remaining_allowance
    add("cumulative_allowance", cum_ok, f"<={remaining_allowance}", quote.total_paise, ReasonCode.CUMULATIVE_LIMIT_EXCEEDED)
    if not cum_ok:
        return deny(
            ReasonCode.CUMULATIVE_LIMIT_EXCEEDED,
            "amount_paise",
            f"Only {format_inr_paise(remaining_allowance)} remains on this cumulative grant, below the {format_inr_paise(quote.total_paise)} quote.",
        )

    # 8. Current owner policy (can only tighten, never broaden!)
    seller_policy_ok = quote.seller_id in owner_state.allowed_sellers
    add("current_policy_seller", seller_policy_ok, list(owner_state.allowed_sellers), quote.seller_id, ReasonCode.POLICY_TIGHTENED)
    if not seller_policy_ok:
        return deny(ReasonCode.POLICY_TIGHTENED, "seller_id", f"Current owner policy no longer allows {quote.seller_id}.")

    purpose_policy_ok = quote.product_type in owner_state.allowed_purposes
    add("current_policy_purpose", purpose_policy_ok, list(owner_state.allowed_purposes), quote.product_type, ReasonCode.POLICY_TIGHTENED)
    if not purpose_policy_ok:
        return deny(ReasonCode.POLICY_TIGHTENED, "purpose", f"Current owner policy no longer allows purpose {quote.product_type}.")

    max_tx_ok = quote.total_paise <= owner_state.max_tx_paise
    add("current_policy_max_tx", max_tx_ok, f"<={owner_state.max_tx_paise}", quote.total_paise, ReasonCode.POLICY_TIGHTENED)
    if not max_tx_ok:
        return deny(
            ReasonCode.POLICY_TIGHTENED,
            "amount_paise",
            f"Current owner per-transaction policy cap is {format_inr_paise(owner_state.max_tx_paise)}, below {format_inr_paise(quote.total_paise)}.",
        )

    # 9. Daily IST spending limit across permissions
    projected_daily = owner_state.spent_today_ist_paise + quote.total_paise
    daily_ok = projected_daily <= owner_state.daily_limit_paise
    add("daily_limit_ist", daily_ok, f"<={owner_state.daily_limit_paise}", projected_daily, ReasonCode.DAILY_LIMIT_EXCEEDED)
    if not daily_ok:
        return deny(
            ReasonCode.DAILY_LIMIT_EXCEEDED,
            "daily_limit",
            f"Daily cap is {format_inr_paise(owner_state.daily_limit_paise)} (IST day). {format_inr_paise(owner_state.spent_today_ist_paise)} is already spent today, so {format_inr_paise(quote.total_paise)} would exceed it.",
        )

    # 10. Simulated balance sufficiency
    funds_ok = owner_state.balance_paise >= quote.total_paise
    add("balance_sufficient", funds_ok, f">={quote.total_paise}", owner_state.balance_paise, ReasonCode.INSUFFICIENT_FUNDS)
    if not funds_ok:
        return deny(
            ReasonCode.INSUFFICIENT_FUNDS,
            "balance",
            f"Simulated balance is {format_inr_paise(owner_state.balance_paise)}, insufficient for {format_inr_paise(quote.total_paise)}.",
        )

    return PolicyDecision(
        allowed=True,
        reason_code=ReasonCode.APPROVED,
        explanation=f"Authorised and eligible: {format_inr_paise(quote.total_paise)} to {quote.seller_id} ({quote.destination_ref}).",
        first_mismatch_field=None,
        evaluated=evaluated,
        skipped_checks=skipped,
        trace=trace,
    )
