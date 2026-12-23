import type { PriceLive } from './liveness'

/** What a ticker is priced like: the fast-move threshold depends on it (E70). */
export type Family = 'index' | 'gold' | 'silver'

/** One ticker in the top bar (E70): the open tab's own prices, from its market's module
 * (`MarketContribution.Tickers`). Display only. */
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
  /** how live it is (enhancement 97: the metals and spot); null before its first price */
  live?: PriceLive | null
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
