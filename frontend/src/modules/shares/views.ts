import type { CandleOut } from '../../core/api/types'
import type { ShareDetailOut, ShareLiveOut, ShareOut } from './types'

/* The shares page's sums: pure, over what the server sent (spec §32.3). */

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
