import type { PaperTradeOut } from '../types'

/*
 * When the closed trades did well: the same figures by weekday, expiry, hour of
 * entry and time held, and the best and worst trades. A trade belongs to the IST day and hour it
 * was opened.
 */

const MIN = 60_000
const HOUR = 60 * MIN
const DAY = 24 * HOUR
const IST = 5.5 * HOUR

/** One day's net, for naming the day behind a pattern. */
export interface DayNet {
  /** epoch ms of a trade on that day */
  ts: number
  net: number
}

export interface PatternRow {
  key: string
  label: string
  /** the different days its trades were opened on: few days make a weak pattern */
  days: number
  trades: number
  wins: number
  net: number
  perTrade: number
  bestDay: DayNet
  worstDay: DayNet
}

interface Bucket {
  key: string
  label: string
}

const istDay = (ts: number) => Math.floor((ts + IST) / DAY)
const istHour = (ts: number) => Math.floor(((ts + IST) % DAY) / HOUR)
/** 0 is Sunday: 01/01/1970 was a Thursday */
const istWeekday = (ts: number) => (istDay(ts) + 4) % 7

/** the closed trades with a result: what every figure here is made of */
const closedOf = (trades: PaperTradeOut[]) =>
  trades.filter((t) => t.status === 'closed' && t.net != null)

/** A row per bucket that has trades, in the buckets' order. */
function rows(
  trades: PaperTradeOut[],
  buckets: readonly Bucket[],
  keyOf: (t: PaperTradeOut) => string | null,
): PatternRow[] {
  const groups = new Map<string, PaperTradeOut[]>()
  for (const t of closedOf(trades)) {
    const key = keyOf(t)
    if (key === null) continue
    const list = groups.get(key)
    if (list) list.push(t)
    else groups.set(key, [t])
  }
  return buckets.flatMap(({ key, label }) => {
    const list = groups.get(key)
    return list ? [rowOf(key, label, list)] : []
  })
}

/** One row of a pattern table: a bucket's trades added up, with its best and worst day. */
function rowOf(key: string, label: string, list: PaperTradeOut[]): PatternRow {
  const byDay = new Map<number, DayNet>()
  let net = 0
  for (const t of list) {
    const n = t.net ?? 0
    net += n
    const day = istDay(t.entry_ts)
    byDay.set(day, { ts: t.entry_ts, net: (byDay.get(day)?.net ?? 0) + n })
  }
  const days = [...byDay.values()].sort((a, b) => a.net - b.net)
  const none = { ts: 0, net: 0 } // never read: a list has a trade, so a day
  return {
    key,
    label,
    days: days.length,
    trades: list.length,
    wins: list.filter((t) => (t.net ?? 0) > 0).length,
    net,
    perTrade: net / list.length,
    bestDay: days[days.length - 1] ?? none,
    worstDay: days[0] ?? none,
  }
}

/** Monday first; a weekend shows only when a special session was traded. */
const WEEKDAYS: readonly Bucket[] = [
  { key: '1', label: 'Monday' },
  { key: '2', label: 'Tuesday' },
  { key: '3', label: 'Wednesday' },
  { key: '4', label: 'Thursday' },
  { key: '5', label: 'Friday' },
  { key: '6', label: 'Saturday' },
  { key: '0', label: 'Sunday' },
]

export function byWeekday(trades: PaperTradeOut[]): PatternRow[] {
  return rows(trades, WEEKDAYS, (t) => String(istWeekday(t.entry_ts)))
}

const EXPIRY: readonly Bucket[] = [
  { key: 'expiry_day', label: 'Expiry day' },
  { key: 'day_before', label: 'Day before' },
  { key: 'other', label: 'Other days' },
]

/** By the trade's own contract: the server knows its market's holidays (`expiry_when`). */
export function byExpiry(trades: PaperTradeOut[]): PatternRow[] {
  return rows(trades, EXPIRY, (t) => t.expiry_when ?? 'other')
}

const two = (n: number) => String(n).padStart(2, '0')
const HOURS: readonly Bucket[] = Array.from({ length: 24 }, (_, h) => ({
  key: String(h),
  label: `${two(h)}:00–${two(h + 1)}:00`,
}))

export function byEntryHour(trades: PaperTradeOut[]): PatternRow[] {
  return rows(trades, HOURS, (t) => String(istHour(t.entry_ts)))
}

/** each band holds the trades held for less than `under` */
const HELD: readonly (Bucket & { under: number })[] = [
  { key: '5m', label: 'Under 5 min', under: 5 * MIN },
  { key: '15m', label: '5–15 min', under: 15 * MIN },
  { key: '30m', label: '15–30 min', under: 30 * MIN },
  { key: '1h', label: '30–60 min', under: HOUR },
  { key: '3h', label: '1–3 hours', under: 3 * HOUR },
  { key: 'more', label: 'Over 3 hours', under: Infinity },
]

export function byTimeHeld(trades: PaperTradeOut[]): PatternRow[] {
  return rows(trades, HELD, (t) => {
    if (t.exit_ts === null) return null
    const held = t.exit_ts - t.entry_ts
    return HELD.find((b) => held < b.under)?.key ?? null
  })
}

/** The `n` trades that made most and the `n` that lost most, each from the largest down. */
export function topTrades(
  trades: PaperTradeOut[],
  n = 5,
): { gainers: PaperTradeOut[]; losers: PaperTradeOut[] } {
  const sorted = closedOf(trades).sort((a, b) => (b.net ?? 0) - (a.net ?? 0))
  return {
    gainers: sorted.filter((t) => (t.net ?? 0) > 0).slice(0, n),
    losers: sorted
      .filter((t) => (t.net ?? 0) < 0)
      .slice(-n)
      .reverse(),
  }
}
