import type { BiasPoint } from '../api/types'

const inr = new Intl.NumberFormat('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
const istClock = new Intl.DateTimeFormat('en-IN', {
  timeZone: 'Asia/Kolkata',
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
  hour12: false,
})

/** a price to two places with Indian digit grouping (1,23,456.78); a dash when unknown */
export function fmtPrice(v: number | null | undefined): string {
  return v == null ? '—' : inr.format(v)
}

/** HH:MM:SS IST of epoch ms */
export function fmtIstTime(ms: number): string {
  return istClock.format(new Date(ms))
}

/** HH:MM:SS.mmm IST, for the Live Feeds drawer's feeds, where ticks share a second. */
export function fmtIstMillis(ms: number): string {
  return `${fmtIstTime(ms)}.${String(((ms % 1000) + 1000) % 1000).padStart(3, '0')}`
}

/** a latency figure in ms for the debug overlay: one decimal under 100, whole from there */
export function fmtMs(v: number): string {
  return v >= 100 ? v.toFixed(0) : v.toFixed(1)
}

/** The newest tick's age in at most five characters: 400ms, 12.3s, 14m, 3h. */
export function fmtTickAge(ms: number | null): string {
  if (ms == null) return '—'
  if (ms < 1000) return `${String(Math.round(ms))}ms`
  if (ms < 60_000) return `${(ms / 1000).toFixed(1)}s`
  if (ms < 3_600_000) return `${String(Math.floor(ms / 60_000))}m`
  return `${String(Math.floor(ms / 3_600_000))}h`
}

/** Tailwind colour class for a tick age: green under 2 s, amber under 10 s, red beyond. */
export function tickAgeColour(ageMs: number | null): string {
  if (ageMs == null) return 'text-fg-muted'
  if (ageMs < 2000) return 'text-bull'
  if (ageMs < 10_000) return 'text-warn'
  return 'text-bear'
}

const compact = new Intl.NumberFormat('en-IN', { notation: 'compact', maximumFractionDigits: 1 })

/** Open interest in lakh/crore-style compact form: 12.3L, 1.2Cr. */
export function fmtOi(v: number | null | undefined): string {
  if (v == null) return '—'
  const a = Math.abs(v)
  if (a >= 1e7) return `${(v / 1e7).toFixed(2)}Cr`
  if (a >= 1e5) return `${(v / 1e5).toFixed(1)}L`
  return compact.format(v)
}

/** a change with its sign: +1.5, −0.3 (a true minus, as `fmtMoney`); no sign on a figure
 * that rounds to zero; a dash when unknown */
export function fmtSigned(v: number | null | undefined, digits = 1): string {
  if (v == null) return '—'
  const s = Math.abs(v).toFixed(digits)
  if (Number(s) === 0) return s
  return v > 0 ? `+${s}` : `−${s}`
}

/** A minute's bias as the chart's hover shows it: "Bias +0.42 Bullish · 42". */
export function biasHoverText(p: BiasPoint): string {
  return `Bias ${fmtSigned(p.bias, 2)} ${p.label} · ${String(p.strength)}`
}

/** Text colour for a bias label. */
export function labelColour(label: 'Bullish' | 'Neutral' | 'Bearish' | undefined): string {
  if (label === 'Bullish') return 'text-bull'
  if (label === 'Bearish') return 'text-bear'
  return 'text-neutral'
}

/** m:ss remaining until `expiresAt`, never negative. */
export function countdown(expiresAt: number, now: number): string {
  const s = Math.max(0, Math.ceil((expiresAt - now) / 1000))
  const m = Math.floor(s / 60)
  return `${String(m)}:${String(s % 60).padStart(2, '0')}`
}

const rupees = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 0 })

/** Signed whole rupees: +₹1,250 / −₹400. */
export function fmtMoney(v: number | null | undefined): string {
  if (v == null) return '—'
  const body = `₹${rupees.format(Math.abs(Math.round(v)))}`
  if (Math.round(v) === 0) return body
  return v > 0 ? `+${body}` : `−${body}`
}

/** A rupee amount with no sign for gains: a balance, not a P&L. */
export function fmtRupees(v: number | null | undefined): string {
  if (v == null) return '—'
  const body = `₹${rupees.format(Math.abs(Math.round(v)))}`
  return Math.round(v) < 0 ? `−${body}` : body
}

/** Colour for a profit-or-loss figure. */
export function pnlColour(v: number | null | undefined): string {
  if (v == null || Math.round(v) === 0) return 'text-fg-muted'
  return v > 0 ? 'text-bull' : 'text-bear'
}

/** A span of time in words short enough for a table: 45s, 12m, 1h 05m. */
export function fmtDuration(ms: number | null | undefined): string {
  if (ms == null) return '—'
  const s = Math.max(0, Math.round(ms / 1000))
  if (s < 60) return `${String(s)}s`
  const m = Math.floor(s / 60)
  if (m < 60) return `${String(m)}m`
  return `${String(Math.floor(m / 60))}h ${String(m % 60).padStart(2, '0')}m`
}

const istParts = new Intl.DateTimeFormat('en-GB', {
  timeZone: 'Asia/Kolkata',
  day: '2-digit',
  month: '2-digit',
  year: 'numeric',
})

/**
 * A date as DD/MM/YYYY, the one format used on screen.
 * Accepts an ISO date (YYYY-MM-DD, as the API sends) or epoch ms (shown as the IST day).
 */
export function fmtDate(v: string | number | null | undefined): string {
  if (v == null || v === '') return '—'
  if (typeof v === 'number') return istParts.format(new Date(v))
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(v)
  return m ? `${m[3] ?? ''}/${m[2] ?? ''}/${m[1] ?? ''}` : v
}

/** The IST day of `ms` as the API takes it: YYYY-MM-DD. */
export function isoDay(ms: number): string {
  return fmtDate(ms).split('/').reverse().join('-')
}

/** Bytes as MB or GB, for storage figures; less than 0.1 MB as KB or B, never "0.0 MB". */
export function fmtBytes(v: number | null | undefined): string {
  if (v == null) return '—'
  if (v < 1024) return `${v.toFixed(0)} B`
  const mb = v / 1_048_576
  if (mb < 0.1) return `${(v / 1024).toFixed(0)} KB`
  if (mb >= 1024) return `${(mb / 1024).toFixed(2)} GB`
  return `${mb >= 10 ? mb.toFixed(0) : mb.toFixed(1)} MB`
}

const count = new Intl.NumberFormat('en-IN')

/** a count or strike with Indian digit grouping (12,34,567); a dash when unknown */
export function fmtCount(v: number | null | undefined): string {
  return v == null ? '—' : count.format(v)
}
