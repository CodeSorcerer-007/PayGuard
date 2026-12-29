import { motion, useReducedMotion, useScroll, useSpring } from 'motion/react'
import { useEffect, useRef, useState } from 'react'
import { formatInr, shortHex } from '../format'
import type { DashboardSnapshot, MonitorStatus } from '../types'

const SWISS_EASE = [0.16, 1, 0.3, 1] as const

/* ---------------------------------------------------------------------------
 * Masked Swiss Display Headline (Kinetic Typography)
 * Reveals each logical line upward from a clipped baseline while preserving the
 * exact accessible heading name via aria-label for screen readers and tests.
 * --------------------------------------------------------------------------- */
export function SwissHeadline({
  text,
  lines,
  className = 'swiss-h1',
  as = 'h1',
  delay = 0.04,
}: {
  text: string
  lines?: string[]
  className?: string
  as?: 'h1' | 'h2'
  delay?: number
}) {
  const reduce = useReducedMotion()
  const rendered = lines && lines.length > 0 ? lines : [text]
  const Tag = as === 'h2' ? 'h2' : 'h1'

  return (
    <Tag className={className} aria-label={text}>
      {rendered.map((line, idx) => (
        <span key={`${line}-${idx}`} className="swiss-line-mask" aria-hidden="true">
          <motion.span
            className="swiss-line-inner"
            initial={reduce ? false : { y: '108%', opacity: 0 }}
            animate={{ y: '0%', opacity: 1 }}
            transition={{
              duration: 0.54,
              delay: delay + idx * 0.07,
              ease: SWISS_EASE,
            }}
          >
            {line}
          </motion.span>
        </span>
      ))}
    </Tag>
  )
}

/* ---------------------------------------------------------------------------
 * Continuous Vermilion Scroll Progress Hairline pinned beneath the topbar.
 * --------------------------------------------------------------------------- */
export function ScrollProgressRule() {
  const reduce = useReducedMotion()
  const { scrollYProgress } = useScroll()
  const scaleX = useSpring(scrollYProgress, {
    stiffness: 280,
    damping: 32,
    restDelta: 0.001,
  })

  if (reduce) return null
  return (
    <motion.div
      className="scroll-progress-rule"
      style={{ scaleX }}
      aria-hidden="true"
    />
  )
}

/* ---------------------------------------------------------------------------
 * Live Drafting Coordinate Readout (Swiss Registration Crosshair Telemetry)
 * Subtle, non-blocking pointer tracking in the bottom-right viewport corner on
 * desktop pointer devices. Never intercepts clicks; hidden on touch/reduced.
 * --------------------------------------------------------------------------- */
export function CoordinateTracker() {
  const reduce = useReducedMotion()
  const [coords, setCoords] = useState<{ x: number; y: number } | null>(null)
  const [isCoarse, setIsCoarse] = useState(false)

  useEffect(() => {
    const mq = window.matchMedia?.('(pointer: coarse)')
    if (mq?.matches) {
      setIsCoarse(true)
      return
    }
    let raf = 0
    let latest = { x: 0, y: 0 }
    const onMove = (e: PointerEvent) => {
      latest = { x: Math.round(e.clientX), y: Math.round(e.clientY) }
      if (!raf) {
        raf = requestAnimationFrame(() => {
          raf = 0
          setCoords(latest)
        })
      }
    }
    const onLeave = () => setCoords(null)
    window.addEventListener('pointermove', onMove, { passive: true })
    document.addEventListener('pointerleave', onLeave)
    return () => {
      if (raf) cancelAnimationFrame(raf)
      window.removeEventListener('pointermove', onMove)
      document.removeEventListener('pointerleave', onLeave)
    }
  }, [])

  if (reduce || isCoarse || !coords) return null
  const pad = (n: number) => String(n).padStart(4, '0')

  return (
    <div className="coord-hud" aria-hidden="true">
      <span className="coord-cross">+</span>
      <span className="mono">
        X:{pad(coords.x)} · Y:{pad(coords.y)}
      </span>
    </div>
  )
}

/* ---------------------------------------------------------------------------
 * Live Ruled Swiss Telemetry Marquee (Seamless 0 -> -50% Infinite Loop)
 * Uses ONLY real live state from PayGuard snapshot + monitor (zero vanity stats).
 * Pauses smoothly on hover; renders static wrapped bar on reduced-motion.
 * --------------------------------------------------------------------------- */
export function SwissTelemetryTape({
  snapshot,
  monitor,
  nowSec,
}: {
  snapshot: DashboardSnapshot
  monitor: MonitorStatus | null
  nowSec: number
}) {
  const istClock = (() => {
    try {
      return new Intl.DateTimeFormat('en-IN', {
        timeZone: 'Asia/Kolkata',
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit',
        hour12: false,
      }).format(new Date(nowSec * 1000)) + ' IST'
    } catch {
      return '--:--:-- IST'
    }
  })()

  const derivedProfile =
    snapshot.runtime?.profile ||
    (snapshot.signer_mode === 'serial'
      ? monitor?.port
        ? 'hardware'
        : 'hybrid'
      : monitor?.port
      ? 'hybrid'
      : 'software')

  const items: { label: string; value: string; tone?: 'ok' | 'bad' | 'warn' }[] = [
    { label: 'PROTO', value: 'PG2' },
    {
      label: 'MODE',
      value: derivedProfile.toUpperCase(),
      tone: derivedProfile === 'hardware' ? (snapshot.device.online && monitor?.connected ? 'ok' : 'warn') : 'ok',
    },
    {
      label: 'KEY',
      value: snapshot.signer_mode === 'simulator' ? 'PRACTICE SIM' : 'USB HARDWARE',
      tone: snapshot.device.online && !snapshot.device.key_mismatch ? 'ok' : 'bad',
    },
    {
      label: 'STOP',
      value: snapshot.policy.stopped ? 'PAUSED' : 'CLEAR',
      tone: snapshot.policy.stopped ? 'bad' : 'ok',
    },
    {
      label: 'POLICY',
      value: `v${snapshot.policy.policy_version} / GEN ${snapshot.policy.auth_generation}`,
    },
    {
      label: 'LEDGER',
      value: snapshot.invariant.balance_invariant_ok ? 'INVARIANT OK' : 'CHECK REQUIRED',
      tone: snapshot.invariant.balance_invariant_ok ? 'ok' : 'bad',
    },
    {
      label: 'FP',
      value: snapshot.device.enrolled_fingerprint
        ? shortHex(snapshot.device.enrolled_fingerprint, 10)
        : 'UNPAIRED',
    },
    {
      label: 'MONITOR',
      value: monitor ? monitor.system_state : 'STANDBY',
      tone:
        monitor?.system_state === 'STOPPED'
          ? 'bad'
          : monitor?.system_state === 'ALERT'
          ? 'warn'
          : 'ok',
    },
    {
      label: 'FUNDS',
      value: `${formatInr(snapshot.policy.balance_paise, true)} SIM`,
    },
    { label: 'CLK', value: istClock },
  ]

  const renderSequence = (prefix: string) =>
    items.map((item, idx) => (
      <span key={`${prefix}-${idx}`} className="tape-item">
        <span className="tape-sep" aria-hidden="true">/</span>
        <span className="tape-key">{item.label}</span>
        <span className={`tape-val ${item.tone ? `tone-${item.tone}` : ''}`}>
          {item.value}
        </span>
      </span>
    ))

  return (
    <div className="telemetry-tape" aria-label="Live system parameters">
      <div className="tape-track">
        <div className="tape-group">{renderSequence('a')}</div>
        <div className="tape-group" aria-hidden="true">{renderSequence('b')}</div>
      </div>
    </div>
  )
}

/* ---------------------------------------------------------------------------
 * Architectural Crosshair Marks (Swiss registration `+` on corners)
 * --------------------------------------------------------------------------- */
export function RegistrationMarks({ accent = false }: { accent?: boolean }) {
  return (
    <>
      <span className={`reg-mark tl ${accent ? 'is-accent' : ''}`} aria-hidden="true" />
      <span className={`reg-mark tr ${accent ? 'is-accent' : ''}`} aria-hidden="true" />
      <span className={`reg-mark bl ${accent ? 'is-accent' : ''}`} aria-hidden="true" />
      <span className={`reg-mark br ${accent ? 'is-accent' : ''}`} aria-hidden="true" />
    </>
  )
}

/* ---------------------------------------------------------------------------
 * Magnetic Swiss Action Button (subtle physical pointer attraction)
 * Uses translateX/Y only with pointer: fine guard and reduced-motion bypass.
 * --------------------------------------------------------------------------- */
export function MagneticButton({
  children,
  className = '',
  strength = 0.14,
  ...rest
}: React.ButtonHTMLAttributes<HTMLButtonElement> & { strength?: number }) {
  const ref = useRef<HTMLButtonElement | null>(null)
  const reduce = useReducedMotion()
  const [offset, setOffset] = useState({ x: 0, y: 0 })

  function onMove(e: React.PointerEvent<HTMLButtonElement>) {
    if (reduce || e.pointerType === 'touch' || !ref.current || rest.disabled) return
    const r = ref.current.getBoundingClientRect()
    const x = (e.clientX - r.left - r.width / 2) * strength
    const y = (e.clientY - r.top - r.height / 2) * strength
    setOffset({ x, y })
  }

  function onLeave() {
    setOffset({ x: 0, y: 0 })
  }

  return (
    <motion.button
      ref={ref}
      className={className}
      onPointerMove={onMove}
      onPointerLeave={onLeave}
      animate={{ x: offset.x, y: offset.y }}
      whileTap={rest.disabled ? undefined : { scale: 0.985 }}
      transition={{ type: 'spring', stiffness: 420, damping: 28, mass: 0.6 }}
      {...(rest as any)}
    >
      {children}
    </motion.button>
  )
}
