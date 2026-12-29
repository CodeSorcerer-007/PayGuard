-- PayGuard initial SQLite schema (requires SQLite >= 3.37 for STRICT tables)

CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    applied_at INTEGER NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS owner_state (
    owner_id TEXT PRIMARY KEY,
    balance_paise INTEGER NOT NULL CHECK (balance_paise >= 0),
    starting_balance_paise INTEGER NOT NULL CHECK (starting_balance_paise >= 0),
    daily_limit_paise INTEGER NOT NULL CHECK (daily_limit_paise > 0),
    max_tx_paise INTEGER NOT NULL CHECK (max_tx_paise > 0),
    allowed_purposes_json TEXT NOT NULL,
    allowed_sellers_json TEXT NOT NULL,
    policy_version INTEGER NOT NULL DEFAULT 1 CHECK (policy_version >= 1),
    auth_generation INTEGER NOT NULL DEFAULT 1 CHECK (auth_generation >= 1),
    stopped INTEGER NOT NULL DEFAULT 0 CHECK (stopped IN (0, 1)),
    stop_event_id TEXT,
    stop_source TEXT,
    stop_reason TEXT,
    stopped_at INTEGER,
    recovery_nonce TEXT,
    recovery_requested_at INTEGER,
    updated_at INTEGER NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS enrolled_devices (
    owner_id TEXT PRIMARY KEY REFERENCES owner_state(owner_id) ON DELETE RESTRICT,
    device_label TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('terminal', 'simulator')),
    pubkey_hex TEXT NOT NULL,
    key_fingerprint TEXT NOT NULL UNIQUE,
    firmware_version TEXT NOT NULL,
    display_profile TEXT NOT NULL DEFAULT 'unverified',
    display_verified INTEGER NOT NULL DEFAULT 0 CHECK (display_verified IN (0, 1)),
    enrolled_at INTEGER NOT NULL,
    last_seen_at INTEGER,
    last_boot_id TEXT,
    last_state TEXT NOT NULL DEFAULT 'offline'
) STRICT;

CREATE TABLE IF NOT EXISTS merchants (
    seller_id TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    operator_name TEXT NOT NULL,
    destination_ref TEXT NOT NULL,
    destination_version INTEGER NOT NULL CHECK (destination_version >= 1),
    mock_account_id TEXT NOT NULL,
    pubkey_hex TEXT NOT NULL,
    default_allowed INTEGER NOT NULL CHECK (default_allowed IN (0, 1)),
    environment TEXT NOT NULL,
    created_at INTEGER NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS quotes (
    quote_id TEXT PRIMARY KEY,
    seller_id TEXT NOT NULL REFERENCES merchants(seller_id) ON DELETE RESTRICT,
    destination_ref TEXT NOT NULL,
    destination_version INTEGER NOT NULL,
    operator_name TEXT NOT NULL,
    product_type TEXT NOT NULL,
    title TEXT NOT NULL,
    origin TEXT NOT NULL,
    destination TEXT NOT NULL,
    travel_date TEXT NOT NULL,
    passengers INTEGER NOT NULL CHECK (passengers >= 1),
    base_fare_paise INTEGER NOT NULL CHECK (base_fare_paise > 0),
    fees_paise INTEGER NOT NULL CHECK (fees_paise >= 0),
    total_paise INTEGER NOT NULL CHECK (total_paise = base_fare_paise + fees_paise),
    currency TEXT NOT NULL CHECK (currency = 'INR'),
    issued_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL CHECK (expires_at > issued_at),
    body_json TEXT NOT NULL,
    quote_sha256 TEXT NOT NULL UNIQUE,
    signature_hex TEXT NOT NULL,
    seller_note_excerpt TEXT,
    scenario_tag TEXT,
    is_paid INTEGER NOT NULL DEFAULT 0 CHECK (is_paid IN (0, 1)),
    CHECK (total_paise > 0)
) STRICT;

CREATE TABLE IF NOT EXISTS tasks (
    task_id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL REFERENCES owner_state(owner_id) ON DELETE RESTRICT,
    agent_id TEXT NOT NULL,
    raw_prompt TEXT NOT NULL,
    origin TEXT NOT NULL,
    destination TEXT NOT NULL,
    travel_date TEXT NOT NULL,
    purpose TEXT NOT NULL,
    passengers INTEGER NOT NULL CHECK (passengers >= 1),
    currency TEXT NOT NULL CHECK (currency = 'INR'),
    limit_paise INTEGER NOT NULL CHECK (limit_paise > 0),
    inclusive_limit INTEGER NOT NULL CHECK (inclusive_limit IN (0, 1)),
    mode TEXT NOT NULL CHECK (mode IN ('LIMIT', 'EXACT')),
    seller_id TEXT NOT NULL,
    destination_ref TEXT NOT NULL,
    uses INTEGER NOT NULL CHECK (uses >= 1),
    ttl_seconds INTEGER NOT NULL CHECK (ttl_seconds > 0),
    review_seconds INTEGER NOT NULL CHECK (review_seconds > 0),
    ambiguity_note TEXT,
    status TEXT NOT NULL DEFAULT 'DRAFT' CHECK (status IN ('DRAFT', 'REVIEWED', 'ACTIVE', 'CLOSED')),
    created_at INTEGER NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS challenges (
    challenge_id TEXT PRIMARY KEY,
    task_id TEXT REFERENCES tasks(task_id) ON DELETE RESTRICT,
    owner_id TEXT NOT NULL REFERENCES owner_state(owner_id) ON DELETE RESTRICT,
    agent_id TEXT NOT NULL,
    mode TEXT NOT NULL CHECK (mode IN ('LIMIT', 'EXACT')),
    target_id TEXT NOT NULL,
    nonce TEXT NOT NULL UNIQUE,
    generation INTEGER NOT NULL CHECK (generation >= 1),
    key_fingerprint TEXT NOT NULL,
    payload_ascii TEXT NOT NULL,
    payload_sha256 TEXT NOT NULL,
    inclusive_limit INTEGER NOT NULL CHECK (inclusive_limit IN (0, 1)),
    quote_id TEXT REFERENCES quotes(quote_id) ON DELETE RESTRICT,
    quote_sha256 TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('PENDING', 'ACCEPTED', 'REJECTED', 'EXPIRED', 'CANCELLED')),
    signature_hex TEXT,
    decision_reason TEXT,
    pages_total INTEGER NOT NULL DEFAULT 3,
    pages_viewed INTEGER NOT NULL DEFAULT 0,
    displayed_at INTEGER,
    issued_at INTEGER NOT NULL,
    review_by INTEGER NOT NULL,
    expires_at INTEGER NOT NULL,
    decided_at INTEGER
) STRICT;

CREATE TABLE IF NOT EXISTS permissions (
    permission_id TEXT PRIMARY KEY,
    task_id TEXT REFERENCES tasks(task_id) ON DELETE RESTRICT,
    challenge_id TEXT NOT NULL UNIQUE REFERENCES challenges(challenge_id) ON DELETE RESTRICT,
    owner_id TEXT NOT NULL REFERENCES owner_state(owner_id) ON DELETE RESTRICT,
    agent_id TEXT NOT NULL,
    mode TEXT NOT NULL CHECK (mode IN ('LIMIT', 'EXACT')),
    generation INTEGER NOT NULL CHECK (generation >= 1),
    key_fingerprint TEXT NOT NULL,
    purpose TEXT NOT NULL,
    seller_id TEXT NOT NULL,
    destination_ref TEXT NOT NULL,
    origin TEXT NOT NULL,
    destination TEXT NOT NULL,
    travel_date TEXT NOT NULL,
    passengers INTEGER NOT NULL CHECK (passengers >= 1),
    currency TEXT NOT NULL CHECK (currency = 'INR'),
    signed_amount_paise INTEGER NOT NULL CHECK (signed_amount_paise > 0),
    inclusive_limit INTEGER NOT NULL CHECK (inclusive_limit IN (0, 1)),
    signed_uses INTEGER NOT NULL CHECK (signed_uses >= 1),
    spent_paise INTEGER NOT NULL DEFAULT 0 CHECK (spent_paise >= 0 AND spent_paise <= signed_amount_paise),
    used_count INTEGER NOT NULL DEFAULT 0 CHECK (used_count >= 0 AND used_count <= signed_uses),
    quote_sha256 TEXT NOT NULL,
    payload_ascii TEXT NOT NULL,
    signature_hex TEXT NOT NULL,
    policy_version INTEGER NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('ACTIVE', 'EXHAUSTED', 'EXPIRED', 'REVOKED')),
    issued_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL,
    revoked_at INTEGER,
    revoke_reason TEXT
) STRICT;

CREATE TABLE IF NOT EXISTS idempotency_keys (
    caller_id TEXT NOT NULL,
    operation TEXT NOT NULL,
    idem_key TEXT NOT NULL,
    request_fingerprint TEXT NOT NULL,
    resource_id TEXT,
    status TEXT NOT NULL CHECK (status IN ('RESERVED', 'COMPLETED')),
    response_json TEXT,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    PRIMARY KEY (caller_id, operation, idem_key)
) STRICT;

CREATE TABLE IF NOT EXISTS transactions (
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
    status TEXT NOT NULL CHECK (status IN ('REQUESTED', 'AWAITING_APPROVAL', 'PAID', 'BLOCKED', 'REJECTED', 'EXPIRED', 'CANCELLED', 'UNRESOLVED')),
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
    UNIQUE (caller_id, client_request_id)
) STRICT;

CREATE TABLE IF NOT EXISTS ledger_entries (
    ledger_ref TEXT PRIMARY KEY,
    tx_id TEXT NOT NULL UNIQUE REFERENCES transactions(tx_id) ON DELETE RESTRICT,
    quote_id TEXT NOT NULL UNIQUE REFERENCES quotes(quote_id) ON DELETE RESTRICT,
    owner_id TEXT NOT NULL REFERENCES owner_state(owner_id) ON DELETE RESTRICT,
    permission_id TEXT NOT NULL REFERENCES permissions(permission_id) ON DELETE RESTRICT,
    seller_id TEXT NOT NULL,
    destination_ref TEXT NOT NULL,
    mock_account_id TEXT NOT NULL,
    amount_paise INTEGER NOT NULL CHECK (amount_paise > 0),
    currency TEXT NOT NULL CHECK (currency = 'INR'),
    balance_before_paise INTEGER NOT NULL CHECK (balance_before_paise >= 0),
    balance_after_paise INTEGER NOT NULL CHECK (balance_after_paise >= 0 AND balance_after_paise = balance_before_paise - amount_paise),
    ist_day TEXT NOT NULL,
    committed_at INTEGER NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS security_events (
    seq INTEGER PRIMARY KEY,
    event_id TEXT NOT NULL UNIQUE,
    event_type TEXT NOT NULL,
    owner_id TEXT NOT NULL,
    actor TEXT NOT NULL,
    entity_type TEXT,
    entity_id TEXT,
    outcome TEXT NOT NULL,
    reason_code TEXT NOT NULL,
    prev_hash TEXT NOT NULL,
    event_hash TEXT NOT NULL UNIQUE,
    body_json TEXT NOT NULL,
    created_at INTEGER NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS receipts (
    receipt_id TEXT PRIMARY KEY,
    tx_id TEXT NOT NULL UNIQUE REFERENCES transactions(tx_id) ON DELETE RESTRICT,
    owner_id TEXT NOT NULL REFERENCES owner_state(owner_id) ON DELETE RESTRICT,
    event_seq INTEGER NOT NULL REFERENCES security_events(seq) ON DELETE RESTRICT,
    event_hash TEXT NOT NULL,
    receipt_json TEXT NOT NULL,
    receipt_sha256 TEXT NOT NULL,
    server_receipt_sig TEXT NOT NULL,
    server_receipt_pubkey TEXT NOT NULL,
    created_at INTEGER NOT NULL
) STRICT;

CREATE INDEX IF NOT EXISTS idx_tx_owner_issued ON transactions(owner_id, issued_at DESC);
CREATE INDEX IF NOT EXISTS idx_ledger_owner_day ON ledger_entries(owner_id, ist_day);
CREATE INDEX IF NOT EXISTS idx_events_owner_seq ON security_events(owner_id, seq);
CREATE INDEX IF NOT EXISTS idx_challenges_status ON challenges(owner_id, status);
CREATE INDEX IF NOT EXISTS idx_permissions_owner_status ON permissions(owner_id, status);
