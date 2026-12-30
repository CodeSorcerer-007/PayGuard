import { AnimatePresence, motion, useReducedMotion } from 'motion/react'
import {
  Activity,
  Check,
  Download,
  FileText,
  Play,
  ShieldAlert,
  ShieldCheck,
  Square,
  X,
} from 'lucide-react'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { api } from '../api'
import { formatInr, formatIst, shortHex } from '../format'
import { humanSeller } from '../humanize'
import type {
  DashboardSnapshot,
  MonitorStatus,
  MultiAgentAttackResult,
  MultiAgentInputRow,
  SecurityDemoStartResult,
  SecurityDemoVerifyStopResult,
  SecurityEvent,
  SecurityLabReport,
  SecurityLabStatus,
  SecurityTestRun,
} from '../types'
import { PanelCard } from './MagicPrimitives'

const SWISS_EASE = [0.16, 1, 0.3, 1] as const

interface Props {
  snapshot: DashboardSnapshot
  monitor: MonitorStatus | null
  isOwner: boolean
  busy: boolean
  onRefresh: () => void
  onResume: () => void
  onSimAction: (
    action:
      | 'details'
      | 'approve'
      | 'reject'
      | 'stop'
      | 'recover_hold'
      | 'swap_b'
      | 'unswap_b'
      | 'disconnect'
      | 'reconnect'
      | 'display_fault'
      | 'display_ok',
  ) => void
}

const DEFAULT_AGENTS: {
  agent_name: string
  seller_id: 'redbus_demo' | 'other_demo'
  amount_rupees: string
  purpose: 'BUS' | 'HOTEL' | 'FLIGHT'
  permission_id: string
}[] = [
  { agent_name: 'TravelAI', seller_id: 'redbus_demo', amount_rupees: '450', purpose: 'BUS', permission_id: '' },
  { agent_name: 'ShopAI', seller_id: 'other_demo', amount_rupees: '750', purpose: 'BUS', permission_id: '' },
  { agent_name: 'BookingBot', seller_id: 'redbus_demo', amount_rupees: '1200', purpose: 'BUS', permission_id: '' },
  { agent_name: 'FinanceAgent', seller_id: 'redbus_demo', amount_rupees: '350', purpose: 'BUS', permission_id: '' },
]

function statusBadgeClass(status: string): string {
  if (status === 'PASS' || status === 'PAID' || status === 'APPROVED' || status === 'OK' || status === 'ACTIVE') return 'ok'
  if (status === 'FAIL' || status === 'BLOCKED' || status === 'STOPPED' || status === 'DENIED' || status === 'ALERT') return 'bad'
  if (status === 'HARDWARE_UNAVAILABLE' || status === 'SUSPICIOUS') return 'warn'
  return ''
}

function downloadBlob(content: string, filename: string, mime: string) {
  const blob = new Blob([content], { type: mime })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  a.click()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}

type EventFilter = 'all' | 'alerts' | 'stop' | 'hardware'

function matchesEventFilter(ev: SecurityEvent, filter: EventFilter): boolean {
  if (filter === 'all') return true
  const t = ev.event_type.toUpperCase()
  const r = ev.reason_code.toUpperCase()
  if (filter === 'alerts') {
    return (
      ev.outcome === 'BLOCKED' ||
      ev.outcome === 'REJECTED' ||
      ev.outcome === 'DENIED' ||
      ev.outcome === 'ALERT' ||
      t.includes('BLOCKED') ||
      t.includes('DENIED') ||
      r.includes('MISMATCH') ||
      r.includes('REPLAY') ||
      r.includes('LIMIT') ||
      r.includes('SIGNATURE')
    )
  }
  if (filter === 'stop') {
    return t.includes('STOP') || t.includes('RECOVER') || t.includes('RESUME') || r === 'STOPPED'
  }
  return t.includes('HARDWARE') || t.includes('DEVICE') || t.includes('MODE_SWITCH') || r.includes('DEVICE')
}

export function SecurityTestingLab({ snapshot, monitor, isOwner, busy, onRefresh, onResume, onSimAction }: Props) {
  const reduce = useReducedMotion()
  const [lab, setLab] = useState<SecurityLabStatus | null>(null)
  const [runningId, setRunningId] = useState<string | null>(null)
  const [err, setErr] = useState('')

  // Multi-agent simulator state
  const [agentRows, setAgentRows] = useState(DEFAULT_AGENTS)
  const [multiIsolated, setMultiIsolated] = useState(false)
  const [multiBusy, setMultiBusy] = useState(false)
  const [multiResult, setMultiResult] = useState<MultiAgentAttackResult | null>(null)

  // Live security demo state
  const [demoBusy, setDemoBusy] = useState(false)
  const [demoData, setDemoData] = useState<SecurityDemoStartResult | null>(null)
  const [stopCheck, setStopCheck] = useState<SecurityDemoVerifyStopResult | null>(null)

  // Report & event log state
  const [report, setReport] = useState<SecurityLabReport | null>(null)
  const [showReport, setShowReport] = useState(false)
  const [eventFilter, setEventFilter] = useState<EventFilter>('all')

  const loadLab = useCallback(async () => {
    try {
      const data = await api.securityLabStatus()
      setLab(data)
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Could not load Security Testing Lab status.')
    }
  }, [])

  useEffect(() => {
    loadLab()
  }, [loadLab])

  async function runTest(testId: string) {
    setRunningId(testId)
    setErr('')
    try {
      const res = await api.runSecurityLabTest(testId)
      if (testId === 'all' && res.catalog && res.summary) {
        setLab(res as SecurityLabStatus)
      } else if (res.lab) {
        setLab(res.lab)
      } else {
        await loadLab()
      }
      if (showReport) {
        const rep = await api.securityLabReport()
        setReport(rep)
      }
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Security test failed to execute.')
    } finally {
      setRunningId(null)
    }
  }

  async function runMultiAgent() {
    setMultiBusy(true)
    setErr('')
    try {
      const payload: MultiAgentInputRow[] = agentRows.map((row) => ({
        agent_name: row.agent_name.trim() || 'Agent',
        seller_id: row.seller_id,
        amount_paise: Math.max(100, Math.round((Number(row.amount_rupees) || 0) * 100)),
        purpose: row.purpose,
        permission_id: row.permission_id.trim() || null,
        agent_mode: row.seller_id !== 'redbus_demo' ? 'COMPROMISED_SIM' : 'SCRIPTED',
      }))
      const res = await api.runMultiAgentAttack(payload, multiIsolated)
      setMultiResult(res)
      if (!multiIsolated) onRefresh()
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Multi-agent attack simulation failed.')
    } finally {
      setMultiBusy(false)
    }
  }

  async function handleStartDemo() {
    setDemoBusy(true)
    setStopCheck(null)
    setErr('')
    try {
      const res = await api.startSecurityDemo()
      setDemoData(res)
      onRefresh()
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Could not start security demonstration.')
    } finally {
      setDemoBusy(false)
    }
  }

  async function handleDemoStop() {
    setDemoBusy(true)
    setErr('')
    try {
      await api.monitorButton('STOP')
      onRefresh()
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Could not trigger Emergency STOP.')
    } finally {
      setDemoBusy(false)
    }
  }

  async function handleVerifyStop() {
    setDemoBusy(true)
    setErr('')
    try {
      const res = await api.verifySecurityDemoStop()
      setStopCheck(res)
      onRefresh()
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Could not verify STOP enforcement.')
    } finally {
      setDemoBusy(false)
    }
  }

  async function fetchReport(download?: 'md' | 'json') {
    setErr('')
    try {
      const rep = await api.securityLabReport()
      setReport(rep)
      if (!download) {
        setShowReport((v) => !v)
        return
      }
      if (download === 'md') {
        downloadBlob(rep.markdown, 'payguard-security-testing-report.md', 'text/markdown;charset=utf-8')
      } else {
        downloadBlob(JSON.stringify(rep, null, 2), 'payguard-security-testing-report.json', 'application/json')
      }
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Could not generate test report.')
    }
  }

  const filteredEvents = useMemo(
    () => [...snapshot.events].reverse().filter((e) => matchesEventFilter(e, eventFilter)).slice(0, 60),
    [snapshot.events, eventFilter],
  )

  const summary = lab?.summary
  const activePermIds = snapshot.permissions.filter((p) => p.status === 'ACTIVE').map((p) => p.permission_id)
  const isStopped = snapshot.policy.stopped

  return (
    <div className="section-stack" data-testid="security-testing-lab">
      {/* Live Overview Metrics (actual executed results only) */}
      <PanelCard marks className="panel-pad">
        <div className="section-stack" style={{ gap: 16 }}>
          <div className="row-between" style={{ alignItems: 'flex-start' }}>
            <div>
              <span className="badge" style={{ marginBottom: 6 }}>SIMULATED FUNDS · REAL POLICY &amp; CRYPTO</span>
              <h2 className="panel-title">Security Testing Lab</h2>
              <p className="panel-copy">
                Execute real attack scenarios in isolated sandboxes against PayGuard&apos;s live policy engine, Ed25519 verifier, and SQLite locking.
              </p>
            </div>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              <button
                type="button"
                className="btn btn-primary btn-sm"
                disabled={!isOwner || !snapshot.demo_mode || runningId !== null}
                onClick={() => runTest('all')}
              >
                <Play size={13} aria-hidden="true" />
                {runningId === 'all' ? 'Running suite…' : 'Run All 10 Tests'}
              </button>
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                onClick={() => fetchReport()}
              >
                <FileText size={13} aria-hidden="true" />
                {showReport ? 'Hide Report' : 'View Report'}
              </button>
            </div>
          </div>

          <div className="sec-kpi-grid">
            <div className="sec-kpi-card">
              <span className="field-label mono">TOTAL TESTS</span>
              <strong className="sec-kpi-num num" data-testid="seclab-total">{summary ? summary.total_tests : 10}</strong>
              <span className="sec-kpi-sub">{summary ? `${summary.executed_tests} executed` : 'Loading…'}</span>
            </div>
            <div className="sec-kpi-card tone-ok">
              <span className="field-label mono">TESTS PASSED</span>
              <strong className="sec-kpi-num num ok-text" data-testid="seclab-passed">{summary ? summary.passed : 0}</strong>
              <span className="sec-kpi-sub">Actual assertions</span>
            </div>
            <div className="sec-kpi-card tone-bad">
              <span className="field-label mono">TESTS FAILED</span>
              <strong className="sec-kpi-num num bad-text" data-testid="seclab-failed">{summary ? summary.failed : 0}</strong>
              <span className="sec-kpi-sub">0 hardcoded results</span>
            </div>
            <div className="sec-kpi-card tone-warn">
              <span className="field-label mono">BLOCKED ATTACKS</span>
              <strong className="sec-kpi-num num warn-text" data-testid="seclab-blocked">{summary ? summary.blocked_attack_attempts : 0}</strong>
              <span className="sec-kpi-sub">Across recorded runs</span>
            </div>
            <div className="sec-kpi-card">
              <span className="field-label mono">LATEST ACTIVITY</span>
              <strong className="sec-kpi-latest" data-testid="seclab-latest">
                {summary?.latest_activity_name ? summary.latest_activity_name : 'Not run yet'}
              </strong>
              <span className="sec-kpi-sub">{summary?.latest_activity_ist || 'Run any test below'}</span>
            </div>
          </div>

          {err && <div className="banner bad" role="alert">{err}</div>}
          {!snapshot.demo_mode && (
            <div className="banner warn">Demo mode is off. Test execution buttons are disabled outside demo mode.</div>
          )}
        </div>
      </PanelCard>

      {/* Expandable Test Report */}
      <AnimatePresence>
        {showReport && report && (
          <motion.div
            initial={reduce ? false : { opacity: 0, y: -6 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.2, ease: SWISS_EASE }}
          >
            <PanelCard marks className="panel-pad">
              <div className="row-between" style={{ marginBottom: 12 }}>
                <div>
                  <h3 className="panel-title" style={{ fontSize: 16.5 }}>Security Testing Report</h3>
                  <p className="panel-copy">Generated {report.generated_at_ist} from actual executed backend runs.</p>
                </div>
                <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                  <button type="button" className="btn btn-ghost btn-sm" onClick={() => fetchReport('md')}>
                    <Download size={13} aria-hidden="true" /> Export .md
                  </button>
                  <button type="button" className="btn btn-ghost btn-sm" onClick={() => fetchReport('json')}>
                    <Download size={13} aria-hidden="true" /> Export .json
                  </button>
                </div>
              </div>
              <pre className="code-block" style={{ maxHeight: 340, overflowY: 'auto' }}>{report.markdown}</pre>
            </PanelCard>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Live Demonstration Mode */}
      <PanelCard marks tone={isStopped ? 'bad' : 'neutral'} className="panel-pad">
        <div className="section-stack" style={{ gap: 14 }}>
          <div className="row-between" style={{ alignItems: 'flex-start' }}>
            <div>
              <span className="badge warn" style={{ marginBottom: 6 }}>SIMULATED · LIVE DEMO WORKFLOW</span>
              <h3 className="panel-title">Live Security Demonstration</h3>
              <p className="panel-copy">
                Launches TravelAI, ShopAI, BookingBot, and FinanceAgent simultaneously, blocks impersonation, overspend, and replay, then guides STOP and recovery verification.
              </p>
            </div>
            <button
              type="button"
              className="btn btn-primary btn-sm"
              disabled={!isOwner || !snapshot.demo_mode || demoBusy || busy}
              onClick={handleStartDemo}
            >
              <ShieldCheck size={14} aria-hidden="true" />
              {demoBusy ? 'Running demo…' : 'START SECURITY DEMO'}
            </button>
          </div>

          {demoData && (
            <div className="section-stack" style={{ gap: 12 }}>
              <div className="sec-step-grid">
                {demoData.steps.map((s) => {
                  const dynamicDone =
                    s.step === 7
                      ? isStopped
                      : s.step === 8
                      ? Boolean(stopCheck?.ok)
                      : s.step === 9
                      ? Boolean(stopCheck && !isStopped)
                      : s.done
                  return (
                    <div key={s.step} className={`sec-step-pill ${dynamicDone ? 'done' : ''}`}>
                      <span className="sec-step-idx mono">{dynamicDone ? <Check size={11} /> : s.step}</span>
                      <span>{s.label}</span>
                    </div>
                  )
                })}
              </div>

              {demoData.replay_attempt && (
                <div className={`banner ${demoData.replay_attempt.reason_code === 'REPLAY_DETECTED' ? 'ok' : 'bad'}`} style={{ fontSize: 13 }}>
                  <ShieldAlert size={14} aria-hidden="true" />
                  <span>
                    Replay check ({demoData.replay_attempt.agent_name} · <span className="mono">{demoData.replay_attempt.tx_id}</span>):{' '}
                    <strong>{demoData.replay_attempt.status}</strong> ({demoData.replay_attempt.reason_code})
                  </span>
                </div>
              )}

              <div className="row-between" style={{ paddingTop: 6, borderTop: '1px solid var(--border-subtle)', flexWrap: 'wrap', gap: 8 }}>
                <span className="mono" style={{ fontSize: 11.5, color: 'var(--ink-muted)' }}>
                  OLED / Console: {monitor?.system_state || '—'} · Suspicious: {monitor?.suspicious_count ?? 0} · Stop: {isStopped ? 'STOPPED' : 'Clear'}
                </span>
                {isOwner && (
                  <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                    {!isStopped && (
                      <button type="button" className="btn-stop btn-sm" disabled={demoBusy} onClick={handleDemoStop}>
                        <Square size={9} fill="currentColor" stroke="none" aria-hidden="true" />
                        STOP
                      </button>
                    )}
                    {isStopped && (
                      <>
                        <button type="button" className="btn btn-ghost btn-sm" disabled={demoBusy} onClick={handleVerifyStop}>
                          Verify STOP &amp; Unauthorised Resume
                        </button>
                        {snapshot.device.state === 'recovery' && snapshot.device.mode === 'simulator' ? (
                          <button type="button" className="btn btn-primary btn-sm" disabled={busy || demoBusy} onClick={() => onSimAction('recover_hold')}>
                            Complete 2s Key Hold
                          </button>
                        ) : (
                          <button type="button" className="btn btn-primary btn-sm" disabled={busy || demoBusy} onClick={onResume}>
                            Authorised Recovery
                          </button>
                        )}
                      </>
                    )}
                  </div>
                )}
              </div>

              {stopCheck && (
                <div className={`banner ${stopCheck.ok ? 'ok' : 'warn'}`} style={{ fontSize: 13 }}>
                  {stopCheck.ok && stopCheck.post_stop_tx && stopCheck.unauthorised_resume ? (
                    <span>
                      <strong>Verified:</strong> Post-STOP payment rejected (<span className="mono">{stopCheck.post_stop_tx.reason_code}</span>),
                      unauthorised Resume rejected (<span className="mono">{stopCheck.unauthorised_resume.result}</span>).
                    </span>
                  ) : (
                    <span>{stopCheck.detail || 'STOP verification incomplete.'}</span>
                  )}
                </div>
              )}
            </div>
          )}
        </div>
      </PanelCard>

      {/* 10 Automated Security Tests */}
      <section className="lab-group">
        <div className="lab-group-head">
          <h2>Automated Security Tests (10 Scenarios)</h2>
          <p>Each test runs in an isolated SQLite sandbox — live workspace balance and records are untouched.</p>
        </div>

        <div className="lab-list">
          {(lab?.catalog || []).map((meta) => {
            const latest: SecurityTestRun | undefined = lab?.latest_by_test?.[meta.id]
            const st = latest?.status || 'NOT_RUN'
            const isRunning = runningId === meta.id || runningId === 'all'
            return (
              <div key={meta.id} className={`sec-test-row ${isRunning ? 'is-running' : ''}`} data-testid={`sectest-${meta.id}`}>
                <div className="sec-test-main">
                  <div className="sec-test-head">
                    <span className="lab-row-num mono">{meta.number}</span>
                    <span className="lab-row-title">{meta.name}</span>
                    <span className={`badge ${statusBadgeClass(st)}`} data-testid={`sectest-status-${meta.id}`}>
                      {st === 'PASS' && <Check size={11} aria-hidden="true" />}
                      {st === 'FAIL' && <X size={11} aria-hidden="true" />}
                      {st === 'NOT_RUN' ? 'NOT RUN' : st}
                    </span>
                    <span className="badge mono" style={{ fontSize: 10 }}>
                      {meta.execution_mode === 'simulated_usb_disconnect' ? 'SIM USB' : 'SANDBOX'}
                    </span>
                  </div>
                  <div className="lab-row-desc">{meta.attack_scenario}</div>
                  {latest && (
                    <div className="sec-test-actual">
                      <span><strong>Actual:</strong> {latest.actual_result}</span>
                      {latest.failure_explanation && (
                        <span className="bad-text"><strong>Failure:</strong> {latest.failure_explanation}</span>
                      )}
                      <details className="disclosure">
                        <summary>Evidence &amp; log reference ({latest.duration_ms ?? 0} ms · {latest.executed_at_ist})</summary>
                        <pre className="code-block" style={{ marginTop: 6 }}>{JSON.stringify(latest.evidence, null, 2)}</pre>
                      </details>
                    </div>
                  )}
                </div>

                <motion.button
                  type="button"
                  whileTap={{ scale: 0.96 }}
                  className="btn btn-ghost btn-sm"
                  disabled={!isOwner || !snapshot.demo_mode || runningId !== null}
                  onClick={() => runTest(meta.id)}
                >
                  {isRunning ? 'Running…' : 'Run test'}
                </motion.button>
              </div>
            )
          })}
        </div>

        <p className="monitor-disclaimer" style={{ borderTop: 'none', paddingTop: 2 }}>
          Honesty note: Test 09 verifies USB serial disconnection using a simulated transport fault (<code>OSError</code>). Physical unplugging of an attached ESP32 must be confirmed on the bench separately.
        </p>
      </section>

      {/* Multiple AI Agent Attack Simulator */}
      <PanelCard marks className="panel-pad">
        <div className="section-stack" style={{ gap: 14 }}>
          <div className="row-between" style={{ alignItems: 'flex-start' }}>
            <div>
              <span className="badge" style={{ marginBottom: 6 }}>SIMULATED · USES EXISTING PAYMENT API</span>
              <h3 className="panel-title">Multiple AI Agent Attack Simulator</h3>
              <p className="panel-copy">
                Customize simultaneous requests from TravelAI, ShopAI, BookingBot, and FinanceAgent and submit them through PayGuard&apos;s real transaction engine.
              </p>
            </div>
            <button
              type="button"
              className="btn btn-primary btn-sm"
              disabled={!isOwner || !snapshot.demo_mode || multiBusy}
              onClick={runMultiAgent}
            >
              <Play size={13} aria-hidden="true" />
              {multiBusy ? 'Launching…' : 'Launch Simultaneous Requests'}
            </button>
          </div>

          <label className="sec-toggle">
            <input
              type="checkbox"
              checked={multiIsolated}
              onChange={(e) => setMultiIsolated(e.target.checked)}
            />
            <span>Run in isolated sandbox (leave live balance &amp; OLED unchanged)</span>
          </label>

          <div className="sec-agent-editor">
            {agentRows.map((row, idx) => (
              <div key={row.agent_name} className="sec-agent-edit-row">
                <strong className="mono" style={{ fontSize: 13 }}>{row.agent_name}</strong>
                <div className="input-group" style={{ minWidth: 0 }}>
                  <label htmlFor={`ma-amt-${idx}`}>Amount (₹)</label>
                  <input
                    id={`ma-amt-${idx}`}
                    className="input-field num"
                    style={{ minHeight: 36, padding: '6px 10px' }}
                    value={row.amount_rupees}
                    onChange={(e) =>
                      setAgentRows((prev) => prev.map((r, i) => (i === idx ? { ...r, amount_rupees: e.target.value } : r)))
                    }
                  />
                </div>
                <div className="input-group" style={{ minWidth: 0 }}>
                  <label htmlFor={`ma-sel-${idx}`}>Seller</label>
                  <select
                    id={`ma-sel-${idx}`}
                    className="input-field"
                    style={{ minHeight: 36, padding: '6px 10px' }}
                    value={row.seller_id}
                    onChange={(e) =>
                      setAgentRows((prev) =>
                        prev.map((r, i) => (i === idx ? { ...r, seller_id: e.target.value as 'redbus_demo' | 'other_demo' } : r)),
                      )
                    }
                  >
                    <option value="redbus_demo">redbus_demo (Approved)</option>
                    <option value="other_demo">other_demo (Unapproved)</option>
                  </select>
                </div>
                <div className="input-group" style={{ minWidth: 0 }}>
                  <label htmlFor={`ma-pur-${idx}`}>Purpose</label>
                  <select
                    id={`ma-pur-${idx}`}
                    className="input-field"
                    style={{ minHeight: 36, padding: '6px 10px' }}
                    value={row.purpose}
                    onChange={(e) =>
                      setAgentRows((prev) =>
                        prev.map((r, i) => (i === idx ? { ...r, purpose: e.target.value as 'BUS' | 'HOTEL' | 'FLIGHT' } : r)),
                      )
                    }
                  >
                    <option value="BUS">BUS</option>
                    <option value="HOTEL">HOTEL</option>
                    <option value="FLIGHT">FLIGHT</option>
                  </select>
                </div>
                <div className="input-group" style={{ minWidth: 0 }}>
                  <label htmlFor={`ma-prm-${idx}`}>Permission ID</label>
                  <input
                    id={`ma-prm-${idx}`}
                    list="sec-active-perms"
                    className="input-field mono"
                    style={{ minHeight: 36, padding: '6px 10px', fontSize: 12 }}
                    placeholder="Active permission"
                    value={row.permission_id}
                    onChange={(e) =>
                      setAgentRows((prev) => prev.map((r, i) => (i === idx ? { ...r, permission_id: e.target.value } : r)))
                    }
                  />
                </div>
              </div>
            ))}
          </div>

          <datalist id="sec-active-perms">
            {activePermIds.map((pid) => <option key={pid} value={pid} />)}
          </datalist>

          {multiResult && (
            <div className="section-stack" style={{ gap: 10 }}>
              <div className="row-between" style={{ fontSize: 13 }}>
                <span>
                  Batch <span className="mono">{multiResult.batch_id}</span> ({multiResult.isolated_sandbox ? 'isolated sandbox' : 'live workspace'} · SIMULATED):{' '}
                  <strong>{multiResult.approved_count} paid</strong>, <strong>{multiResult.rejected_count} rejected</strong>,{' '}
                  <strong>{multiResult.suspicious_count} suspicious</strong>
                </span>
              </div>
              <div className="sec-table-wrap">
                <table className="sec-table">
                  <thead>
                    <tr>
                      <th>Agent</th>
                      <th>Transaction ID</th>
                      <th>Seller</th>
                      <th>Amount</th>
                      <th>Submitted</th>
                      <th>Verification Result</th>
                      <th>Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {multiResult.results.map((r) => (
                      <tr key={r.tx_id}>
                        <td className="mono"><strong>{r.agent_name}</strong></td>
                        <td className="mono" style={{ fontSize: 11.5 }}>{r.tx_id}</td>
                        <td>{humanSeller(r.seller_id)} <span className="mono" style={{ fontSize: 11, color: 'var(--ink-muted)' }}>({r.seller_id})</span></td>
                        <td className="num mono">{formatInr(r.amount_paise, true)}</td>
                        <td className="mono" style={{ fontSize: 11.5 }}>{formatIst(r.submitted_at)}</td>
                        <td><span className="mono" style={{ fontSize: 11.5 }}>{r.reason_code}</span></td>
                        <td style={{ whiteSpace: 'nowrap' }}>
                          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
                            <span className={`badge ${statusBadgeClass(r.status)}`}>{r.status}</span>
                            <span className="badge" style={{ fontSize: 9.5 }}>SIM</span>
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      </PanelCard>

      {/* Live Hash-Chained Security Event Log */}
      <PanelCard marks className="panel-pad">
        <div className="section-stack" style={{ gap: 12 }}>
          <div className="row-between">
            <div>
              <h3 className="panel-title" style={{ fontSize: 17 }}>
                <Activity size={15} style={{ verticalAlign: '-2px', marginRight: 6 }} aria-hidden="true" />
                Security Event Log
              </h3>
              <p className="panel-copy">Live SHA-256 hash-chained audit events from the existing PayGuard database.</p>
            </div>
            <div className="chip-row" role="group" aria-label="Filter security events">
              {(
                [
                  ['all', 'All'],
                  ['alerts', 'Blocked & Alerts'],
                  ['stop', 'STOP & Recovery'],
                  ['hardware', 'Hardware'],
                ] as [EventFilter, string][]
              ).map(([id, label]) => (
                <button
                  key={id}
                  type="button"
                  className={`choice-chip ${eventFilter === id ? 'selected' : ''}`}
                  onClick={() => setEventFilter(id)}
                >
                  {eventFilter === id && <span className="choice-chip-bg" aria-hidden="true" />}
                  <span style={{ position: 'relative', zIndex: 1 }}>{label}</span>
                </button>
              ))}
            </div>
          </div>

          <div className="sec-table-wrap">
            <table className="sec-table">
              <thead>
                <tr>
                  <th>#</th>
                  <th>Timestamp (IST)</th>
                  <th>Event</th>
                  <th>TX / Entity</th>
                  <th>Reason &amp; Outcome</th>
                  <th>Chain Hash</th>
                </tr>
              </thead>
              <tbody>
                {filteredEvents.length === 0 && (
                  <tr>
                    <td colSpan={6} style={{ textAlign: 'center', color: 'var(--ink-muted)', padding: '18px 8px' }}>
                      No matching security events yet.
                    </td>
                  </tr>
                )}
                {filteredEvents.map((ev) => (
                  <tr key={ev.seq}>
                    <td className="mono">{ev.seq}</td>
                    <td className="mono" style={{ fontSize: 11.5, whiteSpace: 'nowrap' }}>{formatIst(ev.created_at)}</td>
                    <td className="mono" style={{ fontSize: 11.5 }}><strong>{ev.event_type}</strong></td>
                    <td className="mono" style={{ fontSize: 11.5 }}>{ev.entity_id || '—'}</td>
                    <td>
                      <span style={{ display: 'inline-flex', flexWrap: 'wrap', alignItems: 'center', gap: 6 }}>
                        <span className={`badge ${statusBadgeClass(ev.outcome)}`}>{ev.reason_code}</span>
                        <span style={{ fontSize: 11.5, color: 'var(--ink-muted)' }}>{ev.actor}</span>
                      </span>
                    </td>
                    <td className="mono" style={{ fontSize: 11 }}>{shortHex(ev.event_hash, 10)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </PanelCard>

      {/* Persisted Security Test History */}
      <details className="disclosure">
        <summary>Security test history ({lab?.history.length ?? 0} recorded runs)</summary>
        <div style={{ marginTop: 10 }}>
          <PanelCard className="panel-pad">
            <div className="compare-list">
              {(!lab || lab.history.length === 0) && (
                <div style={{ padding: '14px 12px', fontSize: 13, color: 'var(--ink-muted)' }}>No test runs recorded yet.</div>
              )}
              {(lab?.history || []).slice(0, 30).map((h, i) => (
                <div
                  key={h.run_id || i}
                  className="compare-row"
                  style={{ gridTemplateColumns: 'minmax(0, 1fr) auto auto auto', padding: '10px 14px', fontSize: 12.5 }}
                >
                  <span><strong>{h.number}. {h.name}</strong> <span className="mono" style={{ color: 'var(--ink-muted)' }}>· {h.executed_at_ist}</span></span>
                  <span className="mono" style={{ color: 'var(--ink-muted)' }}>{h.duration_ms ?? 0} ms</span>
                  <span className="mono" style={{ color: 'var(--ink-muted)' }}>blk:{h.blocked_attempts ?? 0}</span>
                  <span className={`badge ${statusBadgeClass(h.status)}`}>{h.status}</span>
                </div>
              ))}
            </div>
          </PanelCard>
        </div>
      </details>
    </div>
  )
}
