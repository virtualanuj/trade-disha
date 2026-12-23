import type { PriceLive } from './liveness'
import type { Family } from './tickers'

/** One entry on the rates strip (E26). `tab` is where a click goes; null: not clickable. Each
 * market module gives its own (`MarketContribution.RatesPart`). */
export interface Rate {
  name: string
  /** the group it stands in on the strip (enhancement 99) */
  family: Family
  ltp: number | null
  changePct: number | null
  tab: string | null
  /** the exchange whose tabs it belongs with: hidden with them (enhancement 42); spot: none */
  exchange?: string
  /** where the price comes from, for the hover */
  source?: string
  /** how live it is (enhancement 97: the metals and spot); null before its first price */
  live?: PriceLive | null
}

/** the change from `prev` in percent, to two places; null without a price or a previous close */
export function pct(ltp: number | null, prev: number | null | undefined): number | null {
  return ltp == null || !prev ? null : Math.round(((ltp - prev) / prev) * 10000) / 100
}

/** The strip without the rates of a hidden exchange (enhancement 42); spot prices always stay. */
export function visibleRates(rates: Rate[], hidden: readonly string[]): Rate[] {
  if (hidden.length === 0) return rates
  return rates.filter((r) => r.exchange === undefined || !hidden.includes(r.exchange))
}
