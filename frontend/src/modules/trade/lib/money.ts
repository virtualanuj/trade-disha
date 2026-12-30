import type { PaperTradeOut } from '../types'
import { isFuture } from '../../../core/lib/direction'

/** The bank's money in a trade (spec §29.3): an option's premium, or a future's margin. A trade
 * from before the payments held its premium or margin with its charges, and one the bank did
 * not fund has none. */
export function moneyIn(t: PaperTradeOut): number {
  return t.blocked > 0 || !t.banked || isFuture(t.direction) ? t.blocked : t.entry_price * t.qty
}
