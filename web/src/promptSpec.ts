import { formatInr } from './format'

export interface PromptSpec {
  basePaise: number
  inclusive: boolean
  limitPaise: number
  hasAmount: boolean
  hasExplicitRule: boolean
}

const STRICT_AMT_RE = /\b(?:under|below|less\s+than)\s*(?:₹|rs\.?|inr)?\s*([\d,]+(?:\.\d{1,2})?)/i
const INCL_AMT_RE = /\b(?:up\s+to|upto|at\s+most|max(?:imum)?|within|<=)\s*(?:₹|rs\.?|inr)?\s*([\d,]+(?:\.\d{1,2})?)/i
const PLAIN_CUR_RE = /(?:₹|rs\.?|inr)\s*([\d,]+(?:\.\d{1,2})?)/i
const PLAIN_NUM_RE = /\b(\d{2,6}(?:\.\d{1,2})?)\b/

const STRICT_CLAUSE_RE = /\b(?:under|below|less\s+than)\s*(?:₹|rs\.?|inr)?\s*[\d,]+(?:\.\d{1,2})?/i
const INCL_CLAUSE_RE = /\b(?:up\s+to|upto|at\s+most|max(?:imum)?|within|<=)\s*(?:₹|rs\.?|inr)?\s*[\d,]+(?:\.\d{1,2})?/i
const PLAIN_CUR_CLAUSE_RE = /(?:₹|rs\.?|inr)\s*[\d,]+(?:\.\d{1,2})?/i

function toPaise(raw: string): number | null {
  const cleaned = raw.replace(/,/g, '').trim()
  if (!cleaned) return null
  const num = Number(cleaned)
  if (!Number.isFinite(num) || num <= 0) return null
  return Math.round(num * 100)
}

export function formatPromptInr(paise: number): string {
  return formatInr(paise, paise % 100 === 0)
}

export function parsePromptSpec(promptText: string, inclusiveFallback: boolean): PromptSpec {
  const strict = promptText.match(STRICT_AMT_RE)
  if (strict) {
    const base = toPaise(strict[1])
    if (base !== null) {
      return {
        basePaise: base,
        inclusive: false,
        limitPaise: Math.max(1, base - 1),
        hasAmount: true,
        hasExplicitRule: true,
      }
    }
  }
  const incl = promptText.match(INCL_AMT_RE)
  if (incl) {
    const base = toPaise(incl[1])
    if (base !== null) {
      return {
        basePaise: base,
        inclusive: true,
        limitPaise: base,
        hasAmount: true,
        hasExplicitRule: true,
      }
    }
  }
  const plain = promptText.match(PLAIN_CUR_RE) ?? promptText.match(PLAIN_NUM_RE)
  if (plain) {
    const base = toPaise(plain[1])
    if (base !== null) {
      return {
        basePaise: base,
        inclusive: inclusiveFallback,
        limitPaise: inclusiveFallback ? base : Math.max(1, base - 1),
        hasAmount: true,
        hasExplicitRule: false,
      }
    }
  }
  const fallbackBase = 80000
  return {
    basePaise: fallbackBase,
    inclusive: inclusiveFallback,
    limitPaise: inclusiveFallback ? fallbackBase : fallbackBase - 1,
    hasAmount: false,
    hasExplicitRule: false,
  }
}

export function replacePromptRule(promptText: string, nextInclusive: boolean, basePaise: number): string {
  const amtLabel = formatPromptInr(basePaise)
  const replacement = `${nextInclusive ? 'up to' : 'under'} ${amtLabel}`
  if (STRICT_CLAUSE_RE.test(promptText)) {
    return promptText.replace(STRICT_CLAUSE_RE, replacement)
  }
  if (INCL_CLAUSE_RE.test(promptText)) {
    return promptText.replace(INCL_CLAUSE_RE, replacement)
  }
  if (PLAIN_CUR_CLAUSE_RE.test(promptText)) {
    return promptText.replace(PLAIN_CUR_CLAUSE_RE, replacement)
  }
  const trimmed = promptText.trim()
  if (!trimmed) {
    return `Book one bus ticket from Chennai to Bengaluru tomorrow for ${replacement}.`
  }
  const withoutDot = trimmed.replace(/\.+$/, '')
  return `${withoutDot} for ${replacement}.`
}
