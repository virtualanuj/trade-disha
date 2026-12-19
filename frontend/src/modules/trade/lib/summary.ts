import { fmtMoney } from '../../../core/lib/format'
import type { PaperTradeOut } from '../types'

/** Live net profit or loss across the trades; null until every one has a price. */
export function openPnl(trades: PaperTradeOut[]): number | null {
  let total = 0
  for (const t of trades) {
    if (t.live_net == null) return null
    total += t.live_net
  }
  return trades.length ? total : null
}

/** the open trades panel, minimised: how many, and their live net (a dash until every one
 * has a price) */
export function tradesSummary(trades: PaperTradeOut[]): string {
  if (trades.length === 0) return 'None open'
  return `${String(trades.length)} open · ${fmtMoney(openPnl(trades))}`
}
