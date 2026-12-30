import { useEffect, useState } from 'react'
import {
  AlertTriangle,
  Check,
  Clock,
  RefreshCw,
  RotateCcw,
  ShieldAlert,
  ShieldCheck,
  SlidersHorizontal,
  Timer,
  X,
} from 'lucide-react'
import { api } from '../api'
import { formatInr, formatIst, shortHex } from '../format'
import { humanSeller } from '../humanize'
import type {
  CoolingPeriod,
  DashboardSnapshot,
  Permission,
  RecoveryAuditLog,
  RiskRules,
} from '../types'
import { PanelCard } from './MagicPrimitives'
import { SwissHeadline } from './SwissChrome'

interface AdvancedSecurityProps {
  snapshot: DashboardSnapshot
  serverNowSec: number
  isOwner: boolean
  onRefresh: () => Promise<unknown>
}

function fmtMMSS(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds))
  const m = Math.floor(s / 60)
  const rem = s % 60
  return `${String(m).padStart(2, '0')}:${String(rem).padStart(2, '0')}`
}

function statusBadgeTone(status: string): 'ok' | 'warn' | 'bad' | 'accent' {
  if (status === 'ACTIVE' || status === 'PAID' || status === 'SUCCESS_RESTORED' || status === 'DEBIT_CONFIRMED' || status === 'CONSUMED') {
    return 'ok'
  }
  if (status === 'COOLING' || status === 'COMPLETED' || status === 'PENDING_RECONCILIATION' || status === 'NO_DEBIT') {
    return 'warn'
  }
  if (status === 'EXPIRED' || status === 'BLOCKED_EXPIRED' || status === 'CANCELLED' || status === 'REVOKED' || status === 'UNCERTAIN' || status === 'UNCERTAIN_DO_NOT_RETRY' || status === 'UNRESOLVED') {
    return 'bad'
  }
  return 'accent'
}

export function AdvancedSecurityHub({
  snapshot,
  serverNowSec,
  isOwner,
  onRefresh,
}: AdvancedSecurityProps) {
  return (
    <div className="section-stack" style={{ gap: 28 }}>
      <div className="page-header">
        <SwissHeadline
          text="Advanced Security Controls"
          lines={['Advanced Security', 'Controls']}
          className="page-title"
        />
        <p className="page-sub">
          Backend-enforced 5-minute time lock, independent 15-minute high-risk cooling period, and crash-safe payment recovery.
        </p>
      </div>

      <TimeLockSection
        snapshot={snapshot}
        serverNowSec={serverNowSec}
        isOwner={isOwner}
        onRefresh={onRefresh}
      />

      <CoolingPeriodSection
        snapshot={snapshot}
        serverNowSec={serverNowSec}
        isOwner={isOwner}
        onRefresh={onRefresh}
      />

      <RecoveryModeSection
        snapshot={snapshot}
        isOwner={isOwner}
        onRefresh={onRefresh}
      />
    </div>
  )
}

/* ============================================================================
 * 1. DIGITAL PAYMENT TIME LOCK (5 MINUTES)
 * ============================================================================ */

function TimeLockSection({
  snapshot,
  serverNowSec,
  isOwner,
  onRefresh,
}: AdvancedSecurityProps) {
  const [busyId, setBusyId] = useState<string | null>(null)
  const [err, setErr] = useState('')
  const [msg, setMsg] = useState('')

  const activePerms: Permission[] = snapshot.permissions.filter((p) => p.status === 'ACTIVE')
  const expiredPerms: Permission[] = snapshot.permissions.filter((p) => p.status === 'EXPIRED').slice(0, 6)
  const strictMax = snapshot.timelock?.strict_max_seconds ?? 300

  async function revoke(pid: string) {
    setBusyId(pid)
    setErr('')
    setMsg('')
    try {
      await api.revokePermission(pid)
      setMsg(`Revoked permission ${pid}.`)
      await onRefresh()
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Could not revoke permission.')
    } finally {
      setBusyId(null)
    }
  }

  return (
    <PanelCard
      marks
      tone={activePerms.length > 0 ? 'ok' : expiredPerms.length > 0 ? 'warn' : 'neutral'}
      className="panel-pad"
      data-testid="timelock-section"
    >
      <div className="section-stack" style={{ gap: 16 }}>
        <div className="row-between" style={{ alignItems: 'flex-start', flexWrap: 'wrap', gap: 12 }}>
          <div>
            <div style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
              <Timer size={18} strokeWidth={2} aria-hidden="true" />
              <h2 className="panel-title">Digital Payment Time Lock (5 Minutes)</h2>
            </div>
            <p className="panel-copy">
              Every signed permission starts a strict {Math.round(strictMax / 60)}-minute backend countdown.
              Refreshing or restarting the Raspberry Pi never resets the timer, and AI agents cannot extend it.
            </p>
          </div>
          <span className={`badge ${activePerms.length > 0 ? 'ok' : 'warn'}`}>
            {activePerms.length > 0 ? `${activePerms.length} Active` : 'No active lock'}
          </span>
        </div>

        {err && <div className="banner bad">{err}</div>}
        {msg && <div className="banner ok">{msg}</div>}

        {activePerms.length === 0 ? (
          <div className="panel-muted" style={{ padding: '14px 16px', fontSize: 13.5, color: 'var(--ink-secondary)' }}>
            No active signed permissions right now. Create and sign a permission from <strong>Home</strong> to start a persistent 5-minute countdown.
          </div>
        ) : (
          <div className="section-stack" style={{ gap: 12 }}>
            {activePerms.map((p) => {
              const total = Math.max(1, p.time_lock_seconds ?? Math.max(1, p.expires_at - p.issued_at))
              const rem = Math.max(0, p.expires_at - serverNowSec)
              const pct = Math.max(0, Math.min(1, rem / total))
              const expired = rem <= 0
              return (
                <div
                  key={p.permission_id}
                  className="panel-muted"
                  style={{ padding: 16, display: 'flex', flexDirection: 'column', gap: 12 }}
                >
                  <div className="row-between" style={{ flexWrap: 'wrap', gap: 10 }}>
                    <div>
                      <span className={`badge ${expired ? 'bad' : 'ok'}`} style={{ marginBottom: 6 }}>
                        {expired ? 'EXPIRED' : 'TIME LOCK ACTIVE'}
                      </span>
                      <div style={{ fontWeight: 700, fontSize: 15 }}>
                        {humanSeller(p.seller_id)} · {p.inclusive_limit ? 'Up to' : 'Under'}{' '}
                        {formatInr(p.signed_amount_paise)}
                      </div>
                      <div className="mono" style={{ fontSize: 12, color: 'var(--ink-muted)' }}>
                        ID: {p.permission_id} · Mode: {p.mode} · Uses left: {p.remaining_uses}/{p.signed_uses}
                      </div>
                    </div>
                    <div style={{ textAlign: 'right' }}>
                      <div className="field-label mono">REMAINING</div>
                      <div
                        className="num mono"
                        data-testid={`timelock-remaining-${p.permission_id}`}
                        style={{
                          fontSize: 28,
                          fontWeight: 700,
                          letterSpacing: '-0.03em',
                          color: expired ? 'var(--danger-text)' : rem <= 60 ? 'var(--warn-text)' : 'var(--verified-text)',
                        }}
                      >
                        {expired ? '00:00' : fmtMMSS(rem)}
                      </div>
                    </div>
                  </div>

                  <div className="balance-meter" aria-label="Time lock progress">
                    <div
                      className="balance-meter-fill"
                      style={{
                        transform: `scaleX(${pct})`,
                        background: expired
                          ? 'var(--danger)'
                          : rem <= 60
                          ? 'var(--warn)'
                          : 'var(--verified)',
                      }}
                    />
                  </div>

                  <div className="row-between" style={{ fontSize: 12.5, color: 'var(--ink-secondary)', flexWrap: 'wrap', gap: 8 }}>
                    <span>Created: <span className="mono">{formatIst(p.signed_at ?? p.issued_at)}</span></span>
                    <span>Expires: <span className="mono">{formatIst(p.expires_at)}</span></span>
                    {isOwner && !expired && (
                      <button
                        type="button"
                        className="btn btn-ghost btn-sm"
                        disabled={busyId === p.permission_id}
                        onClick={() => revoke(p.permission_id)}
                      >
                        Revoke now
                      </button>
                    )}
                  </div>
                </div>
              )
            })}
          </div>
        )}

        {expiredPerms.length > 0 && (
          <details className="disclosure">
            <summary>Recently expired permissions ({expiredPerms.length})</summary>
            <div className="compare-list" style={{ marginTop: 10 }}>
              {expiredPerms.map((p) => (
                <div
                  key={p.permission_id}
                  className="compare-row"
                  style={{ gridTemplateColumns: '1fr auto auto', padding: '9px 12px', fontSize: 12.5 }}
                >
                  <div>
                    <span className="mono" style={{ fontWeight: 600 }}>{p.permission_id}</span>
                    <div style={{ color: 'var(--ink-muted)' }}>
                      {humanSeller(p.seller_id)} · {formatInr(p.signed_amount_paise)}
                    </div>
                  </div>
                  <span className="mono" style={{ color: 'var(--ink-muted)' }}>
                    Expired {formatIst(p.expired_at ?? p.expires_at)}
                  </span>
                  <span className="badge bad">EXPIRED</span>
                </div>
              ))}
            </div>
          </details>
        )}

        <div className="mono" style={{ fontSize: 11.5, color: 'var(--ink-muted)' }}>
          OLED state: <strong style={{ color: 'var(--ink)' }}>TIME LOCK ACTIVE / Remaining: MM:SS</strong> · Authority: SQLite backend UTC clock (AI agent modification blocked).
        </div>
      </div>
    </PanelCard>
  )
}

/* ============================================================================
 * 2. PAYMENT COOLING PERIOD (15 MINUTES)
 * ============================================================================ */

function CoolingPeriodSection({
  snapshot,
  serverNowSec,
  isOwner,
  onRefresh,
}: AdvancedSecurityProps) {
  const [busy, setBusy] = useState<string | null>(null)
  const [err, setErr] = useState('')
  const [msg, setMsg] = useState('')
  const [selectedNewPerm, setSelectedNewPerm] = useState<Record<string, string>>({})

  const rules: RiskRules = snapshot.risk_rules ?? {
    enabled: true,
    cooling_duration_seconds: 900,
    high_amount_threshold_paise: 120000,
    trigger_on_new_seller: false,
    trigger_on_daily_ratio_pct: 0,
    high_risk_sellers: [],
    high_risk_purposes: [],
    trigger_on_untrusted_note: false,
    updated_at: serverNowSec,
  }

  const [ruleEnabled, setRuleEnabled] = useState(rules.enabled)
  const [ruleThresholdRupees, setRuleThresholdRupees] = useState(String(rules.high_amount_threshold_paise / 100))
  const [ruleDurationMin, setRuleDurationMin] = useState(String(Math.round(rules.cooling_duration_seconds / 60)))
  const [ruleNewSeller, setRuleNewSeller] = useState(rules.trigger_on_new_seller)
  const [ruleDailyRatio, setRuleDailyRatio] = useState(String(rules.trigger_on_daily_ratio_pct))
  const [ruleUntrustedNote, setRuleUntrustedNote] = useState(rules.trigger_on_untrusted_note)

  useEffect(() => {
    setRuleEnabled(rules.enabled)
    setRuleThresholdRupees(String(rules.high_amount_threshold_paise / 100))
    setRuleDurationMin(String(Math.round(rules.cooling_duration_seconds / 60)))
    setRuleNewSeller(rules.trigger_on_new_seller)
    setRuleDailyRatio(String(rules.trigger_on_daily_ratio_pct))
    setRuleUntrustedNote(rules.trigger_on_untrusted_note)
  }, [
    rules.enabled,
    rules.high_amount_threshold_paise,
    rules.cooling_duration_seconds,
    rules.trigger_on_new_seller,
    rules.trigger_on_daily_ratio_pct,
    rules.trigger_on_untrusted_note,
  ])

  const coolings: CoolingPeriod[] = snapshot.cooling_periods ?? []
  const activeCount = coolings.filter((c) => c.status === 'ACTIVE').length
  const freshActivePerms = snapshot.permissions.filter((p) => p.status === 'ACTIVE' && p.expires_at > serverNowSec)

  async function saveRules() {
    setBusy('rules')
    setErr('')
    setMsg('')
    try {
      const threshPaise = Math.round(Number(ruleThresholdRupees) * 100)
      const durSec = Math.round(Number(ruleDurationMin) * 60)
      const ratioPct = Math.max(0, Math.min(100, Math.round(Number(ruleDailyRatio) || 0)))
      await api.updateRiskRules({
        enabled: ruleEnabled,
        high_amount_threshold_paise: threshPaise,
        cooling_duration_seconds: durSec,
        trigger_on_new_seller: ruleNewSeller,
        trigger_on_daily_ratio_pct: ratioPct,
        trigger_on_untrusted_note: ruleUntrustedNote,
      })
      setMsg('Risk cooling rules updated. Existing active cooling timers remain immutable.')
      await onRefresh()
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Failed to update risk rules.')
    } finally {
      setBusy(null)
    }
  }

  async function triggerDemo() {
    setBusy('demo')
    setErr('')
    setMsg('')
    try {
      const amt = Math.max(rules.high_amount_threshold_paise, 150000)
      const res = await api.simulateHighRiskCooling(Math.min(amt, 200000))
      if (res.transaction.status === 'COOLING') {
        setMsg(`High-risk payment ${res.transaction.tx_id} activated the cooling period. Execution is blocked.`)
      } else {
        setMsg(`Demo payment status: ${res.transaction.status} (${res.transaction.reason_code}).`)
      }
      await onRefresh()
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Could not trigger high-risk cooling demo.')
    } finally {
      setBusy(null)
    }
  }

  async function handleCancel(cid: string) {
    setBusy(`cancel-${cid}`)
    setErr('')
    setMsg('')
    try {
      await api.cancelCooling(cid)
      setMsg(`Cooling payment ${cid} cancelled immediately. ₹0 spent.`)
      await onRefresh()
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Could not cancel cooling transaction.')
    } finally {
      setBusy(null)
    }
  }

  async function handleApprove(c: CoolingPeriod) {
    setBusy(`approve-${c.cooling_id}`)
    setErr('')
    setMsg('')
    try {
      const chosenPerm = selectedNewPerm[c.cooling_id] || undefined
      const res = await api.approveCooling(c.cooling_id, chosenPerm)
      if (res.transaction.status === 'PAID') {
        setMsg(`Payment approved after cooling & recheck: ${formatInr(res.transaction.debited_paise, true)} paid.`)
      } else {
        setMsg(`Payment remained BLOCKED (${res.transaction.reason_code}): ${res.transaction.explanation}`)
      }
      await onRefresh()
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Approval blocked.')
    } finally {
      setBusy(null)
    }
  }

  return (
    <PanelCard
      marks
      tone={activeCount > 0 ? 'warn' : 'neutral'}
      className="panel-pad"
      data-testid="cooling-section"
    >
      <div className="section-stack" style={{ gap: 16 }}>
        <div className="row-between" style={{ alignItems: 'flex-start', flexWrap: 'wrap', gap: 12 }}>
          <div>
            <div style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
              <Clock size={18} strokeWidth={2} aria-hidden="true" />
              <h2 className="panel-title">Payment Cooling Period (15 Minutes)</h2>
            </div>
            <p className="panel-copy">
              High-risk payments enter a mandatory, independent 15-minute cooling lock. Completing cooling never auto-executes—fresh owner approval and a valid 5-minute permission are required.
            </p>
          </div>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
            <span className={`badge ${activeCount > 0 ? 'warn' : 'ok'}`}>
              {activeCount > 0 ? `${activeCount} Cooling Active` : 'Clear'}
            </span>
            {isOwner && snapshot.demo_mode && snapshot.device.mode === 'simulator' && (
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                disabled={busy !== null}
                onClick={triggerDemo}
              >
                {busy === 'demo' ? 'Triggering…' : 'Simulate High-Risk Payment'}
              </button>
            )}
          </div>
        </div>

        {err && <div className="banner bad">{err}</div>}
        {msg && <div className="banner ok">{msg}</div>}

        {coolings.length === 0 ? (
          <div className="panel-muted" style={{ padding: '14px 16px', fontSize: 13.5, color: 'var(--ink-secondary)' }}>
            No high-risk transactions currently in cooling mode. High-risk threshold: <strong>{formatInr(rules.high_amount_threshold_paise, true)}</strong> · Duration: <strong>{Math.round(rules.cooling_duration_seconds / 60)} min</strong>.
          </div>
        ) : (
          <div className="section-stack" style={{ gap: 12 }}>
            {coolings.slice(0, 8).map((c) => {
              const rem = c.status === 'ACTIVE' ? Math.max(0, c.ends_at - serverNowSec) : 0
              const pct = c.status === 'ACTIVE' ? Math.max(0, Math.min(1, rem / Math.max(1, c.duration_seconds))) : 0
              const coolingDone = c.status === 'COMPLETED' || c.status === 'BLOCKED_EXPIRED'
              const permExpired = c.permission_expired || (c.permission_expires_at ? serverNowSec >= c.permission_expires_at : false)
              return (
                <div
                  key={c.cooling_id}
                  className="panel-muted"
                  style={{ padding: 16, display: 'flex', flexDirection: 'column', gap: 12 }}
                >
                  <div className="row-between" style={{ flexWrap: 'wrap', gap: 10 }}>
                    <div style={{ flex: 1, minWidth: 220 }}>
                      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 6 }}>
                        <span className={`badge ${statusBadgeTone(c.status)}`}>
                          {c.status === 'ACTIVE' ? 'COOLING PERIOD ACTIVE' : c.status}
                        </span>
                        <span className="badge warn">Risk score: {c.risk_score}</span>
                      </div>
                      <div style={{ fontWeight: 700, fontSize: 15.5 }}>
                        {formatInr(c.amount_paise, true)} → {humanSeller(c.seller_id)}{' '}
                        <span className="mono" style={{ fontSize: 12, color: 'var(--ink-muted)' }}>({c.seller_id})</span>
                      </div>
                      <div style={{ fontSize: 13, color: 'var(--ink-secondary)', marginTop: 4 }}>
                        <strong>Reason:</strong> {c.risk_reason}
                      </div>
                      <div className="mono" style={{ fontSize: 11.5, color: 'var(--ink-muted)', marginTop: 4 }}>
                        TX: {c.tx_id} · Rules: {c.triggered_rules.join(', ')}
                      </div>
                    </div>
                    <div style={{ textAlign: 'right' }}>
                      <div className="field-label mono">COOLING TIMER</div>
                      <div
                        className="num mono"
                        data-testid={`cooling-remaining-${c.cooling_id}`}
                        style={{
                          fontSize: 28,
                          fontWeight: 700,
                          color: c.status === 'ACTIVE' ? 'var(--warn-text)' : 'var(--ink-secondary)',
                        }}
                      >
                        {c.status === 'ACTIVE' ? fmtMMSS(rem) : '00:00'}
                      </div>
                    </div>
                  </div>

                  {c.status === 'ACTIVE' && (
                    <div className="balance-meter" aria-label="Cooling period progress">
                      <div
                        className="balance-meter-fill"
                        style={{ transform: `scaleX(${pct})`, background: 'var(--warn)' }}
                      />
                    </div>
                  )}

                  {permExpired && (c.status === 'ACTIVE' || coolingDone) && (
                    <div className="banner bad" style={{ padding: '9px 12px', fontSize: 12.5 }}>
                      <AlertTriangle size={14} aria-hidden="true" />
                      <span>
                        <strong>Original 5-minute permission expired during cooling.</strong> Payment stays blocked even after cooling finishes until you create and sign a new permission.
                      </span>
                    </div>
                  )}

                  {isOwner && (c.status === 'ACTIVE' || coolingDone) && (
                    <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between' }}>
                      <button
                        type="button"
                        className="btn-stop btn-sm"
                        disabled={busy !== null}
                        onClick={() => handleCancel(c.cooling_id)}
                      >
                        <X size={13} aria-hidden="true" />
                        Cancel payment
                      </button>

                      {coolingDone && (
                        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
                          {permExpired && freshActivePerms.length > 0 && (
                            <select
                              className="input-field"
                              style={{ minWidth: 200 }}
                              value={selectedNewPerm[c.cooling_id] || ''}
                              onChange={(e) =>
                                setSelectedNewPerm((prev) => ({ ...prev, [c.cooling_id]: e.target.value }))
                              }
                            >
                              <option value="">Use original permission (will block)</option>
                              {freshActivePerms.map((p) => (
                                <option key={p.permission_id} value={p.permission_id}>
                                  New: {p.permission_id} ({formatInr(p.signed_amount_paise)})
                                </option>
                              ))}
                            </select>
                          )}
                          <button
                            type="button"
                            className="btn btn-primary btn-sm"
                            disabled={busy !== null}
                            onClick={() => handleApprove(c)}
                          >
                            <Check size={13} aria-hidden="true" />
                            Approve &amp; recheck
                          </button>
                        </div>
                      )}

                      {c.status === 'ACTIVE' && (
                        <span className="mono" style={{ fontSize: 11.5, color: 'var(--warn-text)' }}>
                          Execution locked until {formatIst(c.ends_at)} (AI bypass blocked)
                        </span>
                      )}
                    </div>
                  )}
                </div>
              )
            })}
          </div>
        )}

        <details className="disclosure">
          <summary>
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
              <SlidersHorizontal size={13} aria-hidden="true" /> Configure high-risk cooling rules
            </span>
          </summary>
          <div style={{ paddingTop: 12, display: 'flex', flexDirection: 'column', gap: 12 }}>
            <label className="sec-toggle">
              <input
                type="checkbox"
                checked={ruleEnabled}
                disabled={!isOwner}
                onChange={(e) => setRuleEnabled(e.target.checked)}
              />
              <span>Enable 15-minute cooling period for high-risk payments</span>
            </label>
            <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
              <div className="input-group" style={{ maxWidth: 180 }}>
                <label htmlFor="risk-thresh">High amount threshold (₹)</label>
                <input
                  id="risk-thresh"
                  className="input-field num"
                  value={ruleThresholdRupees}
                  disabled={!isOwner}
                  onChange={(e) => setRuleThresholdRupees(e.target.value)}
                />
              </div>
              <div className="input-group" style={{ maxWidth: 160 }}>
                <label htmlFor="risk-dur">Cooling duration (min)</label>
                <input
                  id="risk-dur"
                  className="input-field num"
                  value={ruleDurationMin}
                  disabled={!isOwner}
                  onChange={(e) => setRuleDurationMin(e.target.value)}
                />
              </div>
              <div className="input-group" style={{ maxWidth: 180 }}>
                <label htmlFor="risk-ratio">Daily cap ratio (%)</label>
                <input
                  id="risk-ratio"
                  className="input-field num"
                  value={ruleDailyRatio}
                  disabled={!isOwner}
                  onChange={(e) => setRuleDailyRatio(e.target.value)}
                />
              </div>
            </div>
            <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap' }}>
              <label className="sec-toggle">
                <input
                  type="checkbox"
                  checked={ruleNewSeller}
                  disabled={!isOwner}
                  onChange={(e) => setRuleNewSeller(e.target.checked)}
                />
                <span>Trigger on first-time seller</span>
              </label>
              <label className="sec-toggle">
                <input
                  type="checkbox"
                  checked={ruleUntrustedNote}
                  disabled={!isOwner}
                  onChange={(e) => setRuleUntrustedNote(e.target.checked)}
                />
                <span>Trigger on untrusted seller note</span>
              </label>
            </div>
            {isOwner && (
              <div>
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  disabled={busy !== null}
                  onClick={saveRules}
                >
                  Save risk rules
                </button>
              </div>
            )}
          </div>
        </details>
      </div>
    </PanelCard>
  )
}

/* ============================================================================
 * 3. PAYMENT RECOVERY MODE
 * ============================================================================ */

function RecoveryModeSection({
  snapshot,
  isOwner,
  onRefresh,
}: {
  snapshot: DashboardSnapshot
  isOwner: boolean
  onRefresh: () => Promise<unknown>
}) {
  const [busy, setBusy] = useState<string | null>(null)
  const [err, setErr] = useState('')
  const [msg, setMsg] = useState('')

  const recovery = snapshot.recovery
  const logs: RecoveryAuditLog[] = recovery?.audit_logs ?? []
  const latest = recovery?.latest_log ?? null
  const incomplete = recovery?.incomplete_transactions ?? []

  async function runInspection() {
    setBusy('run')
    setErr('')
    setMsg('')
    try {
      const res = await api.runRecovery()
      setMsg(res.summary)
      await onRefresh()
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Recovery inspection failed.')
    } finally {
      setBusy(null)
    }
  }

  async function simulateCrash(stage: 'before_debit' | 'after_debit' | 'uncertain') {
    setBusy(`crash-${stage}`)
    setErr('')
    setMsg('')
    try {
      const res = await api.simulateCrash(stage, true, 45000)
      setMsg(
        `Simulated ${stage} crash on ${res.tx_id} and ran restart recovery automatically. Zero duplicate debits.`,
      )
      await onRefresh()
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Crash simulation failed.')
    } finally {
      setBusy(null)
    }
  }

  async function resolveTx(txId: string) {
    setBusy(`res-${txId}`)
    setErr('')
    setMsg('')
    try {
      await api.resolveReconciliation(txId)
      setMsg(`Closed ${txId} safely without retrying or debiting.`)
      await onRefresh()
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Could not close reconciliation item.')
    } finally {
      setBusy(null)
    }
  }

  return (
    <PanelCard
      marks
      tone={incomplete.length > 0 ? 'warn' : latest?.recovered_status === 'SUCCESS_RESTORED' ? 'ok' : 'neutral'}
      className="panel-pad"
      data-testid="recovery-section"
    >
      <div className="section-stack" style={{ gap: 16 }}>
        <div className="row-between" style={{ alignItems: 'flex-start', flexWrap: 'wrap', gap: 12 }}>
          <div>
            <div style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
              <RotateCcw size={18} strokeWidth={2} aria-hidden="true" />
              <h2 className="panel-title">Payment Recovery Mode</h2>
            </div>
            <p className="panel-copy">
              Inspects interrupted transactions against the SQLite bank ledger on every restart. Confirmed debits restore as SUCCESS with zero duplicate debit; uncertain outcomes never auto-retry.
            </p>
          </div>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <span className={`badge ${incomplete.length > 0 ? 'warn' : 'ok'}`}>
              {incomplete.length > 0 ? `${incomplete.length} Needs Review` : 'Ledger Consistent'}
            </span>
            {isOwner && (
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                disabled={busy !== null}
                onClick={runInspection}
              >
                <RefreshCw size={13} className={busy === 'run' ? 'spin-icon' : ''} aria-hidden="true" />
                Run recovery check
              </button>
            )}
          </div>
        </div>

        {err && <div className="banner bad">{err}</div>}
        {msg && <div className="banner ok">{msg}</div>}

        {latest && (
          <div
            className="monitor-oled-bezel"
            role="status"
            aria-label="Latest recovery result"
            data-testid="recovery-banner"
          >
            <div className="monitor-oled-box" style={{ gap: 6 }}>
              <div className="mono" style={{ fontWeight: 700, fontSize: 13.5, color: '#f5f5f7' }}>
                PAYGUARD RECOVERY MODE
              </div>
              <div className="mono" style={{ fontSize: 12, color: '#d1d1d6' }}>
                System restart detected.
              </div>
              <div className="mono" style={{ fontSize: 12, color: '#f5f5f7' }}>
                Transaction: {latest.tx_id}
              </div>
              <div className="mono" style={{ fontSize: 12, color: '#d1d1d6' }}>
                Previous Status: {latest.previous_status}
              </div>
              <div className="mono" style={{ fontSize: 12, color: latest.ledger_status === 'DEBIT_CONFIRMED' ? '#86efac' : '#fde68a' }}>
                Ledger Status: {latest.ledger_status.replace(/_/g, ' ')}
              </div>
              <div className="mono" style={{ fontSize: 12.5, fontWeight: 700, color: latest.recovered_status === 'SUCCESS_RESTORED' ? '#4ade80' : '#fbbf24' }}>
                Recovery Result: {latest.recovered_status.replace(/_/g, ' ')}
              </div>
            </div>
          </div>
        )}

        {incomplete.length > 0 && (
          <div className="section-stack" style={{ gap: 8 }}>
            <div className="field-label mono">AWAITING SAFE RECONCILIATION</div>
            {incomplete.map((tx) => (
              <div
                key={tx.tx_id}
                className="panel-muted"
                style={{ padding: 14, display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}
              >
                <div>
                  <div className="mono" style={{ fontWeight: 700, fontSize: 13.5 }}>
                    {tx.tx_id} · {formatInr(tx.requested_amount_paise ?? 0, true)} · {humanSeller(tx.requested_seller_id)}
                  </div>
                  <div style={{ fontSize: 12.5, color: 'var(--ink-secondary)' }}>
                    {tx.explanation}
                  </div>
                </div>
                <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                  <span className={`badge ${statusBadgeTone(tx.status)}`}>{tx.status}</span>
                  {isOwner && (tx.status === 'PENDING_RECONCILIATION' || tx.status === 'UNRESOLVED') && (
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm"
                      disabled={busy !== null}
                      onClick={() => resolveTx(tx.tx_id)}
                    >
                      Close safely
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}

        {isOwner && snapshot.demo_mode && snapshot.device.mode === 'simulator' && (
          <div className="chip-row">
            <button
              type="button"
              className="choice-chip"
              disabled={busy !== null}
              onClick={() => simulateCrash('after_debit')}
            >
              Simulate crash AFTER debit
            </button>
            <button
              type="button"
              className="choice-chip"
              disabled={busy !== null}
              onClick={() => simulateCrash('before_debit')}
            >
              Simulate crash BEFORE debit
            </button>
            <button
              type="button"
              className="choice-chip"
              disabled={busy !== null}
              onClick={() => simulateCrash('uncertain')}
            >
              Simulate uncertain outcome
            </button>
          </div>
        )}

        {logs.length === 0 ? (
          <div className="panel-muted" style={{ padding: '14px 16px', fontSize: 13.5, color: 'var(--ink-secondary)' }}>
            <ShieldCheck size={14} style={{ verticalAlign: 'middle', marginRight: 6 }} aria-hidden="true" />
            No interrupted transactions recorded. All payments settled cleanly with zero duplicate debits.
          </div>
        ) : (
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
              <thead>
                <tr style={{ textAlign: 'left', borderBottom: '1px solid var(--border-strong)', color: 'var(--ink-muted)', fontSize: 11.5 }}>
                  <th style={{ padding: '8px 6px' }}>TRANSACTION</th>
                  <th style={{ padding: '8px 6px' }}>AMOUNT</th>
                  <th style={{ padding: '8px 6px' }}>SELLER</th>
                  <th style={{ padding: '8px 6px' }}>PREVIOUS</th>
                  <th style={{ padding: '8px 6px' }}>LEDGER</th>
                  <th style={{ padding: '8px 6px' }}>RECOVERY</th>
                  <th style={{ padding: '8px 6px' }}>TIMESTAMP</th>
                </tr>
              </thead>
              <tbody>
                {logs.map((l) => (
                  <tr key={l.log_id} style={{ borderBottom: '1px solid var(--border)' }}>
                    <td className="mono" style={{ padding: '10px 6px', fontWeight: 600 }}>
                      {l.tx_id}
                      {l.ledger_ref && (
                        <div style={{ fontSize: 11, color: 'var(--ink-muted)' }}>{shortHex(l.ledger_ref, 14)}</div>
                      )}
                    </td>
                    <td className="num mono" style={{ padding: '10px 6px' }}>{formatInr(l.amount_paise ?? 0, true)}</td>
                    <td style={{ padding: '10px 6px' }}>{humanSeller(l.seller_id)}</td>
                    <td className="mono" style={{ padding: '10px 6px' }}>{l.previous_status}</td>
                    <td style={{ padding: '10px 6px' }}>
                      <span className={`badge ${statusBadgeTone(l.ledger_status)}`}>
                        {l.ledger_status.replace(/_/g, ' ')}
                      </span>
                    </td>
                    <td style={{ padding: '10px 6px' }}>
                      <span className={`badge ${statusBadgeTone(l.recovered_status)}`}>
                        {l.recovered_status.replace(/_/g, ' ')}
                      </span>
                    </td>
                    <td className="mono" style={{ padding: '10px 6px', fontSize: 11.5, color: 'var(--ink-muted)' }}>
                      {formatIst(l.created_at)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        <div className="mono" style={{ fontSize: 11.5, color: 'var(--ink-muted)' }}>
          <ShieldAlert size={12} style={{ verticalAlign: 'middle', marginRight: 5 }} aria-hidden="true" />
          Balance invariant: {snapshot.invariant.balance_invariant_ok ? 'VERIFIED OK' : 'CHECK REQUIRED'} · Ledger debits: {snapshot.invariant.ledger_debit_count} · Zero duplicate debits enforced by UNIQUE(tx_id) &amp; UNIQUE(quote_id).
        </div>
      </div>
    </PanelCard>
  )
}
