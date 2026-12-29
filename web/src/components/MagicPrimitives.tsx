import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Lock } from 'lucide-react'
import { formatInr } from '../format'
import { BoundaryGauge } from './StageChoreography'
import { RegistrationMarks } from './SwissChrome'

/* Architectural Swiss Cell with razor hairlines & optional registration crosshairs */
export function PanelCard({
  children,
  tone = 'neutral',
  className = '',
  marks = false,
}: {
  children: ReactNode
  tone?: 'neutral' | 'ok' | 'warn' | 'bad'
  className?: string
  marks?: boolean
}) {
  return (
    <div className={`panel-card tone-${tone} ${marks ? 'has-marks' : ''} ${className}`}>
      {marks && <RegistrationMarks accent={tone === 'bad'} />}
      {children}
    </div>
  )
}

/* Swiss Mechanical Split-Flap / Rolling Balance Ticker with ledger delta badge */
export function NumberTicker({
  paise,
  trimZero = true,
  className = '',
}: {
  paise: number
  trimZero?: boolean
  className?: string
}) {
  const [display, setDisplay] = useState(paise)
  const [delta, setDelta] = useState<number | null>(null)
  const prevRef = useRef(paise)

  useEffect(() => {
    const start = prevRef.current
    if (start === paise) return
    prevRef.current = paise
    const diff = paise - start
    setDelta(diff)
    const t = window.setTimeout(() => setDelta(null), 2400)

    const reduced = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
    if (reduced) {
      setDisplay(paise)
      return () => window.clearTimeout(t)
    }
    const dur = 580
    const t0 = performance.now()
    let raf = 0
    const tick = (now: number) => {
      const p = Math.min(1, (now - t0) / dur)
      const eased = 1 - Math.pow(1 - p, 4)
      setDisplay(Math.round(start + diff * eased))
      if (p < 1) raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    return () => {
      cancelAnimationFrame(raf)
      window.clearTimeout(t)
    }
  }, [paise])

  return (
    <span className={`rupee-wrap ${className}`}>
      <span className="num">{formatInr(display, trimZero)}</span>
      {delta !== null && delta !== 0 && (
        <span className={`rupee-delta mono ${delta < 0 ? 'down' : 'up'}`} aria-hidden="true">
          {delta < 0 ? `−${formatInr(Math.abs(delta), true)}` : `+${formatInr(delta, true)}`}
        </span>
      )}
    </span>
  )
}

/* Swiss Poster Specification Sheet: What your Key will lock */
export function PermissionPreviewCard({
  limitLabel,
  mode,
  inclusive,
  healthy,
}: {
  limitLabel: string
  mode: 'LIMIT' | 'EXACT'
  inclusive: boolean
  healthy: boolean
}) {
  return (
    <aside className={`perm-preview ${healthy ? '' : 'is-paused'}`} aria-label="Permission summary">
      <RegistrationMarks accent={!healthy} />

      <div className="perm-preview-head">
        <span className="perm-preview-title mono">
          <Lock size={13} strokeWidth={2.1} aria-hidden="true" />
          What your Key will lock
        </span>
        <span className={`badge ${healthy ? 'ok' : 'bad'}`}>
          <span className={`status-dot ${healthy ? 'ok' : 'bad'}`} aria-hidden="true" />
          {healthy ? 'Ready' : 'Paused'}
        </span>
      </div>

      <div className="perm-preview-amount">
        <span className="field-label mono">{mode === 'EXACT' ? 'APPROVAL MODE' : 'SPENDING CAP'}</span>
        <strong className="num perm-giant-num" key={limitLabel}>{limitLabel}</strong>
        <BoundaryGauge mode={mode} inclusive={inclusive} />
      </div>

      <dl className="perm-preview-list">
        <div>
          <dt className="mono">01 / Seller</dt>
          <dd>RedBus only</dd>
        </div>
        <div>
          <dt className="mono">02 / Route</dt>
          <dd>Chennai to Bengaluru</dd>
        </div>
        <div>
          <dt className="mono">03 / Uses</dt>
          <dd>Single use, 5 min expiry</dd>
        </div>
        <div>
          <dt className="mono">04 / Hidden fees</dt>
          <dd>{mode === 'EXACT' ? 'Exact total verified' : 'Counted inside cap'}</dd>
        </div>
      </dl>
    </aside>
  )
}
