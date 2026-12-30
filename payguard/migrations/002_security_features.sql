-- PayGuard migration 002: Digital Payment Time Lock (5 min), Cooling Period (15 min), and Payment Recovery Mode
-- pragma:foreign_keys=off

-- 1. Extend permissions table with explicit time lock metadata (all existing rows preserved)
ALTER TABLE permissions ADD COLUMN signed_at INTEGER;
ALTER TABLE permissions ADD COLUMN time_lock_seconds INTEGER NOT NULL DEFAULT 300;
ALTER TABLE permissions ADD COLUMN expired_at INTEGER;

UPDATE permissions
SET signed_at = issued_at
WHERE signed_at IS NULL;

-- 2. Safely rebuild transactions table to support PROCESSING, COOLING, and PENDING_RECONCILIATION statuses
--    and additive recovery/cooling columns while preserving 100% of existing history and constraints.
CREATE TABLE transactions_new (
    tx_id TEXT PRIMARY KEY,
    caller_id TEXT NOT NULL,
    client_request_id TEXT NOT NULL,
    idempotency_key TEXT NOT NULL,
    task_id TEXT REFERENCES tasks(task_id) ON DELETE RESTRICT,
    owner_id TEXT NOT NULL REFERENCES owner_state(owner_id) ON DELETE RESTRICT,
    agent_id TEXT NOT NULL,
    permission_id TEXT REFERENCES permissions(permission_id) ON DELETE RESTRICT,
    challenge_id TEXT REFERENCES challenges(challenge_id) ON DELETE RESTRICT,
    quote_id TEXT REFERENCES quotes(quote_id) ON DELETE RESTRICT,
    mode TEXT NOT NULL CHECK (mode IN ('LIMIT', 'EXACT')),
    agent_mode TEXT NOT NULL CHECK (agent_mode IN ('SCRIPTED', 'LIVE_MODEL', 'COMPROMISED_SIM', 'OPERATOR')),
    status TEXT NOT NULL CHECK (status IN (
        'REQUESTED',
        'AWAITING_APPROVAL',
        'PROCESSING',
        'COOLING',
        'PENDING_RECONCILIATION',
        'PAID',
        'BLOCKED',
        'REJECTED',
        'EXPIRED',
        'CANCELLED',
        'UNRESOLVED'
    )),
    reason_code TEXT NOT NULL,
    explanation TEXT NOT NULL,
    first_mismatch_field TEXT,
    requested_seller_id TEXT,
    requested_amount_paise INTEGER CHECK (requested_amount_paise IS NULL OR requested_amount_paise >= 0),
    debited_paise INTEGER NOT NULL DEFAULT 0 CHECK (debited_paise >= 0),
    balance_before_paise INTEGER,
    balance_after_paise INTEGER,
    ledger_ref TEXT,
    decision_trace_json TEXT NOT NULL,
    evaluated_json TEXT NOT NULL,
    skipped_json TEXT NOT NULL,
    policy_snapshot_json TEXT NOT NULL,
    untrusted_excerpt TEXT,
    receipt_id TEXT,
    event_seq INTEGER,
    issued_at INTEGER NOT NULL,
    decided_at INTEGER,
    processing_started_at INTEGER,
    ledger_check_status TEXT CHECK (ledger_check_status IS NULL OR ledger_check_status IN ('DEBIT_CONFIRMED', 'NO_DEBIT', 'UNCERTAIN')),
    recovery_status TEXT CHECK (recovery_status IS NULL OR recovery_status IN ('SUCCESS_RESTORED', 'PENDING_RECONCILIATION', 'UNCERTAIN_DO_NOT_RETRY')),
    recovered_at INTEGER,
    cooling_id TEXT,
    risk_score INTEGER CHECK (risk_score IS NULL OR (risk_score >= 0 AND risk_score <= 100)),
    risk_reason TEXT,
    UNIQUE (caller_id, client_request_id)
) STRICT;

INSERT INTO transactions_new (
    tx_id, caller_id, client_request_id, idempotency_key, task_id,
    owner_id, agent_id, permission_id, challenge_id, quote_id,
    mode, agent_mode, status, reason_code, explanation,
    first_mismatch_field, requested_seller_id, requested_amount_paise,
    debited_paise, balance_before_paise, balance_after_paise,
    ledger_ref, decision_trace_json, evaluated_json, skipped_json,
    policy_snapshot_json, untrusted_excerpt, receipt_id, event_seq,
    issued_at, decided_at
)
SELECT
    tx_id, caller_id, client_request_id, idempotency_key, task_id,
    owner_id, agent_id, permission_id, challenge_id, quote_id,
    mode, agent_mode, status, reason_code, explanation,
    first_mismatch_field, requested_seller_id, requested_amount_paise,
    debited_paise, balance_before_paise, balance_after_paise,
    ledger_ref, decision_trace_json, evaluated_json, skipped_json,
    policy_snapshot_json, untrusted_excerpt, receipt_id, event_seq,
    issued_at, decided_at
FROM transactions;

DROP TABLE transactions;
ALTER TABLE transactions_new RENAME TO transactions;
CREATE INDEX IF NOT EXISTS idx_tx_owner_issued ON transactions(owner_id, issued_at DESC);
CREATE INDEX IF NOT EXISTS idx_tx_status ON transactions(owner_id, status);

-- 3. Configurable high-risk detection rules for the 15-minute cooling period
CREATE TABLE IF NOT EXISTS risk_rules (
    owner_id TEXT PRIMARY KEY REFERENCES owner_state(owner_id) ON DELETE RESTRICT,
    enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    cooling_duration_seconds INTEGER NOT NULL DEFAULT 900 CHECK (cooling_duration_seconds >= 60 AND cooling_duration_seconds <= 86400),
    high_amount_threshold_paise INTEGER NOT NULL DEFAULT 120000 CHECK (high_amount_threshold_paise > 0),
    trigger_on_new_seller INTEGER NOT NULL DEFAULT 0 CHECK (trigger_on_new_seller IN (0, 1)),
    trigger_on_daily_ratio_pct INTEGER NOT NULL DEFAULT 0 CHECK (trigger_on_daily_ratio_pct >= 0 AND trigger_on_daily_ratio_pct <= 100),
    high_risk_sellers_json TEXT NOT NULL DEFAULT '[]',
    high_risk_purposes_json TEXT NOT NULL DEFAULT '[]',
    trigger_on_untrusted_note INTEGER NOT NULL DEFAULT 0 CHECK (trigger_on_untrusted_note IN (0, 1)),
    updated_at INTEGER NOT NULL
) STRICT;

-- 4. Persistent 15-minute cooling periods (independent from 5-minute permission time lock)
CREATE TABLE IF NOT EXISTS cooling_periods (
    cooling_id TEXT PRIMARY KEY,
    tx_id TEXT NOT NULL UNIQUE REFERENCES transactions(tx_id) ON DELETE RESTRICT,
    owner_id TEXT NOT NULL REFERENCES owner_state(owner_id) ON DELETE RESTRICT,
    agent_id TEXT NOT NULL,
    permission_id TEXT REFERENCES permissions(permission_id) ON DELETE RESTRICT,
    quote_id TEXT NOT NULL REFERENCES quotes(quote_id) ON DELETE RESTRICT,
    seller_id TEXT NOT NULL,
    amount_paise INTEGER NOT NULL CHECK (amount_paise > 0),
    mode TEXT NOT NULL CHECK (mode IN ('LIMIT', 'EXACT')),
    reason_code TEXT NOT NULL,
    risk_reason TEXT NOT NULL,
    risk_score INTEGER NOT NULL DEFAULT 0 CHECK (risk_score >= 0 AND risk_score <= 100),
    triggered_rules_json TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('ACTIVE', 'COMPLETED', 'CANCELLED', 'CONSUMED', 'BLOCKED_EXPIRED')),
    duration_seconds INTEGER NOT NULL CHECK (duration_seconds > 0),
    started_at INTEGER NOT NULL,
    ends_at INTEGER NOT NULL CHECK (ends_at > started_at),
    completed_at INTEGER,
    cancelled_at INTEGER,
    cancel_reason TEXT,
    approved_at INTEGER,
    approved_permission_id TEXT REFERENCES permissions(permission_id) ON DELETE RESTRICT,
    updated_at INTEGER NOT NULL
) STRICT;

-- 5. Persistent recovery inspection events (startup / manual / simulated restart)
CREATE TABLE IF NOT EXISTS recovery_events (
    recovery_event_id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL REFERENCES owner_state(owner_id) ON DELETE RESTRICT,
    trigger_source TEXT NOT NULL CHECK (trigger_source IN ('STARTUP', 'MANUAL', 'SIMULATED_RESTART')),
    inspected_count INTEGER NOT NULL DEFAULT 0 CHECK (inspected_count >= 0),
    restored_success_count INTEGER NOT NULL DEFAULT 0 CHECK (restored_success_count >= 0),
    pending_reconciliation_count INTEGER NOT NULL DEFAULT 0 CHECK (pending_reconciliation_count >= 0),
    uncertain_count INTEGER NOT NULL DEFAULT 0 CHECK (uncertain_count >= 0),
    summary TEXT NOT NULL,
    created_at INTEGER NOT NULL
) STRICT;

-- 6. Immutable recovery audit logs
CREATE TABLE IF NOT EXISTS recovery_audit_logs (
    log_id TEXT PRIMARY KEY,
    recovery_event_id TEXT NOT NULL REFERENCES recovery_events(recovery_event_id) ON DELETE RESTRICT,
    tx_id TEXT NOT NULL REFERENCES transactions(tx_id) ON DELETE RESTRICT,
    owner_id TEXT NOT NULL REFERENCES owner_state(owner_id) ON DELETE RESTRICT,
    amount_paise INTEGER,
    seller_id TEXT,
    previous_status TEXT NOT NULL,
    ledger_status TEXT NOT NULL CHECK (ledger_status IN ('DEBIT_CONFIRMED', 'NO_DEBIT', 'UNCERTAIN')),
    recovered_status TEXT NOT NULL,
    ledger_ref TEXT,
    recovery_reason TEXT NOT NULL,
    created_at INTEGER NOT NULL
) STRICT;

CREATE INDEX IF NOT EXISTS idx_cooling_owner_status ON cooling_periods(owner_id, status, ends_at);
CREATE INDEX IF NOT EXISTS idx_cooling_quote_status ON cooling_periods(quote_id, status);
CREATE INDEX IF NOT EXISTS idx_recovery_events_owner ON recovery_events(owner_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_recovery_logs_owner ON recovery_audit_logs(owner_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_recovery_logs_tx ON recovery_audit_logs(tx_id);
