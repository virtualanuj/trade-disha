import type { SignalDirection } from '../../../core/api/types'

/** What a trade's P&L depends on, apart from the price it closes at. */
export interface PnlBasis {
  direction: SignalDirection
  /** the fill, or the price now on a ticket not yet filled */
  entry: number
  qty: number
  /** round-trip cost for the whole trade */
  cost: number
}

/** Net P&L if closed at `price`: the server's `PaperTrade.pnl_at`, side-aware (a sold
 * future gains as the price falls). */
export function netAt(t: PnlBasis, price: number): number {
  const side = t.direction === 'SELL_FUT' ? -1 : 1
  return Math.round((side * (price - t.entry) * t.qty - t.cost) * 100) / 100
}

/** A typed level as the server will keep it: the nearest rupee, half up; under ₹1 as is. */
function asKept(level: number): number {
  return level >= 1 ? Math.floor(level + 0.5) : level
}

/** Net P&L at the target and at the stop (E58); null where a level is missing. */
export function levelPnl(
  t: PnlBasis,
  target: number | null,
  stop: number | null,
): { target: number | null; stop: number | null } {
  return {
    target: target === null ? null : netAt(t, asKept(target)),
    stop: stop === null ? null : netAt(t, asKept(stop)),
  }
}
