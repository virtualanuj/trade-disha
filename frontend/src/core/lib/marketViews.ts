import type { PaperTradeOut } from '../api/types'

/**
 * Small values read out of the store. A selector that returns one of these re-renders its
 * component only when the value changes, not on every frame that replaces the slice.
 */

/** the open paper trades, index and bullion alike, for the top bar */
export function openTradeCount(trades: PaperTradeOut[]): number {
  return trades.reduce((n, t) => n + (t.status === 'open' ? 1 : 0), 0)
}

/** changes whenever a trade opens or closes (not on live P&L), so the pages refetch */
export function tradeRevision(trades: PaperTradeOut[]): number {
  return trades.reduce((n, t) => n + (t.status === 'closed' ? 2 : 1), 0)
}
