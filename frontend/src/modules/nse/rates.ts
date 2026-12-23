import type { IndexPrices, IndexStatsOut } from './types'
import type { QuoteOut } from '../../core/api/types'
import { pct, type Rate } from '../../core/lib/rates'

/**
 * NSE's rates on the strip (E26): NIFTY and SENSEX, both always, a rate not known yet null.
 * NIFTY is the live spot against the stats' previous close, so it moves with the Index
 * tile, and a click opens its tab when `tabs` offers it (it has data).
 */
export function nseRates(
  nifty: IndexPrices | undefined,
  niftyStats: IndexStatsOut | undefined,
  quotes: QuoteOut[],
  tabs: readonly string[],
): Rate[] {
  const ltp = nifty?.spot_ltp ?? null
  const sensex = quotes.find((q) => q.name === 'SENSEX')
  return [
    {
      name: 'NIFTY',
      family: 'index',
      ltp,
      changePct: pct(ltp, niftyStats?.prev_close),
      tab: tabs.includes('NIFTY') ? 'NIFTY' : null,
      exchange: 'NSE',
    },
    {
      name: 'SENSEX',
      family: 'index',
      ltp: sensex?.ltp ?? null,
      changePct: sensex?.change_pct ?? null,
      tab: null,
      exchange: 'NSE',
    },
  ]
}
