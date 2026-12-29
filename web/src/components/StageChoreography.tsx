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
        <span className="mono">FIG. 01 — AUTHORISATION BOUNDARY</span>
        <span className={`mono pipe-status-tag ${healthy ? 'ok' : 'bad'}`}>
          {healthy ? (mode === 'EXACT' ? 'MODE: EXACT QUOTE' : 'MODE: BOUNDED CAP') : 'STATE: HALTED'}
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

      <div className="pipe-footer-strip mono">
        <span>UNTRUSTED PROMPT PATH ───►</span>
        <span className={healthy ? 'pipe-hold-text' : 'pipe-halt-text'}>
          {healthy ? '‖ HARDWARE SIGNATURE REQUIRED' : '× EMERGENCY STOP ACTIVE'}
        </span>
      </div>
    </div>
  )
}

/* ---------------------------------------------------------------------------
 * Stage 01: Precision Swiss Vernier Caliper Boundary Gauge
 * Calibrated scale from ₹795 to ₹805 showing the exact 1-paisa cutoff line
 * between allowed (emerald) and blocked (vermilion diagonal hatch).
 * --------------------------------------------------------------------------- */
export function BoundaryGauge({
  mode,
  inclusive,
}: {
  mode: 'LIMIT' | 'EXACT'
  inclusive: boolean
}) {
  const fillPct = mode === 'EXACT' ? 100 : inclusive ? 56 : 48
  const ticks = [795, 796, 797, 798, 799, 800, 801, 802, 803, 804, 805]
  const labelLeft = mode === 'EXACT' ? 'Bound to 1 quote hash' : inclusive ? 'Allows ≤ ₹800.00' : 'Allows ≤ ₹799.99'
  const labelRight = mode === 'EXACT' ? 'No substitute' : inclusive ? 'Blocks ₹800.01+' : 'Blocks ₹800.00+'

  return (
    <div className="gauge-wrap" aria-hidden="true">
      {mode === 'LIMIT' && (
        <div className="vernier-ticks mono">
          {ticks.map((v) => (
            <span key={v} className={`v-tick ${v === 800 ? 'zero' : v % 5 === 0 ? 'major' : ''}`}>
              <i />
              {(v === 795 || v === 800 || v === 805) && <em>₹{v}</em>}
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
              {inclusive ? '800.00' : '799.99'}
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
        <span className="route-coord mono">13.08°N</span>
      </div>

      <svg className="route-arc-svg" viewBox="0 0 160 44" fill="none" aria-hidden="true">
        {/* Blueprint baseline + ticks */}
        <line x1="10" y1="30" x2="150" y2="30" stroke="currentColor" strokeOpacity="0.16" strokeWidth="1" />
        {[10, 38, 66, 94, 122, 150].map((x) => (
          <line key={x} x1={x} y1="27" x2={x} y2="33" stroke="currentColor" strokeOpacity="0.26" strokeWidth="1" />
        ))}
        {/* Dashed reference arc */}
        <path
          d="M10 30 Q80 -2 150 30"
          stroke="currentColor"
          strokeOpacity="0.22"
          strokeWidth="1.25"
          strokeDasharray="3 3"
        />
        {/* Active animated drawn arc */}
        <motion.path
          d="M10 30 Q80 -2 150 30"
          stroke="var(--accent)"
          strokeWidth="2"
          strokeLinecap="square"
          initial={reduce ? { pathLength: 1 } : { pathLength: 0 }}
          animate={{ pathLength: 1 }}
          transition={{ duration: 0.72, ease: SWISS_EASE }}
        />
        {/* Origin square node */}
        <rect x="6" y="26" width="8" height="8" fill="var(--ink)" />
        {/* Arrival node + pulse */}
        <motion.rect
          x="146"
          y="26"
          width="8"
          height="8"
          fill="var(--accent)"
          initial={reduce ? { scale: 1 } : { scale: 0 }}
          animate={{ scale: 1 }}
          transition={{ delay: 0.52, type: 'spring', stiffness: 460, damping: 24 }}
        />
        {!reduce && (
          <motion.circle
            cx="150"
            cy="30"
            r="9"
            stroke="var(--accent)"
            strokeWidth="1"
            fill="none"
            initial={{ scale: 0.7, opacity: 0.8 }}
            animate={{ scale: 1.9, opacity: 0 }}
            transition={{ duration: 1.8, repeat: Infinity, repeatDelay: 0.8, ease: 'easeOut' }}
          />
        )}
        {/* Moving transit marker along the curve */}
        {!reduce && (
          <circle r="3.2" fill="var(--verified)" stroke="var(--surface)" strokeWidth="1.4">
            <animateMotion dur="2.6s" begin="0.25s" repeatCount="indefinite" path="M10 30 Q80 -2 150 30" />
          </circle>
        )}
      </svg>

      <div className="route-station end">
        <span className="route-city-tag dest">{destination}</span>
        <span className="route-coord mono">12.97°N</span>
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
      <span className="bridge-proto mono">PG2</span>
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
            stroke="#14f09b"
            strokeOpacity="0.45"
            strokeWidth="1"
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
              stroke="#14f09b"
              strokeWidth="1.5"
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
            fill="rgba(20, 240, 155, 0.14)"
            stroke="#14f09b"
            strokeWidth="1.8"
            initial={reduce ? { pathLength: 1 } : { pathLength: 0 }}
            animate={{ pathLength: 1 }}
            transition={{ duration: 0.34, ease: SWISS_EASE }}
          />
          {/* Snapping mechanical shackle */}
          <motion.path
            d="M35 41v-6a9 9 0 0 1 18 0v6"
            stroke="#e4cdfa"
            strokeWidth="2.8"
            strokeLinecap="round"
            initial={reduce ? { y: 0 } : { y: -7 }}
            animate={{ y: 0 }}
            transition={{ delay: 0.08, type: 'spring', stiffness: 520, damping: 20 }}
          />
          <rect x="30" y="41" width="28" height="20" rx="4" fill="#047857" stroke="#14f09b" strokeWidth="1.6" />
          <motion.path
            d="M38 51l4 4 8-8.5"
            stroke="#ffffff"
            strokeWidth="2.6"
            strokeLinecap="round"
            strokeLinejoin="round"
            initial={reduce ? { pathLength: 1 } : { pathLength: 0 }}
            animate={{ pathLength: 1 }}
            transition={{ delay: 0.18, duration: 0.24, ease: SWISS_EASE }}
          />
        </svg>
      </div>
      <div className="signing-stamp-title">Signed by your Key</div>
      <div className="signing-stamp-sub mono">
        {mode === 'EXACT' ? 'LOCKED TO EXACT QUOTE HASH' : 'LOCKED TO SELLER · ROUTE · CAP'}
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
          <span className="settle-kicker mono">01 / VAULT</span>
          <span className="settle-label">Your balance</span>
          <span className="settle-sub mono">KEY AUTHORIZED</span>
        </div>

        <div className="settle-track paid">
          <motion.div
            className="settle-bar paid"
            initial={reduce ? { scaleX: 1 } : { scaleX: 0 }}
            animate={{ scaleX: 1 }}
            transition={{ duration: 0.58, ease: SWISS_EASE }}
          />
          <motion.span
            className="settle-chip paid mono"
            initial={reduce ? { x: 0, opacity: 1 } : { x: -46, opacity: 0 }}
            animate={{ x: 0, opacity: 1 }}
            transition={{ duration: 0.5, ease: SWISS_EASE, delay: 0.08 }}
          >
            <Check size={12} strokeWidth={2.8} /> {amountLabel}
          </motion.span>
          <span className="settle-seq mono">SIG OK · CAP OK · 1× DEBIT</span>
        </div>

        <div className="settle-node end">
          <span className="settle-kicker mono">02 / MERCHANT</span>
          <span className="settle-label">{sellerName}</span>
          <span className="settle-sub ok mono">SETTLED ONCE</span>
        </div>
      </div>
    )
  }

  return (
    <div className="settle-wrap blocked" aria-hidden="true">
      <div className="settle-node">
        <span className="settle-kicker mono">× ATTACK VECTOR</span>
        <span className="settle-label">Bad request</span>
        <span className="settle-sub bad mono">{sellerName}</span>
      </div>

      <div className="settle-track blocked">
        {/* Armored hatched Swiss deflection wall */}
        <div className="settle-wall" />
        {/* Packet fires toward the wall then physically recoils left */}
        <motion.div
          className="settle-strike"
          initial={reduce ? { x: 0, opacity: 1 } : { x: -58, opacity: 0 }}
          animate={
            reduce
              ? { x: 0, opacity: 1 }
              : {
                  x: [-58, 2, -14, -10],
                  opacity: [0, 1, 1, 1],
                  scale: [0.9, 1.12, 0.96, 1],
                }
          }
          transition={{ duration: 0.62, times: [0, 0.42, 0.72, 1], ease: SWISS_EASE }}
        >
          <ShieldAlert size={16} strokeWidth={2.2} />
        </motion.div>
        <motion.span
          className="settle-blocked-tag mono"
          initial={reduce ? { opacity: 1 } : { opacity: 0, y: 6 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ delay: 0.28, duration: 0.26, ease: SWISS_EASE }}
        >
          <X size={11} strokeWidth={2.8} /> ₹0 DEBITED · DEFLECTED
        </motion.span>
      </div>

      <div className="settle-node end">
        <span className="settle-kicker mono">PROTECTED</span>
        <span className="settle-label">Your balance</span>
        <span className="settle-sub ok mono">UNTOUCHED</span>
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
          <strong style={{ color: 'var(--verified)' }}>{paidCount} WON</strong>
          {' / '}
          <strong style={{ color: 'var(--danger)' }}>{count - paidCount} BLOCKED</strong>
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
