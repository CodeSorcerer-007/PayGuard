import { motion, useReducedMotion, useScroll, useSpring } from 'motion/react'
import { useRef, useState } from 'react'

const EASE_OUT = [0.16, 1, 0.3, 1] as const

/* Masked headline reveal preserving exact accessible heading text */
export function SwissHeadline({
  text,
  lines,
  className = 'page-title',
  as = 'h1',
  delay = 0.03,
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
        <span key={`${line}-${idx}`} className="headline-mask" aria-hidden="true">
          <motion.span
            className="headline-inner"
            initial={reduce ? false : { y: '100%', opacity: 0 }}
            animate={{ y: '0%', opacity: 1 }}
            transition={{
              duration: 0.48,
              delay: delay + idx * 0.06,
              ease: EASE_OUT,
            }}
          >
            {line}
          </motion.span>
        </span>
      ))}
    </Tag>
  )
}

/* Subtle cobalt scroll progress hairline beneath sticky header */
export function ScrollProgressRule() {
  const reduce = useReducedMotion()
  const { scrollYProgress } = useScroll()
  const scaleX = useSpring(scrollYProgress, {
    stiffness: 300,
    damping: 34,
    restDelta: 0.001,
  })

  if (reduce) return null
  return <motion.div className="scroll-progress-rule" style={{ scaleX }} aria-hidden="true" />
}

/* Gentle magnetic hover lift for primary CTAs */
export function MagneticButton({
  children,
  className = '',
  strength = 0.09,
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
