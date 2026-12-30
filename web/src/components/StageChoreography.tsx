import { motion, useReducedMotion } from 'motion/react'
import {
  ArrowRight,
  Check,
  KeyRound,
  Lock,
  MessageSquareText,
  ReceiptText,
  ShieldAlert,
  ShieldCheck,
  X,
} from 'lucide-react'
import { formatInr } from '../format'

const SWISS_EASE = [0.16, 1, 0.3, 1] as const

/* ---------------------------------------------------------------------------
 * Stage 01: Architectural 4-Chamber Security Gate Schematic (SVG + Motion)
 * Shows an untrusted prompt packet entering from chamber 01, parsed into rules
 * at 02, and physically halted at the oscillating mechanical 03 KEY GATE shutter
 * before it can ever cross the diagonal-hatched bulkhead into 04 SETTLEMENT.
 * --------------------------------------------------------------------------- */
export function SecurityPipelineDiagram({
  mode,
  healthy,
}: {
  mode: 'LIMIT' | 'EXACT'
  healthy: boolean
}) {
  const reduce = useReducedMotion()
  const nodes = [
    { id: '01', label: 'Chat request', sub: 'Untrusted', Icon: MessageSquareText, role: 'input' as const },
    { id: '02', label: 'Rule parser', sub: mode === 'EXACT' ? 'Exact hash' : 'Cap + seller', Icon: ReceiptText, role: 'parse' as const },
    { id: '03', label: 'Key gate', sub: healthy ? 'Stops here' : 'STOP latched', Icon: KeyRound, role: 'gate' as const },
    { id: '04', label: 'Settlement', sub: 'Only if signed', Icon: ShieldCheck, role: 'vault' as const },
  ]

  return (
    <div
      className={`pipe-stage ${healthy ? '' : 'is-stopped'}`}
      aria-label="Payment flow: Chat request to rule parser, held at your Hardware Key gate before any settlement"
    >
      <div className="pipe-header-strip">
        <span className="pipe-strip-title">How PayGuard protects your balance</span>
        <span className={`badge ${healthy ? 'accent-soft' : 'bad'}`}>
          {healthy ? (mode === 'EXACT' ? 'Exact quote mode' : 'Spending cap mode') : 'Emergency stop active'}
        </span>
      </div>

      <div className="pipe-blueprint">
        {/* Calibrated ruler ticks behind the bus */}
        <div className="pipe-ruler" aria-hidden="true">
          {[0, 12.5, 25, 37.5, 50, 62.5, 75, 87.5, 100].map((pct) => (
            <span
              key={pct}
              className={`pipe-ruler-tick ${pct % 25 === 0 ? 'major' : ''}`}
              style={{ left: `${pct}%` }}
            />
          ))}
        </div>

        {/* Signal track + traveling request packet + shutter bulkhead */}
        <div className="pipe-track" aria-hidden="true">
          <div className="pipe-wire" />
          <motion.div
            className={`pipe-fill ${healthy ? '' : 'paused'}`}
            initial={reduce ? { scaleX: 0.66 } : { scaleX: 0 }}
            animate={{ scaleX: healthy ? 0.66 : 0.66 }}
            transition={{ duration: 0.65, ease: SWISS_EASE, delay: 0.1 }}
          />
          {/* Bulkhead hatched barrier isolating Settlement chamber */}
          <div className={`pipe-bulkhead ${healthy ? '' : 'bad'}`} />

          {!reduce && healthy && (
            <>
              <motion.span
                className="pipe-packet"
                initial={{ left: '2%', opacity: 0 }}
                animate={{
                  left: ['2%', '34%', '62.5%', '62.5%', '60.5%', '62.5%'],
                  opacity: [0, 1, 1, 1, 0.9, 0],
                  scale: [0.85, 1, 1.15, 0.95, 0.9, 0.6],
                }}
                transition={{
                  duration: 3.1,
                  repeat: Infinity,
                  repeatDelay: 0.55,
                  times: [0, 0.28, 0.54, 0.64, 0.78, 1],
                  ease: SWISS_EASE,
                }}
              />
              {/* Secondary faint scout packet for continuous flow rhythm */}
              <motion.span
                className="pipe-packet echo"
                initial={{ left: '2%', opacity: 0 }}
                animate={{
                  left: ['2%', '62%'],
                  opacity: [0, 0.55, 0],
                }}
                transition={{
                  duration: 3.1,
                  delay: 1.55,
                  repeat: Infinity,
                  repeatDelay: 0.55,
                  ease: SWISS_EASE,
                }}
              />
              {/* Vertical laser stop bar pulsing at impact point */}
              <motion.span
                className="pipe-stop-flash"
                animate={{ opacity: [0.35, 1, 0.35], scaleY: [0.85, 1.25, 0.85] }}
                transition={{ duration: 3.1, repeat: Infinity, repeatDelay: 0.55, times: [0.45, 0.56, 0.82] }}
              />
            </>
          )}
        </div>

        <div className="pipe-nodes">
          {nodes.map((s, idx) => {
            const Icon = s.Icon
            return (
              <motion.div
                key={s.id}
                className={`pipe-node role-${s.role}`}
                initial={reduce ? false : { opacity: 0, y: 10 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.38, delay: 0.08 + idx * 0.07, ease: SWISS_EASE }}
              >
                <span className="pipe-index mono">{s.id}</span>
                <span className={`pipe-icon ${s.role === 'gate' ? (healthy ? 'gate' : 'stopped') : ''}`}>
                  <Icon size={16} strokeWidth={1.85} aria-hidden="true" />
                  {s.role === 'gate' && !reduce && healthy && (
                    <motion.span
                      className="pipe-gate-ring"
                      initial={{ scale: 0.92, opacity: 0.65 }}
                      animate={{ scale: 1.48, opacity: 0 }}
                      transition={{ duration: 1.8, repeat: Infinity, repeatDelay: 1.85, ease: 'easeOut' }}
                      aria-hidden="true"
                    />
                  )}
                </span>
                <span className="pipe-label">{s.label}</span>
                <span className="pipe-sub mono">{s.sub}</span>
              </motion.div>
            )
          })}
        </div>
      </div>

      <div className="pipe-footer-strip">
        <span>AI prompt stays untrusted until signed</span>
        <span className={healthy ? 'pipe-hold-text' : 'pipe-halt-text'}>
          {healthy ? 'Hardware signature required before payment' : 'Emergency stop active'}
        </span>
      </div>
    </div>
  )
}

/* ---------------------------------------------------------------------------
 * Stage 01: Precision Swiss Vernier Caliper Boundary Gauge
 * Calibrated scale centered dynamically on the user's entered amount, showing
 * the exact 1-paisa cutoff line between allowed and blocked.
 * --------------------------------------------------------------------------- */
export function BoundaryGauge({
  mode,
  inclusive,
  baseAmountPaise = 80000,
}: {
  mode: 'LIMIT' | 'EXACT'
  inclusive: boolean
  baseAmountPaise?: number
}) {
  const safeBase = Math.max(100, Math.round(baseAmountPaise))
  const centerRupees = Math.round(safeBase / 100)
  const startRupees = Math.max(0, centerRupees - 5)
  const ticks = Array.from({ length: 11 }, (_, idx) => startRupees + idx)
  const allowCapPaise = inclusive ? safeBase : Math.max(1, safeBase - 1)
  const blockMinPaise = inclusive ? safeBase + 1 : safeBase
  const rangeStartPaise = startRupees * 100
  const rangeSpanPaise = 1000
  const rawPct = ((allowCapPaise - rangeStartPaise) / rangeSpanPaise) * 100
  const fillPct = mode === 'EXACT' ? 100 : Math.max(12, Math.min(88, rawPct))
  const labelLeft = mode === 'EXACT' ? 'Bound to 1 quote hash' : `Allows ≤ ${formatInr(allowCapPaise)}`
  const labelRight = mode === 'EXACT' ? 'No substitute' : `Blocks ${formatInr(blockMinPaise)}+`

  return (
    <div className="gauge-wrap" aria-hidden="true">
      {mode === 'LIMIT' && (
        <div className="vernier-ticks mono">
          {ticks.map((v) => (
            <span key={v} className={`v-tick ${v === centerRupees ? 'zero' : v % 5 === 0 ? 'major' : ''}`}>
              <i />
              {(v === startRupees || v === centerRupees || v === startRupees + 10) && (
                <em>{formatInr(v * 100, true)}</em>
              )}
            </span>
          ))}
        </div>
      )}

      <div className={`gauge-rail ${mode === 'EXACT' ? 'is-exact' : ''}`}>
        <motion.div
          className={`gauge-fill ${mode === 'EXACT' ? 'exact' : ''}`}
          initial={false}
          animate={{ scaleX: fillPct / 100 }}
          transition={{ type: 'spring', stiffness: 380, damping: 32 }}
        />
        {mode === 'LIMIT' && (
          <motion.span
            className="gauge-pin"
            initial={false}
            animate={{ left: `${fillPct}%` }}
            transition={{ type: 'spring', stiffness: 380, damping: 32 }}
          >
            <span className="gauge-pin-head mono">
              {(allowCapPaise / 100).toFixed(2)}
            </span>
          </motion.span>
        )}
      </div>

      <div className="gauge-labels mono">
        <span className="ok">{labelLeft}</span>
        <span className="bad">{labelRight}</span>
      </div>
    </div>
  )
}

/* ---------------------------------------------------------------------------
 * Stage 02: Swiss Federal Railway (SBB)-inspired Route Transit Diagram
 * Crisp geometric arc with waypoint ticks, live gliding transit marker,
 * and pulsing arrival beacon.
 * --------------------------------------------------------------------------- */
export function RouteCoachArc({ origin, destination }: { origin: string; destination: string }) {
  const reduce = useReducedMotion()
  return (
    <div className="route-line-wrap" aria-label={`Route from ${origin} to ${destination}`}>
      <div className="route-station">
        <span className="route-city-tag">{origin}</span>
      </div>

      <svg className="route-arc-svg" viewBox="0 0 160 40" fill="none" aria-hidden="true">
        <line x1="10" y1="26" x2="150" y2="26" stroke="currentColor" strokeOpacity="0.14" strokeWidth="1.2" />
        <path
          d="M10 26 Q80 -2 150 26"
          stroke="currentColor"
          strokeOpacity="0.16"
          strokeWidth="1.25"
          strokeDasharray="3 3"
        />
        <motion.path
          d="M10 26 Q80 -2 150 26"
          stroke="var(--accent)"
          strokeWidth="2"
          strokeLinecap="round"
          initial={reduce ? { pathLength: 1 } : { pathLength: 0 }}
          animate={{ pathLength: 1 }}
          transition={{ duration: 0.65, ease: SWISS_EASE }}
        />
        <circle cx="10" cy="26" r="4" fill="var(--ink)" />
        <motion.circle
          cx="150"
          cy="26"
          r="4"
          fill="var(--accent)"
          initial={reduce ? { scale: 1 } : { scale: 0 }}
          animate={{ scale: 1 }}
          transition={{ delay: 0.45, type: 'spring', stiffness: 460, damping: 24 }}
        />
        {!reduce && (
          <circle r="3" fill="var(--verified)" stroke="#ffffff" strokeWidth="1.4">
            <animateMotion dur="2.6s" begin="0.2s" repeatCount="indefinite" path="M10 26 Q80 -2 150 26" />
          </circle>
        )}
      </svg>

      <div className="route-station end">
        <span className="route-city-tag dest">{destination}</span>
      </div>
    </div>
  )
}

/* ---------------------------------------------------------------------------
 * Stage 02: Live Encrypted Signal Conduit (Pass <-> Hardware Key)
 * --------------------------------------------------------------------------- */
export function PassKeyBridge({
  signed,
  pagesViewed,
  totalPages,
  healthy,
}: {
  signed: boolean
  pagesViewed: number
  totalPages: number
  healthy: boolean
}) {
  const reduce = useReducedMotion()
  const readyToSign = pagesViewed >= totalPages && healthy

  return (
    <div className="bridge-col" aria-hidden="true">
      <div className={`bridge-pill mono ${signed ? 'signed' : readyToSign ? 'ready' : ''}`}>
        {signed ? (
          <>
            <Lock size={11} strokeWidth={2.2} />
            <span>SIGNED</span>
          </>
        ) : (
          <>
            <KeyRound size={11} strokeWidth={2.2} />
            <span>{readyToSign ? 'READY' : `${Math.min(pagesViewed, totalPages)}/${totalPages}`}</span>
          </>
        )}
      </div>

      <div className="bridge-lanes">
        <div className="bridge-rail">
          <motion.span
            className={`bridge-signal ${signed ? 'signed' : ''}`}
            initial={false}
            animate={
              reduce
                ? { scaleX: signed ? 1 : 0.45 }
                : signed
                ? { x: ['0%', '0%'], opacity: 1 }
                : { x: ['-100%', '100%'], opacity: [0, 1, 0] }
            }
            transition={{
              duration: signed ? 0.3 : 1.25,
              repeat: reduce || signed ? 0 : Infinity,
              ease: 'linear',
            }}
          />
        </div>
        <div className="bridge-rail secondary">
          <motion.span
            className={`bridge-signal ${signed ? 'signed' : ''}`}
            initial={false}
            animate={
              reduce
                ? { scaleX: signed ? 1 : 0.3 }
                : signed
                ? { x: ['0%', '0%'], opacity: 1 }
                : { x: ['100%', '-100%'], opacity: [0, 0.7, 0] }
            }
            transition={{
              duration: signed ? 0.3 : 1.75,
              delay: 0.3,
              repeat: reduce || signed ? 0 : Infinity,
              ease: 'linear',
            }}
          />
        </div>
      </div>

      <span className={`bridge-arrow ${signed ? 'signed' : ''}`}>
        {signed ? <Check size={13} strokeWidth={2.6} /> : <ArrowRight size={13} strokeWidth={2.2} />}
      </span>
      <span className="bridge-proto">Key</span>
    </div>
  )
}

/* ---------------------------------------------------------------------------
 * Stage 02 -> 03: Mechanical Padlock Seal Snap Ceremony
 * Rotating Swiss reticle ring + snapping shackle + radiating lock wave.
 * --------------------------------------------------------------------------- */
export function LockShutStamp({ mode }: { mode: 'LIMIT' | 'EXACT' }) {
  const reduce = useReducedMotion()
  return (
    <motion.div
      className="signing-stamp"
      role="status"
      aria-live="polite"
      initial={reduce ? false : { opacity: 0, scale: 0.94 }}
      animate={{ opacity: 1, scale: 1 }}
      transition={{ duration: 0.22, ease: SWISS_EASE }}
    >
      <div className="lock-seal">
        <svg width="88" height="88" viewBox="0 0 88 88" fill="none" aria-hidden="true">
          {/* Outer rotating calibration ring */}
          <motion.circle
            cx="44"
            cy="44"
            r="39"
            stroke="#34D399"
            strokeOpacity="0.45"
            strokeWidth="1.2"
            strokeDasharray="4 4"
            initial={reduce ? { rotate: 0 } : { rotate: -40 }}
            animate={{ rotate: 0 }}
            transition={{ duration: 0.55, ease: SWISS_EASE }}
            style={{ originX: '44px', originY: '44px' }}
          />
          {/* Expanding lock confirmation shockwave */}
          {!reduce && (
            <motion.circle
              cx="44"
              cy="44"
              r="30"
              stroke="#6EE7B7"
              strokeWidth="1.4"
              initial={{ scale: 0.8, opacity: 0.9 }}
              animate={{ scale: 1.32, opacity: 0 }}
              transition={{ duration: 0.6, ease: 'easeOut' }}
              style={{ originX: '44px', originY: '44px' }}
            />
          )}
          {/* Inner solid seal */}
          <motion.circle
            cx="44"
            cy="44"
            r="28"
            fill="rgba(16, 185, 129, 0.22)"
            stroke="#6EE7B7"
            strokeWidth="1.6"
            initial={reduce ? { pathLength: 1 } : { pathLength: 0 }}
            animate={{ pathLength: 1 }}
            transition={{ duration: 0.34, ease: SWISS_EASE }}
          />
          {/* Snapping mechanical shackle */}
          <motion.path
            d="M35 41v-6a9 9 0 0 1 18 0v6"
            stroke="#F8FAFC"
            strokeWidth="2.6"
            strokeLinecap="round"
            initial={reduce ? { y: 0 } : { y: -7 }}
            animate={{ y: 0 }}
            transition={{ delay: 0.08, type: 'spring', stiffness: 520, damping: 20 }}
          />
          <rect x="30" y="41" width="28" height="20" rx="5" fill="#059669" stroke="#6EE7B7" strokeWidth="1.4" />
          <motion.path
            d="M38 51l4 4 8-8.5"
            stroke="#FFFFFF"
            strokeWidth="2.4"
            strokeLinecap="round"
            strokeLinejoin="round"
            initial={reduce ? { pathLength: 1 } : { pathLength: 0 }}
            animate={{ pathLength: 1 }}
            transition={{ delay: 0.18, duration: 0.24, ease: SWISS_EASE }}
          />
        </svg>
      </div>
      <div className="signing-stamp-title">Signed by your Key</div>
      <div className="signing-stamp-sub">
        {mode === 'EXACT' ? 'Locked to this exact ticket' : 'Locked to seller, route, and limit'}
      </div>
    </motion.div>
  )
}

/* ---------------------------------------------------------------------------
 * Stage 04: Choreographed Settlement Clearing Rail (PAID) vs
 * Armored Barrier Ricochet Deflection (BLOCKED).
 * --------------------------------------------------------------------------- */
export function SettlementFlowDiagram({
  variant,
  amountLabel,
  sellerName,
}: {
  variant: 'paid' | 'blocked'
  amountLabel: string
  sellerName: string
}) {
  const reduce = useReducedMotion()

  if (variant === 'paid') {
    return (
      <div className="settle-wrap paid" aria-hidden="true">
        <div className="settle-node">
          <span className="settle-kicker">From</span>
          <span className="settle-label">Your balance</span>
          <span className="settle-sub">Approved by Key</span>
        </div>

        <div className="settle-track paid">
          <motion.div
            className="settle-bar paid"
            initial={reduce ? { scaleX: 1 } : { scaleX: 0 }}
            animate={{ scaleX: 1 }}
            transition={{ duration: 0.54, ease: SWISS_EASE }}
          />
          <motion.span
            className="settle-chip paid"
            initial={reduce ? { x: 0, opacity: 1 } : { x: -40, opacity: 0 }}
            animate={{ x: 0, opacity: 1 }}
            transition={{ duration: 0.46, ease: SWISS_EASE, delay: 0.08 }}
          >
            <Check size={12} strokeWidth={2.8} /> {amountLabel}
          </motion.span>
          <span className="settle-seq">Charged once</span>
        </div>

        <div className="settle-node end">
          <span className="settle-kicker">To</span>
          <span className="settle-label">{sellerName}</span>
          <span className="settle-sub ok">Paid</span>
        </div>
      </div>
    )
  }

  return (
    <div className="settle-wrap blocked" aria-hidden="true">
      <div className="settle-node">
        <span className="settle-kicker">Request</span>
        <span className="settle-label">Unapproved charge</span>
        <span className="settle-sub bad">{sellerName}</span>
      </div>

      <div className="settle-track blocked">
        <div className="settle-wall" />
        <motion.div
          className="settle-strike"
          initial={reduce ? { x: 0, opacity: 1 } : { x: -52, opacity: 0 }}
          animate={
            reduce
              ? { x: 0, opacity: 1 }
              : {
                  x: [-52, 2, -12, -8],
                  opacity: [0, 1, 1, 1],
                  scale: [0.92, 1.1, 0.96, 1],
                }
          }
          transition={{ duration: 0.58, times: [0, 0.42, 0.72, 1], ease: SWISS_EASE }}
        >
          <ShieldAlert size={16} strokeWidth={2.2} />
        </motion.div>
        <motion.span
          className="settle-blocked-tag"
          initial={reduce ? { opacity: 1 } : { opacity: 0, y: 6 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ delay: 0.25, duration: 0.24, ease: SWISS_EASE }}
        >
          <X size={11} strokeWidth={2.8} /> Blocked · ₹0 taken
        </motion.span>
      </div>

      <div className="settle-node end">
        <span className="settle-kicker">Your balance</span>
        <span className="settle-label">Protected</span>
        <span className="settle-sub ok">Unchanged</span>
      </div>
    </div>
  )
}

/* ---------------------------------------------------------------------------
 * Safety Lab: Live 20-Request Concurrency Race Matrix
 * Visualizes 20 simultaneous requests slamming 1 single-use lock:
 * exactly 1 wins (emerald), 19 snap blocked (vermilion hatch).
 * --------------------------------------------------------------------------- */
export function RaceResultGrid({
  paidCount,
  total,
  label,
}: {
  paidCount: number
  total: number
  label: string
}) {
  const reduce = useReducedMotion()
  const count = Math.min(20, Math.max(1, total))
  const winPct = Math.round((paidCount / count) * 100)

  return (
    <div className="race-viz" aria-label={label}>
      <div className="race-viz-head">
        <span className="mono">{label}</span>
        <span className="mono">
        <span className="mono">{paidCount} allowed</span>
        {' · '}
        <span style={{ color: 'var(--danger-text)' }}>{count - paidCount} blocked</span>
        </span>
      </div>

      {/* Ratio bar */}
      <div className="race-ratio-bar" aria-hidden="true">
        <motion.div
          className="race-ratio-win"
          initial={reduce ? { scaleX: winPct / 100 } : { scaleX: 0 }}
          animate={{ scaleX: winPct / 100 }}
          transition={{ duration: 0.45, ease: SWISS_EASE }}
        />
      </div>

      <div className="race-grid">
        {Array.from({ length: count }).map((_, idx) => {
          const isWinner = idx < paidCount
          return (
            <motion.span
              key={idx}
              className={`race-cell ${isWinner ? 'win' : 'block'}`}
              title={`Request ${idx + 1}: ${isWinner ? 'Paid once' : 'Blocked'}`}
              initial={reduce ? false : { opacity: 0, y: 6, scale: 0.85 }}
              animate={{ opacity: 1, y: 0, scale: 1 }}
              transition={{
                delay: reduce ? 0 : idx * 0.022,
                duration: 0.22,
                ease: SWISS_EASE,
              }}
            >
              <span className="race-cell-num mono">{String(idx + 1).padStart(2, '0')}</span>
              {isWinner ? <Check size={12} strokeWidth={2.8} /> : <X size={11} strokeWidth={2.4} />}
            </motion.span>
          )
        })}
      </div>
    </div>
  )
}

/* ---------------------------------------------------------------------------
 * Safety Lab: Split Payment Cumulative Cap Allocation Diagram
 * --------------------------------------------------------------------------- */
export function SplitAllowanceBar({
  spentPaise,
  capPaise = 80000,
}: {
  spentPaise: number
  capPaise?: number
}) {
  const reduce = useReducedMotion()
  const firstPct = 45000 / capPaise
  const secondPct = Math.max(0, spentPaise - 45000) / capPaise

  return (
    <div className="split-viz" aria-label="Split payment cap allocation">
      <div className="split-viz-head mono">
        <span>2-USE CAP ALLOCATION (₹{capPaise / 100})</span>
        <span style={{ color: 'var(--verified)' }}>₹{(spentPaise / 100).toFixed(0)} USED / ₹{capPaise / 100}</span>
      </div>
      <div className="split-bar-track">
        <motion.div
          className="split-seg seg-a"
          style={{ width: `${Math.min(100, firstPct * 100)}%` }}
          initial={reduce ? { scaleX: 1 } : { scaleX: 0 }}
          animate={{ scaleX: 1 }}
          transition={{ duration: 0.4, ease: SWISS_EASE }}
        >
          <span className="mono">₹450</span>
        </motion.div>
        <motion.div
          className="split-seg seg-b"
          style={{ width: `${Math.min(100, secondPct * 100)}%` }}
          initial={reduce ? { scaleX: 1 } : { scaleX: 0 }}
          animate={{ scaleX: 1 }}
          transition={{ delay: 0.24, duration: 0.4, ease: SWISS_EASE }}
        >
          <span className="mono">₹350</span>
        </motion.div>
      </div>
      <div className="split-legend mono">
        <span><i className="dot-a" /> ₹450 PAID (USE 1)</span>
        <span><i className="dot-x" /> ₹400 REJECTED (OVER CAP)</span>
        <span><i className="dot-b" /> ₹350 PAID (USE 2)</span>
      </div>
    </div>
  )
}
