import type { IndexPrices, IndexStatsOut } from './types'
import { pct } from '../../core/lib/rates'
import type { Ticker } from '../../core/lib/tickers'

/** An index tab's tickers (E70): its spot and its near-month future, each with its own day. */
export function indexTickers(
  focus: string,
  prices: Record<string, IndexPrices>,
  stats: Record<string, IndexStatsOut>,
): Ticker[] {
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
