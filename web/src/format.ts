export function formatInr(paise: number | null | undefined, trimZero = false): string {
  if (paise === null || paise === undefined) return '₹0.00'
  const sign = paise < 0 ? '-' : ''
  const abs = Math.abs(paise)
  const rupees = Math.floor(abs / 100)
  const rem = abs % 100
  const s = String(rupees)
  let grouped = s
  if (s.length > 3) {
    const last3 = s.slice(-3)
    let rest = s.slice(0, -3)
    const parts: string[] = []
    while (rest.length > 2) {
      parts.unshift(rest.slice(-2))
      rest = rest.slice(0, -2)
    }
    if (rest) parts.unshift(rest)
    grouped = `${parts.join(',')},${last3}`
  }
  if (trimZero && rem === 0) return `${sign}₹${grouped}`
  return `${sign}₹${grouped}.${String(rem).padStart(2, '0')}`
}

export function formatIst(epochSec: number | null | undefined): string {
  if (!epochSec) return '—'
  try {
    return new Intl.DateTimeFormat('en-IN', {
      timeZone: 'Asia/Kolkata',
      day: '2-digit',
      month: 'short',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
      hour12: false,
    }).format(new Date(epochSec * 1000)) + ' IST'
  } catch {
    return `${epochSec}s`
  }
}

export function formatIstShort(epochSec: number | null | undefined): string {
  if (!epochSec) return '—'
  try {
    return new Intl.DateTimeFormat('en-IN', {
      timeZone: 'Asia/Kolkata',
      day: '2-digit',
      month: 'short',
      hour: '2-digit',
      minute: '2-digit',
      hour12: false,
    }).format(new Date(epochSec * 1000)) + ' IST'
  } catch {
    return `${epochSec}s`
  }
}

export function formatTravelDate(yyyymmdd: string): string {
  if (!/^\d{8}$/.test(yyyymmdd)) return yyyymmdd
  const y = Number(yyyymmdd.slice(0, 4))
  const m = Number(yyyymmdd.slice(4, 6)) - 1
  const d = Number(yyyymmdd.slice(6, 8))
  return new Intl.DateTimeFormat('en-IN', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
  }).format(new Date(Date.UTC(y, m, d)))
}

export function formatCountdown(expiresAt: number, nowSec: number): string {
  const diff = expiresAt - nowSec
  if (diff <= 0) return 'Expired'
  const m = Math.floor(diff / 60)
  const s = diff % 60
  return `${m}:${String(s).padStart(2, '0')}`
}

export function shortHex(hex: string | null | undefined, n = 12): string {
  if (!hex) return '—'
  if (hex.length <= n) return hex
  return `${hex.slice(0, n)}…`
}
