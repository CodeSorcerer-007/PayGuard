import { useEffect, useRef, useState, type ReactNode } from 'react'
import { formatInr } from '../format'

export function PanelCard({
  children,
  tone = 'neutral',
  className = '',
  'data-testid': dataTestId,
}: {
  children: ReactNode
  tone?: 'neutral' | 'ok' | 'warn' | 'bad'
  className?: string
  marks?: boolean
  'data-testid'?: string
}) {
  return (
    <div className={`panel-card tone-${tone} ${className}`} data-testid={dataTestId}>
      {children}
    </div>
  )
}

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
    const t = window.setTimeout(() => setDelta(null), 2200)

    const reduced = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
    if (reduced) {
      setDisplay(paise)
      return () => window.clearTimeout(t)
    }
    const dur = 500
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
        <span className={`rupee-delta ${delta < 0 ? 'down' : 'up'}`} aria-hidden="true">
          {delta < 0 ? `−${formatInr(Math.abs(delta), true)}` : `+${formatInr(delta, true)}`}
        </span>
      )}
    </span>
  )
}
