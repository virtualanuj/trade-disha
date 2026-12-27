import { fmtMoney } from '../../../core/lib/format'
import type { PaperTradeOut } from '../types'

/** The live figures added up; null with none, and until every one is known: a total that left
 * some out would read as the whole. */
export function liveTotal(values: readonly (number | null | undefined)[]): number | null {
  let total = 0
  for (const v of values) {
    if (v == null) return null
    total += v
  }
  return values.length ? total : null
}

/** Live net profit or loss across the trades; null until every one has a price. */
export function openPnl(trades: readonly PaperTradeOut[]): number | null {
  return liveTotal(trades.map((t) => t.live_net))
}

/** the open trades panel, minimised: how many, and their live net (a dash until every one
 * has a price) */
export function tradesSummary(trades: PaperTradeOut[]): string {
  if (trades.length === 0) return 'None open'
  return `${String(trades.length)} open · ${fmtMoney(openPnl(trades))}`
}
