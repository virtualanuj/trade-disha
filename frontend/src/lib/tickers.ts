import type { BullionOut, IndexPrices, IndexStatsOut, QuoteOut } from '../api/types'
import { spotRead } from './rates'

/** What a ticker is priced like: the fast-move threshold depends on it (E70). */
export type Family = 'index' | 'gold' | 'silver'

/** One ticker in the top bar (E70): the open tab's own prices. Display only. */
export interface Ticker {
  /** NIFTY, NIFTY FUT, SILVER, XAGUSD */
  name: string
  /** where the price comes from, for the hover */
  source: string
  ltp: number | null
  /** the day's change in percent */
  changePct: number | null
  dayHigh: number | null
  dayLow: number | null
  /** the price five minutes ago (the backend's `price_ago`); null after a gap */
  ago5m: number | null
  family: Family
  /** a spot price: false once its last tick is old (spot shut or quiet) */
  live?: boolean
}

/**
 * A fast move (E70): the price has moved at least this many percent in five minutes.
 * Twice it is a strong one. Display only, so a constant rather than a parameter.
 */
export const FAST_MOVE_PCT: Record<Family, number> = { index: 0.2, gold: 0.25, silver: 0.4 }

export const FAMILY_TEXT: Record<Family, string> = {
  index: 'an index',
  gold: 'gold',
  silver: 'silver',
}

/** How long a touch of the day's high or low stays highlighted after the price leaves it. */
export const EXTREME_HOLD_MS = 15_000

function familyOf(contract: string): Family {
  return contract.startsWith('SILVER') ? 'silver' : 'gold'
}

/** the change from `prev` in percent, to two places; null without both */
function pct(ltp: number | null, prev: number | null | undefined): number | null {
  return ltp == null || !prev ? null : Math.round(((ltp - prev) / prev) * 10000) / 100
}

/**
 * The open tab's tickers (E70). An index tab: its spot and its near-month future. An MCX
 * tab: the contract, then its metal's spot price from cTrader once there is one (a mini
 * reads its metal's: GOLDM with XAUUSD).
 */
export function tabTickers(
  focus: string,
  onBullion: boolean,
  prices: Record<string, IndexPrices>,
  stats: Record<string, IndexStatsOut>,
  bullion: BullionOut | null,
  quotes: QuoteOut[],
  /** the market clock now, to judge whether a spot price is live */
  nowMs: number,
): Ticker[] {
  if (onBullion) {
    const family = familyOf(focus)
    const m = bullion?.metals.find((x) => x.metal === focus)
    const out: Ticker[] = [
      {
        name: focus,
        source: 'MCX near-month future',
        ltp: m?.ltp ?? null,
        changePct: m?.change_pct ?? null,
        dayHigh: m?.day_high ?? null,
        dayLow: m?.day_low ?? null,
        ago5m: m?.ago_5m ?? null,
        family,
      },
    ]
    const read = spotRead(quotes, focus, nowMs)
    const q = read ? quotes.find((x) => x.name === read.symbol) : undefined
    if (read && q) {
      out.push({
        name: read.symbol,
        source: 'spot, cTrader; day 18:00 to 17:00 New York',
        ltp: read.ltp,
        changePct: read.changePct,
        dayHigh: q.day_high,
        dayLow: q.day_low,
        ago5m: q.ago_5m,
        family,
        live: read.live,
      })
    }
    return out
  }
  const p = prices[focus]
  const s = stats[focus]
  const spot = p?.spot_ltp ?? null
  return [
    {
      name: focus,
      source: 'index spot',
      ltp: spot,
      changePct: pct(spot, s?.prev_close),
      dayHigh: s?.day_high ?? null,
      dayLow: s?.day_low ?? null,
      ago5m: s?.spot_ago_5m ?? null,
      family: 'index',
    },
    {
      name: `${focus} FUT`,
      source: 'near-month future',
      ltp: p?.fut_ltp ?? null,
      changePct: s?.fut_change_pct ?? null,
      dayHigh: s?.fut_day_high ?? null,
      dayLow: s?.fut_day_low ?? null,
      ago5m: s?.fut_ago_5m ?? null,
      family: 'index',
    },
  ]
}

export interface FastMove {
  dir: 'up' | 'down'
  /** the move in five minutes, percent, signed */
  pct: number
  /** at least twice the threshold */
  strong: boolean
  threshold: number
}

/** The ticker's fast move (E70), or null while it moves less than its family's threshold. */
export function fastMove(t: Ticker): FastMove | null {
  if (t.ltp == null || !t.ago5m) return null
  const move = Math.round(((t.ltp - t.ago5m) / t.ago5m) * 10000) / 100
  const threshold = FAST_MOVE_PCT[t.family]
  if (Math.abs(move) < threshold) return null
  return {
    dir: move > 0 ? 'up' : 'down',
    pct: move,
    strong: Math.abs(move) >= 2 * threshold,
    threshold,
  }
}

export type Extreme = 'high' | 'low'

/**
 * At the day's high or low (E70): the price touches or passes it. The price can be ahead
 * of the frame that carries the range, so past it counts. Nothing before the day has a range.
 */
export function atExtreme(t: Ticker): Extreme | null {
  const { ltp, dayHigh, dayLow } = t
  if (ltp == null || dayHigh == null || dayLow == null || dayHigh <= dayLow) return null
  if (ltp >= dayHigh) return 'high'
  if (ltp <= dayLow) return 'low'
  return null
}

/** The last touch of a high or low, on the market clock. */
export interface Touch {
  side: Extreme
  ts: number
}

/** The side still highlighted at `now`: the last touch, for `EXTREME_HOLD_MS` after it. */
export function heldExtreme(touch: Touch | null, now: number): Extreme | null {
  return touch && now - touch.ts < EXTREME_HOLD_MS ? touch.side : null
}
