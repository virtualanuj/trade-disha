import { fmtDate, fmtIstTime } from './format'

/**
 * How live a price is: `live`; `quiet`, longer than usual without one; `stale`, stopped while
 * its market is open; `closed`, its market is shut. It says that prices are arriving, not that
 * they move: a source can go on sending one price.
 */
export type PriceState = 'live' | 'quiet' | 'stale' | 'closed'

export interface PriceLive {
  state: PriceState
  /** the state in words with the last price's time, for a hover */
  text: string
}

/** how old a source's last price may be before it reads quiet, then stale */
export interface AgeLimits {
  quietMs: number
  staleMs: number
}

export const STATE_WORD: Record<PriceState, string> = {
  live: 'live',
  quiet: 'slow',
  stale: 'not updating',
  closed: 'closed',
}

/** A price whose last tick was at `ts`; null before its first. `now` is the market clock. */
export function priceLive(
  ts: number | null | undefined,
  now: number,
  limits: AgeLimits,
  closed: boolean,
): PriceLive | null {
  if (ts == null) return null
  const age = now - ts
  const state: PriceState = closed
    ? 'closed'
    : age <= limits.quietMs
      ? 'live'
      : age <= limits.staleMs
        ? 'quiet'
        : 'stale'
  // while live the time would change with every tick, and the dot already says it
  if (state === 'live') return { state, text: STATE_WORD.live }
  const day = fmtDate(ts)
  const at = day === fmtDate(now) ? fmtIstTime(ts) : `${day} ${fmtIstTime(ts)}`
  return { state, text: `${STATE_WORD[state]}, last price ${at}` }
}

/** a price to dim: what it shows is not the market now */
export function isOld(live: PriceLive | null | undefined): boolean {
  return live?.state === 'stale' || live?.state === 'closed'
}
