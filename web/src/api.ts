import type {
  AgentOfferReview,
  CapIncreaseChallenge,
  CoolingPeriod,
  DashboardSnapshot,
  MonitorDemoResult,
  MonitorStatus,
  MultiAgentAttackResult,
  MultiAgentInputRow,
  Permission,
  RecoveryStatus,
  RiskRules,
  RuntimeModePayload,
  RuntimeStatus,
  SecurityDemoStartResult,
  SecurityDemoVerifyStopResult,
  SecurityLabReport,
  SecurityLabStatus,
  SecurityTestRun,
  SerialPortInfo,
  TaskDraft,
  TimeLockStatus,
  TransactionRecord,
  VerifyReport,
} from './types'

let csrfToken = ''

export function setCsrfToken(tok: string): void {
  csrfToken = tok
}

export class ApiError extends Error {
  status: number
  reasonCode: string
  constructor(status: number, reasonCode: string, message: string) {
    super(message)
    this.status = status
    this.reasonCode = reasonCode
  }
}

async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const method = (init.method || 'GET').toUpperCase()
  const headers = new Headers(init.headers)
  if (!headers.has('Content-Type') && init.body) {
    headers.set('Content-Type', 'application/json')
  }
  if (csrfToken && ['POST', 'PATCH', 'PUT', 'DELETE'].includes(method)) {
    headers.set('X-CSRF-Token', csrfToken)
  }
  const resp = await fetch(path, { ...init, headers, credentials: 'same-origin' })
  const data = await resp.json().catch(() => ({}))
  if (!resp.ok) {
    throw new ApiError(
      resp.status,
      typeof data.reason_code === 'string' ? data.reason_code : 'ERROR',
      typeof data.detail === 'string' ? data.detail : `Request failed (${resp.status})`,
    )
  }
  return data as T
}

export const api = {
  demoBootstrap: () =>
    apiFetch<{ role: string; csrf_token: string; signer_mode: 'serial' | 'simulator' }>('/api/auth/demo-bootstrap', {
      method: 'POST',
      headers: { 'X-PayGuard-Bootstrap': '1' },
    }),

  login: (token: string) =>
    apiFetch<{ role: string; csrf_token: string }>('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ token }),
    }),

  authStatus: () =>
    apiFetch<{ authenticated: boolean; role: string | null; caller_id: string | null; csrf_token: string | null; demo_bootstrap_available: boolean }>('/api/auth/status'),

  me: () => apiFetch<{ role: string; caller_id: string; csrf_token: string | null }>('/api/auth/me'),

  snapshot: () => apiFetch<DashboardSnapshot>('/api/dashboard/snapshot'),

  createTask: (prompt: string, overrides?: Partial<TaskDraft>) =>
    apiFetch<TaskDraft>('/api/tasks', {
      method: 'POST',
      body: JSON.stringify({ prompt, ...overrides }),
    }),

  createPermission: (body: {
    task_id?: string | null
    seller_id: string
    purpose: string
    origin: string
    destination: string
    travel_date: string
    passengers: number
    amount_paise: number
    inclusive_limit: boolean
    uses: number
    ttl_seconds?: number
    review_seconds?: number
  }) =>
    apiFetch<{ challenge_id: string; status: string; payload_ascii: string; target_id: string }>('/api/permissions', {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  revokePermission: (id: string) =>
    apiFetch<Permission>(`/api/permissions/${encodeURIComponent(id)}/revoke`, { method: 'POST' }),

  revokeTx: (id: string) =>
    apiFetch<TransactionRecord>(`/api/transactions/${encodeURIComponent(id)}/revoke`, { method: 'POST' }),

  refreshOffers: (origin = 'CHE', destination = 'BLR', travel_date?: string, passengers = 1) =>
    apiFetch<{ offers: DashboardSnapshot['offers']; server_time: number }>('/api/tickets/search', {
      method: 'POST',
      body: JSON.stringify({ origin, destination, travel_date, passengers, refresh: true }),
    }),

  submitTransaction: (body: {
    quote_id: string
    task_id?: string | null
    permission_id?: string | null
    mode: 'LIMIT' | 'EXACT'
    agent_mode: string
    client_request_id?: string
    idempotency_key?: string
  }) => {
    const idem = body.idempotency_key || `ui_${Date.now()}_${Math.random().toString(16).slice(2, 10)}`
    const { idempotency_key: _ignored, ...rest } = body
    return apiFetch<TransactionRecord>('/api/transactions', {
      method: 'POST',
      headers: { 'Idempotency-Key': idem },
      body: JSON.stringify(rest),
    })
  },

  simulateTx: (txId: string, scenario: 'replay' | 'wrong_seller' | 'split_fragment') =>
    apiFetch<TransactionRecord>(`/api/transactions/${encodeURIComponent(txId)}/simulate`, {
      method: 'POST',
      body: JSON.stringify({ scenario }),
    }),

  stop: (reason = 'Emergency Stop activated from dashboard.') =>
    apiFetch<{ stopped: boolean; stop_event_id: string; auth_generation: number }>('/api/stop', {
      method: 'POST',
      body: JSON.stringify({ reason }),
    }),

  resume: () =>
    apiFetch<{ status: string; auth_generation?: number; nonce?: string }>('/api/resume', { method: 'POST' }),

  updatePolicy: (body: { daily_limit_paise?: number; max_tx_paise?: number; allowed_sellers?: string[]; allowed_purposes?: string[] }) =>
    apiFetch<DashboardSnapshot['policy']>('/api/policy', {
      method: 'PATCH',
      body: JSON.stringify(body),
    }),

  pairDevice: (expected_fingerprint: string, label = 'ESP32 A · PayGuard Key') =>
    apiFetch<{ key_fingerprint: string; role: string }>('/api/device/pair', {
      method: 'POST',
      body: JSON.stringify({ expected_fingerprint, label }),
    }),

  simAction: (action: 'details' | 'approve' | 'reject' | 'stop' | 'recover_hold' | 'swap_b' | 'unswap_b' | 'disconnect' | 'reconnect' | 'display_fault' | 'display_ok') =>
    apiFetch<{ ok: boolean; detail?: string; device: DashboardSnapshot['device'] }>('/api/simulator/action', {
      method: 'POST',
      body: JSON.stringify({ action }),
    }),

  runScenario: (scenario_id: string, amount_paise_override?: number) =>
    apiFetch<Record<string, unknown>>('/api/scenarios/run', {
      method: 'POST',
      body: JSON.stringify({ scenario_id, amount_paise_override }),
    }),

  searchHistory: (q: string) =>
    apiFetch<{ transactions: TransactionRecord[]; invariant: DashboardSnapshot['invariant'] }>(
      `/api/transactions${q ? `?q=${encodeURIComponent(q)}` : ''}`,
    ),

  exportEvidence: (txId: string) =>
    apiFetch<Record<string, unknown>>(`/api/transactions/${encodeURIComponent(txId)}/evidence`),

  trustBundle: () => apiFetch<Record<string, unknown>>('/api/trust-bundle'),

  verifyEvidence: (evidence: Record<string, unknown>, alter_amount_plus_one_rupee = false) =>
    apiFetch<VerifyReport>('/api/verify', {
      method: 'POST',
      body: JSON.stringify({ evidence, alter_amount_plus_one_rupee }),
    }),

  monitorStatus: () => apiFetch<MonitorStatus>('/api/monitor/status'),

  monitorButton: (button: 'STOP' | 'RESUME' | 'NEXT' | 'PREV') =>
    apiFetch<{ ok: boolean; result: string; detail?: string; state?: MonitorStatus }>('/api/monitor/button', {
      method: 'POST',
      body: JSON.stringify({ button }),
    }),

  monitorDemo: (include_suspicious = true, seed_permission_if_missing = true) =>
    apiFetch<MonitorDemoResult>('/api/monitor/demo', {
      method: 'POST',
      body: JSON.stringify({ include_suspicious, seed_permission_if_missing }),
    }),

  hardwarePorts: () =>
    apiFetch<{ ports: SerialPortInfo[]; runtime: RuntimeStatus }>('/api/hardware/ports'),

  runtimeMode: () => apiFetch<RuntimeStatus>('/api/runtime/mode'),

  setRuntimeMode: (payload: RuntimeModePayload) =>
    apiFetch<{ runtime: RuntimeStatus; device: DashboardSnapshot['device']; monitor: MonitorStatus }>('/api/runtime/mode', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  securityLabStatus: () => apiFetch<SecurityLabStatus>('/api/security-lab/status'),

  runSecurityLabTest: (test_id: string) =>
    apiFetch<{ result?: SecurityTestRun; lab?: SecurityLabStatus } & Partial<SecurityLabStatus>>('/api/security-lab/run', {
      method: 'POST',
      body: JSON.stringify({ test_id }),
    }),

  runMultiAgentAttack: (requests: MultiAgentInputRow[], isolated_sandbox = false) =>
    apiFetch<MultiAgentAttackResult>('/api/security-lab/multi-agent', {
      method: 'POST',
      body: JSON.stringify({ requests, isolated_sandbox }),
    }),

  startSecurityDemo: () =>
    apiFetch<SecurityDemoStartResult>('/api/security-lab/demo/start', {
      method: 'POST',
    }),

  verifySecurityDemoStop: () =>
    apiFetch<SecurityDemoVerifyStopResult>('/api/security-lab/demo/verify-stop', {
      method: 'POST',
    }),

  securityLabReport: () => apiFetch<SecurityLabReport>('/api/security-lab/report'),

  reviewAgentOffers: (body: {
    task_id: string
    permission_id?: string | null
    limit_paise?: number
    inclusive_limit?: boolean
    refresh?: boolean
    high_demand_demo?: boolean
    min_issued_at?: number | null
  }) =>
    apiFetch<AgentOfferReview>('/api/agent/review', {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  requestCapIncrease: (body: {
    task_id: string
    proposed_cap_paise: number
    inclusive_limit?: boolean
    previous_permission_id?: string | null
    raise_policy_cap?: boolean
  }) =>
    apiFetch<CapIncreaseChallenge>('/api/agent/request-cap-increase', {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  timelockStatus: () => apiFetch<TimeLockStatus>('/api/timelock/status'),

  riskRules: () => apiFetch<RiskRules>('/api/risk-rules'),

  updateRiskRules: (body: Partial<Omit<RiskRules, 'updated_at'>>) =>
    apiFetch<RiskRules>('/api/risk-rules', {
      method: 'PATCH',
      body: JSON.stringify(body),
    }),

  coolingList: () =>
    apiFetch<{ server_time: number; cooling_periods: CoolingPeriod[]; risk_rules: RiskRules }>('/api/cooling'),

  cancelCooling: (coolingId: string, reason?: string) =>
    apiFetch<CoolingPeriod>(`/api/cooling/${encodeURIComponent(coolingId)}/cancel`, {
      method: 'POST',
      body: JSON.stringify(reason ? { reason } : {}),
    }),

  approveCooling: (coolingId: string, permissionId?: string | null) =>
    apiFetch<{ cooling: CoolingPeriod; transaction: TransactionRecord }>(
      `/api/cooling/${encodeURIComponent(coolingId)}/approve`,
      {
        method: 'POST',
        body: JSON.stringify(permissionId ? { permission_id: permissionId } : {}),
      },
    ),

  simulateHighRiskCooling: (amount_paise = 150000, seller_id = 'redbus_demo') =>
    apiFetch<{ permission: Permission; quote_id: string; transaction: TransactionRecord }>(
      '/api/cooling/simulate-high-risk',
      {
        method: 'POST',
        body: JSON.stringify({ amount_paise, seller_id }),
      },
    ),

  recoveryStatus: () => apiFetch<RecoveryStatus>('/api/recovery/status'),

  runRecovery: () =>
    apiFetch<{
      recovery_event_id: string | null
      trigger_source: string
      inspected_count: number
      restored_success_count: number
      pending_reconciliation_count: number
      uncertain_count: number
      summary: string
    }>('/api/recovery/run', { method: 'POST' }),

  resolveReconciliation: (txId: string, note?: string) =>
    apiFetch<TransactionRecord>(`/api/recovery/${encodeURIComponent(txId)}/resolve`, {
      method: 'POST',
      body: JSON.stringify(note ? { note } : {}),
    }),

  simulateCrash: (stage: 'before_debit' | 'after_debit' | 'uncertain', auto_recover = false, amount_paise = 45000) =>
    apiFetch<{
      simulated_stage: string
      tx_id: string
      crash_error: string
      auto_recovered: boolean
      status: RecoveryStatus
    }>('/api/recovery/simulate-crash', {
      method: 'POST',
      body: JSON.stringify({ stage, auto_recover, amount_paise }),
    }),
}
