import type {
  PositionOut,
  ShareLotOut,
  ShareOrderOut,
  ShareOrderState,
  ShareProduct,
  ShareReason,
  ShareSide,
} from '../types'
import { fmtCount, fmtPrice } from '../../../core/lib/format'

/* The share book's words and sums (spec §8.12). */

/** the most one order may ask for, as the server has it */
const MOST_SHARES = 10_000_000

export const PRODUCT_TEXT: Record<ShareProduct, { label: string; title: string }> = {
  DELIVERY: { label: 'Delivery', title: 'Paid for in full, and yours for as long as you like' },
  INTRADAY: {
    label: 'Intraday',
    title: 'Bought on a margin, and sold the same day if you have not sold it yourself',
  },
}

export const SIDE_TEXT: Record<ShareSide, { label: string; cls: string }> = {
  BUY: { label: 'Buy', cls: 'text-bull' },
  SELL: { label: 'Sell', cls: 'text-bear' },
}

export const STATE_TEXT: Record<ShareOrderState, { label: string; title: string }> = {
  open: { label: 'Waiting', title: 'Until somebody takes it, or the day ends' },
  filled: { label: 'Filled', title: '' },
  lapsed: { label: 'Lapsed', title: 'The day ended before it filled' },
  withdrawn: { label: 'Withdrawn', title: 'Taken back before it filled' },
}

/** who sold: words to follow the sale; nothing for one placed by hand */
export const REASON_NOTE: Record<ShareReason, string> = {
  hand: '',
  target: 'at the target',
  stop: 'at the stop',
  square_off: 'at the square-off',
}

/** Shares typed on a ticket: a whole number from 1, or null when the box holds none. */
export function parseQty(text: string): number | null {
  const v = Number(text.trim())
  return text.trim() !== '' && Number.isInteger(v) && v >= 1 && v <= MOST_SHARES ? v : null
}

/** What a ticket starts with: the default in whole lots to buy, all that can be sold to sell. */
export function startQty(
  side: ShareSide,
  { defaultQty, lot, sellable }: { defaultQty: number; lot: number; sellable: number },
): number {
  if (side === 'SELL' && sellable > 0) return sellable
  return Math.ceil(defaultQty / lot) * lot
}

export interface Totals {
  cost: number
  value: number | null
  day: number | null
  net: number | null
}

/** a sum to the paisa; null when any part is, so a part never reads as the whole */
function sum(parts: (number | null)[]): number | null {
  let total = 0
  for (const v of parts) {
    if (v === null) return null
    total += v
  }
  return Math.round(total * 100) / 100
}

export function totals(held: PositionOut[]): Totals {
  return {
    cost: sum(held.map((p) => p.cost)) ?? 0,
    value: sum(held.map((p) => p.value)),
    day: sum(held.map((p) => p.day_gross)),
    net: sum(held.map((p) => p.net)),
  }
}

/** what the shares held would make if sold now; null with none, or one without a price */
export function liveNet(held: PositionOut[]): number | null {
  return held.length > 0 ? totals(held).net : null
}

export interface SoldFigures {
  /** purchases sold: a sale of shares bought twice counts two */
  count: number
  won: number
  lost: number
  gross: number
  net: number
  charges: number
}

export function soldFigures(lots: ShareLotOut[]): SoldFigures {
  return {
    count: lots.length,
    won: lots.filter((x) => (x.net ?? 0) > 0).length,
    lost: lots.filter((x) => (x.net ?? 0) <= 0).length,
    gross: sum(lots.map((x) => x.gross)) ?? 0,
    net: sum(lots.map((x) => x.net)) ?? 0,
    charges: sum(lots.map((x) => x.charges)) ?? 0,
  }
}

/** whether shares bought on `day` have been held for more than twelve months (both ISO) */
export function longTerm(day: string, today: string): boolean {
  const year = Date.UTC(Number(day.slice(0, 4)) + 1, Number(day.slice(5, 7)) - 1, +day.slice(8, 10))
  return Date.parse(`${today}T00:00:00Z`) > year
}

/** "10 at 1,280.00", or "10 at the market" */
export function orderText(o: ShareOrderOut): string {
  return `${fmtCount(o.qty)} at ${o.limit === null ? 'the market' : fmtPrice(o.limit)}`
}
