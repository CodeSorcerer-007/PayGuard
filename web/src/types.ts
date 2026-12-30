export interface Merchant {
  seller_id: string
  display_name: string
  operator_name: string
  destination_ref: string
  destination_version: number
  default_allowed: boolean
}

export interface Offer {
  quote_id: string
  seller_id: string
  destination_ref: string
  destination_version: number
  operator_name: string
  product_type: string
  title: string
  origin: string
  destination: string
  travel_date: string
  passengers: number
  base_fare_paise: number
  fees_paise: number
  total_paise: number
  currency: string
  issued_at: number
  expires_at: number
  quote_sha256: string
  signature_hex: string
  seller_note_excerpt: string | null
  scenario_tag: string | null
  is_paid: boolean
}

export interface TaskDraft {
  task_id: string
  raw_prompt: string
  origin: string
  destination: string
  travel_date: string
  purpose: string
  passengers: number
  currency: string
  limit_paise: number
  inclusive_limit: boolean
  mode: 'LIMIT' | 'EXACT'
  seller_id: string
  destination_ref: string
  uses: number
  ttl_seconds: number
  review_seconds: number
  ambiguity_note: string | null
  status: string
}

export interface Permission {
  permission_id: string
  task_id: string | null
  challenge_id: string
  mode: 'LIMIT' | 'EXACT'
  generation: number
  key_fingerprint: string
  purpose: string
  seller_id: string
  destination_ref: string
  origin: string
  destination: string
  travel_date: string
  passengers: number
  currency: string
  signed_amount_paise: number
  inclusive_limit: boolean
  signed_uses: number
  spent_paise: number
  used_count: number
  remaining_paise: number
  remaining_uses: number
  quote_sha256: string
  payload_ascii: string
  signature_hex: string
  policy_version: number
  status: 'ACTIVE' | 'EXHAUSTED' | 'EXPIRED' | 'REVOKED'
  issued_at: number
  signed_at?: number | null
  time_lock_seconds?: number
  remaining_seconds?: number
  expired_at?: number | null
  expires_at: number
  revoked_at: number | null
  revoke_reason: string | null
}

export interface DecisionStep {
  check: string
  status: 'PASS' | 'FAIL' | 'SKIP'
  expected: unknown
  actual: unknown
  reason_code: string
}

export interface TransactionRecord {
  tx_id: string
  caller_id: string
  client_request_id: string
  idempotency_key: string
  task_id: string | null
  permission_id: string | null
  challenge_id: string | null
  quote_id: string | null
  mode: 'LIMIT' | 'EXACT'
  agent_mode: string
  status:
    | 'REQUESTED'
    | 'AWAITING_APPROVAL'
    | 'PROCESSING'
    | 'COOLING'
    | 'PENDING_RECONCILIATION'
    | 'PAID'
    | 'BLOCKED'
    | 'REJECTED'
    | 'EXPIRED'
    | 'CANCELLED'
    | 'UNRESOLVED'
  reason_code: string
  explanation: string
  first_mismatch_field: string | null
  requested_seller_id: string | null
  requested_amount_paise: number | null
  debited_paise: number
  balance_before_paise: number | null
  balance_after_paise: number | null
  ledger_ref: string | null
  decision_trace: DecisionStep[]
  evaluated: Record<string, unknown>
  skipped_checks: string[]
  policy_snapshot: Record<string, unknown>
  untrusted_excerpt: string | null
  receipt_id: string | null
  event_seq: number | null
  issued_at: number
  decided_at: number | null
  processing_started_at?: number | null
  ledger_check_status?: 'DEBIT_CONFIRMED' | 'NO_DEBIT' | 'UNCERTAIN' | null
  recovery_status?: 'SUCCESS_RESTORED' | 'PENDING_RECONCILIATION' | 'UNCERTAIN_DO_NOT_RETRY' | null
  recovered_at?: number | null
  cooling_id?: string | null
  risk_score?: number | null
  risk_reason?: string | null
  cooling_period?: CoolingPeriod | null
  idempotent_replay?: boolean
}

export interface SecurityEvent {
  seq: number
  event_id: string
  event_type: string
  actor: string
  entity_type: string | null
  entity_id: string | null
  outcome: string
  reason_code: string
  prev_hash: string
  event_hash: string
  body: Record<string, unknown>
  created_at: number
}

export interface PendingOled {
  challenge_id: string
  target_id: string
  mode: 'LIMIT' | 'EXACT'
  inclusive_limit: boolean
  pages: string[][]
  pages_viewed: number
  issued_at: number
  review_by: number
  expires_at: number
  digest_hex: string
}

export interface DeviceStatus {
  mode: 'serial' | 'simulator'
  role: string
  online: boolean
  port: string | null
  firmware_version: string
  display_profile: string
  display_state: string
  display_verified: boolean
  stopped: boolean
  key_mismatch: boolean
  observed_fingerprint: string | null
  enrolled_fingerprint: string | null
  last_ack_frame: string | null
  boot_id: string | null
  state: string
  last_error: string | null
  pending: PendingOled | null
  observed_events: { ts: number; direction: string; frame: string }[]
  physical_inputs: { ts: number; button: string; note: string }[]
}

export interface PolicyState {
  owner_id: string
  balance_paise: number
  starting_balance_paise: number
  daily_limit_paise: number
  max_tx_paise: number
  allowed_purposes: string[]
  allowed_sellers: string[]
  policy_version: number
  auth_generation: number
  spent_today_ist_paise: number
  stopped: boolean
  stop_event_id: string | null
  stop_source: string | null
  stop_reason: string | null
  stopped_at: number | null
  recovery_pending: boolean
}

export interface ScenarioItem {
  id: string
  title: string
  description: string
}

export type RuntimeProfile = 'software' | 'hybrid' | 'hardware'

export interface RuntimeStatus {
  profile: RuntimeProfile
  signer_mode: 'serial' | 'simulator'
  serial_port: string | null
  serial_baud: number
  monitor_mode: 'software' | 'serial'
  monitor_port: string | null
  monitor_baud: number
  monitor_connected: boolean
  signer_online: boolean
  no_silent_fallback: boolean
  demo_mode: boolean
  simulator_key_enrolled: boolean
  simulator_fingerprint: string | null
  hardware_key_enrolled: boolean
  hardware_fingerprint: string | null
  active_role: string | null
  active_enrolled_fingerprint: string | null
}

export interface SerialPortInfo {
  device: string
  description: string
  manufacturer: string | null
  product: string | null
  vid: string | null
  pid: string | null
  hwid: string | null
  in_use_by: 'signer' | 'monitor' | null
}

export interface RuntimeModePayload {
  profile?: RuntimeProfile
  signer_mode?: 'simulator' | 'serial'
  serial_port?: string
  serial_baud?: number
  monitor_mode?: 'software' | 'serial'
  monitor_port?: string
  monitor_baud?: number
}

export interface DashboardSnapshot {
  server_time: number
  environment: string
  demo_mode: boolean
  signer_mode: 'serial' | 'simulator'
  runtime?: RuntimeStatus
  ollama_configured: boolean
  policy: PolicyState
  device: DeviceStatus
  permissions: Permission[]
  transactions: TransactionRecord[]
  offers: Offer[]
  events: SecurityEvent[]
  last_event_seq: number
  scenarios: ScenarioItem[]
  invariant: {
    starting_balance_paise: number
    ending_balance_paise: number
    ledger_debit_sum_paise: number
    ledger_debit_count: number
    permission_spent_sum_paise: number
    permission_used_count_sum: number
    balance_invariant_ok: boolean
    permission_sync_ok: boolean
  }
  timelock?: TimeLockStatus
  risk_rules?: RiskRules
  cooling_periods?: CoolingPeriod[]
  recovery?: RecoveryStatus
  oled_status?: OledDisplayState | null
  merchants: Merchant[]
}

export interface VerifyReport {
  valid: boolean
  record_kind: string
  tx_id: string | null
  status: string
  reason_code: string | null
  debited_paise: number
  first_failure: {
    check: string
    status: string
    detail: string
    expected: unknown
    actual: unknown
  } | null
  failure_count: number
  signed_facts: string[]
  server_accounted_facts: string[]
  unverifiable_or_disclosed: string[]
  checks: {
    check: string
    status: string
    detail: string
    expected: unknown
    actual: unknown
    category: string
  }[]
}

export interface MonitorAlert {
  tx_id: string
  agent_id: string
  agent_mode: string | null
  seller_id: string
  amount_paise: number
  amount_inr: string
  status: string
  category: 'APPROVED' | 'SUSPICIOUS' | 'REJECTED' | 'ACTIVE'
  reason_code: string
  explanation: string
  timestamp: number
}

export interface MonitorButtonAction {
  button: 'STOP' | 'RESUME' | 'NEXT' | 'PREV'
  source: string
  result: string
  detail: string
  seq: number | null
  ts: number
}

export interface MonitorStatus {
  connected: boolean
  oled_status?: 'CONNECTED' | 'DISCONNECTED' | 'SOFTWARE_MIRROR'
  port: string | null
  firmware_version: string | null
  boot_id: string | null
  last_seen_ts: number | null
  last_error: string | null
  system_state: 'MONITORING' | 'ALERT' | 'STOPPED'
  stopped: boolean
  recovery_pending: boolean
  active_requests: number
  suspicious_count: number
  approved_count: number
  rejected_count: number
  alert_index: number
  alert_total: number
  selected_alert: MonitorAlert | null
  alerts: MonitorAlert[]
  latest_button_action: MonitorButtonAction | null
  stats: {
    commands_accepted: number
    commands_deduped: number
    commands_rejected: number
  }
  oled_mode?: string | null
  oled_line1?: string | null
  oled_line2?: string | null
  timelock_remaining_s?: number
  cooling_remaining_s?: number
  recovery_incomplete_count?: number
  security_notice: string
}

export interface MonitorDemoResult {
  batch_id: string
  stopped_during_run: boolean
  total_requests: number
  approved_count: number
  suspicious_count: number
  rejected_count: number
  results: MonitorAlert[]
  monitor: MonitorStatus
}

export interface SecurityTestMeta {
  id: string
  number: string
  name: string
  attack_scenario: string
  expected_result: string
  execution_mode: string
}

export interface SecurityTestRun {
  run_id?: string
  test_id: string
  number: string
  name: string
  attack_scenario: string
  expected_result: string
  actual_result: string
  status: 'PASS' | 'FAIL' | 'HARDWARE_UNAVAILABLE' | 'NOT_RUN'
  execution_mode: string
  physical_hardware_verified: boolean
  failure_explanation: string | null
  blocked_attempts?: number
  evidence: Record<string, unknown>
  duration_ms?: number
  executed_at?: number
  executed_at_ist: string | null
  isolated_sandbox?: boolean
}

export interface SecurityLabStatus {
  catalog: SecurityTestMeta[]
  latest_by_test: Record<string, SecurityTestRun>
  last_batch: SecurityTestRun[] | null
  summary: {
    total_tests: number
    executed_tests: number
    passed: number
    failed: number
    hardware_unavailable: number
    blocked_attack_attempts: number
    latest_activity_ts: number | null
    latest_activity_ist: string | null
    latest_activity_name: string | null
    latest_activity_status: string | null
  }
  hardware_status: {
    signer_mode: 'serial' | 'simulator'
    signer_online: boolean
    display_state: string
    display_verified: boolean
    physical_usb_attached: boolean
  }
  history: SecurityTestRun[]
  disclaimer: string
}

export interface MultiAgentInputRow {
  agent_name: string
  seller_id: 'redbus_demo' | 'other_demo'
  amount_paise: number
  purpose: 'BUS' | 'HOTEL' | 'FLIGHT'
  permission_id?: string | null
  agent_mode?: 'SCRIPTED' | 'COMPROMISED_SIM' | 'OPERATOR'
}

export interface MultiAgentAttackEntry extends MonitorAlert {
  agent_name: string
  purpose: string
  permission_id: string | null
  quote_id: string
  submitted_at: number
  submitted_at_ist: string
  simulated: boolean
  debited_paise: number
  event_seq: number | null
}

export interface MultiAgentAttackResult {
  batch_id: string
  simulated: boolean
  isolated_sandbox: boolean
  stopped_during_run: boolean
  total_requests: number
  approved_count: number
  suspicious_count: number
  rejected_count: number
  results: MultiAgentAttackEntry[]
  monitor: MonitorStatus
}

export interface SecurityDemoStartResult {
  demo_id: string
  simulated: boolean
  stopped_before_start: boolean
  batch: Omit<MultiAgentAttackResult, 'monitor'>
  replay_attempt: (MonitorAlert & { agent_name: string; original_tx_id: string; simulated: boolean }) | null
  monitor: MonitorStatus
  steps: { step: number; label: string; done: boolean }[]
}

export interface SecurityDemoVerifyStopResult {
  ok: boolean
  stopped: boolean
  detail?: string
  post_stop_tx?: MonitorAlert
  unauthorised_resume?: { ok: boolean; result: string; detail?: string }
  monitor?: MonitorStatus
}

export interface SecurityLabReport {
  generated_at: number
  generated_at_ist: string
  summary: SecurityLabStatus['summary']
  hardware_status: SecurityLabStatus['hardware_status']
  monitor_connected: boolean
  backend_stopped: boolean
  tests: SecurityTestRun[]
  markdown: string
}

export interface AgentOfferAlternative extends Offer {
  delta_paise: number
}

export interface AgentOfferReview {
  status: 'MATCH_FOUND' | 'LIMIT_TOO_LOW' | 'NO_MATCHING_OFFERS'
  requires_owner_approval: boolean
  limit_paise: number
  inclusive_limit: boolean
  preferred_seller: string
  purpose: string
  origin: string
  destination: string
  matching_within_limit: Offer[]
  lowest_above_limit: AgentOfferAlternative | null
  alternatives_above_limit: AgentOfferAlternative[]
  proposed_cap_paise: number | null
  exceeds_max_tx_policy: boolean
  exceeds_daily_remaining: boolean
  excluded_unapproved_count: number
  excluded_unapproved_cheapest_paise: number | null
  excluded_wrong_scope_count: number
  agent_message: string
  task_id: string
  permission_id: string | null
  batch_issued_at: number | null
  max_tx_paise: number
  daily_limit_paise: number
  daily_remaining_paise: number
  offers: Offer[]
}

export interface CapIncreaseChallenge {
  challenge_id: string
  status: string
  payload_ascii: string
  target_id: string
  previous_limit_paise: number
  proposed_cap_paise: number
  inclusive_limit: boolean
}

export interface OledDisplayState {
  mode: 'TIME_LOCK' | 'COOLING' | 'RECOVERY_CHECKING' | 'RECOVERY_DONE' | 'BLOCKED_EXPIRED' | string
  line1: string
  line2: string
  remaining_seconds?: number
}

export interface TimeLockStatus {
  server_time: number
  strict_max_seconds: number
  active_count: number
  primary_active: Permission | null
  active_permissions: Permission[]
  recent_expired: Permission[]
  ai_can_modify_timer: boolean
}

export interface RiskRules {
  enabled: boolean
  cooling_duration_seconds: number
  high_amount_threshold_paise: number
  trigger_on_new_seller: boolean
  trigger_on_daily_ratio_pct: number
  high_risk_sellers: string[]
  high_risk_purposes: string[]
  trigger_on_untrusted_note: boolean
  updated_at: number
}

export interface CoolingPeriod {
  cooling_id: string
  tx_id: string
  agent_id: string
  permission_id: string | null
  permission_status: string | null
  permission_expires_at: number | null
  permission_expired: boolean
  quote_id: string
  seller_id: string
  amount_paise: number
  mode: 'LIMIT' | 'EXACT'
  reason_code: string
  risk_reason: string
  risk_score: number
  triggered_rules: string[]
  status: 'ACTIVE' | 'COMPLETED' | 'CANCELLED' | 'CONSUMED' | 'BLOCKED_EXPIRED'
  duration_seconds: number
  started_at: number
  ends_at: number
  remaining_seconds: number
  completed_at: number | null
  cancelled_at: number | null
  cancel_reason: string | null
  approved_at: number | null
  approved_permission_id: string | null
  requires_new_permission: boolean
}

export interface RecoveryEvent {
  recovery_event_id: string
  owner_id: string
  trigger_source: 'STARTUP' | 'MANUAL' | 'SIMULATED_RESTART'
  inspected_count: number
  restored_success_count: number
  pending_reconciliation_count: number
  uncertain_count: number
  summary: string
  created_at: number
}

export interface RecoveryAuditLog {
  log_id: string
  recovery_event_id: string
  tx_id: string
  owner_id: string
  amount_paise: number | null
  seller_id: string | null
  previous_status: string
  ledger_status: 'DEBIT_CONFIRMED' | 'NO_DEBIT' | 'UNCERTAIN'
  recovered_status: string
  ledger_ref: string | null
  recovery_reason: string
  created_at: number
}

export interface IncompleteTx {
  tx_id: string
  requested_amount_paise: number | null
  requested_seller_id: string | null
  status: string
  ledger_check_status: string | null
  recovery_status: string | null
  recovered_at: number | null
  issued_at: number
  explanation: string
}

export interface RecoveryStatus {
  server_time: number
  incomplete_count: number
  incomplete_transactions: IncompleteTx[]
  events: RecoveryEvent[]
  audit_logs: RecoveryAuditLog[]
  latest_log: RecoveryAuditLog | null
}
