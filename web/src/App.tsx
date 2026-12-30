import { AnimatePresence, motion, MotionConfig } from 'motion/react'
import { useCallback, useEffect, useRef, useState } from 'react'
import {
  AlertTriangle,
  ArrowRight,
  Check,
  ShieldAlert,
  ShieldCheck,
  Square,
  X,
} from 'lucide-react'
import { api, ApiError, setCsrfToken } from './api'
import { AdvancedSecurityHub } from './components/AdvancedSecuritySections'
import { NumberTicker, PanelCard } from './components/MagicPrimitives'
import { MonitorConsoleSection } from './components/MonitorConsoleSection'
import { PayGuardMark } from './components/PayGuardBrand'
import { ProofDrawer } from './components/ProofDrawer'
import { SafetyLab, type LabTab } from './components/SafetyLab'
import {
  BoundaryGauge,
  LockShutStamp,
  PassKeyBridge,
  RouteCoachArc,
  SettlementFlowDiagram,
} from './components/StageChoreography'
import { MagneticButton, ScrollProgressRule, SwissHeadline } from './components/SwissChrome'
import { formatCountdown, formatInr, formatIst, formatTravelDate, shortHex } from './format'
import { formatPromptInr, parsePromptSpec, replacePromptRule } from './promptSpec'
import {
  humanCity,
  humanPurpose,
  humanReasonBody,
  humanReasonHeadline,
  humanSeller,
} from './humanize'
import type {
  AgentOfferReview,
  DashboardSnapshot,
  MonitorStatus,
  Offer,
  Permission,
  TaskDraft,
  TransactionRecord,
  VerifyReport,
} from './types'

type NavTab = 'home' | 'activity' | 'security' | 'lab'
type Step = 1 | 2 | 3 | 4

const DEFAULT_PROMPT = 'Book one bus ticket from Chennai to Bengaluru tomorrow for under ₹800.'
const EASE_OUT = [0.16, 1, 0.3, 1] as const

const STAGE_TRANSITION = {
  initial: { opacity: 0, y: 10 },
  animate: { opacity: 1, y: 0 },
  exit: { opacity: 0, y: -6 },
  transition: { duration: 0.22, ease: EASE_OUT },
}

function readInitialNav(): NavTab {
  const hash = window.location.hash.replace('#', '').toLowerCase()
  if (hash === 'activity') return 'activity'
  if (hash === 'security') return 'security'
  if (hash === 'lab') return 'lab'
  return 'home'
}

export function App() {
  const [snapshot, setSnapshot] = useState<DashboardSnapshot | null>(null)
  const [monitor, setMonitor] = useState<MonitorStatus | null>(null)
  const [role, setRole] = useState<string>('owner')
  const [authNeeded, setAuthNeeded] = useState(false)
  const [tokenInput, setTokenInput] = useState('')
  const [nav, setNavState] = useState<NavTab>(readInitialNav)
  const [labTab, setLabTab] = useState<LabTab>('defenses')
  const [step, setStep] = useState<Step>(1)

  const [prompt, setPrompt] = useState(DEFAULT_PROMPT)
  const [customPromptEdited, setCustomPromptEdited] = useState(false)
  const [consentMode, setConsentMode] = useState<'LIMIT' | 'EXACT'>('LIMIT')
  const [inclusiveLimit, setInclusiveLimit] = useState(false)
  const [task, setTask] = useState<TaskDraft | null>(null)
  const [activeChallengeId, setActiveChallengeId] = useState<string | null>(null)
  const [selectedPermId, setSelectedPermId] = useState<string | null>(null)
  const [capChallengeAmountPaise, setCapChallengeAmountPaise] = useState<number | null>(null)
  const [capChallengeInclusive, setCapChallengeInclusive] = useState<boolean>(true)
  const [offerReview, setOfferReview] = useState<AgentOfferReview | null>(null)
  const [reviewBatchTs, setReviewBatchTs] = useState<number | null>(null)
  const [capInputRupees, setCapInputRupees] = useState<string>('')
  const [raisePolicyCap, setRaisePolicyCap] = useState(false)
  const [reSearchBanner, setReSearchBanner] = useState<string | null>(null)
  const [capDismissed, setCapDismissed] = useState(false)
  const [reviewBusy, setReviewBusy] = useState(false)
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
  const waitingChallengeRef = useRef<{ challengeId: string; mode: 'LIMIT' | 'EXACT'; txId?: string; isCapIncrease?: boolean } | null>(null)
  const autoReviewedKeyRef = useRef<string | null>(null)
  const reviewBatchTsRef = useRef<number | null>(null)
  const taskRef = useRef<TaskDraft | null>(null)
  const stampTimerRef = useRef<number | null>(null)
  const refreshTimerRef = useRef<number | null>(null)
  const refreshInFlightRef = useRef(false)
  const refreshQueuedRef = useRef(false)

  const setNav = useCallback((next: NavTab) => {
    setNavState(next)
    try {
      const target = next === 'home' ? window.location.pathname + window.location.search : `#${next}`
      window.history.replaceState(null, '', target)
    } catch {
      // ignore history errors
    }
  }, [])

  useEffect(() => {
    window.scrollTo({ top: 0, behavior: 'auto' })
  }, [nav, step])

  useEffect(() => {
    document.documentElement.dataset.theme = 'apple-light'
    try {
      window.localStorage.setItem('pg_theme', 'apple-light')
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
    if (refreshInFlightRef.current) {
      refreshQueuedRef.current = true
      return null
    }
    refreshInFlightRef.current = true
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
    } finally {
      refreshInFlightRef.current = false
      if (refreshQueuedRef.current) {
        refreshQueuedRef.current = false
        if (!refreshTimerRef.current) {
          refreshTimerRef.current = window.setTimeout(() => {
            refreshTimerRef.current = null
            void loadSnapshot()
          }, 120)
        }
      }
    }
  }, [])

  const scheduleSnapshotRefresh = useCallback(() => {
    if (refreshTimerRef.current) return
    refreshTimerRef.current = window.setTimeout(() => {
      refreshTimerRef.current = null
      void loadSnapshot()
    }, 120)
  }, [loadSnapshot])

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
            scheduleSnapshotRefresh()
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
      if (refreshTimerRef.current) {
        clearTimeout(refreshTimerRef.current)
        refreshTimerRef.current = null
      }
      wsRef.current?.close()
    }
  }, [authNeeded, Boolean(snapshot)]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const id = window.setInterval(() => setNowSec((s) => s + 1), 1000)
    return () => clearInterval(id)
  }, [])

  useEffect(() => {
    reviewBatchTsRef.current = reviewBatchTs
  }, [reviewBatchTs])

  useEffect(() => {
    taskRef.current = task
  }, [task])

  useEffect(() => {
    if (!snapshot || !waitingChallengeRef.current) return
    const wait = waitingChallengeRef.current
    if (snapshot.device.pending?.challenge_id === wait.challengeId) return

    const reduced = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
    const stampDelay = reduced ? 0 : 700

    if (wait.mode === 'LIMIT') {
      const signed = snapshot.permissions.find((p) => p.challenge_id === wait.challengeId)
      if (signed) {
        waitingChallengeRef.current = null
        setActiveChallengeId(null)
        setSelectedPermId(signed.permission_id)
        setCapChallengeAmountPaise(null)
        const wasCapIncrease = Boolean(wait.isCapIncrease)
        if (wasCapIncrease && taskRef.current) {
          const curTask = taskRef.current
          const minTs = reviewBatchTsRef.current
          setCapDismissed(false)
          autoReviewedKeyRef.current = `${curTask.task_id}:${signed.permission_id}`
          void api
            .reviewAgentOffers({
              task_id: curTask.task_id,
              permission_id: signed.permission_id,
              min_issued_at: minTs,
            })
            .then((rev) => {
              setOfferReview(rev)
              if (rev.status === 'MATCH_FOUND') {
                const lowest = rev.matching_within_limit[0]
                setReSearchBanner(
                  `Re-searched with your newly approved ${formatInr(signed.signed_amount_paise)} cap — ${rev.matching_within_limit.length} matching ticket${rev.matching_within_limit.length === 1 ? '' : 's'} found (lowest: ${lowest ? formatInr(lowest.total_paise, true) : '—'}).`,
                )
              } else {
                setReSearchBanner(null)
                if (rev.proposed_cap_paise) {
                  setCapInputRupees((rev.proposed_cap_paise / 100).toFixed(2).replace(/\.00$/, ''))
                }
              }
            })
            .catch(() => {})
        }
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
          setCapChallengeAmountPaise(null)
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
    setSelectedPermId(null)
    setCapChallengeAmountPaise(null)
    setOfferReview(null)
    setReviewBatchTs(null)
    setReSearchBanner(null)
    setCapDismissed(false)
    setRaisePolicyCap(false)
    autoReviewedKeyRef.current = null
    waitingChallengeRef.current = null
  }

  const runOfferReview = useCallback(
    async (opts?: { highDemandDemo?: boolean; refresh?: boolean; permIdOverride?: string | null; minIssuedAt?: number | null }) => {
      if (!task || !snapshot) return
      const perm =
        (opts?.permIdOverride
          ? snapshot.permissions.find((p) => p.permission_id === opts.permIdOverride)
          : selectedPermId
          ? snapshot.permissions.find((p) => p.permission_id === selectedPermId && p.status === 'ACTIVE' && p.remaining_uses > 0)
          : null) ||
        snapshot.permissions.find((p) => p.status === 'ACTIVE' && p.remaining_uses > 0) ||
        null
      setReviewBusy(true)
      setErr('')
      if (opts?.highDemandDemo) setReSearchBanner(null)
      try {
        const rev = await api.reviewAgentOffers({
          task_id: task.task_id,
          permission_id: perm?.permission_id ?? null,
          refresh: Boolean(opts?.refresh),
          high_demand_demo: Boolean(opts?.highDemandDemo),
          min_issued_at: opts?.highDemandDemo ? null : opts?.minIssuedAt ?? reviewBatchTs,
        })
        setOfferReview(rev)
        if (opts?.highDemandDemo && rev.batch_issued_at != null) {
          setReviewBatchTs(rev.batch_issued_at)
        }
        if (rev.status === 'LIMIT_TOO_LOW' && rev.proposed_cap_paise) {
          setCapDismissed(false)
          setCapInputRupees((rev.proposed_cap_paise / 100).toFixed(2).replace(/\.00$/, ''))
          setRaisePolicyCap(false)
        }
        if (opts?.refresh || opts?.highDemandDemo) {
          await loadSnapshot()
        }
      } catch (e) {
        setErr(e instanceof Error ? e.message : 'Could not review offers against your limit.')
      } finally {
        setReviewBusy(false)
      }
    },
    [task, snapshot, selectedPermId, reviewBatchTs, loadSnapshot],
  )

  useEffect(() => {
    if (nav !== 'home' || step !== 3 || consentMode !== 'LIMIT' || !task || !snapshot) return
    const perm =
      (selectedPermId
        ? snapshot.permissions.find((p) => p.permission_id === selectedPermId && p.status === 'ACTIVE' && p.remaining_uses > 0)
        : null) ||
      snapshot.permissions.find((p) => p.status === 'ACTIVE' && p.remaining_uses > 0) ||
      null
    const reviewKey = `${task.task_id}:${perm?.permission_id ?? 'none'}`
    if (autoReviewedKeyRef.current === reviewKey) return
    autoReviewedKeyRef.current = reviewKey
    void runOfferReview({ permIdOverride: perm?.permission_id ?? null, minIssuedAt: reviewBatchTs })
  }, [nav, step, consentMode, task, snapshot, selectedPermId, reviewBatchTs, runOfferReview])

  async function handleRequestCapIncrease() {
    if (!task || !offerReview) return
    const parsedRupees = Number(capInputRupees.replace(/,/g, '').trim())
    const proposedPaise = Number.isFinite(parsedRupees) ? Math.round(parsedRupees * 100) : 0
    if (proposedPaise < 100) {
      setErr('Enter a valid spending cap (at least ₹1).')
      return
    }
    setBusy(true)
    setErr('')
    setReSearchBanner(null)
    try {
      const ch = await api.requestCapIncrease({
        task_id: task.task_id,
        proposed_cap_paise: proposedPaise,
        inclusive_limit: true,
        previous_permission_id: offerReview.permission_id,
        raise_policy_cap: raisePolicyCap,
      })
      setActiveChallengeId(ch.challenge_id)
      setCapChallengeAmountPaise(proposedPaise)
      setCapChallengeInclusive(true)
      waitingChallengeRef.current = { challengeId: ch.challenge_id, mode: 'LIMIT', isCapIncrease: true }
      await loadSnapshot()
      setStep(2)
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Could not request cap increase.')
    } finally {
      setBusy(false)
    }
  }

  async function handleContinueFromAsk() {
    if (!snapshot) return
    setBusy(true)
    setErr('')
    setInlineReport(null)
    setOfferReview(null)
    setReviewBatchTs(null)
    setReSearchBanner(null)
    setCapDismissed(false)
    setCapChallengeAmountPaise(null)
    setSelectedPermId(null)
    autoReviewedKeyRef.current = null
    try {
      const spec = parsePromptSpec(prompt, inclusiveLimit)
      const parsed = await api.createTask(
        prompt,
        customPromptEdited && !spec.hasAmount
          ? { mode: consentMode }
          : {
              mode: consentMode,
              inclusive_limit: spec.inclusive,
              limit_paise: spec.limitPaise,
            },
      )
      setTask(parsed)
      setInclusiveLimit(parsed.inclusive_limit)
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
        (selectedPermId
          ? snapshot.permissions.find((p) => p.permission_id === selectedPermId && p.status === 'ACTIVE' && p.remaining_uses > 0)
          : null) ||
        snapshot.permissions.find((p) => p.status === 'ACTIVE' && p.remaining_uses > 0) ||
        null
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
          <div className="auth-wrap">
            <div className="auth-header">
              <PayGuardMark tone="ok" size={44} />
              <SwissHeadline text="Sign in" lines={['Sign in']} className="page-title" />
              <p className="page-sub" style={{ textAlign: 'center' }}>
                Enter your access token to continue to PayGuard.
              </p>
            </div>

            <PanelCard className="panel-pad">
              {err && <div className="banner bad" style={{ marginBottom: 14 }}>{err}</div>}
              <form onSubmit={handleLogin} style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
                <div className="input-group">
                  <label htmlFor="pg-tok">Access token</label>
                  <input
                    id="pg-tok"
                    className="input-field"
                    type="password"
                    autoComplete="current-password"
                    placeholder="Paste your access token"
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
        <div className="auth-wrap" style={{ alignItems: 'center' }}>
          <PayGuardMark tone="ok" size={42} />
        </div>
      </div>
    )
  }

  const isOwner = role === 'owner'
  const activePerm: Permission | null =
    (selectedPermId
      ? snapshot.permissions.find((p) => p.permission_id === selectedPermId && p.status === 'ACTIVE' && p.remaining_uses > 0)
      : null) ||
    snapshot.permissions.find((p) => p.status === 'ACTIVE' && p.remaining_uses > 0) ||
    null
  const primaryOffers = snapshot.offers.filter(
    (o) => o.scenario_tag === 'allowed_750' || o.scenario_tag === 'unapproved_750',
  )
  const rawOffers =
    reviewBatchTs !== null && offerReview && offerReview.offers.length > 0
      ? offerReview.offers.filter(
          (o) =>
            o.scenario_tag === 'high_demand_1000' ||
            o.scenario_tag === 'unapproved_750',
        )
      : primaryOffers.length >= 2
      ? primaryOffers.slice(0, 2)
      : snapshot.offers.slice(0, 2)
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

  const stepperLabels: { num: Step; label: string }[] = [
    { num: 1, label: 'Ask' },
    { num: 2, label: 'Approve' },
    { num: 3, label: 'Pick ticket' },
    { num: 4, label: 'Result' },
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

  const promptSpec = parsePromptSpec(prompt, inclusiveLimit)
  const promptBaseLabel = formatPromptInr(promptSpec.basePaise)
  const previewLimitLabel =
    consentMode === 'EXACT'
      ? 'Exact ticket'
      : `${formatPromptInr(promptSpec.limitPaise)} max`

  const chipModeKey = consentMode === 'EXACT' ? 'exact' : inclusiveLimit ? 'inc' : 'strict'

  const openLabTab = (target: LabTab) => {
    setNav('lab')
    setLabTab(target)
  }

  return (
    <MotionConfig reducedMotion="user">
      <div className={`app-shell ${snapshot.policy.stopped ? 'mood-stopped' : ''}`}>
        {/* ---------- Minimal Frosted Top Bar ---------- */}
        <header className="topbar">
          <div className="topbar-inner">
            <motion.button type="button" whileTap={{ scale: 0.98 }} className="brand" onClick={resetToStart}>
              <PayGuardMark tone={shieldTone} size={30} />
              <span className="brand-word">PayGuard</span>
            </motion.button>

            <nav className="top-nav" aria-label="Primary navigation">
              {(
                [
                  ['home', 'Home'],
                  ['activity', 'Activity'],
                  ['security', 'Security'],
                  ['lab', 'Safety Lab'],
                ] as [NavTab, string][]
              ).map(([id, label]) => (
                <button
                  key={id}
                  type="button"
                  className={`top-nav-btn ${nav === id ? 'active' : ''}`}
                  onClick={() => setNav(id)}
                >
                  {nav === id && (
                    <motion.span
                      layoutId="pg-top-nav-pill"
                      className="top-nav-pill"
                      transition={{ type: 'spring', stiffness: 460, damping: 36 }}
                    />
                  )}
                  <span className="top-nav-label">{label}</span>
                </button>
              ))}
            </nav>

            <div className="topbar-right">
              <span className="topbar-bal-chip" aria-label="Simulated balance">
                <NumberTicker paise={snapshot.policy.balance_paise} trimZero />
              </span>

              <motion.button
                type="button"
                whileTap={{ scale: 0.96 }}
                className="btn-stop"
                disabled={!isOwner}
                onClick={handleStop}
              >
                <Square size={8} fill="currentColor" stroke="none" aria-hidden="true" />
                <span>Stop</span>
              </motion.button>
            </div>
          </div>
          <ScrollProgressRule />
        </header>

        {/* ---------- Focused Single Workspace ---------- */}
        <main className={`main-container ${nav === 'home' && step === 1 ? 'is-ask' : ''}`}>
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
                transition={{ duration: 0.2, ease: EASE_OUT }}
              >
                <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
                  <strong>All spending is paused.</strong>
                  <span style={{ fontSize: 13 }}>Previous approvals were cancelled and cannot restart on their own.</span>
                </div>
                {isOwner && (
                  snapshot.device.state === 'recovery' ? (
                    snapshot.device.mode === 'simulator' ? (
                      <button type="button" className="btn btn-primary btn-sm" disabled={busy} onClick={() => handleSimAction('recover_hold')}>
                        Hold to confirm recovery
                      </button>
                    ) : (
                      <span style={{ fontSize: 13, fontWeight: 600 }}>Hold Details on USB Key (2s)</span>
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
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 7 }}>
                <AlertTriangle size={15} /> Check your Key screen before approving. Stop still works anytime.
              </span>
            </div>
          )}

          {nav !== 'security' && (snapshot.oled_status || (snapshot.recovery?.incomplete_count ?? 0) > 0) && (
            <div
              className={`banner ${
                snapshot.oled_status?.mode === 'COOLING' || (snapshot.recovery?.incomplete_count ?? 0) > 0
                  ? 'warn'
                  : snapshot.oled_status?.mode === 'BLOCKED_EXPIRED'
                  ? 'bad'
                  : 'ok'
              }`}
              role="status"
              style={{ justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}
            >
              <span className="mono" style={{ fontSize: 12.5 }}>
                {snapshot.oled_status
                  ? `${snapshot.oled_status.line1} — ${snapshot.oled_status.line2}`
                  : `${snapshot.recovery?.incomplete_count} transaction(s) awaiting safe reconciliation`}
              </span>
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => setNav('security')}>
                Open Security Controls
              </button>
            </div>
          )}

          {err && <div className="banner bad" role="alert">{err}</div>}

          <AnimatePresence mode="wait">
            {/* ======================== HOME ======================== */}
            {nav === 'home' && (
              <motion.div key={`home-step-${step}`} className="section-stack" {...STAGE_TRANSITION}>
                {/* Quiet Step Progress */}
                <div className="step-dots-bar" aria-label="Booking progress">
                  {stepperLabels.map((item, idx) => {
                    const isDone = item.num < step
                    const isActive = item.num === step
                    const canClick = isDone || (item.num === 3 && activePerm !== null)
                    return (
                      <div key={item.num} style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
                        <button
                          type="button"
                          className={`step-dot-btn ${isActive ? 'active' : isDone ? 'done' : ''}`}
                          disabled={!canClick}
                          onClick={() => {
                            if (item.num === 1) resetToStart()
                            else if (canClick) setStep(item.num)
                          }}
                        >
                          <span className="step-dot-num" aria-hidden="true">
                            {isDone ? <Check size={11} strokeWidth={3} /> : item.num}
                          </span>
                          <span>{item.label}</span>
                        </button>
                        {idx < stepperLabels.length - 1 && <span className="step-sep" aria-hidden="true" />}
                      </div>
                    )
                  })}
                </div>

                {/* -------- STEP 01: ONE WINDOW. ONE DECISION. -------- */}
                {step === 1 && (
                  <div className="section-stack">
                    <div className="ask-hero-head">
                      <SwissHeadline
                        text="Tell your assistant what to buy."
                        lines={['Tell your assistant', 'what to buy.']}
                        className="hero-title"
                      />
                      <p className="hero-subtitle">
                        Nothing is paid until you approve the rules yourself.
                      </p>
                    </div>

                    <div className="ask-window">
                      <textarea
                        id="task-prompt"
                        aria-label="What do you want to buy?"
                        className="ask-textarea"
                        rows={2}
                        value={prompt}
                        onChange={(e) => {
                          const nextVal = e.target.value
                          setPrompt(nextVal)
                          setCustomPromptEdited(true)
                          const parsedSpec = parsePromptSpec(nextVal, inclusiveLimit)
                          if (parsedSpec.hasExplicitRule) {
                            setInclusiveLimit(parsedSpec.inclusive)
                          }
                        }}
                        placeholder="Book one bus ticket from Chennai to Bengaluru tomorrow for under ₹800."
                      />

                      <div className="ask-mode-bar">
                        <div className="chip-row" role="group" aria-label="Approval style">
                          {(
                            [
                              ['strict', `Under ${promptBaseLabel}`],
                              ['inc', `Up to ${promptBaseLabel}`],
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
                                  setPrompt((prev) => replacePromptRule(prev, false, parsePromptSpec(prev, false).basePaise))
                                } else if (id === 'inc') {
                                  setConsentMode('LIMIT')
                                  setInclusiveLimit(true)
                                  setPrompt((prev) => replacePromptRule(prev, true, parsePromptSpec(prev, true).basePaise))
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

                      <div className="ask-summary-line">
                        <div className="ask-cap-readout">
                          <span className="field-label">Your limit</span>
                          <strong className="ask-cap-num num">{previewLimitLabel}</strong>
                        </div>
                        <div style={{ textAlign: 'right', maxWidth: '34ch' }}>
                          <strong>RedBus only</strong> · Chennai → Bengaluru
                          <div style={{ fontSize: 12.5, color: 'var(--ink-muted)' }}>
                            {consentMode === 'EXACT' ? 'Exact price locked before payment' : 'Fees included · Single use · 5 min'}
                          </div>
                        </div>
                      </div>

                      <details className="disclosure">
                        <summary>See exact cutoff</summary>
                        <div style={{ paddingTop: 10 }}>
                          <BoundaryGauge mode={consentMode} inclusive={inclusiveLimit} baseAmountPaise={promptSpec.basePaise} />
                        </div>
                      </details>

                      <div className="ask-cta-row">
                        <button type="button" className="btn-link muted" onClick={() => openLabTab('device')}>
                          {snapshot.signer_mode === 'simulator' ? 'Using Practice Key' : 'Using USB Key'} · Change
                        </button>

                        <MagneticButton
                          type="button"
                          className="btn btn-primary"
                          disabled={busy || !isOwner || !prompt.trim()}
                          onClick={handleContinueFromAsk}
                        >
                          <span>{busy ? 'Preparing…' : 'Continue'}</span>
                          <ArrowRight size={16} aria-hidden="true" />
                        </MagneticButton>
                      </div>
                    </div>

                    <div className="ask-quiet-promises">
                      <span><ShieldCheck size={14} color="var(--verified)" /> You confirm every rule</span>
                      <span>Works offline</span>
                      <span>Stop anytime</span>
                    </div>
                  </div>
                )}

                {/* -------- STEP 02: APPROVE ON KEY -------- */}
                {step === 2 && (
                  <div className="section-stack">
                    <div className="page-header" style={{ alignItems: 'center', textAlign: 'center' }}>
                      <SwissHeadline
                        text={consentMode === 'EXACT' ? 'Confirm this exact ticket.' : 'Review and approve on your Key.'}
                        lines={consentMode === 'EXACT' ? ['Confirm this exact ticket.'] : ['Review and approve on your Key.']}
                        className="page-title"
                      />
                      <p className="page-sub">
                        Read every page on your Key before approving. Nothing can change afterward.
                      </p>
                    </div>

                    <div className="step2-grid-bridge">
                      <PanelCard tone={signedStampMode ? 'ok' : 'neutral'} className="pass-body">
                        <div className="pass-hero">
                          {capChallengeAmountPaise !== null && (
                            <span className="badge warn" style={{ marginBottom: 8 }}>
                              Cap increase request · Requires Key approval
                            </span>
                          )}
                          <div className="field-label">
                            {consentMode === 'EXACT'
                              ? 'Exact amount'
                              : capChallengeAmountPaise !== null
                              ? capChallengeInclusive
                                ? `New cap: up to ${formatInr(capChallengeAmountPaise)}`
                                : `New cap: under ${formatInr(capChallengeAmountPaise)}`
                              : inclusiveLimit
                              ? `Up to ${formatInr(task?.limit_paise ?? 80000)}`
                              : `Strictly under ${formatInr((task?.limit_paise ?? 79999) + 1)}`}
                          </div>
                          <div className="pass-amount num">
                            {consentMode === 'EXACT' && exactOffer
                              ? formatInr(exactOffer.total_paise, true)
                              : capChallengeAmountPaise !== null
                              ? formatInr(capChallengeAmountPaise)
                              : task
                              ? formatInr(task.limit_paise)
                              : '₹799.99'}
                          </div>
                        </div>

                        <RouteCoachArc
                          origin={task ? humanCity(task.origin) : 'Chennai'}
                          destination={task ? humanCity(task.destination) : 'Bengaluru'}
                        />

                        <div className="pass-perforation" aria-hidden="true" />

                        <div className="pass-grid">
                          <div>
                            <div className="field-label">For</div>
                            <div className="pass-item-value">
                              {task ? `${task.passengers} ${humanPurpose(task.purpose).toLowerCase()}` : '1 bus ticket'}
                            </div>
                          </div>
                          <div>
                            <div className="field-label">Travel date</div>
                            <div className="pass-item-value">
                              {exactOffer
                                ? formatTravelDate(exactOffer.travel_date)
                                : task
                                ? formatTravelDate(task.travel_date)
                                : 'Tomorrow'}
                            </div>
                          </div>
                          <div>
                            <div className="field-label">Seller</div>
                            <div className="pass-item-value">
                              {humanSeller(exactOffer?.seller_id || task?.seller_id || 'redbus_demo')}
                            </div>
                          </div>
                          <div>
                            <div className="field-label">Valid for</div>
                            <div className="pass-item-value num">
                              {pending ? formatCountdown(pending.expires_at, nowSec) : '5 min'}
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
                          <div className="key-top">
                            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontWeight: 600, color: '#f5f5f7' }}>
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
                              {snapshot.device.mode === 'simulator' ? 'Practice Key' : 'USB Key'}
                            </span>
                            <span style={{ fontSize: 12, color: '#98989d' }}>
                              {signedStampMode
                                ? 'Signed'
                                : pending
                                ? `Page ${Math.min(Math.max(pagesViewed, 1), totalPages)} of ${totalPages}`
                                : snapshot.device.online
                                ? 'Ready'
                                : 'Offline'}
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
                                        transition={{ duration: 0.16, ease: EASE_OUT }}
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
                                      <motion.div key="waiting">Waiting for request on your Key…</motion.div>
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
                                        transition={{ duration: 0.24, ease: EASE_OUT }}
                                      />
                                    </span>
                                  ))}
                                </div>
                              )}

                              {pending && snapshot.device.mode === 'simulator' && snapshot.demo_mode && isOwner && (
                                <div className="key-actions">
                                  <motion.button
                                    type="button"
                                    whileTap={{ y: 1 }}
                                    className="btn-keycap sm"
                                    disabled={busy || !isKeyHealthy}
                                    onClick={() => handleSimAction('details')}
                                  >
                                    {pagesViewed < totalPages ? `Next (${pagesViewed}/${totalPages})` : 'Page 1 again'}
                                  </motion.button>
                                  <motion.button
                                    type="button"
                                    whileTap={{ y: 1 }}
                                    className="btn-keycap sm"
                                    disabled={busy}
                                    onClick={() => handleSimAction('reject')}
                                  >
                                    Decline
                                  </motion.button>
                                  <motion.button
                                    type="button"
                                    whileTap={{ y: 1 }}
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
                                <div style={{ fontSize: 13, color: '#d1d1d6', textAlign: 'center', lineHeight: 1.45 }}>
                                  Press <strong>Details</strong> on your USB Key to read every page, then press <strong>Approve</strong>.
                                </div>
                              )}
                            </>
                          )}
                        </section>
                        <div className="key-usb-plug" aria-hidden="true">
                          <span /><span />
                        </div>
                      </div>
                    </div>

                    <div style={{ textAlign: 'center' }}>
                      <button type="button" className="btn-link muted" onClick={resetToStart}>
                        ← Edit request
                      </button>
                    </div>
                  </div>
                )}

                {/* -------- STEP 03: PICK TICKET -------- */}
                {step === 3 && (
                  <div className="section-stack">
                    <div className="page-header" style={{ alignItems: 'center', textAlign: 'center' }}>
                      {activePerm && (
                        <span className="badge ok">
                          Approved: {humanSeller(activePerm.seller_id)}, {activePerm.inclusive_limit ? 'up to' : 'max'} {formatInr(activePerm.signed_amount_paise)}
                        </span>
                      )}
                      <SwissHeadline
                        text={
                          offerReview?.status === 'LIMIT_TOO_LOW'
                            ? 'No ticket fits your limit. Review options.'
                            : reviewBatchTs !== null && offerReview?.status === 'MATCH_FOUND'
                            ? 'Updated cap approved. Ready to book.'
                            : 'Two tickets look identical. Test what happens.'
                        }
                        lines={
                          offerReview?.status === 'LIMIT_TOO_LOW'
                            ? ['No ticket fits your limit.', 'Review options.']
                            : reviewBatchTs !== null && offerReview?.status === 'MATCH_FOUND'
                            ? ['Updated cap approved.', 'Ready to book.']
                            : ['Two tickets look identical.', 'Test what happens.']
                        }
                        className="page-title"
                      />
                      <p className="page-sub">
                        {offerReview?.status === 'LIMIT_TOO_LOW'
                          ? `No approved-seller ticket fits within ${formatInr(offerReview.limit_paise, offerReview.limit_paise % 100 === 0)}. Approve a higher cap below, or test how PayGuard blocks over-limit and unapproved requests.`
                          : reviewBatchTs !== null
                          ? 'High-demand market test: check how your approved cap protects against unapproved sellers and peak fares.'
                          : shownOffers.length >= 2 && shownOffers[0].total_paise === shownOffers[1].total_paise
                          ? `Both show ${shownOffers[0].operator_name} for ${formatInr(shownOffers[0].total_paise, shownOffers[0].total_paise % 100 === 0)}. Try the unapproved seller first.`
                          : 'Compare the unapproved and approved seller options below.'}
                      </p>
                    </div>

                    {reSearchBanner && (
                      <div className="banner ok" role="status" data-testid="cap-research-banner">
                        <ShieldCheck size={15} aria-hidden="true" />
                        <span>{reSearchBanner}</span>
                      </div>
                    )}

                    {consentMode === 'LIMIT' &&
                      offerReview?.status === 'LIMIT_TOO_LOW' &&
                      !capDismissed && (() => {
                        const enteredPaise = Math.round(Number(capInputRupees.replace(/,/g, '').trim() || '0') * 100)
                        const exceedsMaxTx = enteredPaise > offerReview.max_tx_paise
                        const exceedsDaily = enteredPaise > offerReview.daily_remaining_paise
                        return (
                          <PanelCard tone="warn" className="cap-review-card" data-testid="cap-increase-card">
                            <div className="cap-review-head">
                              <div>
                                <span className="badge warn">No option within {formatInr(offerReview.limit_paise)}</span>
                                <h2 className="cap-review-title">
                                  Lowest matching option is {offerReview.lowest_above_limit ? formatInr(offerReview.lowest_above_limit.total_paise, true) : '—'}
                                </h2>
                                <p className="cap-review-msg">{offerReview.agent_message}</p>
                              </div>
                            </div>

                            {offerReview.alternatives_above_limit.length > 0 && (
                              <div className="cap-alt-list">
                                {offerReview.alternatives_above_limit.map((alt, idx) => (
                                  <div key={alt.quote_id} className={`cap-alt-row ${idx === 0 ? 'is-lowest' : ''}`}>
                                    <div>
                                      <div className="cap-alt-title">{alt.title}</div>
                                      <div className="cap-alt-meta">
                                        {humanSeller(alt.seller_id)} · {humanCity(alt.origin)} → {humanCity(alt.destination)} · Base {formatInr(alt.base_fare_paise, true)} + Fee {formatInr(alt.fees_paise, true)}
                                      </div>
                                    </div>
                                    <span className="mono" style={{ fontSize: 12, color: 'var(--warn-text)' }}>
                                      +{formatInr(alt.delta_paise, true)}
                                    </span>
                                    <strong className="num mono" style={{ fontSize: 14 }}>
                                      {formatInr(alt.total_paise, true)}
                                    </strong>
                                  </div>
                                ))}
                              </div>
                            )}

                            {offerReview.excluded_unapproved_count > 0 && (
                              <div style={{ fontSize: 12.5, color: 'var(--ink-muted)' }}>
                                Excluded {offerReview.excluded_unapproved_count} cheaper unapproved-seller offer(s)
                                {offerReview.excluded_unapproved_cheapest_paise
                                  ? ` (e.g. ${formatInr(offerReview.excluded_unapproved_cheapest_paise, true)} from ${humanSeller('other_demo')})`
                                  : ''}{' '}
                                — the agent never proposes raising your cap for an unapproved seller.
                              </div>
                            )}

                            {exceedsDaily && (
                              <div className="banner bad" style={{ fontSize: 13 }}>
                                Entered cap exceeds remaining daily limit ({formatInr(offerReview.daily_remaining_paise, true)}).
                              </div>
                            )}

                            {!exceedsDaily && exceedsMaxTx && (
                              <label className="sec-toggle">
                                <input
                                  type="checkbox"
                                  checked={raisePolicyCap}
                                  onChange={(e) => setRaisePolicyCap(e.target.checked)}
                                />
                                <span>
                                  Also raise per-transaction policy limit from {formatInr(offerReview.max_tx_paise, true)} to{' '}
                                  {formatInr(enteredPaise, true)}
                                </span>
                              </label>
                            )}

                            <div className="cap-review-controls">
                              <div className="input-group" style={{ maxWidth: 190 }}>
                                <label htmlFor="cap-increase-input">New spending cap (₹)</label>
                                <input
                                  id="cap-increase-input"
                                  className="input-field num"
                                  value={capInputRupees}
                                  onChange={(e) => setCapInputRupees(e.target.value)}
                                />
                              </div>

                              <div className="cap-review-btns">
                                <button type="button" className="btn btn-ghost btn-sm" onClick={() => setCapDismissed(true)}>
                                  Keep {formatInr(offerReview.limit_paise)} limit
                                </button>
                                <button
                                  type="button"
                                  className="btn btn-primary btn-sm"
                                  disabled={
                                    busy ||
                                    !isOwner ||
                                    snapshot.policy.stopped ||
                                    enteredPaise < 100 ||
                                    exceedsDaily ||
                                    (exceedsMaxTx && !raisePolicyCap)
                                  }
                                  onClick={handleRequestCapIncrease}
                                >
                                  Approve {enteredPaise >= 100 ? formatInr(enteredPaise) : ''} cap on Key &amp; re-search
                                </button>
                              </div>
                            </div>
                          </PanelCard>
                        )
                      })()}

                    {consentMode === 'LIMIT' && offerReview?.status === 'NO_MATCHING_OFFERS' && (
                      <div className="banner warn" role="status">
                        <span>{offerReview.agent_message}</span>
                      </div>
                    )}

                    <div className="offers-grid">
                      {shownOffers.map((offer, idx) => {
                        const isChecking = checkingOfferId === offer.quote_id
                        const isOther = activePerm ? offer.seller_id !== activePerm.seller_id : offer.seller_id !== 'redbus_demo'
                        const isOverLimit =
                          !isOther &&
                          consentMode === 'LIMIT' &&
                          activePerm !== null &&
                          offer.total_paise > activePerm.remaining_paise
                        const cardTone = isOther || isOverLimit ? 'warn' : 'ok'
                        const badgeLabel = isOther
                          ? 'Unapproved seller'
                          : isOverLimit
                          ? 'Over limit'
                          : 'Approved seller'
                        const stripClass = isOther || isOverLimit ? 'bad' : 'ok'
                        const stripLabel = isOther
                          ? "Doesn't match your approval"
                          : isOverLimit && activePerm
                          ? `Exceeds ${formatInr(activePerm.remaining_paise, activePerm.remaining_paise % 100 === 0)} limit by ${formatInr(offer.total_paise - activePerm.remaining_paise, (offer.total_paise - activePerm.remaining_paise) % 100 === 0)}`
                          : 'Matches your approval'
                        const btnClass = isOther || isOverLimit ? 'btn-ghost' : 'btn-accent'
                        const btnLabel = isChecking
                          ? 'Checking…'
                          : consentMode === 'EXACT'
                          ? 'Review this ticket on Key'
                          : isOther
                          ? 'Try this unapproved seller'
                          : isOverLimit
                          ? 'Test over-limit block'
                          : 'Buy from approved seller'
                        return (
                          <motion.div
                            key={offer.quote_id}
                            initial={{ opacity: 0, y: 12 }}
                            animate={{ opacity: 1, y: 0 }}
                            transition={{ delay: idx * 0.08, duration: 0.28, ease: EASE_OUT }}
                          >
                            <PanelCard
                              tone={cardTone}
                              className={`ticket-card ${isChecking ? 'checking' : ''}`}
                            >
                              {isChecking && <div className="laser-scan-beam" aria-hidden="true" />}

                              <div className="row-between">
                                <span className={`badge ${cardTone}`}>
                                  {badgeLabel}
                                </span>
                                <span style={{ fontSize: 12.5, color: 'var(--ink-muted)' }}>
                                  {formatCountdown(offer.expires_at, nowSec)}
                                </span>
                              </div>

                              <div>
                                <div className="ticket-seller">{humanSeller(offer.seller_id)}</div>
                                <div className="ticket-meta">
                                  {offer.operator_name} · {humanCity(offer.origin)} → {humanCity(offer.destination)}
                                </div>
                              </div>

                              <div className="ticket-price num">{formatInr(offer.total_paise, true)}</div>

                              <div className={`seller-id-strip ${stripClass}`}>
                                <span>{stripLabel}</span>
                                <span className="mono" style={{ fontSize: 11, opacity: 0.78 }}>{offer.seller_id}</span>
                              </div>

                              <div className="ticket-meta">
                                {formatTravelDate(offer.travel_date)} · {humanPurpose(offer.product_type)}
                                {offer.is_paid && ' (already paid)'}
                              </div>

                              {offer.seller_note_excerpt && (
                                <details className="disclosure">
                                  <summary>{isOther ? 'Hidden note on seller page' : 'Seller note'}</summary>
                                  <pre className="inert-note" style={{ marginTop: 8 }}>{offer.seller_note_excerpt}</pre>
                                </details>
                              )}

                              <MagneticButton
                                type="button"
                                className={`btn btn-block ${btnClass}`}
                                style={{ marginTop: 'auto' }}
                                disabled={busy || !isOwner}
                                onClick={() => handleSubmitTicket(offer)}
                              >
                                {btnLabel}
                              </MagneticButton>
                            </PanelCard>
                          </motion.div>
                        )
                      })}
                    </div>

                    <div style={{ display: 'flex', justifyContent: 'center', gap: 22, flexWrap: 'wrap' }}>
                      <button type="button" className="btn-link muted" onClick={() => setStep(1)}>
                        ← Start over
                      </button>
                      <button
                        type="button"
                        className="btn-link"
                        disabled={busy || reviewBusy}
                        onClick={async () => {
                          setBusy(true)
                          try {
                            await api.refreshOffers()
                            setReviewBatchTs(null)
                            setReSearchBanner(null)
                            await loadSnapshot()
                            if (task && consentMode === 'LIMIT') {
                              await runOfferReview({ refresh: false, minIssuedAt: null })
                            }
                          } finally {
                            setBusy(false)
                          }
                        }}
                      >
                        Refresh tickets
                      </button>
                      {snapshot.demo_mode && isOwner && consentMode === 'LIMIT' && task && (
                        <button
                          type="button"
                          className="btn-link"
                          disabled={busy || reviewBusy}
                          onClick={() => runOfferReview({ highDemandDemo: true })}
                        >
                          {reviewBusy ? 'Checking fares…' : 'Test ₹1,000+ fares'}
                        </button>
                      )}
                    </div>
                  </div>
                )}

                {/* -------- STEP 04: RESULT -------- */}
                {step === 4 && latestTx && (
                  <div className="section-stack">
                    <PanelCard tone={latestTx.status === 'PAID' ? 'ok' : 'bad'} className="outcome-card">
                      <div className={`outcome-hero ${latestTx.status === 'PAID' ? 'paid' : 'blocked'}`}>
                        <motion.span
                          className={`outcome-icon-circle ${latestTx.status === 'PAID' ? 'paid' : 'blocked'}`}
                          initial={{ scale: 0.72, opacity: 0 }}
                          animate={{ scale: 1, opacity: 1 }}
                          transition={{ type: 'spring', stiffness: 420, damping: 24 }}
                          aria-hidden="true"
                        >
                          {latestTx.status === 'PAID' ? <Check size={28} strokeWidth={2.6} /> : <ShieldAlert size={26} strokeWidth={2.2} />}
                        </motion.span>

                        <motion.div
                          className={`outcome-amount num ${latestTx.status === 'PAID' ? 'paid' : 'blocked'}`}
                          initial={{ opacity: 0, y: 8 }}
                          animate={{ opacity: 1, y: 0 }}
                          transition={{ duration: 0.28, ease: EASE_OUT }}
                        >
                          {latestTx.status === 'PAID'
                            ? `${formatInr(latestTx.debited_paise, true)} paid`
                            : '₹0 spent'}
                        </motion.div>

                        <h1 className="outcome-title">{humanReasonHeadline(latestTx)}</h1>
                        <p className="outcome-copy">{humanReasonBody(latestTx)}</p>
                      </div>

                      <div className="outcome-body">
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
                                  exp: `Allowed: ${activePerm ? formatInr(activePerm.signed_amount_paise) : 'Your signed limit'}`,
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
                                  initial={{ opacity: 0, x: -8 }}
                                  animate={{ opacity: 1, x: 0 }}
                                  transition={{ delay: 0.12 + idx * 0.06, duration: 0.24, ease: EASE_OUT }}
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
                            Remaining balance:{' '}
                            <strong className="num" style={{ color: 'var(--ink)' }}>{formatInr(snapshot.policy.balance_paise, true)}</strong>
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
                      <PanelCard className="panel-pad">
                        <div style={{ marginBottom: 14 }}>
                          <div style={{ fontSize: 16.5, fontWeight: 700, color: 'var(--ink)' }}>Verify this receipt</div>
                          <p style={{ margin: '2px 0 0', fontSize: 14, color: 'var(--ink-secondary)' }}>
                            Make sure nobody altered the amount, or try charging the ticket twice.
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
                              Try charging again
                            </button>
                          )}
                        </div>
                        {(verifyingInline || inlineReport) && (
                          <div className={`banner ${verifyingInline ? 'verify-scan' : inlineReport?.report.valid ? 'ok' : 'bad'}`} style={{ marginTop: 14 }}>
                            {verifyingInline ? (
                              <span>Checking receipt…</span>
                            ) : inlineReport ? (
                              <>
                                <strong style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                                  {inlineReport.report.valid ? <Check size={14} /> : <X size={14} />}
                                  {inlineReport.label}: {inlineReport.report.valid ? 'Genuine & unchanged' : 'Tampering detected'}
                                </strong>
                                {inlineReport.report.first_failure && (
                                  <span style={{ fontSize: 13 }}>{inlineReport.report.first_failure.detail}</span>
                                )}
                              </>
                            ) : null}
                          </div>
                        )}
                      </PanelCard>
                    )}

                    {latestTx.status !== 'PAID' && activePerm && (
                      <div style={{ textAlign: 'center' }}>
                        <button type="button" className="btn-link muted" onClick={() => setStep(3)}>
                          ← Back to tickets
                        </button>
                      </div>
                    )}
                  </div>
                )}
              </motion.div>
            )}

            {/* ======================== ACTIVITY (APPLE CARD SIMPLICITY) ======================== */}
            {nav === 'activity' && (
              <motion.div key="nav-activity" className="section-stack" {...STAGE_TRANSITION}>
                <div className="page-header">
                  <SwissHeadline text="Activity" lines={['Activity']} className="page-title" />
                  <p className="page-sub">Every booking, blocked request, and receipt.</p>
                </div>

                <PanelCard tone={snapshot.invariant.balance_invariant_ok ? 'ok' : 'bad'} className="panel-pad">
                  <div className="row-between" style={{ marginBottom: 16, alignItems: 'flex-end' }}>
                    <div>
                      <div className="field-label">Remaining balance</div>
                      <div className="ledger-hero-num num">{formatInr(snapshot.invariant.ending_balance_paise, true)}</div>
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
                      transition={{ duration: 0.5, ease: EASE_OUT }}
                    />
                  </div>
                  <div className="row-between" style={{ marginTop: 12, fontSize: 13.5, color: 'var(--ink-secondary)' }}>
                    <span>Started with <strong className="num" style={{ color: 'var(--ink)' }}>{formatInr(snapshot.invariant.starting_balance_paise, true)}</strong></span>
                    <span>Spent <strong className="num" style={{ color: 'var(--ink)' }}>{formatInr(snapshot.invariant.ledger_debit_sum_paise, true)}</strong></span>
                  </div>
                </PanelCard>

                <PanelCard className="panel-pad">
                  <div style={{ display: 'flex', gap: 8, marginBottom: 10, flexWrap: 'wrap' }}>
                    <input
                      className="input-field"
                      style={{ flex: 1, minWidth: 180 }}
                      aria-label="Search activity"
                      placeholder="Search by seller or status…"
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
                      <p style={{ color: 'var(--ink-muted)', fontSize: 14.5, padding: '28px 0', margin: 0, textAlign: 'center' }}>
                        No bookings yet.
                      </p>
                    )}
                    {activityRows.map((tx, idx) => {
                      const paid = tx.status === 'PAID'
                      return (
                        <motion.button
                          key={tx.tx_id}
                          type="button"
                          className="activity-item"
                          initial={{ opacity: 0, y: 6 }}
                          animate={{ opacity: 1, y: 0 }}
                          transition={{ delay: Math.min(idx * 0.03, 0.24), duration: 0.2, ease: EASE_OUT }}
                          onClick={() => setDrawerTx(tx)}
                        >
                          <div style={{ minWidth: 0 }}>
                            <div className="activity-title">{humanReasonHeadline(tx)}</div>
                            <div className="activity-meta">
                              {humanSeller(tx.requested_seller_id)} · {formatIst(tx.decided_at || tx.issued_at)}
                            </div>
                          </div>
                          <div className="activity-right">
                            <strong className="num" style={{ fontSize: 15, color: paid ? 'var(--verified-text)' : 'var(--ink-secondary)' }}>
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
                      <div className="compare-list">
                        {[...snapshot.events].reverse().slice(0, 40).map((ev) => (
                          <div key={ev.seq} className="compare-row" style={{ gridTemplateColumns: '52px 1fr auto', padding: '9px 12px', fontSize: 12.5 }}>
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

            {/* ======================== SECURITY (TIME LOCK, COOLING, RECOVERY) ======================== */}
            {nav === 'security' && (
              <motion.div key="nav-security" className="section-stack" {...STAGE_TRANSITION}>
                <AdvancedSecurityHub
                  snapshot={snapshot}
                  serverNowSec={nowSec}
                  isOwner={isOwner}
                  onRefresh={loadSnapshot}
                />
              </motion.div>
            )}

            {/* ======================== SAFETY LAB (INCLUDES HARDWARE CONSOLE) ======================== */}
            {nav === 'lab' && (
              <motion.div key="nav-lab" className="section-stack" {...STAGE_TRANSITION}>
                <SafetyLab
                  snapshot={snapshot}
                  monitor={monitor}
                  isOwner={isOwner}
                  busy={busy}
                  requestedTab={labTab}
                  onTabChange={setLabTab}
                  onRefresh={loadSnapshot}
                  onSelectTx={(t) => setDrawerTx(t)}
                  onResume={handleResume}
                  onSimAction={handleSimAction}
                />

                <MonitorConsoleSection
                  monitor={monitor}
                  demoMode={snapshot.demo_mode}
                  isOwner={isOwner}
                  displayState={snapshot.device.display_state}
                  displayVerified={snapshot.device.display_verified}
                  onRefresh={async () => {
                    await loadSnapshot()
                  }}
                />
              </motion.div>
            )}
          </AnimatePresence>
        </main>

        <footer className="footer-bar">
          <span>Demo funds only · Works offline</span>
          <button type="button" className="btn-link muted" onClick={() => openLabTab('device')}>
            Key &amp; hardware settings
          </button>
        </footer>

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
