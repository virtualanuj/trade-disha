import type { PaperTradeOut } from '../types'

/** +1 where a rising price gains (a bought option or future), −1 for a future sold */
const side = (t: PaperTradeOut): number => (t.direction === 'SELL_FUT' ? -1 : 1)

/** Price risked and gained per unit, from the fill to the stop and to the target as they stand
 * now. Either is not positive when its level is on the wrong side of the fill. */
export function riskReward(t: PaperTradeOut): { risk: number; reward: number } {
  return {
    risk: side(t) * (t.entry_price - t.stop_price),
    reward: side(t) * (t.target_price - t.entry_price),
  }
}

/** The money risked at the entry: from the fill to the stop the trade opened with, times its
 * quantity (spec §28.3). Moving the stop later does not change it; it is not positive for a
 * trade that filled at or past that stop. */
export function riskTaken(t: PaperTradeOut): number {
  return side(t) * (t.entry_price - t.first_stop) * t.qty
}

/** `net` in R, over the money risked at the entry; null without a net or a risk */
export function inR(t: PaperTradeOut, net: number | null | undefined): number | null {
  const risk = riskTaken(t)
  return risk > 0 && net != null ? net / risk : null
}
