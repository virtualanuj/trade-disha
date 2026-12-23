import type { BullionMetalOut, WorldOut } from './types'
import { fmtCount, fmtIstTime, fmtSigned } from '../../core/lib/format'

/** Prices further behind than this are not compared: the figure would not be of one moment. */
export const COMPARE_MAX_AGE_MS = 180_000
/** A rupee rate older than this says when it is from: currency trading stops at 17:00. */
const RATE_OLD_MS = 300_000

/** A contract against its metal's world price in rupees (enhancement 98), as its card says it. */
export interface WorldRead {
  /** rupees in MCX's unit, duty paid; null while either price is old */
  rupees: string | null
  /** how far MCX is above or below it, in % */
  premium: string | null
  /** how the world figure is made up */
  basis: string
}

/** Null without a world price and a rupee rate: the card then has no such line. `w` is the
 * price to read: spot's, or the metal's world future's. */
export function worldRead(
  m: BullionMetalOut,
  nowMs: number,
  w: WorldOut | null = m.world,
): WorldRead | null {
  if (w == null) return null
  const recent = (ts: number | null) => ts != null && nowMs - ts <= COMPARE_MAX_AGE_MS
  const current = recent(w.usd_ts) && recent(m.updated_ts)
  const rateAt =
    nowMs - w.usdinr_ts > RATE_OLD_MS ? ` (at ${fmtIstTime(w.usdinr_ts).slice(0, 5)})` : ''
  return {
    rupees: current ? `₹${fmtCount(Math.round(w.rupees))}` : null,
    premium: current && w.premium_pct != null ? `${fmtSigned(w.premium_pct, 2)}%` : null,
    basis: `${w.symbol} × ₹${w.usdinr.toFixed(2)}${rateAt} + ${String(w.duty_pct)}% duty`,
  }
}
