"""Stable machine-readable reason codes and safe human explanations."""

from __future__ import annotations

from enum import StrEnum


class ReasonCode(StrEnum):
    OK = "OK"
    APPROVED = "APPROVED"
    SELLER_NOT_ALLOWED = "SELLER_NOT_ALLOWED"
    UNKNOWN_SELLER = "UNKNOWN_SELLER"
    DESTINATION_MISMATCH = "DESTINATION_MISMATCH"
    QUOTE_MISMATCH = "QUOTE_MISMATCH"
    QUOTE_EXPIRED = "QUOTE_EXPIRED"
    INVALID_QUOTE_SIGNATURE = "INVALID_QUOTE_SIGNATURE"
    PURPOSE_MISMATCH = "PURPOSE_MISMATCH"
    ROUTE_MISMATCH = "ROUTE_MISMATCH"
    DATE_MISMATCH = "DATE_MISMATCH"
    PASSENGER_MISMATCH = "PASSENGER_MISMATCH"
    CURRENCY_MISMATCH = "CURRENCY_MISMATCH"
    LIMIT_EXCEEDED = "LIMIT_EXCEEDED"
    FEE_EXCEEDS_LIMIT = "FEE_EXCEEDS_LIMIT"
    CUMULATIVE_LIMIT_EXCEEDED = "CUMULATIVE_LIMIT_EXCEEDED"
    DAILY_LIMIT_EXCEEDED = "DAILY_LIMIT_EXCEEDED"
    POLICY_TIGHTENED = "POLICY_TIGHTENED"
    INSUFFICIENT_FUNDS = "INSUFFICIENT_FUNDS"
    NO_USES_REMAINING = "NO_USES_REMAINING"
    ALREADY_USED = "ALREADY_USED"
    REPLAY_DETECTED = "REPLAY_DETECTED"
    IDEMPOTENCY_CONFLICT = "IDEMPOTENCY_CONFLICT"
    SPLIT_NOT_ALLOWED = "SPLIT_NOT_ALLOWED"
    EXPIRED = "EXPIRED"
    REVOKED = "REVOKED"
    STOPPED = "STOPPED"
    BAD_SIGNATURE = "BAD_SIGNATURE"
    MODE_MISMATCH = "MODE_MISMATCH"
    OWNER_MISMATCH = "OWNER_MISMATCH"
    AGENT_MISMATCH = "AGENT_MISMATCH"
    GENERATION_MISMATCH = "GENERATION_MISMATCH"
    KEY_MISMATCH = "KEY_MISMATCH"
    CHALLENGE_NOT_PENDING = "CHALLENGE_NOT_PENDING"
    USER_REJECTED = "USER_REJECTED"
    CANCELLED = "CANCELLED"
    DEVICE_OFFLINE = "DEVICE_OFFLINE"
    DEVICE_KEY_MISMATCH = "DEVICE_KEY_MISMATCH"
    DISPLAY_UNVERIFIED = "DISPLAY_UNVERIFIED"
    SIGNER_BUSY = "SIGNER_BUSY"
    INVALID_AMOUNT = "INVALID_AMOUNT"
    INVALID_INPUT = "INVALID_INPUT"
    UNRESOLVED_COMMIT = "UNRESOLVED_COMMIT"
    HIGH_RISK_COOLING = "HIGH_RISK_COOLING"
    COOLING_PERIOD_ACTIVE = "COOLING_PERIOD_ACTIVE"
    COOLING_CANCELLED = "COOLING_CANCELLED"
    PENDING_RECONCILIATION = "PENDING_RECONCILIATION"
    RECOVERY_RESTORED = "RECOVERY_RESTORED"
    NO_ACTIVE_PERMISSION = "NO_ACTIVE_PERMISSION"
    NOT_FOUND = "NOT_FOUND"
    UNAUTHORIZED = "UNAUTHORIZED"
    FORBIDDEN = "FORBIDDEN"


REASON_DESCRIPTIONS: dict[ReasonCode, str] = {
    ReasonCode.OK: "All checks passed.",
    ReasonCode.APPROVED: "Authorised and committed.",
    ReasonCode.SELLER_NOT_ALLOWED: "The requested seller is not approved in your permission.",
    ReasonCode.UNKNOWN_SELLER: "The requested seller is not in the trusted merchant registry.",
    ReasonCode.DESTINATION_MISMATCH: "The seller destination reference or version does not match the trusted registry or permission.",
    ReasonCode.QUOTE_MISMATCH: "The submitted quote does not match the quote bound to this exact approval.",
    ReasonCode.QUOTE_EXPIRED: "The seller quote has expired.",
    ReasonCode.INVALID_QUOTE_SIGNATURE: "The seller quote signature is invalid or its fields were altered.",
    ReasonCode.PURPOSE_MISMATCH: "The item's catalogue product type does not match the allowed purpose.",
    ReasonCode.ROUTE_MISMATCH: "The origin or destination does not match your permission.",
    ReasonCode.DATE_MISMATCH: "The travel date does not match your permission.",
    ReasonCode.PASSENGER_MISMATCH: "The passenger count does not match your permission.",
    ReasonCode.CURRENCY_MISMATCH: "Only INR is permitted for this payment.",
    ReasonCode.LIMIT_EXCEEDED: "The total amount exceeds the permitted limit.",
    ReasonCode.FEE_EXCEEDS_LIMIT: "The fare including fees exceeds the permitted limit.",
    ReasonCode.CUMULATIVE_LIMIT_EXCEEDED: "This payment would exceed the remaining cumulative allowance on the permission.",
    ReasonCode.DAILY_LIMIT_EXCEEDED: "This payment would exceed the owner's daily spending limit (Asia/Kolkata day).",
    ReasonCode.POLICY_TIGHTENED: "Current owner policy is tighter than the signed permission and blocked this payment.",
    ReasonCode.INSUFFICIENT_FUNDS: "The simulated bank balance is insufficient for this payment.",
    ReasonCode.NO_USES_REMAINING: "This permission has no remaining uses.",
    ReasonCode.ALREADY_USED: "This approval, request ID, or quote has already been consumed.",
    ReasonCode.REPLAY_DETECTED: "Replay detected: a fresh operation tried to reuse a consumed approval, request ID, or paid quote.",
    ReasonCode.IDEMPOTENCY_CONFLICT: "The Idempotency-Key was previously used with different request inputs.",
    ReasonCode.SPLIT_NOT_ALLOWED: "A partial payment cannot satisfy an exact checkout approval.",
    ReasonCode.EXPIRED: "The approval or permission has expired.",
    ReasonCode.REVOKED: "The permission or pending approval was revoked.",
    ReasonCode.STOPPED: "Global emergency stop is active. No spending is permitted until physical recovery.",
    ReasonCode.BAD_SIGNATURE: "The cryptographic signature failed verification against the pinned key.",
    ReasonCode.MODE_MISMATCH: "The approval mode (LIMIT vs EXACT) does not match this request.",
    ReasonCode.OWNER_MISMATCH: "The permission belongs to a different owner.",
    ReasonCode.AGENT_MISMATCH: "The permission is scoped to a different agent.",
    ReasonCode.GENERATION_MISMATCH: "The authorisation generation is stale due to a Stop or reset event.",
    ReasonCode.KEY_MISMATCH: "The signature key fingerprint does not match the enrolled PayGuard Key.",
    ReasonCode.CHALLENGE_NOT_PENDING: "The approval challenge is no longer awaiting a response.",
    ReasonCode.USER_REJECTED: "Rejected on the PayGuard Key.",
    ReasonCode.CANCELLED: "Cancelled before completion.",
    ReasonCode.DEVICE_OFFLINE: "The PayGuard Key is offline or its link went stale.",
    ReasonCode.DEVICE_KEY_MISMATCH: "An unexpected device key was detected. The original enrolled key pin is preserved and spending is blocked.",
    ReasonCode.DISPLAY_UNVERIFIED: "The device display is unverified or faulted; signing is disabled.",
    ReasonCode.SIGNER_BUSY: "The PayGuard Key is currently displaying another challenge.",
    ReasonCode.INVALID_AMOUNT: "Amount must be a positive integer number of paise within bounds.",
    ReasonCode.INVALID_INPUT: "Request fields are malformed or violate protocol rules.",
    ReasonCode.UNRESOLVED_COMMIT: "Commit outcome was ambiguous and must be reconciled by stable ID before retrying.",
    ReasonCode.HIGH_RISK_COOLING: "High-risk payment detected. A mandatory 15-minute cooling period is active before fresh approval.",
    ReasonCode.COOLING_PERIOD_ACTIVE: "Payment is blocked while the 15-minute cooling period is active.",
    ReasonCode.COOLING_CANCELLED: "Payment was cancelled by the owner during or after the cooling period.",
    ReasonCode.PENDING_RECONCILIATION: "No ledger debit was confirmed after interruption. Marked for safe reconciliation without auto-retry.",
    ReasonCode.RECOVERY_RESTORED: "System restart detected. Ledger debit was already confirmed; transaction restored as SUCCESS without a duplicate debit.",
    ReasonCode.NO_ACTIVE_PERMISSION: "No active permission covers this request.",
    ReasonCode.NOT_FOUND: "Requested record was not found.",
    ReasonCode.UNAUTHORIZED: "Authentication is required.",
    ReasonCode.FORBIDDEN: "You do not have permission to perform this action.",
}
