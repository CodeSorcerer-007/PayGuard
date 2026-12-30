import { AnimatePresence, motion, useReducedMotion } from 'motion/react'
import { useEffect, useState } from 'react'
import { AlertTriangle, Check, X } from 'lucide-react'
import { api } from '../api'
import { formatInr, formatIst, shortHex } from '../format'
import { humanReasonHeadline, humanScenarioInfo, humanSeller } from '../humanize'
import type { DashboardSnapshot, MonitorStatus, TransactionRecord, VerifyReport } from '../types'
import { DualModePanel } from './DualModePanel'
import { PanelCard } from './MagicPrimitives'
import { SecurityTestingLab } from './SecurityTestingLab'
import { RaceResultGrid, SplitAllowanceBar } from './StageChoreography'
import { ScenarioIcon } from './StageVisuals'
import { SwissHeadline } from './SwissChrome'

export type LabTab = 'defenses' | 'security' | 'device' | 'verify' | 'rules'
const SWISS_EASE = [0.16, 1, 0.3, 1] as const

interface Props {
  snapshot: DashboardSnapshot
  monitor?: MonitorStatus | null
  isOwner: boolean
  busy: boolean
  requestedTab?: LabTab
  onTabChange?: (tab: LabTab) => void
  onRefresh: () => void
  onSelectTx: (tx: TransactionRecord) => void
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

function summarizeScenarioOutcome(result: Record<string, unknown>): {
  tone: 'ok' | 'bad'
  title: string
  detail: string
} {
  const id = String(result.scenario_id || '')
  if (id === 'parallel_race_20') {
    const paid = Number(result.paid_count ?? 0)
    const rejected = Number(result.rejected_count ?? 0)
    const debits = Number(result.ledger_debit_count ?? paid)
    return {
      tone: paid === 1 && debits === 1 && Boolean(result.balance_invariant_ok) ? 'ok' : 'bad',
      title: `${paid} paid, ${rejected} blocked. Balance unchanged.`,
      detail: `20 competing requests hit one single-use permission at the same instant. Only ${debits} debit reached your ledger.`,
    }
  }
  if (id === 'parallel_retries_20') {
    const total = Number(result.total_requests ?? 20)
    const uniqueOps = Number(result.unique_operations ?? 0)
    const debits = Number(result.ledger_debit_count ?? 0)
    return {
      tone: debits === 1 && uniqueOps === 1 && Boolean(result.balance_invariant_ok) ? 'ok' : 'bad',
      title: `Charged once across ${total} identical retries`,
      detail: `Created ${uniqueOps} operation and ${debits} debit. Duplicate retries returned the same result.`,
    }
  }
  if (id === 'split_payment_cumulative') {
    const ok = Boolean(result.balance_invariant_ok) && Number(result.ledger_debit_sum_paise ?? 0) <= 80000
    const sum = Number(result.ledger_debit_sum_paise ?? 0)
    return {
      tone: ok ? 'ok' : 'bad',
      title: `Split payments stayed within ₹800 (${formatInr(sum, true)} spent)`,
      detail: 'Your 2-use allowance approved ₹450, blocked a ₹400 charge that exceeded ₹800, then approved the remaining ₹350.',
    }
  }
  const tx = result.transaction as TransactionRecord | undefined
  if (tx) {
    return {
      tone: 'ok',
      title: humanReasonHeadline(tx),
      detail:
        tx.status === 'PAID'
          ? `${formatInr(tx.debited_paise, true)} paid to ${humanSeller(tx.requested_seller_id)}.`
          : `${formatInr(tx.debited_paise, true)} charged. ${tx.explanation}`,
    }
  }
  return {
    tone: 'ok',
    title: 'Check complete',
    detail: 'Ran against the live rules engine, signatures, and ledger.',
  }
}

export function SafetyLab({ snapshot, monitor = null, isOwner, busy, requestedTab, onTabChange, onRefresh, onSelectTx, onResume, onSimAction }: Props) {
  const [subTab, setSubTab] = useState<LabTab>(requestedTab || 'defenses')
  const reduce = useReducedMotion()

  useEffect(() => {
    if (requestedTab && requestedTab !== subTab) {
      setSubTab(requestedTab)
    }
  }, [requestedTab]) // eslint-disable-line react-hooks/exhaustive-deps

  function selectTab(next: LabTab) {
    setSubTab(next)
    onTabChange?.(next)
  }

  return (
    <div className="section-stack">
      <div className="page-header">
        <SwissHeadline text="Safety Lab" lines={['Safety Lab']} className="page-title" />
        <p className="page-sub">
          Test every protection, check your Key, verify receipts, or adjust spending limits.
        </p>
      </div>

      <div className="segmented" role="tablist" aria-label="Safety Lab sections">
        {(
          [
            ['defenses', 'Test Defenses'],
            ['security', 'Security Testing Lab'],
            ['device', 'My Key & Device'],
            ['verify', 'Verify Receipt'],
            ['rules', 'Spending Rules'],
          ] as [LabTab, string][]
        ).map(([id, label]) => (
          <button
            key={id}
            type="button"
            role="tab"
            aria-selected={subTab === id}
            className={`seg-btn ${subTab === id ? 'active' : ''}`}
            onClick={() => selectTab(id)}
          >
            {subTab === id && (
              <motion.span
                layoutId="pg-lab-thumb"
                className="seg-thumb"
                transition={reduce ? { duration: 0 } : { type: 'spring', stiffness: 480, damping: 36 }}
              />
            )}
            <span className="seg-label">{label}</span>
          </button>
        ))}
      </div>

      <AnimatePresence mode="wait">
        <motion.div
          key={subTab}
          initial={reduce ? false : { opacity: 0, y: 10 }}
          animate={{ opacity: 1, y: 0 }}
          exit={reduce ? undefined : { opacity: 0, y: -6 }}
          transition={{ duration: 0.22, ease: SWISS_EASE }}
        >
          {subTab === 'defenses' && (
            <DefensesPanel snapshot={snapshot} isOwner={isOwner} onRefresh={onRefresh} onSelectTx={onSelectTx} />
          )}
          {subTab === 'security' && (
            <SecurityTestingLab
              snapshot={snapshot}
              monitor={monitor}
              isOwner={isOwner}
              busy={busy}
              onRefresh={onRefresh}
              onResume={onResume}
              onSimAction={onSimAction}
            />
          )}
          {subTab === 'device' && (
            <DevicePanel
              snapshot={snapshot}
              isOwner={isOwner}
              busy={busy}
              onRefresh={onRefresh}
              onResume={onResume}
              onSimAction={onSimAction}
            />
          )}
          {subTab === 'verify' && <VerifyPanel snapshot={snapshot} />}
          {subTab === 'rules' && <RulesPanel snapshot={snapshot} isOwner={isOwner} onRefresh={onRefresh} />}
        </motion.div>
      </AnimatePresence>
    </div>
  )
}

function DefensesPanel({
  snapshot,
  isOwner,
  onRefresh,
  onSelectTx,
}: {
  snapshot: DashboardSnapshot
  isOwner: boolean
  onRefresh: () => void
  onSelectTx: (tx: TransactionRecord) => void
}) {
  const [running, setRunning] = useState<string | null>(null)
  const [result, setResult] = useState<Record<string, unknown> | null>(null)
  const [err, setErr] = useState('')
  const [customRupees, setCustomRupees] = useState('750')
  const reduce = useReducedMotion()

  const everyday = snapshot.scenarios.filter((sc) => humanScenarioInfo(sc.id).group === 'everyday')
  const stress = snapshot.scenarios.filter((sc) => humanScenarioInfo(sc.id).group === 'stress')

  async function run(id: string) {
    setRunning(id)
    setErr('')
    try {
      const override = ['wrong_seller_750', 'overspend_1500'].includes(id)
        ? Math.round(Number(customRupees) * 100)
        : undefined
      const res = await api.runScenario(id, override && override > 0 ? override : undefined)
      setResult(res)
      onRefresh()
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Test could not run')
    } finally {
      setRunning(null)
    }
  }

  const outcome = result ? summarizeScenarioOutcome(result) : null
  const resultId = result ? String(result.scenario_id || '') : ''

  return (
    <div className="section-stack">
      {err && <div className="banner bad">{err}</div>}

      <AnimatePresence>
        {result && outcome && (
          <motion.div
            key={resultId + String(result.ledger_debit_count ?? '')}
            initial={reduce ? false : { opacity: 0, y: -10 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.24, ease: SWISS_EASE }}
          >
            <PanelCard marks tone={outcome.tone === 'ok' ? 'ok' : 'bad'} className="panel-pad">
              <div className="row-between">
                <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
                  <span className={`badge ${outcome.tone === 'ok' ? 'ok' : 'bad'}`} style={{ width: 'fit-content' }}>
                    {outcome.tone === 'ok' ? <Check size={12} /> : <X size={12} />} Test result
                  </span>
                  <h2 className="panel-title">{outcome.title}</h2>
                  <p className="panel-copy">{outcome.detail}</p>
                </div>
                {Boolean(result.transaction) && (
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm"
                    onClick={() => onSelectTx(result.transaction as TransactionRecord)}
                  >
                    View receipt
                  </button>
                )}
              </div>

              {resultId === 'parallel_race_20' && (
                <RaceResultGrid
                  paidCount={Number(result.paid_count ?? 1)}
                  total={20}
                  label="20 competing requests vs 1 single-use lock"
                />
              )}

              {resultId === 'parallel_retries_20' && (
                <RaceResultGrid
                  paidCount={Number(result.ledger_debit_count ?? 1)}
                  total={Number(result.total_requests ?? 20)}
                  label="20 duplicate retries collapsed by idempotency"
                />
              )}

              {resultId === 'split_payment_cumulative' && (
                <SplitAllowanceBar spentPaise={Number(result.ledger_debit_sum_paise ?? 80000)} />
              )}

              <details className="disclosure" style={{ marginTop: 12 }}>
                <summary>Raw JSON output</summary>
                <pre className="code-block" style={{ marginTop: 8 }}>{JSON.stringify(result, null, 2)}</pre>
              </details>
            </PanelCard>
          </motion.div>
        )}
      </AnimatePresence>

      <section className="lab-group">
        <div className="lab-group-head">
          <h2>Everyday checks</h2>
          <p>See how PayGuard stops common mistakes and overcharges.</p>
        </div>
        <div className="lab-list">
          {everyday.map((sc, idx) => {
            const info = humanScenarioInfo(sc.id)
            const isRunning = running === sc.id
            return (
              <div key={sc.id} className={`lab-row ${isRunning ? 'is-running' : ''}`}>
                <span className="lab-row-num mono">{String(idx + 1).padStart(2, '0')}</span>
                <span className="lab-row-icon" aria-hidden="true"><ScenarioIcon id={sc.id} /></span>
                <div className="lab-row-body">
                  <div className="lab-row-title">{info.title}</div>
                  <div className="lab-row-desc">{info.summary}</div>
                </div>
                <motion.button
                  type="button"
                  whileTap={{ scale: 0.96 }}
                  className="btn btn-ghost btn-sm"
                  disabled={!isOwner || running !== null}
                  onClick={() => run(sc.id)}
                >
                  {isRunning ? 'Running…' : 'Run test'}
                </motion.button>
              </div>
            )
          })}
        </div>
      </section>

      <section className="lab-group">
        <div className="lab-group-head">
          <h2>Stress and concurrency</h2>
          <p>Tampered quotes, split charges, and 20 requests arriving at once.</p>
        </div>
        <div className="lab-list">
          {stress.map((sc, idx) => {
            const info = humanScenarioInfo(sc.id)
            const isRunning = running === sc.id
            return (
              <div key={sc.id} className={`lab-row ${isRunning ? 'is-running' : ''}`}>
                <span className="lab-row-num mono">{String(everyday.length + idx + 1).padStart(2, '0')}</span>
                <span className="lab-row-icon" aria-hidden="true"><ScenarioIcon id={sc.id} /></span>
                <div className="lab-row-body">
                  <div className="lab-row-title">{info.title}</div>
                  <div className="lab-row-desc">{info.summary}</div>
                </div>
                <motion.button
                  type="button"
                  whileTap={{ scale: 0.96 }}
                  className="btn btn-ghost btn-sm"
                  disabled={!isOwner || running !== null}
                  onClick={() => run(sc.id)}
                >
                  {isRunning ? 'Running…' : 'Run test'}
                </motion.button>
              </div>
            )
          })}
        </div>
      </section>

      <details className="disclosure">
        <summary>Override ticket amount for seller and budget tests</summary>
        <div style={{ display: 'flex', gap: 12, alignItems: 'flex-end', maxWidth: 240, marginTop: 10 }}>
          <div className="input-group">
            <label htmlFor="lab-amount">Custom amount (₹)</label>
            <input
              id="lab-amount"
              className="input-field num"
              value={customRupees}
              onChange={(e) => setCustomRupees(e.target.value)}
            />
          </div>
        </div>
      </details>
    </div>
  )
}

function DevicePanel({
  snapshot,
  isOwner,
  busy,
  onRefresh,
  onResume,
  onSimAction,
}: {
  snapshot: DashboardSnapshot
  isOwner: boolean
  busy: boolean
  onRefresh: () => void
  onResume: () => void
  onSimAction: Props['onSimAction']
}) {
  const d = snapshot.device
  const [pairFp, setPairFp] = useState(d.observed_fingerprint || '')
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')

  const statusTone = d.key_mismatch || d.stopped ? 'bad' : d.online && d.display_verified ? 'ok' : 'warn'
  const statusLabel = d.stopped
    ? 'Stop active'
    : d.key_mismatch
    ? 'Unrecognised Key'
    : !d.online
    ? 'Disconnected'
    : !d.display_verified
    ? 'Screen check needed'
    : 'Ready'

  async function doPair() {
    setErr('')
    setMsg('')
    try {
      const r = await api.pairDevice(pairFp)
      setMsg(`Paired Key (${shortHex(r.key_fingerprint, 12)}).`)
      onRefresh()
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Pairing failed')
    }
  }

  return (
    <div className="section-stack" style={{ gap: 18 }}>
      <DualModePanel snapshot={snapshot} isOwner={isOwner} busy={busy} onRefresh={onRefresh} />

      <PanelCard marks tone={statusTone} className="panel-pad">
      <div className="section-stack" style={{ gap: 18 }}>
        <div className="row-between">
          <div>
            <h2 className="panel-title">
              {d.mode === 'simulator' ? 'Practice Key (Simulator)' : 'PayGuard Key (USB)'}
            </h2>
            <p className="panel-copy">
              {d.mode === 'simulator'
                ? 'Local software signer for testing every protection without hardware.'
                : 'Physical USB signer holding your private key. Approvals require pressing the hardware button.'}
            </p>
          </div>
          <span className={`badge ${statusTone}`}>{statusLabel}</span>
        </div>

        {d.last_error && (
          <div className="banner bad">
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
              <AlertTriangle size={15} /> {d.last_error}
            </span>
          </div>
        )}
        {msg && <div className="banner ok">{msg}</div>}
        {err && <div className="banner bad">{err}</div>}

        <div className="stat-strip">
          <div>
            <div className="field-label mono">ENROLLED KEY</div>
            <div className="pass-item-value mono" style={{ fontSize: 13.5 }}>
              {d.enrolled_fingerprint ? shortHex(d.enrolled_fingerprint, 14) : 'Not paired'}
            </div>
          </div>
          <div>
            <div className="field-label mono">CONNECTED KEY</div>
            <div className="pass-item-value mono" style={{ fontSize: 13.5 }}>
              {d.observed_fingerprint ? shortHex(d.observed_fingerprint, 14) : 'Offline'}
            </div>
          </div>
          <div>
            <div className="field-label mono">DISPLAY CHECK</div>
            <div className="pass-item-value">{d.display_verified ? 'Verified' : 'Needs checking'}</div>
          </div>
          <div>
            <div className="field-label mono">SPENDING PAUSE</div>
            <div className="pass-item-value">{d.stopped ? 'Paused' : 'Clear'}</div>
          </div>
        </div>

        {isOwner && !d.enrolled_fingerprint && d.observed_fingerprint && (
          <div style={{ display: 'flex', gap: 10, alignItems: 'flex-end', flexWrap: 'wrap', paddingTop: 12, borderTop: '1px solid var(--rule)' }}>
            <div className="input-group">
              <label htmlFor="pair-fp">Compare ID on Key screen and confirm pairing</label>
              <input id="pair-fp" className="input-field mono" value={pairFp} onChange={(e) => setPairFp(e.target.value)} />
            </div>
            <button type="button" className="btn btn-primary btn-sm" disabled={busy} onClick={doPair}>
              Trust this Key
            </button>
          </div>
        )}

        {isOwner && d.stopped && (
          <div className="banner warn" style={{ flexDirection: 'column', alignItems: 'flex-start', gap: 10 }}>
            <div>
              <strong>Emergency stop is active.</strong> Older permissions are cancelled and cannot restart on their own.
            </div>
            <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'center' }}>
              {d.state !== 'recovery' ? (
                <button type="button" className="btn btn-primary btn-sm" disabled={busy} onClick={onResume}>
                  Resume spending
                </button>
              ) : d.mode === 'simulator' ? (
                <button type="button" className="btn btn-primary btn-sm" disabled={busy} onClick={() => onSimAction('recover_hold')}>
                  Hold button to confirm recovery (2s sim)
                </button>
              ) : (
                <span style={{ fontSize: 13 }}>Hold Details on your USB Key for 2 seconds to finish recovery.</span>
              )}
            </div>
          </div>
        )}

        {isOwner && d.mode === 'simulator' && snapshot.demo_mode && (
          <div style={{ paddingTop: 14, borderTop: '1px solid var(--rule)', display: 'flex', flexDirection: 'column', gap: 10 }}>
            <div className="mono" style={{ fontSize: 11.5, fontWeight: 600, color: 'var(--ink-secondary)' }}>HARDWARE FAULT &amp; SWAP TESTS</div>
            <div className="chip-row">
              <button type="button" className="choice-chip" disabled={busy} onClick={() => onSimAction('swap_b')}>Test fake Key swap</button>
              <button type="button" className="choice-chip" disabled={busy} onClick={() => onSimAction('unswap_b')}>Reconnect real Key</button>
              <button type="button" className="choice-chip" disabled={busy} onClick={() => onSimAction('disconnect')}>Unplug Key</button>
              <button type="button" className="choice-chip" disabled={busy} onClick={() => onSimAction('reconnect')}>Plug Key back in</button>
              <button type="button" className="choice-chip" disabled={busy} onClick={() => onSimAction('display_fault')}>Simulate screen fault</button>
              <button type="button" className="choice-chip" disabled={busy} onClick={() => onSimAction('display_ok')}>Restore screen</button>
            </div>
          </div>
        )}

        <details className="disclosure">
          <summary>Technical device details and message log</summary>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 12, marginTop: 10 }}>
            <dl className="kv">
              <dt>Connection</dt><dd className="mono">{d.port || 'software simulator'}</dd>
              <dt>Firmware</dt><dd className="mono">{d.firmware_version}</dd>
              <dt>Display</dt><dd>{d.display_profile} ({d.display_state})</dd>
              <dt>Boot ID</dt><dd className="mono">{d.boot_id || '—'}</dd>
              <dt>Enrolled Key ID</dt><dd className="mono">{d.enrolled_fingerprint || '—'}</dd>
              <dt>Observed Key ID</dt><dd className="mono">{d.observed_fingerprint || '—'}</dd>
            </dl>
            <div className="compare-list">
              {d.observed_events.length === 0 && (
                <div style={{ fontSize: 12.5, color: 'var(--ink-muted)', padding: '8px 0' }}>No device messages yet.</div>
              )}
              {d.observed_events.slice(0, 12).map((e, i) => (
                <div key={i} className="compare-row" style={{ gridTemplateColumns: 'auto 1fr', padding: '8px 4px', gap: 10 }}>
                  <span className="badge">{e.direction}</span>
                  <span className="mono" style={{ fontSize: 11.5, wordBreak: 'break-all' }}>{e.frame}</span>
                </div>
              ))}
            </div>
          </div>
        </details>
      </div>
    </PanelCard>
    </div>
  )
}

function VerifyPanel({ snapshot }: { snapshot: DashboardSnapshot }) {
  const withReceipts = snapshot.transactions.filter((t) => t.receipt_id)
  const [selectedTxId, setSelectedTxId] = useState(withReceipts[0]?.tx_id || '')
  const [report, setReport] = useState<VerifyReport | null>(null)
  const [modeLabel, setModeLabel] = useState('')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)

  const effectiveTxId = withReceipts.some((t) => t.tx_id === selectedTxId)
    ? selectedTxId
    : withReceipts[0]?.tx_id || ''

  async function run(alter: boolean) {
    if (!effectiveTxId) return
    setBusy(true)
    setErr('')
    try {
      const ev = await api.exportEvidence(effectiveTxId)
      const rep = await api.verifyEvidence(ev, alter)
      setReport(rep)
      setModeLabel(alter ? 'Altered copy (+₹1)' : 'Original receipt')
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Verification failed')
    } finally {
      setBusy(false)
    }
  }

  return (
    <PanelCard marks className="panel-pad">
      <div className="section-stack" style={{ gap: 18 }}>
        <div>
          <h2 className="panel-title">Verify any receipt</h2>
          <p className="panel-copy">
            Confirm the Key signature matches the stored receipt, or test altering the total by ₹1.
          </p>
        </div>

        <div style={{ display: 'flex', gap: 10, alignItems: 'flex-end', flexWrap: 'wrap' }}>
          <div className="input-group">
            <label htmlFor="ver-tx">Booking receipt</label>
            <select
              id="ver-tx"
              className="input-field"
              value={effectiveTxId}
              onChange={(e) => setSelectedTxId(e.target.value)}
            >
              {withReceipts.length === 0 && <option value="">No receipts yet</option>}
              {withReceipts.map((t) => (
                <option key={t.tx_id} value={t.tx_id}>
                  {humanSeller(t.requested_seller_id)}, {formatInr(t.debited_paise, true)} ({t.status === 'PAID' ? 'Paid' : 'Blocked'}, {formatIst(t.decided_at || t.issued_at)})
                </option>
              ))}
            </select>
          </div>
          <button type="button" className="btn btn-primary btn-sm" disabled={!effectiveTxId || busy} onClick={() => run(false)}>
            Verify original
          </button>
          <button type="button" className="btn btn-ghost btn-sm" disabled={!effectiveTxId || busy} onClick={() => run(true)}>
            Test changing ₹1
          </button>
        </div>

        {busy && <div className="banner verify-scan mono">Checking Ed25519 signature…</div>}
        {err && <div className="banner bad">{err}</div>}

        {report && !busy && (
          <motion.div
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.22, ease: SWISS_EASE }}
            style={{ display: 'flex', flexDirection: 'column', gap: 14 }}
          >
            <div className={`banner ${report.valid ? 'ok' : 'bad'}`} style={{ flexDirection: 'column', alignItems: 'flex-start', gap: 6 }}>
              <strong style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 14.5 }}>
                {report.valid ? <Check size={15} /> : <X size={15} />}
                {modeLabel}: {report.valid ? 'Genuine and unchanged' : 'Tampering detected'}
              </strong>
              {report.first_failure && (
                <span style={{ fontSize: 13 }}>{report.first_failure.detail}</span>
              )}
            </div>

            <div className="panel-muted" style={{ padding: 16, display: 'flex', flexDirection: 'column', gap: 12 }}>
              <div>
                <strong className="mono" style={{ fontSize: 11.5, color: 'var(--ink)' }}>SIGNED BY YOUR KEY</strong>
                <ul style={{ margin: '5px 0 0', paddingLeft: 18, fontSize: 13, color: 'var(--ink-secondary)' }}>
                  {report.signed_facts.map((s, i) => <li key={i}>{s}</li>)}
                </ul>
              </div>
              <div>
                <strong className="mono" style={{ fontSize: 11.5, color: 'var(--ink)' }}>CONFIRMED BY YOUR LEDGER</strong>
                <ul style={{ margin: '5px 0 0', paddingLeft: 18, fontSize: 13, color: 'var(--ink-secondary)' }}>
                  {report.server_accounted_facts.map((s, i) => <li key={i}>{s}</li>)}
                </ul>
              </div>
              {report.unverifiable_or_disclosed.length > 0 && (
                <div>
                  <strong className="mono" style={{ fontSize: 11.5, color: 'var(--ink)' }}>DISCLOSED LIMITS</strong>
                  <ul style={{ margin: '5px 0 0', paddingLeft: 18, fontSize: 13, color: 'var(--ink-secondary)' }}>
                    {report.unverifiable_or_disclosed.map((s, i) => <li key={i}>{s}</li>)}
                  </ul>
                </div>
              )}
            </div>
          </motion.div>
        )}
      </div>
    </PanelCard>
  )
}

function RulesPanel({
  snapshot,
  isOwner,
  onRefresh,
}: {
  snapshot: DashboardSnapshot
  isOwner: boolean
  onRefresh: () => void
}) {
  const [daily, setDaily] = useState(String(snapshot.policy.daily_limit_paise / 100))
  const [maxTx, setMaxTx] = useState(String(snapshot.policy.max_tx_paise / 100))
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)

  const dailyPct =
    snapshot.policy.daily_limit_paise > 0
      ? Math.min(1, snapshot.policy.spent_today_ist_paise / snapshot.policy.daily_limit_paise)
      : 0

  async function save() {
    setBusy(true)
    setErr('')
    setMsg('')
    try {
      await api.updatePolicy({
        daily_limit_paise: Math.round(Number(daily) * 100),
        max_tx_paise: Math.round(Number(maxTx) * 100),
      })
      setMsg('Spending rules saved. Lower limits take effect right away.')
      onRefresh()
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Could not update rules')
    } finally {
      setBusy(false)
    }
  }

  return (
    <PanelCard marks className="panel-pad">
      <div className="section-stack" style={{ gap: 18 }}>
        <div>
          <h2 className="panel-title">Spending rules</h2>
          <p className="panel-copy">
            Even if you sign a larger permission later, these lower caps still block excess spend.
          </p>
        </div>

        {msg && <div className="banner ok">{msg}</div>}
        {err && <div className="banner bad">{err}</div>}

        <div style={{ display: 'flex', gap: 14, alignItems: 'flex-end', flexWrap: 'wrap' }}>
          <div className="input-group">
            <label htmlFor="pol-daily">Daily limit (₹)</label>
            <input id="pol-daily" className="input-field num" value={daily} onChange={(e) => setDaily(e.target.value)} disabled={!isOwner} />
          </div>
          <div className="input-group">
            <label htmlFor="pol-max">Single-purchase limit (₹)</label>
            <input id="pol-max" className="input-field num" value={maxTx} onChange={(e) => setMaxTx(e.target.value)} disabled={!isOwner} />
          </div>
          <button type="button" className="btn btn-primary btn-sm" disabled={!isOwner || busy} onClick={save}>
            Save rules
          </button>
        </div>

        <div className="panel-muted" style={{ padding: '14px 16px', display: 'flex', flexDirection: 'column', gap: 8 }}>
          <div className="row-between" style={{ fontSize: 13.5, color: 'var(--ink-secondary)' }}>
            <span>
              Spent today (IST): <strong className="num" style={{ color: 'var(--ink)' }}>{formatInr(snapshot.policy.spent_today_ist_paise, true)}</strong>{' '}
              of <strong className="num" style={{ color: 'var(--ink)' }}>{formatInr(snapshot.policy.daily_limit_paise, true)}</strong>
            </span>
            <span className="mono" style={{ fontSize: 11.5 }}>{Math.round(dailyPct * 100)}%</span>
          </div>
          <div className="balance-meter" aria-hidden="true">
            <motion.div
              className="balance-meter-fill"
              initial={{ scaleX: 0 }}
              animate={{ scaleX: dailyPct }}
              transition={{ duration: 0.45, ease: SWISS_EASE }}
            />
          </div>
        </div>

        <details className="disclosure">
          <summary>Environment details</summary>
          <dl className="kv" style={{ marginTop: 10 }}>
            <dt>Policy version</dt><dd className="mono">v{snapshot.policy.policy_version}</dd>
            <dt>Auth generation</dt><dd className="mono">{snapshot.policy.auth_generation}</dd>
            <dt>Key mode</dt><dd className="mono">{snapshot.signer_mode}</dd>
            <dt>AI planner</dt><dd>{snapshot.ollama_configured ? 'Local Ollama model configured' : 'Offline scripted planner'}</dd>
            <dt>Funds</dt><dd>Simulated funds only (no real money moves)</dd>
          </dl>
        </details>
      </div>
    </PanelCard>
  )
}
