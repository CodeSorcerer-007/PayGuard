import { motion, useReducedMotion } from 'motion/react'
import { useMemo } from 'react'
import { formatInr } from '../format'
import type { TransactionRecord } from '../types'

const DRAFT_EASE = [0.16, 1, 0.3, 1] as const

/* ---------------------------------------------------------------------------
 * AXIOMATICA-inspired Wireframe Octahedron / Tensegrity Brand Mark
 * --------------------------------------------------------------------------- */
export function TensegrityMark({ tone = 'ok' }: { tone?: 'ok' | 'warn' | 'bad' }) {
  const stroke = tone === 'bad' ? 'var(--accent)' : 'var(--ink)'
  const nodeFill = tone === 'bad' ? 'var(--accent)' : tone === 'warn' ? 'var(--warn)' : 'var(--accent)'
  return (
    <svg width="34" height="34" viewBox="0 0 36 36" fill="none" aria-hidden="true">
      <polygon points="18,3 31,14 25,31 11,31 5,14" stroke={stroke} strokeWidth="1.25" />
      <polygon points="18,3 11,31 31,14 5,14 25,31" stroke={stroke} strokeWidth="1" strokeOpacity="0.82" />
      <line x1="18" y1="3" x2="18" y2="33" stroke={nodeFill} strokeWidth="0.9" strokeDasharray="2 2" />
      <circle cx="18" cy="3" r="1.8" fill={stroke} />
      <circle cx="18" cy="18" r="2.2" fill={nodeFill} />
    </svg>
  )
}

/* ---------------------------------------------------------------------------
 * Mini Tension-Cable Sparkline Glyph embedded inside chamfered CTA buttons
 * --------------------------------------------------------------------------- */
export function ButtonCableGlyph({ variant = 'light' }: { variant?: 'light' | 'dark' | 'red' }) {
  const stroke = variant === 'dark' ? '#c82822' : variant === 'red' ? '#f2f0eb' : '#c82822'
  return (
    <svg width="46" height="14" viewBox="0 0 46 14" fill="none" aria-hidden="true" className="btn-cable-glyph">
      <polyline points="1,11 12,11 20,7 31,9 44,3" stroke={stroke} strokeWidth="1.15" />
      <circle cx="1" cy="11" r="1.6" fill={stroke} />
      <circle cx="20" cy="7" r="1.4" fill="none" stroke={stroke} strokeWidth="1" />
      <circle cx="31" cy="9" r="1.4" fill={stroke} />
      <circle cx="44" cy="3" r="1.8" fill={stroke} />
    </svg>
  )
}

/* ---------------------------------------------------------------------------
 * Real-data Tension Sparkline (derives points from actual transactions)
 * --------------------------------------------------------------------------- */
export function SystemSparkline({
  transactions,
  height = 40,
}: {
  transactions: TransactionRecord[]
  height?: number
}) {
  const points = useMemo(() => {
    const recent = [...transactions].slice(0, 8).reverse()
    if (recent.length === 0) {
      // Flat nominal baseline representing zero activity yet (truthful, no fake volatility)
      return [0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5]
    }
    const vals = recent.map((t) => Math.max(t.debited_paise || t.requested_amount_paise || 0, 10000))
    const maxV = Math.max(...vals, 80000)
    const norm = vals.map((v) => 0.16 + (v / maxV) * 0.7)
    if (norm.length === 1) {
      // Connect a flat nominal baseline into the single event node instead of an orphaned dot
      return [0.5, 0.5, 0.5, norm[0]]
    }
    return norm
  }, [transactions])

  const w = 180
  const padX = 6
  const coords = points.map((p, idx) => {
    const x = padX + (idx / Math.max(points.length - 1, 1)) * (w - padX * 2)
    const y = height - 6 - p * (height - 12)
    return { x, y }
  })
  const d = coords.map((c, i) => `${i === 0 ? 'M' : 'L'} ${c.x.toFixed(1)} ${c.y.toFixed(1)}`).join(' ')
  const last = coords[coords.length - 1]

  return (
    <svg
      className="spark-svg"
      viewBox={`0 0 ${w} ${height}`}
      preserveAspectRatio="none"
      fill="none"
      aria-hidden="true"
    >
      <line x1="0" y1={height - 4} x2={w} y2={height - 4} stroke="var(--rule)" strokeWidth="1" />
      <path d={d} stroke="var(--ink)" strokeWidth="1" strokeOpacity="0.55" />
      {coords.map((c, i) => (
        <circle
          key={i}
          cx={c.x}
          cy={c.y}
          r={i === coords.length - 1 ? 2.8 : 2}
          fill={i === coords.length - 1 ? 'var(--accent)' : 'var(--surface-bright)'}
          stroke={i === coords.length - 1 ? 'var(--accent)' : 'var(--ink)'}
          strokeWidth="1"
        />
      ))}
      {last && (
        <circle cx={last.x} cy={last.y} r="5.5" stroke="var(--accent)" strokeOpacity="0.35" strokeWidth="1" />
      )}
    </svg>
  )
}

/* ---------------------------------------------------------------------------
 * Centerpiece Animated Tensegrity Trust Column
 * Directly honors the reference sculpture: articulated carbon-black compression
 * struts with steel bearing caps, razor-thin crimson tension cables, vertical
 * axis plumb-line, and leader callouts mapped to real PayGuard invariants.
 * --------------------------------------------------------------------------- */
export function TensegrityTrustColumn({
  step,
  stopped,
  balancePaise,
  capLabel,
  sellerLabel,
  signerLabel,
}: {
  step: 1 | 2 | 3 | 4
  stopped: boolean
  balancePaise: number
  capLabel: string
  sellerLabel: string
  signerLabel: string
}) {
  const reduce = useReducedMotion()

  // Articulated 5-strut tensegrity column geometry (viewBox 0 0 380 420)
  const nodes = [
    { id: 'NODE_05', label: formatInr(balancePaise, true), tag: 'LEDGER', x: 205, y: 58, side: 'left', active: step === 4 },
    { id: 'NODE_04', label: stopped ? 'STOP LATCHED' : signerLabel, tag: 'KEY_GATE', x: 215, y: 132, side: 'left', active: step === 2 || stopped },
    { id: 'NODE_03', label: capLabel, tag: 'CAP_RULE', x: 185, y: 208, side: 'left', active: step === 1 },
    { id: 'NODE_02', label: sellerLabel, tag: 'SELLER', x: 180, y: 286, side: 'left', active: step === 3 },
    { id: 'NODE_01', label: 'UNTRUSTED', tag: 'PROMPT', x: 194, y: 362, side: 'left', active: step === 1 },
  ]

  // Compression rods (thick carbon-black struts with highlight + steel end bearings)
  const rods: [number, number, number, number][] = [
    [168, 86, 286, 42],
    [194, 174, 244, 108],
    [174, 250, 290, 200],
    [186, 330, 258, 254],
    [168, 382, 272, 344],
  ]

  // Diagonal red tension cables (critical load-bearing rules)
  const redCables: [number, number, number, number][] = [
    [286, 42, 244, 108],
    [168, 86, 244, 108],
    [244, 108, 290, 200],
    [194, 174, 290, 200],
    [194, 174, 174, 250],
    [290, 200, 258, 254],
    [174, 250, 258, 254],
    [258, 254, 272, 344],
    [186, 330, 272, 344],
    [186, 330, 168, 382],
  ]

  // Fine outer carbon stabiliser tendons
  const darkCables: [number, number, number, number][] = [
    [168, 86, 194, 174],
    [286, 42, 290, 200],
    [244, 108, 258, 254],
    [174, 250, 186, 330],
    [290, 200, 272, 344],
    [194, 174, 186, 330],
    [168, 86, 174, 250],
    [258, 254, 168, 382],
  ]

  return (
    <div className={`tensegrity-stage ${stopped ? 'is-stopped' : ''}`} aria-label="PayGuard structural trust column">
      <svg viewBox="0 0 365 416" className="tensegrity-svg" fill="none">
        {/* Soft cast floor shadow */}
        <ellipse cx="222" cy="392" rx="64" ry="8" fill="rgba(23,22,20,0.09)" />

        {/* Dashed crimson plumb-axis */}
        <line x1="228" y1="18" x2="228" y2="404" stroke="var(--accent)" strokeWidth="1" strokeDasharray="3 3" strokeOpacity="0.65" />
        <polygon points="228,12 224.5,20 231.5,20" fill="var(--accent)" />
        <polygon points="228,408 224.5,400 231.5,400" fill="var(--accent)" />

        {/* Fine outer carbon stabiliser cables */}
        <g stroke="var(--ink)" strokeWidth="0.65" strokeOpacity="0.52">
          {darkCables.map(([x1, y1, x2, y2], idx) => (
            <line key={`dc-${idx}`} x1={x1} y1={y1} x2={x2} y2={y2} />
          ))}
        </g>

        {/* Animated breathing tensegrity assembly */}
        <motion.g
          animate={reduce || stopped ? { y: 0 } : { y: [0, -3.5, 0] }}
          transition={{ duration: 5.8, repeat: Infinity, ease: 'easeInOut' }}
        >
          {/* Load-bearing crimson tension cables */}
          <g>
            {redCables.map(([x1, y1, x2, y2], idx) => (
              <motion.line
                key={`rc-${idx}`}
                x1={x1}
                y1={y1}
                x2={x2}
                y2={y2}
                stroke="var(--accent)"
                strokeWidth={stopped ? 1.5 : 1.05}
                strokeOpacity={stopped ? 0.95 : 0.8}
                initial={reduce ? { pathLength: 1 } : { pathLength: 0 }}
                animate={{ pathLength: 1 }}
                transition={{ duration: 0.7, delay: idx * 0.04, ease: DRAFT_EASE }}
              />
            ))}
          </g>

          {/* Heavy carbon-fiber compression struts */}
          {rods.map(([x1, y1, x2, y2], idx) => (
            <g key={`rod-${idx}`}>
              <line x1={x1 + 2} y1={y1 + 3} x2={x2 + 2} y2={y2 + 3} stroke="rgba(23,22,20,0.16)" strokeWidth="9" strokeLinecap="round" />
              <line x1={x1} y1={y1} x2={x2} y2={y2} stroke="#1a1917" strokeWidth="8.5" strokeLinecap="round" />
              <line x1={x1} y1={y1} x2={x2} y2={y2} stroke="#44423d" strokeWidth="2" strokeLinecap="round" strokeOpacity="0.65" />
              {/* Steel bearing ball joints at each end */}
              <circle cx={x1} cy={y1} r="4" fill="#d9d6cf" stroke="#171614" strokeWidth="1.2" />
              <circle cx={x1 - 0.8} cy={y1 - 0.8} r="1.2" fill="#ffffff" />
              <circle cx={x2} cy={y2} r="4" fill="#d9d6cf" stroke="#171614" strokeWidth="1.2" />
              <circle cx={x2 - 0.8} cy={y2 - 0.8} r="1.2" fill="#ffffff" />
              {/* Central red tension pin */}
              <circle
                cx={(x1 + x2) / 2}
                cy={(y1 + y2) / 2}
                r="2.2"
                fill={stopped && idx === 1 ? 'var(--accent)' : '#ebe9e3'}
                stroke={stopped && idx === 1 ? 'var(--accent)' : '#171614'}
                strokeWidth="1"
              />
            </g>
          ))}
        </motion.g>

        {/* Precision callout leader lines and NODE_0x labels */}
        {nodes.map((n, idx) => {
          const lx = 10
          const anchorX = rods[idx][0]
          const anchorY = rods[idx][1]
          return (
            <g key={n.id}>
              <polyline
                points={`${lx + 86},${n.y} ${anchorX - 18},${n.y} ${anchorX},${anchorY}`}
                stroke={n.active ? 'var(--accent)' : 'var(--ink)'}
                strokeWidth={n.active ? 1 : 0.65}
                strokeOpacity={n.active ? 0.9 : 0.45}
                fill="none"
              />
              <circle
                cx={anchorX}
                cy={anchorY}
                r={n.active ? 3.5 : 2}
                fill={n.active ? 'var(--accent)' : 'var(--ink)'}
              />
              <text
                x={lx}
                y={n.y - 4}
                className="mono"
                fontSize="8.8"
                fontWeight="700"
                fill={n.active ? 'var(--accent)' : 'var(--ink)'}
                letterSpacing="0.06em"
              >
                {n.id} · {n.tag}
              </text>
              <text
                x={lx}
                y={n.y + 8}
                className="mono"
                fontSize="8.5"
                fontWeight="500"
                fill={n.active ? 'var(--accent)' : 'var(--ink-muted)'}
                letterSpacing="0.04em"
              >
                {n.label}
              </text>
            </g>
          )
        })}
      </svg>
    </div>
  )
}

/* ---------------------------------------------------------------------------
 * Bottom 4-Column Engineering Mini-Diagrams (mirroring the reference strip)
 * --------------------------------------------------------------------------- */
export function MiniStrutDiagram() {
  return (
    <svg viewBox="0 0 110 90" fill="none" className="strip-thumb-svg" aria-hidden="true">
      <line x1="18" y1="74" x2="96" y2="20" stroke="#171614" strokeWidth="10" strokeLinecap="round" />
      <line x1="18" y1="74" x2="96" y2="20" stroke="#57544d" strokeWidth="2.5" strokeLinecap="round" strokeOpacity="0.65" />
      <line x1="20" y1="72" x2="86" y2="86" stroke="var(--accent)" strokeWidth="1.2" />
      <line x1="18" y1="74" x2="10" y2="12" stroke="var(--accent)" strokeWidth="1" strokeOpacity="0.8" />
      <circle cx="18" cy="74" r="5" fill="#d9d6cf" stroke="#171614" strokeWidth="1.3" />
    </svg>
  )
}

export function MiniCycleDial() {
  const reduce = useReducedMotion()
  const dots = Array.from({ length: 12 }).map((_, i) => {
    const a = (i / 12) * Math.PI * 2
    return { x: 52 + Math.cos(a) * 34, y: 45 + Math.sin(a) * 34 }
  })
  return (
    <svg viewBox="0 0 104 90" fill="none" className="strip-thumb-svg" aria-hidden="true">
      <motion.g
        style={{ originX: '52px', originY: '45px' }}
        animate={reduce ? { rotate: 0 } : { rotate: 360 }}
        transition={{ duration: 28, repeat: Infinity, ease: 'linear' }}
      >
        <circle cx="52" cy="45" r="34" stroke="var(--rule-strong)" strokeWidth="0.9" strokeDasharray="3 3" />
        {dots.map((d, i) => (
          <circle key={i} cx={d.x} cy={d.y} r="1.8" fill={i === 0 ? 'var(--accent)' : 'var(--surface-bright)'} stroke="var(--ink)" strokeWidth="0.8" />
        ))}
      </motion.g>
      <circle cx="52" cy="45" r="14" stroke="var(--rule-strong)" strokeWidth="0.8" fill="var(--surface-bright)" />
      <polygon points="49,39 58,45 49,51" fill="var(--ink)" />
    </svg>
  )
}

export function MiniCrossJunction() {
  return (
    <svg viewBox="0 0 110 90" fill="none" className="strip-thumb-svg" aria-hidden="true">
      <line x1="12" y1="84" x2="98" y2="8" stroke="#171614" strokeWidth="7" strokeLinecap="round" />
      <line x1="18" y1="8" x2="92" y2="84" stroke="#171614" strokeWidth="5.5" strokeLinecap="round" />
      <line x1="55" y1="2" x2="55" y2="88" stroke="var(--accent)" strokeWidth="1.2" />
      <line x1="8" y1="45" x2="104" y2="45" stroke="var(--accent)" strokeWidth="1" strokeOpacity="0.7" />
      <circle cx="55" cy="45" r="6" fill="#e6e3dc" stroke="#171614" strokeWidth="1.3" />
      <circle cx="55" cy="45" r="2" fill="var(--accent)" />
    </svg>
  )
}

export function MiniTowerGrid() {
  return (
    <svg viewBox="0 0 110 90" fill="none" className="strip-thumb-svg" aria-hidden="true">
      <rect x="20" y="10" width="70" height="70" stroke="var(--rule-strong)" strokeWidth="0.9" fill="var(--surface-bright)" />
      <line x1="36" y1="10" x2="36" y2="80" stroke="var(--rule)" strokeWidth="0.7" />
      <line x1="74" y1="10" x2="74" y2="80" stroke="var(--rule)" strokeWidth="0.7" />
      <polyline points="55,14 68,28 42,44 68,60 44,76" stroke="#171614" strokeWidth="2.8" strokeLinejoin="bevel" />
      <polyline points="42,14 68,28 42,44 68,60 55,76" stroke="var(--accent)" strokeWidth="1" />
      <circle cx="68" cy="28" r="2.2" fill="var(--accent)" />
      <circle cx="42" cy="44" r="2.2" fill="var(--accent)" />
      <circle cx="68" cy="60" r="2.2" fill="var(--accent)" />
    </svg>
  )
}
