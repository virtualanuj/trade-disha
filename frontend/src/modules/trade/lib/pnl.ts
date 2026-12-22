import type { SignalDirection } from '../../../core/api/types'
import type { PaperTradeOut } from '../types'

/** What a trade's P&L depends on, apart from the price it closes at. */
export interface PnlBasis {
  direction: SignalDirection
  /** the fill, or the price now on a ticket not yet filled */
  entry: number
  qty: number
  /** what opening it costs */
  entry_charges: number
  /** the closing order's charges: a flat part, and a % of its value */
  exit_fixed: number
  exit_pct: number
  /** the exchange's price step; null when it is not known */
  tick: number | null
}

/** A trade's basis: its fill, and the rates it opened with. */
export function basisOf(t: PaperTradeOut): PnlBasis {
  return {
    direction: t.direction,
    entry: t.entry_price,
    qty: t.qty,
    entry_charges: t.entry_charges,
    exit_fixed: t.exit_fixed,
    exit_pct: t.exit_pct,
    tick: t.tick,
  }
}

/** Net P&L if closed at `price`: the server's `PaperTrade.pnl_at`, side-aware (a sold
 * future gains as the price falls), after both orders' charges (spec §8.8). */
export function netAt(t: PnlBasis, price: number): number {
  const side = t.direction === 'SELL_FUT' ? -1 : 1
  const charges = t.entry_charges + t.exit_fixed + (t.exit_pct / 100) * price * t.qty
  return Math.round((side * (price - t.entry) * t.qty - charges) * 100) / 100
}

/** A level as the server will keep it: on the nearest tick, half up, with the same slack for
 * floating point (`signal_common.py:round_to_tick`, E92). */
function asKept(level: number, tick: number | null): number {
  if (tick === null) return level
  return Math.round(Math.floor(level / tick + 0.5 + 1e-6) * tick * 100) / 100
}

/** Net P&L at the target and at the stop (E58); null where a level is missing. */
export function levelPnl(
  t: PnlBasis,
  target: number | null,
  stop: number | null,
): { target: number | null; stop: number | null } {
  return {
    target: target === null ? null : netAt(t, asKept(target, t.tick)),
    stop: stop === null ? null : netAt(t, asKept(stop, t.tick)),
  }
}
