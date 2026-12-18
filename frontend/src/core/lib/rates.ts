/** One entry on the rates strip (E26). `tab` is where a click goes; null: not clickable. Each
 * market module gives its own (`MarketContribution.RatesPart`). */
export interface Rate {
  name: string
  ltp: number | null
  changePct: number | null
  tab: string | null
  /** the exchange whose tabs it belongs with: hidden with them (enhancement 42); spot: none */
  exchange?: string
  /** a spot price (E65): false when its last tick is old (spot shut or quiet) */
  live?: boolean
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
