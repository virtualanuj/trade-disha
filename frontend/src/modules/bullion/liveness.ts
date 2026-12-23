import type { HealthResponse } from '../../core/api/types'
import { priceLive, type AgeLimits, type PriceLive } from '../../core/lib/liveness'
import { wallClock } from '../../core/lib/sessions'
import { bullionStatus } from './banner'

/*
 * How live gold and silver prices are (enhancement 97). Each is judged on its own last tick, so
 * one contract that stops shows while the others go on. Display only.
 */

/** The MCX contracts and spot gold tick about once a second or faster. Stale comes before the
 * server's own limit for MCX (15 s, `bullion_live_max_tick_age_ms`), which is what stops trades. */
export const BUSY_LIMITS: AgeLimits = { quietMs: 3_000, staleMs: 9_000 }
/** Spot silver is quiet for more than 3 s about half the time, on a healthy feed. */
export const SPOT_SILVER_LIMITS: AgeLimits = { quietMs: 30_000, staleMs: 90_000 }

/** The world futures' quotes change every second or two, less when their market is quiet. */
export const FUTURE_LIMITS: AgeLimits = { quietMs: 10_000, staleMs: 30_000 }

/** MCX is shut: its hours are over, or a holiday. False while that is not known. */
export function mcxShut(health: HealthResponse | null): boolean {
  const status = bullionStatus(health)?.status
  return status === 'closed' || status === 'holiday'
}

export function mcxLive(
  ts: number | null | undefined,
  now: number,
  shut: boolean,
): PriceLive | null {
  return priceLive(ts, now, BUSY_LIMITS, shut)
}

const HOUR_MS = 3_600_000
/** the last prices come a few minutes before the close, and the first after the open */
const EDGE_MS = 5 * 60_000

/**
 * The spot market is shut: from 17:00 to 18:00 New York time each day, and from Friday's 17:00
 * to Sunday's 18:00 (the server's `spot_day`), a few minutes wider at each end. Its holidays
 * are not known, so on one a price reads as not updating.
 */
export function spotShut(now: number): boolean {
  const ny = new Date(wallClock(now, 'America/New_York'))
  const day = ny.getUTCDay()
  const time = ny.getTime() % (24 * HOUR_MS)
  const closed = time >= 17 * HOUR_MS - EDGE_MS
  const opened = time >= 18 * HOUR_MS + EDGE_MS
  if (day === 6) return true
  if (day === 0) return !opened
  return closed && (day === 5 || !opened)
}

/** A spot price that still ticks is live, whatever the hour. */
export function spotLive(
  symbol: string,
  ts: number | null | undefined,
  now: number,
): PriceLive | null {
  const limits = symbol === 'XAGUSD' ? SPOT_SILVER_LIMITS : BUSY_LIMITS
  const old = ts != null && now - ts > limits.quietMs
  return priceLive(ts, now, limits, old && spotShut(now))
}

/** A world future's price (enhancement 98): its market never shuts, so its age says it all. */
export function futureLive(ts: number | null | undefined, now: number): PriceLive | null {
  return priceLive(ts, now, FUTURE_LIMITS, false)
}
