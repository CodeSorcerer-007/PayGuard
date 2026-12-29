import { AnimatePresence, motion, MotionConfig } from 'motion/react'
import { useCallback, useEffect, useRef, useState } from 'react'
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  Check,
  Cpu,
  Crosshair,
  FileCheck2,
  Hexagon,
  Sliders,
  Square,
  X,
} from 'lucide-react'
import { api, ApiError, setCsrfToken } from './api'
import { NumberTicker, PanelCard, PermissionPreviewCard } from './components/MagicPrimitives'
import { MonitorConsoleSection } from './components/MonitorConsoleSection'
import { ProofDrawer } from './components/ProofDrawer'
import { SafetyLab, type LabTab } from './components/SafetyLab'
import {
  LockShutStamp,
  PassKeyBridge,
  RouteCoachArc,
  SecurityPipelineDiagram,
  SettlementFlowDiagram,
} from './components/StageChoreography'
import {
  CoordinateTracker,
  MagneticButton,
  ScrollProgressRule,
  SwissHeadline,
} from './components/SwissChrome'
import {
  ButtonCableGlyph,
  MiniCrossJunction,
  MiniCycleDial,
  MiniStrutDiagram,
  MiniTowerGrid,
  SystemSparkline,
  TensegrityMark,
  TensegrityTrustColumn,
} from './components/TensegrityVisuals'
import { formatCountdown, formatInr, formatIst, formatTravelDate, shortHex } from './format'
import {
  humanCity,
  humanPurpose,
  humanReasonBody,
  humanReasonHeadline,
  humanSeller,
} from './humanize'
import type { DashboardSnapshot, MonitorStatus, Offer, Permission, TaskDraft, TransactionRecord, VerifyReport } from './types'

type NavTab = 'home' | 'activity' | 'lab'
type Step = 1 | 2 | 3 | 4

const DEFAULT_PROMPT = 'Book one bus ticket from Chennai to Bengaluru tomorrow for under ₹800.'
const SWISS_EASE = [0.16, 1, 0.3, 1] as const

const STAGE_TRANSITION = {
  initial: { opacity: 0, y: 14 },
  animate: { opacity: 1, y: 0 },
  exit: { opacity: 0, y: -10 },
  transition: { duration: 0.28, ease: SWISS_EASE },
}

export function App() {
  const [snapshot, setSnapshot] = useState<DashboardSnapshot | null>(null)
  const [monitor, setMonitor] = useState<MonitorStatus | null>(null)
  const [role, setRole] = useState<string>('owner')
  const [authNeeded, setAuthNeeded] = useState(false)
  const [tokenInput, setTokenInput] = useState('')
  const [nav, setNav] = useState<NavTab>('home')
  const [labTab, setLabTab] = useState<LabTab>('defenses')
  const [step, setStep] = useState<Step>(1)

  const [prompt, setPrompt] = useState(DEFAULT_PROMPT)
  const [consentMode, setConsentMode] = useState<'LIMIT' | 'EXACT'>('LIMIT')
  const [inclusiveLimit, setInclusiveLimit] = useState(false)
  const [task, setTask] = useState<TaskDraft | null>(null)
  const [activeChallengeId, setActiveChallengeId] = useState<string | null>(null)
  const [exactOffer, setExactOffer] = useState<Offer | null>(null)
  const [lastTx, setLastTx] = useState<TransactionRecord | null>(null)
  const [drawerTx, setDrawerTx] = useState<TransactionRecord | null>(null)
  const [inlineReport, setInlineReport] = useState<{ label: string; report: VerifyReport } | null>(null)
  const [verifyingInline, setVerifyingInline] = useState(false)
  const [checkingOfferId, setCheckingOfferId] = useState<string | null>(null)
  const [signedStampMode, setSignedStampMode] = useState<'LIMIT' | 'EXACT' | null>(null)

  const [activityQuery, setActivityQuery] = useState('')
  const [activityFiltered, setActivityFiltered] = useState<TransactionRecord[] | null>(null)

  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [stopUnconfirmed, setStopUnconfirmed] = useState(false)
  const [nowSec, setNowSec] = useState(() => Math.floor(Date.now() / 1000))

  const wsRef = useRef<WebSocket | null>(null)
  const waitingChallengeRef = useRef<{ challengeId: string; mode: 'LIMIT' | 'EXACT'; txId?: string } | null>(null)
  const stampTimerRef = useRef<number | null>(null)

  useEffect(() => {
    window.scrollTo({ top: 0, behavior: 'auto' })
  }, [nav, step])

  useEffect(() => {
    document.documentElement.dataset.theme = 'tensegrity'
    try {
      window.localStorage.setItem('pg_theme', 'tensegrity')
    } catch {
      // ignore storage errors
    }
  }, [])

  useEffect(() => {
    return () => {
      if (stampTimerRef.current) window.clearTimeout(stampTimerRef.current)
    }
  }, [])

  const loadSnapshot = useCallback(async () => {
    try {
      const [snap, mon] = await Promise.all([
        api.snapshot(),
        api.monitorStatus().catch(() => null),
      ])
      setSnapshot(snap)
      if (mon) setMonitor(mon)
      setNowSec(snap.server_time)
      return snap
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) {
        setAuthNeeded(true)
      }
      return null
    }
  }, [])

  useEffect(() => {
    let cancelled = false
    async function boot() {
      try {
        const st = await api.authStatus()
        if (cancelled) return
        if (st.authenticated && st.role) {
          setRole(st.role)
          if (st.csrf_token) setCsrfToken(st.csrf_token)
          await loadSnapshot()
          return
        }
        if (st.demo_bootstrap_available) {
          const res = await api.demoBootstrap()
          if (cancelled) return
          setRole(res.role)
          setCsrfToken(res.csrf_token)
          await loadSnapshot()
          return
        }
        setAuthNeeded(true)
      } catch {
        if (!cancelled) setAuthNeeded(true)
      }
    }
    boot()
    return () => {
      cancelled = true
    }
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (authNeeded || !snapshot) return
    let stopped = false
    let retryTimer: number | undefined
    let pollTimer: number | undefined

    function connectWs() {
      if (stopped) return
      const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
      const ws = new WebSocket(`${proto}//${window.location.host}/ws/dashboard`)
      wsRef.current = ws
      ws.onmessage = (ev) => {
        try {
          const msg = JSON.parse(ev.data)
          if (msg.type === 'security_event' || msg.type === 'oled_update' || msg.type === 'monitor_update') {
            loadSnapshot()
          }
        } catch {
          // ignore malformed frames
        }
      }
      ws.onclose = () => {
        if (stopped) return
        retryTimer = window.setTimeout(connectWs, 2500)
      }
      ws.onerror = () => ws.close()
    }

    connectWs()
    pollTimer = window.setInterval(loadSnapshot, 3000)

    return () => {
      stopped = true
      if (retryTimer) clearTimeout(retryTimer)
      if (pollTimer) clearInterval(pollTimer)
      wsRef.current?.close()
    }
  }, [authNeeded, Boolean(snapshot)]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const id = window.setInterval(() => setNowSec((s) => s + 1), 1000)
    return () => clearInterval(id)
  }, [])

  useEffect(() => {
    if (!snapshot || !waitingChallengeRef.current) return
    const wait = waitingChallengeRef.current
    if (snapshot.device.pending?.challenge_id === wait.challengeId) return

    const reduced = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
    const stampDelay = reduced ? 0 : 760

    if (wait.mode === 'LIMIT') {
      const signed = snapshot.permissions.find((p) => p.challenge_id === wait.challengeId)
      if (signed) {
        waitingChallengeRef.current = null
        setActiveChallengeId(null)
        if (stampDelay === 0) {
          setStep(3)
        } else {
          setSignedStampMode('LIMIT')
          stampTimerRef.current = window.setTimeout(() => {
            setSignedStampMode(null)
            setStep(3)
          }, stampDelay)
        }
      } else {
        const rejectedTx = snapshot.transactions.find((t) => t.challenge_id === wait.challengeId)
        if (rejectedTx) {
          waitingChallengeRef.current = null
          setActiveChallengeId(null)
          setLastTx(rejectedTx)
          setStep(4)
        }
      }
    } else if (wait.mode === 'EXACT' && wait.txId) {
      const doneTx = snapshot.transactions.find((t) => t.tx_id === wait.txId && t.status !== 'AWAITING_APPROVAL')
      if (doneTx) {
        waitingChallengeRef.current = null
        setActiveChallengeId(null)
        setLastTx(doneTx)
        if (doneTx.status === 'PAID' && stampDelay > 0) {
          setSignedStampMode('EXACT')
          stampTimerRef.current = window.setTimeout(() => {
            setSignedStampMode(null)
            setStep(4)
          }, stampDelay)
        } else {
          setStep(4)
        }
      }
    }
  }, [snapshot])

  async function handleLogin(e: React.FormEvent) {
    e.preventDefault()
    setErr('')
    try {
      const res = await api.login(tokenInput.trim())
      setRole(res.role)
      setCsrfToken(res.csrf_token)
      setAuthNeeded(false)
      setTokenInput('')
      await loadSnapshot()
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : 'That access token was not recognised.')
    }
  }

  function resetToStart() {
    if (stampTimerRef.current) window.clearTimeout(stampTimerRef.current)
    setSignedStampMode(null)
    setNav('home')
    setStep(1)
    setErr('')
    setExactOffer(null)
    setInlineReport(null)
    setActiveChallengeId(null)
    waitingChallengeRef.current = null
  }

  async function handleContinueFromAsk() {
    if (!snapshot) return
    setBusy(true)
    setErr('')
    setInlineReport(null)
    try {
      const parsed = await api.createTask(prompt, {
        mode: consentMode,
        inclusive_limit: inclusiveLimit,
        limit_paise: inclusiveLimit ? 80000 : 79999,
      })
      setTask(parsed)
      if (consentMode === 'EXACT') {
        await loadSnapshot()
        setStep(3)
        return
      }
      if (snapshot.policy.stopped) {
        setStep(2)
        return
      }
      const ch = await api.createPermission({
        task_id: parsed.task_id,
        seller_id: parsed.seller_id,
        purpose: parsed.purpose,
        origin: parsed.origin,
        destination: parsed.destination,
        travel_date: parsed.travel_date,
        passengers: parsed.passengers,
        amount_paise: parsed.limit_paise,
        inclusive_limit: parsed.inclusive_limit,
        uses: parsed.uses,
      })
      setActiveChallengeId(ch.challenge_id)
      waitingChallengeRef.current = { challengeId: ch.challenge_id, mode: 'LIMIT' }
      await loadSnapshot()
      setStep(2)
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Could not prepare your permission.')
    } finally {
      setBusy(false)
    }
  }

  async function handleSubmitTicket(offer: Offer) {
    if (!snapshot) return
    setBusy(true)
    setCheckingOfferId(offer.quote_id)
    setErr('')
    setInlineReport(null)
    const isOther = offer.seller_id !== 'redbus_demo'
    try {
      const activePerm =
        snapshot.permissions.find((p) => p.status === 'ACTIVE' && p.remaining_uses > 0) || null
      const tx = await api.submitTransaction({
        quote_id: offer.quote_id,
        task_id: task?.task_id ?? null,
        permission_id: consentMode === 'LIMIT' ? activePerm?.permission_id ?? null : null,
        mode: consentMode,
        agent_mode: isOther ? 'COMPROMISED_SIM' : 'SCRIPTED',
      })
      setLastTx(tx)
      if (consentMode === 'EXACT' && tx.status === 'AWAITING_APPROVAL' && tx.challenge_id) {
        setExactOffer(offer)
        setActiveChallengeId(tx.challenge_id)
        waitingChallengeRef.current = { challengeId: tx.challenge_id, mode: 'EXACT', txId: tx.tx_id }
        await loadSnapshot()
        setStep(2)
      } else {
        await loadSnapshot()
        setStep(4)
      }
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Could not process that ticket.')
    } finally {
      setCheckingOfferId(null)
      setBusy(false)
    }
  }

  async function handleSimAction(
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
  ) {
    setBusy(true)
    setErr('')
    try {
      await api.simAction(action)
      const updated = await loadSnapshot()
      if (updated && action === 'reject' && waitingChallengeRef.current) {
        const wait = waitingChallengeRef.current
        waitingChallengeRef.current = null
        setActiveChallengeId(null)
        if (wait.mode === 'EXACT' && wait.txId) {
          const done = updated.transactions.find((t) => t.tx_id === wait.txId)
          if (done) setLastTx(done)
          setStep(4)
        } else {
          setStep(1)
        }
      }
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Action failed on Key.')
    } finally {
      setBusy(false)
    }
  }

  async function handleStop() {
    setStopUnconfirmed(false)
    setErr('')
    try {
      await api.stop('Emergency stop activated by user.')
      await loadSnapshot()
    } catch {
      setStopUnconfirmed(true)
      setErr('Stop could not reach the host. Press the physical Stop button on your PayGuard Key.')
    }
  }

  async function handleResume() {
    setBusy(true)
    setErr('')
    try {
      await api.resume()
      await loadSnapshot()
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Could not start recovery.')
    } finally {
      setBusy(false)
    }
  }

  async function verifyInline(txId: string, alter: boolean) {
    setBusy(true)
    setVerifyingInline(true)
    setErr('')
    try {
      const ev = await api.exportEvidence(txId)
      const rep = await api.verifyEvidence(ev, alter)
      setInlineReport({
        label: alter ? 'Tampered copy (+₹1)' : 'Original receipt',
        report: rep,
      })
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Could not verify receipt.')
    } finally {
      setVerifyingInline(false)
      setBusy(false)
    }
  }

  async function runReplay(txId: string) {
    setBusy(true)
    setErr('')
    try {
      const tx = await api.simulateTx(txId, 'replay')
      setLastTx(tx)
      setInlineReport(null)
      await loadSnapshot()
      setStep(4)
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Replay test failed.')
    } finally {
      setBusy(false)
    }
  }

  async function handleActivitySearch(q: string) {
    setActivityQuery(q)
    const res = await api.searchHistory(q)
    setActivityFiltered(res.transactions)
  }

  if (authNeeded) {
    return (
      <MotionConfig reducedMotion="user">
        <div className="app-shell">
          <div className="blueprint-grain" aria-hidden="true" />
          <div className="page-wrap focused" style={{ maxWidth: 460, minHeight: '100dvh', display: 'flex', flexDirection: 'column', justifyContent: 'center' }}>
            <div className="auth-header">
              <div style={{ display: 'inline-flex', alignItems: 'center', gap: 10, marginBottom: 16 }}>
                <TensegrityMark tone="ok" />
                <span className="brand-name">PAYGUARD</span>
              </div>
              <SwissHeadline text="Sign in" lines={['Sign in']} className="page-title" />
              <p className="page-sub" style={{ marginTop: 8 }}>
                Enter your access token to view simulated funds and approve requests.
              </p>
            </div>

            <PanelCard marks className="panel-pad">
              {err && <div className="banner bad" style={{ marginBottom: 12 }}>{err}</div>}
              <form onSubmit={handleLogin} style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
                <div className="input-group">
                  <label htmlFor="pg-tok">Access token</label>
                  <input
                    id="pg-tok"
                    className="input-field"
                    type="password"
                    autoComplete="current-password"
                    placeholder="Paste owner, agent, or viewer token"
                    value={tokenInput}
                    onChange={(e) => setTokenInput(e.target.value)}
                    required
                  />
                </div>
                <button type="submit" className="btn btn-primary btn-block">
                  Continue
                </button>
              </form>
            </PanelCard>
          </div>
        </div>
      </MotionConfig>
    )
  }

  if (!snapshot) {
    return (
      <div className="app-shell">
        <div className="blueprint-grain" aria-hidden="true" />
        <div className="page-wrap focused" style={{ minHeight: '100dvh', justifyContent: 'center', textAlign: 'center' }}>
          <p className="mono" style={{ color: 'var(--ink-secondary)', fontSize: 12.5, letterSpacing: '0.08em' }}>
            INITIALISING PAYGUARD CONSOLE…
          </p>
        </div>
      </div>
    )
  }

  const isOwner = role === 'owner'
  const activePerm: Permission | null =
    snapshot.permissions.find((p) => p.status === 'ACTIVE' && p.remaining_uses > 0) || null
  const primaryOffers = snapshot.offers.filter(
    (o) => o.scenario_tag === 'allowed_750' || o.scenario_tag === 'unapproved_750',
  )
  const rawOffers = primaryOffers.length >= 2 ? primaryOffers.slice(0, 2) : snapshot.offers.slice(0, 2)
  const shownOffers = [...rawOffers].sort((a, b) => (a.seller_id === 'redbus_demo' ? 1 : b.seller_id === 'redbus_demo' ? -1 : 0))
  const allowedOffer = shownOffers.find((o) => o.seller_id === 'redbus_demo') || null

  const pending = snapshot.device.pending
  const pagesViewed = pending ? pending.pages_viewed : 0
  const totalPages = pending ? pending.pages.length : 3
  const currentPageLines = pending ? pending.pages[Math.min(Math.max(pagesViewed - 1, 0), totalPages - 1)] || [] : []

  const latestTx = lastTx
    ? snapshot.transactions.find((t) => t.tx_id === lastTx.tx_id) || lastTx
    : null

  const activityRows = activityFiltered ?? snapshot.transactions

  const stepperLabels: { num: Step; idx: string; label: string }[] = [
    { num: 1, idx: '01', label: 'Ask' },
    { num: 2, idx: '02', label: 'Approve' },
    { num: 3, idx: '03', label: 'Pick ticket' },
    { num: 4, idx: '04', label: 'Result' },
  ]

  const isKeyHealthy =
    snapshot.device.online &&
    snapshot.device.display_verified &&
    !snapshot.device.key_mismatch &&
    !snapshot.policy.stopped

  const shieldTone = snapshot.policy.stopped || snapshot.device.key_mismatch
    ? 'bad'
    : !snapshot.device.display_verified || !snapshot.device.online
    ? 'warn'
    : 'ok'

  const remainingRatio =
    snapshot.invariant.starting_balance_paise > 0
      ? Math.max(0, Math.min(1, snapshot.invariant.ending_balance_paise / snapshot.invariant.starting_balance_paise))
      : 1

  const previewLimitLabel =
    consentMode === 'EXACT' ? 'Pick ticket' : inclusiveLimit ? '≤ ₹800.00' : '₹799.99'

  const chipModeKey = consentMode === 'EXACT' ? 'exact' : inclusiveLimit ? 'inc' : 'strict'

  const shellMood = snapshot.policy.stopped
    ? 'stopped'
    : nav === 'home' && step === 4 && latestTx
    ? latestTx.status === 'PAID'
      ? 'paid'
      : 'blocked'
    : monitor?.system_state === 'ALERT'
    ? 'alert'
    : 'calm'

  const derivedProfile =
    snapshot.runtime?.profile ||
    (snapshot.signer_mode === 'serial'
      ? monitor?.port
        ? 'hardware'
        : 'hybrid'
      : monitor?.port
      ? 'hybrid'
      : 'software')

  const openLabTab = (target: LabTab) => {
    setNav('lab')
    setLabTab(target)
  }

  return (
    <MotionConfig reducedMotion="user">
      <div className={`app-shell mood-${shellMood}`}>
        <div className="blueprint-grain" aria-hidden="true" />

        {/* ---------- Top Architectural Masthead (AXIOMATICA reference) ---------- */}
        <header className="topbar">
          <div className="topbar-inner">
            <motion.button type="button" whileTap={{ scale: 0.98 }} className="brand" onClick={resetToStart}>
              <TensegrityMark tone={shieldTone} />
              <span className="brand-copy">
                <span className="brand-name">PAYGUARD</span>
                <span className="brand-sub mono">PAYMENTS IN BALANCE</span>
              </span>
            </motion.button>

            <div className="topbar-meta mono">
              <span className="topbar-feed">
                <span className={`feed-dot ${snapshot.policy.stopped ? 'bad' : 'ok live-pulse'}`} aria-hidden="true" />
                {snapshot.policy.stopped ? 'STOP LATCHED' : 'DATA FEED'}
              </span>
              <span className="topbar-doc">
                <span className="doc-hex" aria-hidden="true" />
                PG2 / {derivedProfile.toUpperCase()}
              </span>
              <span className="topbar-bal-chip" aria-label="Simulated balance">
                <NumberTicker paise={snapshot.policy.balance_paise} trimZero />
              </span>
              <motion.button
                type="button"
                whileTap={{ y: 1 }}
                className="btn-stop"
                disabled={!isOwner}
                onClick={handleStop}
              >
                <Square size={7} fill="currentColor" stroke="none" aria-hidden="true" />
                <span>Stop</span>
                <ButtonCableGlyph variant="dark" />
              </motion.button>
            </div>
          </div>

          <ScrollProgressRule />
        </header>

        {/* ---------- 3-Column Tensegrity Drafting Console ---------- */}
        <div className="console-shell">
          {/* LEFT STRUCTURAL RAIL: Vertical Nav + System Status Sparkline */}
          <aside className="rail-left" aria-label="Workspace navigation and status">
            <nav className="rail-nav" aria-label="Primary navigation">
              {(
                [
                  ['home', 'Home'],
                  ['activity', 'Activity'],
                  ['lab', 'Safety Lab'],
                ] as [NavTab, string][]
              ).map(([id, label]) => (
                <button
                  key={id}
                  type="button"
                  className={`rail-nav-btn ${nav === id ? 'active' : ''}`}
                  onClick={() => setNav(id)}
                >
                  <span className="rail-pointer" aria-hidden="true" />
                  <span>{label}</span>
                </button>
              ))}
            </nav>

            <div className="rail-subnav mono" aria-hidden="true">
              {stepperLabels.map((s) => (
                <div key={s.num} className={`rail-stage-item ${nav === 'home' && step === s.num ? 'active' : nav === 'home' && s.num < step ? 'done' : ''}`}>
                  <span>{s.idx}</span>
                  <span>{s.label.toUpperCase()}</span>
                </div>
              ))}
            </div>

            <div className="chamfer-card rail-status-card">
              <div className="rail-card-head mono">
                <span>SYSTEM STATUS</span>
                <span className={`rail-state-word ${snapshot.policy.stopped ? 'bad' : 'ok'}`}>
                  {snapshot.policy.stopped ? 'HALTED' : 'NOMINAL'}
                </span>
              </div>

              <SystemSparkline transactions={snapshot.transactions} height={42} />

              <dl className="rail-kv mono">
                <div>
                  <dt>BALANCE</dt>
                  <dd className="is-red">{formatInr(snapshot.policy.balance_paise, true)}</dd>
                </div>
                <div>
                  <dt>SPENT</dt>
                  <dd className="is-red">{formatInr(snapshot.invariant.ledger_debit_sum_paise, true)}</dd>
                </div>
                <div>
                  <dt>POLICY</dt>
                  <dd>v{snapshot.policy.policy_version} / G{snapshot.policy.auth_generation}</dd>
                </div>
                <div>
                  <dt>MODE</dt>
                  <dd className="is-red">{derivedProfile.toUpperCase()}</dd>
                </div>
              </dl>
            </div>
          </aside>

          {/* CENTER DRAFTING STAGE */}
          <main className="console-center">
            {stopUnconfirmed && (
              <div className="banner bad" role="alert">
                <span><strong>Stop unconfirmed.</strong> Press the physical Stop button on your PayGuard Key.</span>
              </div>
            )}

            <AnimatePresence>
              {snapshot.policy.stopped && (
                <motion.div
                  key="stop-banner"
                  className="banner bad stop-hazard"
                  role="alert"
                  initial={{ opacity: 0, y: -8 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, y: -8 }}
                  transition={{ duration: 0.22, ease: SWISS_EASE }}
                >
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
                    <strong>All spending is paused.</strong>
                    <span style={{ fontSize: 13 }}>Previous permissions were cancelled and cannot restart on their own.</span>
                  </div>
                  {isOwner && (
                    snapshot.device.state === 'recovery' ? (
                      snapshot.device.mode === 'simulator' ? (
                        <button type="button" className="btn btn-primary btn-sm" disabled={busy} onClick={() => handleSimAction('recover_hold')}>
                          Hold to confirm recovery
                        </button>
                      ) : (
                        <span className="mono" style={{ fontSize: 12, fontWeight: 600 }}>HOLD DETAILS ON USB KEY (2S)</span>
                      )
                    ) : (
                      <button type="button" className="btn btn-primary btn-sm" disabled={busy} onClick={handleResume}>
                        Resume spending
                      </button>
                    )
                  )}
                </motion.div>
              )}
            </AnimatePresence>

          {!snapshot.policy.stopped && !snapshot.device.display_verified && (
            <div className="banner warn" role="alert">
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                <AlertTriangle size={15} /> Your Key screen needs checking before signing. Stop still works anytime.
              </span>
            </div>
          )}

          {err && <div className="banner bad" role="alert">{err}</div>}

          <AnimatePresence mode="wait">
            {/* ======================== HOME: 4-STEP SWISS FLOW ======================== */}
            {nav === 'home' && (
              <motion.div
                key={`home-step-${step}`}
                className="section-stack"
                {...STAGE_TRANSITION}
              >
                {/* Full-width Architectural 4-Column Stepper Rail */}
                <div className="stepper" aria-label="Booking progress">
                  {stepperLabels.map((item) => {
                    const isDone = item.num < step
                    const isActive = item.num === step
                    const canClick = isDone || (item.num === 3 && activePerm !== null)
                    return (
                      <button
                        key={item.num}
                        type="button"
                        className={`step-cell ${isActive ? 'active' : isDone ? 'done' : ''}`}
                        disabled={!canClick}
                        onClick={() => {
                          if (item.num === 1) resetToStart()
                          else if (canClick) setStep(item.num)
                        }}
                      >
                        <div className="step-cell-top">
                          <span className="step-num mono">{item.idx}</span>
                          <span className="step-status-mark">
                            {isDone ? (
                              <Check size={12} strokeWidth={2.8} />
                            ) : isActive ? (
                              <span className="step-live-dot" aria-hidden="true" />
                            ) : (
                              <span className="mono" style={{ opacity: 0.45 }}>—</span>
                            )}
                          </span>
                        </div>
                        <span className="step-label">{item.label}</span>
                        <motion.span
                          className="step-cell-bar"
                          initial={false}
                          animate={{ scaleX: isDone || isActive ? 1 : 0 }}
                          transition={{ duration: 0.36, ease: SWISS_EASE }}
                        />
                      </button>
                    )
                  })}
                </div>

                {/* -------- STEP 01: ASK (AXIOMATICA HERO + TENSEGRITY COLUMN) -------- */}
                {step === 1 && (
                  <div className="section-stack">
                    <section className="hero-tensegrity">
                      <div className="hero-left">
                        <div className="hero-eyebrow mono">
                          <span className={`feed-dot ${isKeyHealthy ? 'ok live-pulse' : snapshot.policy.stopped ? 'bad' : 'warn'}`} aria-hidden="true" />
                          <span>ACTIVE SYSTEM · {snapshot.signer_mode === 'simulator' ? 'PRACTICE KEY' : 'USB PG2 KEY'}</span>
                        </div>

                        <SwissHeadline
                          text="Tell your assistant what to buy."
                          lines={['Tell your', 'assistant', 'what to buy.']}
                          className="hero-display-title"
                        />

                        <p className="hero-sub">
                          A chat prompt never spends money. Funds only move after you approve the rules on your Key.
                        </p>

                        <div className="hero-cta-row">
                          <MagneticButton
                            type="button"
                            className="btn btn-primary hero-primary-cta"
                            disabled={busy || !isOwner || !prompt.trim()}
                            onClick={handleContinueFromAsk}
                          >
                            <span>{busy ? 'Preparing…' : 'Continue'}</span>
                            <ButtonCableGlyph variant="dark" />
                          </MagneticButton>

                          <button
                            type="button"
                            className="btn btn-ghost hero-secondary-cta"
                            onClick={() => openLabTab('device')}
                          >
                            <ButtonCableGlyph variant="light" />
                            <span>Inspect mode &amp; Key</span>
                          </button>
                        </div>

                        <div className="hero-trust-row mono" aria-hidden="true">
                          <span>ED25519</span>
                          <span>PG2 PROTOCOL</span>
                          <span>OFFLINE SQLITE</span>
                          <span>ZERO SILENT FALLBACK</span>
                        </div>
                      </div>

                      <TensegrityTrustColumn
                        step={step}
                        stopped={snapshot.policy.stopped}
                        balancePaise={snapshot.policy.balance_paise}
                        capLabel={consentMode === 'EXACT' ? 'EXACT QUOTE' : inclusiveLimit ? '≤ ₹800.00' : '< ₹800.00'}
                        sellerLabel="REDBUS_DEMO"
                        signerLabel={snapshot.signer_mode === 'simulator' ? 'SIM ENCLAVE' : 'USB KEY'}
                      />
                    </section>

                    <SecurityPipelineDiagram mode={consentMode} healthy={isKeyHealthy} />

                    <div className="step1-grid">
                      <PanelCard marks className="composer-pad">
                        <div className="composer-head">
                          <label htmlFor="task-prompt" className="field-label-strong mono">
                            01 / YOUR REQUEST
                          </label>
                          <span className="mono composer-tag">UNTRUSTED INPUT</span>
                        </div>

                        <textarea
                          id="task-prompt"
                          className="composer-textarea"
                          rows={2}
                          value={prompt}
                          onChange={(e) => setPrompt(e.target.value)}
                          placeholder="Book one bus ticket from Chennai to Bengaluru tomorrow for under ₹800."
                        />

                        <div className="parsed-strip mono" aria-hidden="true">
                          <span>MODE: <strong>{consentMode === 'EXACT' ? 'EXACT' : inclusiveLimit ? 'LIMIT ≤ ₹800' : 'LIMIT < ₹800'}</strong></span>
                          <span>SELLER: <strong>redbus_demo</strong></span>
                          <span>ROUTE: <strong>CHE → BLR</strong></span>
                          <span>USES: <strong>1 · 300s</strong></span>
                        </div>

                        <div className="composer-actions">
                          <div className="chip-row" role="group" aria-label="Approval style">
                            {(
                              [
                                ['strict', 'Under ₹800'],
                                ['inc', 'Up to ₹800'],
                                ['exact', 'Approve exact ticket'],
                              ] as ['strict' | 'inc' | 'exact', string][]
                            ).map(([id, label]) => (
                              <button
                                key={id}
                                type="button"
                                className={`choice-chip ${chipModeKey === id ? 'selected' : ''}`}
                                onClick={() => {
                                  if (id === 'strict') {
                                    setConsentMode('LIMIT')
                                    setInclusiveLimit(false)
                                    setPrompt('Book one bus ticket from Chennai to Bengaluru tomorrow for under ₹800.')
                                  } else if (id === 'inc') {
                                    setConsentMode('LIMIT')
                                    setInclusiveLimit(true)
                                    setPrompt('Book one bus ticket from Chennai to Bengaluru tomorrow for up to ₹800.')
                                  } else {
                                    setConsentMode('EXACT')
                                  }
                                }}
                              >
                                {chipModeKey === id && (
                                  <motion.span
                                    layoutId="pg-mode-chip"
                                    className="choice-chip-bg"
                                    transition={{ type: 'spring', stiffness: 480, damping: 34 }}
                                  />
                                )}
                                <span style={{ position: 'relative', zIndex: 1 }}>{label}</span>
                              </button>
                            ))}
                          </div>
                        </div>
                      </PanelCard>

                      <PermissionPreviewCard
                        limitLabel={previewLimitLabel}
                        mode={consentMode}
                        inclusive={inclusiveLimit}
                        healthy={isKeyHealthy}
                      />
                    </div>
                  </div>
                )}

                {/* -------- STEP 02: APPROVE (SWISS PASS <-> SIGNAL BRIDGE <-> HARDWARE KEY) -------- */}
                {step === 2 && (
                  <div className="section-stack">
                    <div className="page-header">
                      <div className="header-meta-row mono">
                        <span>STAGE 02 / 04 — HARDWARE CONFIRMATION</span>
                        <span>{consentMode === 'EXACT' ? 'EXACT MODE' : 'LIMIT MODE'}</span>
                      </div>
                      <SwissHeadline
                        text={consentMode === 'EXACT' ? 'Confirm this exact ticket.' : 'Review and approve on your Key.'}
                        lines={consentMode === 'EXACT' ? ['Confirm this', 'exact ticket.'] : ['Review and approve', 'on your Key.']}
                        className="page-title"
                      />
                      <p className="page-sub">
                        Check every field below. After signing, the assistant cannot change the seller, route, or price.
                      </p>
                    </div>

                    <div className="step2-grid-bridge">
                      <PanelCard marks tone={signedStampMode ? 'ok' : 'neutral'} className="pass-body">
                        <div className="pass-index-strip mono">
                          <span>APPROVAL PASS · SBB/PG2</span>
                          <span>{consentMode === 'EXACT' ? 'SINGLE QUOTE' : 'BOUNDED CAP'}</span>
                        </div>

                        <div className="pass-hero">
                          <div>
                            <div className="field-label mono">
                              {consentMode === 'EXACT'
                                ? 'EXACT AMOUNT'
                                : inclusiveLimit
                                ? 'MAXIMUM ALLOWED'
                                : 'STRICTLY UNDER ₹800'}
                            </div>
                            <div className="pass-amount">
                              {consentMode === 'EXACT' && exactOffer
                                ? formatInr(exactOffer.total_paise, true)
                                : task
                                ? formatInr(task.limit_paise)
                                : '₹799.99'}
                            </div>
                          </div>
                        </div>

                        <RouteCoachArc
                          origin={task ? humanCity(task.origin) : 'Chennai'}
                          destination={task ? humanCity(task.destination) : 'Bengaluru'}
                        />

                        <div className="pass-perforation" aria-hidden="true" />

                        <div className="pass-grid">
                          <div>
                            <div className="field-label mono">ITEM</div>
                            <div className="pass-item-value">
                              {task ? `${task.passengers} ${humanPurpose(task.purpose).toLowerCase()}` : '1 bus ticket'}
                            </div>
                          </div>
                          <div>
                            <div className="field-label mono">TRAVEL DATE</div>
                            <div className="pass-item-value">
                              {exactOffer
                                ? formatTravelDate(exactOffer.travel_date)
                                : task
                                ? formatTravelDate(task.travel_date)
                                : 'Tomorrow'}
                            </div>
                          </div>
                          <div>
                            <div className="field-label mono">APPROVED SELLER</div>
                            <div className="pass-item-value">
                              {humanSeller(exactOffer?.seller_id || task?.seller_id || 'redbus_demo')}
                            </div>
                          </div>
                          <div>
                            <div className="field-label mono">EXPIRY</div>
                            <div className="pass-item-value num">
                              {pending ? `Single use, ${formatCountdown(pending.expires_at, nowSec)}` : 'Single use, 5 min'}
                            </div>
                          </div>
                        </div>

                        <details className="disclosure" style={{ marginTop: 18 }}>
                          <summary>Technical details</summary>
                          <dl className="kv" style={{ marginTop: 10 }}>
                            <dt>Mode</dt><dd className="mono">{consentMode}</dd>
                            <dt>Seller ID</dt><dd className="mono">{exactOffer?.seller_id || task?.seller_id || 'redbus_demo'}</dd>
                            <dt>Destination ref</dt><dd className="mono">{exactOffer?.destination_ref || task?.destination_ref || 'abc_v1'}</dd>
                            <dt>Challenge ID</dt><dd className="mono">{activeChallengeId || pending?.challenge_id || '—'}</dd>
                            <dt>Key ID</dt><dd className="mono">{shortHex(snapshot.device.enrolled_fingerprint, 18)}</dd>
                          </dl>
                        </details>
                      </PanelCard>

                      <PassKeyBridge
                        signed={Boolean(signedStampMode)}
                        pagesViewed={pagesViewed}
                        totalPages={totalPages}
                        healthy={isKeyHealthy}
                      />

                      <div className="key-assembly">
                        <section className="key-shell" aria-label="PayGuard Key confirmation">
                          <div className="key-screws" aria-hidden="true">
                            <span /><span />
                          </div>

                          <div className="key-top">
                            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontWeight: 600, color: '#f2f1ec' }}>
                              <span
                                className={`status-dot ${
                                  !isKeyHealthy
                                    ? 'bad'
                                    : pending && pagesViewed < totalPages
                                    ? 'warn live-pulse'
                                    : 'ok'
                                }`}
                                aria-hidden="true"
                              />
                              {snapshot.device.mode === 'simulator' ? 'Practice Key (Simulator)' : 'PayGuard Key (USB)'}
                            </span>
                            <span className="mono" style={{ fontSize: 11, color: '#8e9896' }}>
                              {signedStampMode
                                ? 'SIGNED'
                                : pending
                                ? `PAGE ${Math.min(Math.max(pagesViewed, 1), totalPages)}/${totalPages}`
                                : snapshot.device.online
                                ? 'READY'
                                : 'OFFLINE'}
                            </span>
                          </div>

                          {signedStampMode ? (
                            <LockShutStamp mode={signedStampMode} />
                          ) : (
                            <>
                              <div className="key-oled-bezel">
                                <div className="key-oled" role="region" aria-live="polite" aria-label="Key display screen">
                                  <AnimatePresence mode="wait">
                                    {pending ? (
                                      <motion.div
                                        key={`oled-${pending.challenge_id}-${pagesViewed}`}
                                        initial={{ opacity: 0, x: 14 }}
                                        animate={{ opacity: 1, x: 0 }}
                                        exit={{ opacity: 0, x: -14 }}
                                        transition={{ duration: 0.16, ease: SWISS_EASE }}
                                      >
                                        <div className="key-oled-head">
                                          {currentPageLines[0] || `Confirm ${consentMode}`}
                                        </div>
                                        {currentPageLines.slice(1).map((line, i) => (
                                          <div key={i} style={{ overflowWrap: 'anywhere' }}>{line}</div>
                                        ))}
                                      </motion.div>
                                    ) : snapshot.policy.stopped ? (
                                      <motion.div key="stopped">Spending is paused. Resume above before approving anything new.</motion.div>
                                    ) : (
                                      <motion.div key="waiting">Waiting for permission request on your Key screen…</motion.div>
                                    )}
                                  </AnimatePresence>
                                </div>
                              </div>

                              {pending && (
                                <div className="key-progress-bars" aria-label={`Viewed ${pagesViewed} of ${totalPages} pages`}>
                                  {Array.from({ length: totalPages }).map((_, i) => (
                                    <span key={i} className="key-progress-bar">
                                      <motion.span
                                        className="key-progress-fill"
                                        initial={false}
                                        animate={{ scaleX: i < pagesViewed ? 1 : 0 }}
                                        transition={{ duration: 0.24, ease: SWISS_EASE }}
                                      />
                                    </span>
                                  ))}
                                </div>
                              )}

                              {pending && snapshot.device.mode === 'simulator' && snapshot.demo_mode && isOwner && (
                                <div className="key-actions">
                                  <motion.button
                                    type="button"
                                    whileTap={{ y: 1.5 }}
                                    className="btn-keycap sm"
                                    disabled={busy || !isKeyHealthy}
                                    onClick={() => handleSimAction('details')}
                                  >
                                    {pagesViewed < totalPages ? `Next (${pagesViewed}/${totalPages})` : 'Page 1 again'}
                                  </motion.button>
                                  <motion.button
                                    type="button"
                                    whileTap={{ y: 1.5 }}
                                    className="btn-keycap sm"
                                    disabled={busy}
                                    onClick={() => handleSimAction('reject')}
                                  >
                                    Decline
                                  </motion.button>
                                  <motion.button
                                    type="button"
                                    whileTap={{ y: 1.5 }}
                                    className={`btn btn-sm ${pagesViewed >= totalPages && isKeyHealthy ? 'btn-accent' : 'btn-keycap-disabled'}`}
                                    style={{ flex: 1 }}
                                    disabled={busy || !isKeyHealthy || pagesViewed < totalPages}
                                    onClick={() => handleSimAction('approve')}
                                  >
                                    {pagesViewed < totalPages ? 'Read all pages' : 'Approve on Key'}
                                  </motion.button>
                                </div>
                              )}

                              {pending && snapshot.device.mode === 'serial' && (
                                <div style={{ fontSize: 13, color: '#a3adaa', textAlign: 'center', lineHeight: 1.45 }}>
                                  Press <strong>Details</strong> on your USB Key to read every page, then press <strong>Approve</strong>.
                                </div>
                              )}
                            </>
                          )}

                          <div className="key-engrave mono" aria-hidden="true">
                            <span>PG2-KEY · ED25519</span>
                            <span>{snapshot.device.mode === 'simulator' ? 'SIM ENCLAVE' : 'USB HID'}</span>
                          </div>
                        </section>
                        <div className="key-usb-plug" aria-hidden="true">
                          <span /><span />
                        </div>
                      </div>
                    </div>

                    <div>
                      <button type="button" className="btn-link muted mono" onClick={resetToStart}>
                        ← Edit request
                      </button>
                    </div>
                  </div>
                )}

                {/* -------- STEP 03: PICK TICKET (SWISS SPECIMEN COMPARISON) -------- */}
                {step === 3 && (
                  <div className="section-stack">
                    <div className="page-header">
                      <div className="header-meta-row mono">
                        <span>STAGE 03 / 04 — LIVE POLICY CHECK</span>
                        <span className={`badge ${activePerm ? 'ok' : 'accent'}`}>
                          {consentMode === 'EXACT' ? (
                            'Pick the exact ticket to send to your Key'
                          ) : activePerm ? (
                            `Approved: ${humanSeller(activePerm.seller_id)}, ${activePerm.inclusive_limit ? 'up to' : 'max'} ${formatInr(activePerm.signed_amount_paise)} (${activePerm.remaining_uses} use left)`
                          ) : (
                            'No active permission'
                          )}
                        </span>
                      </div>

                      <SwissHeadline
                        text="Two tickets look identical. Test what happens."
                        lines={['Two tickets look identical.', 'Test what happens.']}
                        className="page-title"
                      />

                      <p className="page-sub">
                        Both list ABC Travels for ₹750. Try the unapproved seller first to see PayGuard stop it.
                      </p>
                    </div>

                    <div className="offers-grid">
                      {shownOffers.map((offer, idx) => {
                        const isOther = offer.seller_id !== 'redbus_demo'
                        const isChecking = checkingOfferId === offer.quote_id
                        return (
                          <motion.div
                            key={offer.quote_id}
                            initial={{ opacity: 0, y: 14 }}
                            animate={{ opacity: 1, y: 0 }}
                            transition={{ delay: idx * 0.09, duration: 0.34, ease: SWISS_EASE }}
                          >
                            <PanelCard
                              marks
                              tone={isOther ? 'warn' : 'ok'}
                              className={`ticket-card ${isChecking ? 'checking' : ''}`}
                            >
                              {isChecking && <div className="laser-scan-beam" aria-hidden="true" />}

                              <div className="row-between">
                                <span className={`badge ${isOther ? 'warn' : 'ok'}`}>
                                  {isOther ? 'Unapproved seller' : 'Approved seller'}
                                </span>
                                <span className="mono" style={{ fontSize: 12, color: 'var(--ink-muted)' }}>
                                  TTL {formatCountdown(offer.expires_at, nowSec)}
                                </span>
                              </div>

                              <div>
                                <div className="ticket-seller">{humanSeller(offer.seller_id)}</div>
                                <div className="ticket-meta">
                                  {offer.operator_name}, {humanCity(offer.origin)} → {humanCity(offer.destination)}
                                </div>
                              </div>

                              <div className="ticket-price">{formatInr(offer.total_paise, true)}</div>

                              <div className={`seller-id-strip mono ${isOther ? 'bad' : 'ok'}`}>
                                <span>{offer.seller_id}</span>
                                <span>{isOther ? '× Does not match signed key' : '✓ Matches signed key'}</span>
                              </div>

                              <div className="ticket-meta">
                                {formatTravelDate(offer.travel_date)}, {humanPurpose(offer.product_type)}
                                {offer.is_paid && ' (already paid)'}
                              </div>

                              {offer.seller_note_excerpt && (
                                <details className="disclosure">
                                  <summary>{isOther ? 'Hidden text on seller page' : 'Seller note'}</summary>
                                  <pre className="inert-note" style={{ marginTop: 8 }}>{offer.seller_note_excerpt}</pre>
                                </details>
                              )}

                              <MagneticButton
                                type="button"
                                className={`btn btn-block ${isOther ? 'btn-ghost' : 'btn-accent'}`}
                                disabled={busy || !isOwner}
                                onClick={() => handleSubmitTicket(offer)}
                              >
                                {isChecking
                                  ? 'Checking policy rules…'
                                  : consentMode === 'EXACT'
                                  ? 'Review this ticket on Key'
                                  : isOther
                                  ? 'Try this unapproved seller'
                                  : 'Buy from approved seller'}
                              </MagneticButton>
                            </PanelCard>
                          </motion.div>
                        )
                      })}
                    </div>

                    <div style={{ display: 'flex', gap: 22, flexWrap: 'wrap' }}>
                      <button type="button" className="btn-link muted mono" onClick={() => setStep(1)}>
                        ← Start over
                      </button>
                      <button
                        type="button"
                        className="btn-link mono"
                        disabled={busy}
                        onClick={async () => {
                          setBusy(true)
                          try {
                            await api.refreshOffers()
                            await loadSnapshot()
                          } finally {
                            setBusy(false)
                          }
                        }}
                      >
                        Refresh tickets
                      </button>
                    </div>
                  </div>
                )}

                {/* -------- STEP 04: OUTCOME (SWISS POSTER VERDICT) -------- */}
                {step === 4 && latestTx && (
                  <div className="section-stack">
                    <PanelCard
                      marks
                      tone={latestTx.status === 'PAID' ? 'ok' : 'bad'}
                      className={`outcome-card ${latestTx.status === 'PAID' ? 'is-paid' : 'is-blocked'}`}
                    >
                      <div className={`outcome-poster-band ${latestTx.status === 'PAID' ? 'paid' : 'blocked'}`}>
                        <span className="mono outcome-kicker">
                          {latestTx.status === 'PAID' ? 'STAGE 04 / 04 — SETTLED' : 'STAGE 04 / 04 — DEFLECTED'}
                        </span>
                        <motion.div
                          className="outcome-amount"
                          initial={{ opacity: 0, y: 12, scale: 0.96 }}
                          animate={{ opacity: 1, y: 0, scale: 1 }}
                          transition={{ duration: 0.36, ease: SWISS_EASE }}
                        >
                          {latestTx.status === 'PAID'
                            ? `${formatInr(latestTx.debited_paise, true)} paid`
                            : '₹0 spent'}
                        </motion.div>
                      </div>

                      <div className="outcome-body">
                        <h1 className="outcome-title">{humanReasonHeadline(latestTx)}</h1>
                        <p className="outcome-copy">{humanReasonBody(latestTx)}</p>

                        <SettlementFlowDiagram
                          variant={latestTx.status === 'PAID' ? 'paid' : 'blocked'}
                          amountLabel={formatInr(latestTx.status === 'PAID' ? latestTx.debited_paise : latestTx.requested_amount_paise, true)}
                          sellerName={humanSeller(latestTx.requested_seller_id)}
                        />

                        {latestTx.status !== 'PAID' && (() => {
                          const matchedOffer = snapshot.offers.find((o) => o.quote_id === latestTx.quote_id) || null
                          const priceBad = ['LIMIT_EXCEEDED', 'FEE_EXCEEDS_LIMIT', 'CUMULATIVE_LIMIT_EXCEEDED', 'DAILY_LIMIT_EXCEEDED'].includes(latestTx.reason_code)
                          const routeBad = latestTx.reason_code === 'ROUTE_MISMATCH'
                          const sellerBad = latestTx.reason_code === 'SELLER_NOT_ALLOWED' || latestTx.reason_code === 'DESTINATION_MISMATCH'
                          const routeActual = matchedOffer
                            ? `${humanCity(matchedOffer.origin)} → ${humanCity(matchedOffer.destination)}`
                            : '—'
                          return (
                            <div className="compare-list">
                              {[
                                {
                                  key: 'price',
                                  label: 'Price',
                                  exp: `Allowed: ${activePerm ? formatInr(activePerm.signed_amount_paise) : 'Under ₹800'}`,
                                  act: formatInr(latestTx.requested_amount_paise),
                                  bad: priceBad,
                                },
                                {
                                  key: 'route',
                                  label: 'Route',
                                  exp: `Allowed: ${activePerm ? `${humanCity(activePerm.origin)} → ${humanCity(activePerm.destination)}` : 'Chennai → Bengaluru'}`,
                                  act: routeActual,
                                  bad: routeBad,
                                },
                                {
                                  key: 'seller',
                                  label: 'Seller',
                                  exp: `Allowed: ${humanSeller(activePerm?.seller_id || 'redbus_demo')}`,
                                  act: humanSeller(latestTx.requested_seller_id),
                                  bad: sellerBad,
                                },
                              ].map((row, idx) => (
                                <motion.div
                                  key={row.key}
                                  className={`compare-row ${row.bad ? 'mismatch' : ''}`}
                                  initial={{ opacity: 0, x: -12 }}
                                  animate={{ opacity: 1, x: 0 }}
                                  transition={{ delay: 0.16 + idx * 0.08, duration: 0.28, ease: SWISS_EASE }}
                                >
                                  <strong>{row.label}</strong>
                                  <span className="cmp-exp">{row.exp}</span>
                                  <span className="cmp-act num">{row.act}</span>
                                  <span className={`badge ${row.bad ? 'bad' : 'ok'}`}>
                                    {row.bad ? <X size={11} /> : <Check size={11} />}
                                  </span>
                                </motion.div>
                              ))}
                            </div>
                          )
                        })()}

                        {latestTx.status === 'PAID' && (
                          <p className="outcome-balance">
                            Simulated balance updated to{' '}
                            <strong className="num" style={{ color: 'var(--verified)' }}>{formatInr(snapshot.policy.balance_paise, true)}</strong>
                          </p>
                        )}

                        <div className="outcome-actions">
                          {latestTx.status !== 'PAID' && latestTx.reason_code === 'SELLER_NOT_ALLOWED' && activePerm && allowedOffer ? (
                            <MagneticButton
                              type="button"
                              className="btn btn-primary"
                              disabled={busy || !isOwner}
                              onClick={() => handleSubmitTicket(allowedOffer)}
                            >
                              <span>Now try the approved seller</span>
                              <ArrowRight size={15} aria-hidden="true" />
                            </MagneticButton>
                          ) : (
                            <button type="button" className="btn btn-primary" onClick={resetToStart}>
                              Start a new booking
                            </button>
                          )}

                          <button type="button" className="btn btn-ghost" onClick={() => setDrawerTx(latestTx)}>
                            View receipt
                          </button>
                        </div>
                      </div>
                    </PanelCard>

                    {latestTx.status === 'PAID' && latestTx.receipt_id && (
                      <PanelCard marks className="panel-pad">
                        <div style={{ marginBottom: 12 }}>
                          <span className="mono field-label">CRYPTOGRAPHIC INTEGRITY CHECK</span>
                          <div style={{ fontSize: 16, fontWeight: 700, color: 'var(--ink)', marginTop: 2 }}>Check this receipt</div>
                          <p style={{ margin: '2px 0 0', fontSize: 13.5, color: 'var(--ink-secondary)' }}>
                            Verify the signature, alter ₹1, or try charging this ticket a second time.
                          </p>
                        </div>
                        <div className="chip-row">
                          <button type="button" className="choice-chip" disabled={busy} onClick={() => verifyInline(latestTx.tx_id, false)}>
                            Verify this receipt
                          </button>
                          <button type="button" className="choice-chip" disabled={busy} onClick={() => verifyInline(latestTx.tx_id, true)}>
                            Test changing ₹750 to ₹751
                          </button>
                          {snapshot.demo_mode && isOwner && (
                            <button type="button" className="choice-chip" disabled={busy} onClick={() => runReplay(latestTx.tx_id)}>
                              Try charging again (replay)
                            </button>
                          )}
                        </div>
                        {(verifyingInline || inlineReport) && (
                          <div className={`banner ${verifyingInline ? 'verify-scan' : inlineReport?.report.valid ? 'ok' : 'bad'}`} style={{ marginTop: 12 }}>
                            {verifyingInline ? (
                              <span className="mono">Checking Ed25519 signature…</span>
                            ) : inlineReport ? (
                              <>
                                <strong style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                                  {inlineReport.report.valid ? <Check size={14} /> : <X size={14} />}
                                  {inlineReport.label}: {inlineReport.report.valid ? 'Genuine & unchanged' : 'Tampering detected'}
                                </strong>
                                {inlineReport.report.first_failure && (
                                  <span style={{ fontSize: 12.5 }}>{inlineReport.report.first_failure.detail}</span>
                                )}
                              </>
                            ) : null}
                          </div>
                        )}
                      </PanelCard>
                    )}

                    {latestTx.status !== 'PAID' && activePerm && (
                      <div>
                        <button type="button" className="btn-link muted mono" onClick={() => setStep(3)}>
                          ← Back to tickets
                        </button>
                      </div>
                    )}
                  </div>
                )}
              </motion.div>
            )}

            {/* ======================== ACTIVITY TAB ======================== */}
            {nav === 'activity' && (
              <motion.div key="nav-activity" className="section-stack" {...STAGE_TRANSITION}>
                <div className="page-header">
                  <div className="header-meta-row mono">
                    <span>§02 — AUDIT LEDGER</span>
                    <span>{snapshot.transactions.length} ENTRIES</span>
                  </div>
                  <SwissHeadline text="Activity" lines={['Activity']} className="page-title" />
                  <p className="page-sub">Every booking attempt, blocked request, and signed receipt.</p>
                </div>

                <PanelCard marks tone={snapshot.invariant.balance_invariant_ok ? 'ok' : 'bad'} className="panel-pad">
                  <div className="row-between" style={{ marginBottom: 14 }}>
                    <div className="stat-strip" style={{ border: 'none', padding: 0, flex: 1 }}>
                      <div>
                        <div className="field-label mono">STARTING BALANCE</div>
                        <div className="ledger-big-num num">{formatInr(snapshot.invariant.starting_balance_paise, true)}</div>
                      </div>
                      <div>
                        <div className="field-label mono">TOTAL SPENT</div>
                        <div className="ledger-big-num num">{formatInr(snapshot.invariant.ledger_debit_sum_paise, true)}</div>
                      </div>
                      <div>
                        <div className="field-label mono">REMAINING</div>
                        <div className="ledger-big-num num" style={{ color: 'var(--verified)' }}>{formatInr(snapshot.invariant.ending_balance_paise, true)}</div>
                      </div>
                    </div>
                    <span className={`badge ${snapshot.invariant.balance_invariant_ok ? 'ok' : 'bad'}`}>
                      {snapshot.invariant.balance_invariant_ok ? 'Balance matches ledger' : 'Check ledger'}
                    </span>
                  </div>
                  <div className="balance-meter" aria-label="Remaining balance proportion">
                    <motion.div
                      className="balance-meter-fill"
                      initial={{ scaleX: 0 }}
                      animate={{ scaleX: remainingRatio }}
                      transition={{ duration: 0.56, ease: SWISS_EASE }}
                    />
                  </div>
                </PanelCard>

                <PanelCard className="panel-pad">
                  <div style={{ display: 'flex', gap: 8, marginBottom: 14, flexWrap: 'wrap' }}>
                    <input
                      className="input-field"
                      style={{ flex: 1, minWidth: 180 }}
                      aria-label="Search activity"
                      placeholder="Search by seller, status, or reference…"
                      value={activityQuery}
                      onChange={(e) => setActivityQuery(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter') handleActivitySearch(activityQuery)
                      }}
                    />
                    <button type="button" className="btn btn-ghost btn-sm" onClick={() => handleActivitySearch(activityQuery)}>
                      Search
                    </button>
                  </div>

                  <div className="activity-list">
                    {activityRows.length === 0 && (
                      <p style={{ color: 'var(--ink-muted)', fontSize: 14, padding: '24px 0', margin: 0, textAlign: 'center' }}>
                        No activity yet. Start a booking on Home to see entries here.
                      </p>
                    )}
                    {activityRows.map((tx, idx) => {
                      const paid = tx.status === 'PAID'
                      return (
                        <motion.button
                          key={tx.tx_id}
                          type="button"
                          className="activity-item"
                          initial={{ opacity: 0, y: 8 }}
                          animate={{ opacity: 1, y: 0 }}
                          transition={{ delay: Math.min(idx * 0.035, 0.25), duration: 0.22, ease: SWISS_EASE }}
                          onClick={() => setDrawerTx(tx)}
                        >
                          <div style={{ minWidth: 0 }}>
                            <div className="activity-title">{humanReasonHeadline(tx)}</div>
                            <div className="activity-meta mono">
                              {humanSeller(tx.requested_seller_id)} · {formatIst(tx.decided_at || tx.issued_at)}
                            </div>
                          </div>
                          <div className="activity-right">
                            <strong className="num" style={{ color: paid ? 'var(--verified)' : 'var(--ink-secondary)' }}>
                              {paid ? `−${formatInr(tx.debited_paise, true)}` : '₹0'}
                            </strong>
                            <span className={`badge ${paid ? 'ok' : tx.status === 'AWAITING_APPROVAL' ? 'warn' : 'bad'}`}>
                              {paid ? 'Paid' : tx.status === 'AWAITING_APPROVAL' ? 'Waiting' : 'Blocked'}
                            </span>
                          </div>
                        </motion.button>
                      )
                    })}
                  </div>
                </PanelCard>

                <details className="disclosure">
                  <summary>Audit log ({snapshot.events.length} events)</summary>
                  <div style={{ marginTop: 10 }}>
                    <PanelCard className="panel-pad">
                      <div className="compare-list" style={{ marginTop: 0, borderTop: 'none' }}>
                        {[...snapshot.events].reverse().slice(0, 40).map((ev) => (
                          <div key={ev.seq} className="compare-row" style={{ gridTemplateColumns: '52px 1fr auto', padding: '7px 4px', fontSize: 12 }}>
                            <span className="mono" style={{ color: 'var(--ink-muted)' }}>#{ev.seq}</span>
                            <span className="mono" style={{ overflowWrap: 'anywhere' }}>
                              {ev.event_type} ({ev.reason_code})
                            </span>
                            <span className="mono" style={{ color: 'var(--ink-muted)' }}>{shortHex(ev.event_hash, 10)}</span>
                          </div>
                        ))}
                      </div>
                    </PanelCard>
                  </div>
                </details>
              </motion.div>
            )}

            {/* ======================== SAFETY LAB TAB ======================== */}
            {nav === 'lab' && (
              <motion.div key="nav-lab" {...STAGE_TRANSITION}>
                <SafetyLab
                  snapshot={snapshot}
                  isOwner={isOwner}
                  busy={busy}
                  requestedTab={labTab}
                  onTabChange={setLabTab}
                  onRefresh={loadSnapshot}
                  onSelectTx={(t) => setDrawerTx(t)}
                  onResume={handleResume}
                  onSimAction={handleSimAction}
                />
              </motion.div>
            )}
          </AnimatePresence>

          <MonitorConsoleSection
            monitor={monitor}
            demoMode={snapshot.demo_mode}
            isOwner={isOwner}
            onRefresh={async () => {
              await loadSnapshot()
            }}
          />
          </main>

          {/* RIGHT TELEMETRY RAIL: Live Metrics + System Navigation Tile Grid */}
          <aside className="rail-right" aria-label="Live metrics and quick controls">
            <div className="chamfer-card rail-metrics-card">
              <div className="rail-metrics-head mono">
                <span className="rail-dot-label">
                  <span className={`tiny-dot ${snapshot.policy.stopped ? 'bad' : 'ok'}`} aria-hidden="true" />
                  LIVE METRICS
                </span>
                <span>—</span>
              </div>

              <div className="rail-node-id mono">
                {snapshot.policy.stopped ? 'STATE_HALTED' : `NODE_${derivedProfile.toUpperCase()}`}
              </div>

              <div className="rail-metric-stack">
                <div>
                  <span className="rail-metric-k mono">BALANCE</span>
                  <span className="rail-metric-v mono">{formatInr(snapshot.policy.balance_paise, true)}</span>
                </div>
                <div>
                  <span className="rail-metric-k mono">SPENDING CAP</span>
                  <span className="rail-metric-v mono">{previewLimitLabel}</span>
                </div>
                <div>
                  <span className="rail-metric-k mono">DAILY SPENT</span>
                  <span className="rail-metric-v mono">{formatInr(snapshot.policy.spent_today_ist_paise, true)}</span>
                </div>
                <div>
                  <span className="rail-metric-k mono">KEY STATUS</span>
                  <span className="rail-metric-v mono">
                    {snapshot.policy.stopped ? 'PAUSED' : isKeyHealthy ? 'NOMINAL' : 'CHECK KEY'}
                  </span>
                </div>
              </div>

              <div className="rail-divider" />

              <div className="rail-phase-row">
                <div>
                  <span className="rail-metric-k mono">CYCLE PHASE</span>
                  <span className="rail-phase-val mono">
                    {nav === 'home' ? `STAGE 0${step}` : nav.toUpperCase()}
                  </span>
                </div>
                <SystemSparkline transactions={snapshot.transactions} height={32} />
              </div>

              <div className="rail-action-stack">
                <button
                  type="button"
                  className="chamfer-btn-dark"
                  onClick={() => openLabTab('device')}
                >
                  <span>CONFIGURE MODE</span>
                  <ButtonCableGlyph variant="dark" />
                </button>
                <button
                  type="button"
                  className="chamfer-btn-light"
                  onClick={() => openLabTab('verify')}
                >
                  <ButtonCableGlyph variant="light" />
                  <span>VERIFY RECEIPT</span>
                </button>
              </div>
            </div>

            <div className="chamfer-card rail-navgrid-card">
              <div className="rail-metrics-head mono">
                <span className="rail-dot-label">
                  <span className="tiny-dot ok" aria-hidden="true" />
                  SYSTEM NAVIGATION
                </span>
              </div>

              <div className="rail-tile-grid">
                <button
                  type="button"
                  aria-label="Open overview"
                  className={`rail-tile ${nav === 'home' ? 'active' : ''}`}
                  onClick={() => setNav('home')}
                >
                  <Hexagon size={17} strokeWidth={1.6} aria-hidden="true" />
                  <span className="mono">OVERVIEW</span>
                </button>
                <button
                  type="button"
                  aria-label="Open activity ledger"
                  className={`rail-tile ${nav === 'activity' ? 'active' : ''}`}
                  onClick={() => setNav('activity')}
                >
                  <Activity size={17} strokeWidth={1.6} aria-hidden="true" />
                  <span className="mono">LEDGER</span>
                </button>
                <button
                  type="button"
                  aria-label="Open safety lab defenses"
                  className={`rail-tile ${nav === 'lab' && labTab === 'defenses' ? 'active' : ''}`}
                  onClick={() => openLabTab('defenses')}
                >
                  <Crosshair size={17} strokeWidth={1.6} aria-hidden="true" />
                  <span className="mono">DEFENSES</span>
                </button>
                <button
                  type="button"
                  aria-label="Open key and device panel"
                  className={`rail-tile ${nav === 'lab' && labTab === 'device' ? 'active' : ''}`}
                  onClick={() => openLabTab('device')}
                >
                  <Cpu size={17} strokeWidth={1.6} aria-hidden="true" />
                  <span className="mono">DEVICE</span>
                </button>
                <button
                  type="button"
                  aria-label="Open receipt verifier"
                  className={`rail-tile ${nav === 'lab' && labTab === 'verify' ? 'active' : ''}`}
                  onClick={() => openLabTab('verify')}
                >
                  <FileCheck2 size={17} strokeWidth={1.6} aria-hidden="true" />
                  <span className="mono">VERIFY</span>
                </button>
                <button
                  type="button"
                  aria-label="Open spending rules"
                  className={`rail-tile ${nav === 'lab' && labTab === 'rules' ? 'active' : ''}`}
                  onClick={() => openLabTab('rules')}
                >
                  <Sliders size={17} strokeWidth={1.6} aria-hidden="true" />
                  <span className="mono">RULES</span>
                </button>
              </div>
            </div>
          </aside>
        </div>

        {/* ---------- Bottom 4-Column Engineering Strip (AXIOMATICA reference) ---------- */}
        <section className="engineering-strip" aria-label="PayGuard architecture overview">
          <div className="eng-cell">
            <div className="eng-text">
              <span className="eng-kicker mono">— PROTOCOL</span>
              <h3 className="eng-title">PG2 BOUNDARY</h3>
              <p className="eng-copy">Hardware-signed Ed25519 grants enforcing seller, route, and cap rules.</p>
            </div>
            <MiniStrutDiagram />
          </div>
          <button type="button" className="eng-cell eng-cell-btn" onClick={() => openLabTab('defenses')}>
            <div className="eng-text">
              <span className="eng-kicker mono">— SYSTEM IN MOTION</span>
              <h3 className="eng-title">SEE THE CYCLE</h3>
              <p className="eng-copy">Run 12 live attack vectors including 20-way race and fee overrun checks.</p>
            </div>
            <MiniCycleDial />
          </button>
          <button type="button" className="eng-cell eng-cell-btn" onClick={() => openLabTab('device')}>
            <div className="eng-text">
              <span className="eng-kicker mono">— DUAL-MODE</span>
              <h3 className="eng-title">SW OR USB KEY</h3>
              <p className="eng-copy">Switch cleanly between simulator, hybrid, or dual ESP32 hardware rigs.</p>
            </div>
            <MiniCrossJunction />
          </button>
          <button type="button" className="eng-cell eng-cell-btn" onClick={() => openLabTab('verify')}>
            <div className="eng-text">
              <span className="eng-kicker mono">— VERIFICATION</span>
              <h3 className="eng-title">OFFLINE PROOF</h3>
              <p className="eng-copy">Audit hash-chained receipts and detect even a single ₹1 alteration.</p>
            </div>
            <MiniTowerGrid />
          </button>
        </section>

        <footer className="footer-note mono">
          <span>Simulated funds and demo sellers only. Key: {snapshot.signer_mode === 'simulator' ? 'Practice Key (Simulator)' : 'USB PayGuard Key'}. Works offline.</span>
          <span>TENSEGRITY PG2 · DRAFTING CONSOLE</span>
        </footer>

        <CoordinateTracker />

        <AnimatePresence>
          {drawerTx && (
            <ProofDrawer
              tx={drawerTx}
              permission={snapshot.permissions.find((p) => p.permission_id === drawerTx.permission_id) || null}
              demoMode={snapshot.demo_mode}
              isOwner={isOwner}
              onClose={() => setDrawerTx(null)}
              onAfterAction={loadSnapshot}
            />
          )}
        </AnimatePresence>
      </div>
    </MotionConfig>
  )
}
