import type { CandleOut, OverlayOut } from '../../core/api/types'
import { fmtSigned } from '../../core/lib/format'
import type {
  ShareDetailOut,
  CompanyEventOut,
  ShareLiveOut,
  ShareOut,
  ShareYearOut,
  WatchlistOut,
} from './types'

/* The shares page's sums: pure, over what the server sent (spec §27.3). */

const DAY_MS = 86_400_000
const IST_MS = 19_800_000

/** the start of `ms`'s IST day, epoch ms: a daily candle's time */
const istMidnight = (ms: number): number => Math.floor((ms + IST_MS) / DAY_MS) * DAY_MS - IST_MS

export interface Change {
  /** rupees a share */
  points: number
  pct: number
}

/** the day's move from the previous close; null while either is unknown */
export function change(s: Pick<ShareLiveOut, 'ltp' | 'prev_close'>): Change | null {
  if (s.ltp == null || !s.prev_close) return null
  const points = s.ltp - s.prev_close
  return { points, pct: (points / s.prev_close) * 100 }
}

export type CircuitSide = 'upper' | 'lower'

/** the circuit limit the price is at: past it nobody may trade today */
export function circuitAt(s: ShareLiveOut): CircuitSide | null {
  if (s.ltp == null) return null
  if (s.upper_circuit != null && s.ltp >= s.upper_circuit) return 'upper'
  if (s.lower_circuit != null && s.ltp <= s.lower_circuit) return 'lower'
  return null
}

const SERIES_NOTE: Readonly<Record<string, string>> = {
  BE: 'Trade to trade: delivery only',
  BZ: 'Trade to trade: delivery only',
  SM: 'Small company: traded in lots',
  ST: 'Small company, trade to trade: delivery only, in lots',
  SZ: 'Small company, trade to trade: delivery only, in lots',
}

/** what a share's series means for trading it; null for the usual one (EQ) */
export function seriesNote(series: string): string | null {
  return SERIES_NOTE[series] ?? null
}

/** what of the list is shown: every share, the F&O stocks, or one watchlist by its id */
export type ShareShown = 'all' | 'fno' | number

/** a stored choice of what is shown, or every share for anything else */
export function asShown(v: unknown): ShareShown {
  return v === 'fno' || (typeof v === 'number' && Number.isInteger(v)) ? v : 'all'
}

/**
 * The shares a choice shows (spec §27.8) and the watchlist it is, if one: a watchlist's in its
 * own order, the F&O stocks and every share in the list's. A watchlist that is gone shows every
 * share.
 */
export function shownShares(
  shares: ShareOut[],
  lists: WatchlistOut[],
  shown: ShareShown,
): { shares: ShareOut[]; list: WatchlistOut | null } {
  if (shown === 'fno') return { shares: shares.filter((s) => s.fno), list: null }
  const list = typeof shown === 'number' ? lists.find((w) => w.id === shown) : undefined
  if (list === undefined) return { shares, list: null }
  const by = new Map(shares.map((s) => [s.symbol, s]))
  return { shares: list.symbols.flatMap((x) => by.get(x) ?? []), list }
}

/** what the list can be ranked by: `list` is the server's order, by symbol */
export type ShareSort = 'list' | 'change' | 'gap' | 'volume' | 'high' | 'low'

export const SORTS: readonly { id: ShareSort; label: string; title: string }[] = [
  { id: 'list', label: 'Symbol', title: 'In the list’s own order, by symbol' },
  { id: 'change', label: '% change', title: 'The day’s move from the previous close' },
  { id: 'gap', label: 'Gap', title: 'The day’s open against the previous close' },
  {
    id: 'volume',
    label: 'Volume',
    title: 'Today’s volume against a usual day’s (20 days), for the part of the session gone',
  },
  { id: 'high', label: '52w high', title: 'How far below its 52-week high' },
  { id: 'low', label: '52w low', title: 'How far above its 52-week low' },
]

/** a stored sort, or the list's own for anything else */
export function asSort(v: unknown): ShareSort {
  return SORTS.find((s) => s.id === v)?.id ?? 'list'
}

/**
 * The part of today's continuous trading that has gone, 0 to 1; null before it begins, when an
 * auction's volume is only what would trade and the open is not yet a trade (spec §30.5).
 */
export function sessionGone(
  now: number,
  session: { start: number; end: number } | null,
): number | null {
  if (session === null || now <= session.start || session.end <= session.start) return null
  return Math.min(1, (now - session.start) / (session.end - session.start))
}

/**
 * The figure a share is ranked by (spec §27.6); null while it cannot be known, which puts the
 * share last. `gone` is `sessionGone`.
 * - change, gap: per cent of the previous close
 * - volume: today's as a multiple of what a usual day would have traded by now
 * - high, low: per cent from the 52-week high (below it) or low (above it), today's included
 */
export function rankOf(
  by: ShareSort,
  share: Pick<ShareOut, 'year'>,
  live: ShareLiveOut,
  gone: number | null,
): number | null {
  const year = share.year
  switch (by) {
    case 'list':
      return null
    case 'change':
      return change(live)?.pct ?? null
    case 'gap':
      if (gone === null || live.day_open == null || !live.prev_close) return null
      return ((live.day_open - live.prev_close) / live.prev_close) * 100
    case 'volume':
      if (gone === null || live.volume == null || !year?.avg_volume) return null
      return live.volume / (year.avg_volume * gone)
    case 'high': {
      if (year === null || live.ltp == null) return null
      const high = Math.max(year.high, live.day_high ?? 0, live.ltp)
      return ((live.ltp - high) / high) * 100
    }
    case 'low': {
      if (year === null || live.ltp == null) return null
      const low = Math.min(year.low, live.day_low ?? Infinity, live.ltp)
      return low > 0 ? ((live.ltp - low) / low) * 100 : null
    }
  }
}

/** whether the sort puts the largest figure first as it comes: the nearest to a 52-week low is
 * the smallest */
const LARGEST_FIRST: Readonly<Record<ShareSort, boolean>> = {
  list: true,
  change: true,
  gap: true,
  volume: true,
  high: true,
  low: false,
}

/**
 * The shares in the sort's order: the biggest riser, gap or volume first, or the nearest to its
 * 52-week high or low; `flipped` turns it round. A share with no figure is last either way, and
 * shares that tie keep the list's order. `shares` itself for the list's own order.
 */
export function sortShares(
  shares: ShareOut[],
  live: Readonly<Record<string, ShareLiveOut>>,
  by: ShareSort,
  gone: number | null,
  flipped = false,
): ShareOut[] {
  if (by === 'list') return flipped ? [...shares].reverse() : shares
  const sign = LARGEST_FIRST[by] !== flipped ? -1 : 1
  const ranked = shares.map((s, at) => ({
    s,
    at,
    r: rankOf(by, s, live[s.symbol] ?? s.live, gone),
  }))
  ranked.sort((a, b) => {
    if (a.r === null || b.r === null) return a.r === b.r ? a.at - b.at : a.r === null ? 1 : -1
    return a.r === b.r ? a.at - b.at : sign * (a.r - b.r)
  })
  return ranked.map((x) => x.s)
}

/** a ranking figure as a row shows it: a multiple for the volume, per cent for the others */
export function rankText(by: ShareSort, r: number | null): string {
  if (r === null) return '—'
  return by === 'volume' ? `${r.toFixed(r < 1 ? 2 : 1)}×` : `${fmtSigned(r, 1)}%`
}

/** the listed shares whose symbol or company holds what was typed; all of them for nothing */
export function matching(shares: ShareOut[], typed: string): ShareOut[] {
  const q = typed.trim().toUpperCase()
  if (q === '') return shares
  return shares.filter((s) => s.symbol.includes(q) || s.name.toUpperCase().includes(q))
}

/** the day's minutes with those that came since, each in its place; one the day has already
 * (the minute in progress) is replaced. `day` itself when none came. */
export function mergeBars(day: CandleOut[], bars: CandleOut[]): CandleOut[] {
  let out = day
  for (const b of bars) {
    const last = out[out.length - 1]
    if (last === undefined || b.t > last.t) out = [...out, b]
    else out = [...out.filter((c) => c.t < b.t), b, ...out.filter((c) => c.t > b.t)]
  }
  return out
}

const sameLine = (a: OverlayOut, b: OverlayOut): boolean =>
  a.ema_fast === b.ema_fast &&
  a.ema_slow === b.ema_slow &&
  a.vwap === b.vwap &&
  a.supertrend === b.supertrend

/**
 * The chart's lines with the points that came since, as `mergeBars` has the minutes. `lines`
 * itself when what came is what it ends with already: every move of the share brings the last
 * closed minute's point again, and the chart must not be given its lines anew for that.
 */
export function mergeLines(lines: OverlayOut[], came: OverlayOut[]): OverlayOut[] {
  let out = lines
  for (const p of came) {
    const last = out[out.length - 1]
    if (last === undefined || p.t > last.t) out = [...out, p]
    else if (p.t === last.t && sameLine(p, last)) continue
    else out = [...out.filter((x) => x.t < p.t), p, ...out.filter((x) => x.t > p.t)]
  }
  return out
}

/** a share's levels of the day before, for its minute chart (spec §27.7) */
export function dayBeforeLevels(year: ShareYearOut | null): { price: number; title: string }[] {
  if (year === null) return []
  return [
    { price: year.prev_high, title: 'Prev high' },
    { price: year.prev_close, title: 'Prev close' },
    { price: year.prev_low, title: 'Prev low' },
  ]
}

/**
 * The daily candles with the day in progress as the last, from the share as it stands.
 * `days` itself before the share's first trade of the day, and on a closed day, when its
 * prices are those of a session `days` has already.
 */
export function withToday(days: CandleOut[], d: ShareDetailOut | null): CandleOut[] {
  if (d?.live.ts == null || d.live.ltp == null) return days
  if (d.day_open == null || d.day_high == null || d.day_low == null) return days
  const t = istMidnight(d.live.ts)
  const last = days[days.length - 1]
  if (last !== undefined && last.t >= t) return days
  return [
    ...days,
    {
      t,
      o: d.day_open,
      h: d.day_high,
      l: d.day_low,
      c: d.live.ltp,
      v: d.live.volume ?? 0,
      synthetic: false,
      bv: null,
      sv: null,
    },
  ]
}

/* The open share's company events (spec §27.9). */

/** the events to show: those to come, the nearest first, then the year's past ones, the
 * latest first. `today` is the market's day, ISO. */
export function eventsShown(
  events: readonly CompanyEventOut[],
  today: string,
): { coming: CompanyEventOut[]; past: CompanyEventOut[] } {
  const since = `${String(Number(today.slice(0, 4)) - 1)}${today.slice(4)}`
  const byDay = (a: CompanyEventOut, b: CompanyEventOut) => a.ex_day.localeCompare(b.ex_day)
  return {
    coming: events.filter((e) => e.ex_day >= today).sort(byDay),
    past: events.filter((e) => e.ex_day < today && e.ex_day >= since).sort((a, b) => byDay(b, a)),
  }
}

/** an event in a few words: "Dividend ₹19.50 · Interim", "Bonus 3:1", "Split 1 into 5" */
export function eventText(e: CompanyEventOut): string {
  if (e.kind === 'DIVIDEND') {
    return `Dividend ₹${e.amount.toFixed(2)}${e.label ? ` · ${e.label}` : ''}`
  }
  if (e.kind === 'BONUS') return `Bonus ${String(e.gives - e.per)}:${String(e.per)}`
  if (e.kind === 'SPLIT') return `Split ${String(e.per)} into ${String(e.gives)}`
  return e.label || e.note
}
