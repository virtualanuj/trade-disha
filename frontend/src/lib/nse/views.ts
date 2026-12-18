import type { IndexPrices } from '../../api/nseTypes'

/** the newest spot or future tick of any index, for the top bar's feed age */
export function newestIndexTickTs(prices: Record<string, IndexPrices>): number | null {
  let latest: number | null = null
  for (const p of Object.values(prices)) {
    for (const ts of [p.spot_ts, p.fut_ts]) {
      if (ts != null && (latest == null || ts > latest)) latest = ts
    }
  }
  return latest
}
