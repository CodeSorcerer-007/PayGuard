/* Minimal Apple-inspired rounded squircle emblem for PayGuard */
export function PayGuardMark({ tone = 'ok', size = 30 }: { tone?: 'ok' | 'warn' | 'bad'; size?: number }) {
  const bg =
    tone === 'bad'
      ? '#DC2626'
      : tone === 'warn'
      ? '#D97706'
      : '#0071E3'

  return (
    <span
      className="pg-mark"
      style={{ width: size, height: size, borderRadius: Math.round(size * 0.28), background: bg }}
      aria-hidden="true"
    >
      <svg width={Math.round(size * 0.54)} height={Math.round(size * 0.54)} viewBox="0 0 24 24" fill="none">
        <path
          d="M12 2.8L4.8 5.9v5.2c0 4.7 3 9 7.2 10.2 4.2-1.2 7.2-5.5 7.2-10.2V5.9L12 2.8z"
          stroke="#ffffff"
          strokeWidth="2"
          strokeLinejoin="round"
        />
        <circle cx="12" cy="10.7" r="2" fill="#ffffff" />
        <path d="M12 12.7v2.9" stroke="#ffffff" strokeWidth="2" strokeLinecap="round" />
      </svg>
    </span>
  )
}
