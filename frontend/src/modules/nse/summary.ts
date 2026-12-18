import type { ChainOut, IndexPrices, IndexStatsOut } from './types'
import { fmtPrice, fmtSigned } from '../../core/lib/format'

/* NSE's panels' lines while minimised (`lib/panelSummary.ts`). Unknowns read "—". */

/** the Index tiles: spot, with the day's change once the stats have it */
export function tilesSummary(
  prices: IndexPrices | undefined,
  stats: IndexStatsOut | undefined,
): string {
  if (prices?.spot_ltp == null) return '—'
  const spot = fmtPrice(prices.spot_ltp)
  return stats?.change_pct == null ? spot : `${spot} · ${fmtSigned(stats.change_pct, 2)}%`
}

/** the option chain: PCR and the max-pain strike */
export function chainSummary(chain: ChainOut | undefined): string {
  if (!chain) return '—'
  const pcr = chain.pcr == null ? '—' : chain.pcr.toFixed(2)
  const pain = chain.max_pain == null ? '—' : String(chain.max_pain)
  return `PCR ${pcr} · max pain ${pain}`
}
