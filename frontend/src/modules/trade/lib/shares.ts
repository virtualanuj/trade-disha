import type { SharePhase } from '../../../core/api/types'
import type {
  PositionOut,
  ShareBookOut,
  ShareEventOut,
  ShareLotOut,
  ShareOrderOut,
  ShareOrderState,
  ShareProduct,
  ShareReason,
  ShareSide,
} from '../types'
import { fmtCount, fmtDate, fmtPrice, fmtRupees, isoDay } from '../../../core/lib/format'

/* The share book's words and sums (spec §8.12). */

/** the most one order may ask for, as the server has it */
const MOST_SHARES = 10_000_000

export const PRODUCT_TEXT: Record<ShareProduct, { label: string; title: string }> = {
  DELIVERY: { label: 'Delivery', title: 'Paid for in full, and yours for as long as you like' },
  MTF: {
    label: 'MTF',
    title:
      'Margin trading facility: you pay a part and borrow the rest at interest, for as long as you like',
  },
  INTRADAY: {
    label: 'Intraday',
    title:
      'On a margin, and closed the same day at the square-off if you have not done it yourself',
  },
  AUCTION: { label: 'Auction', title: 'Bought in by the exchange, as nobody sold them back' },
}

export const SIDE_TEXT: Record<ShareSide, { label: string; cls: string }> = {
  BUY: { label: 'Buy', cls: 'text-bull' },
  SELL: { label: 'Sell', cls: 'text-bear' },
}

/** what an order does: "Buy", "Sell short", "Buy back" */
export function sideText(
  side: ShareSide,
  short: boolean,
): { label: string; doing: string; cls: string } {
  const { label, cls } = SIDE_TEXT[side]
  if (short) {
    return side === 'SELL'
      ? { label: 'Sell short', doing: 'Selling short', cls }
      : { label: 'Buy back', doing: 'Buying back', cls }
  }
  return { label, doing: side === 'BUY' ? 'Buying' : 'Selling', cls }
}

/** what the target and the stop do, to be read on their boxes */
export function levelHints(short: boolean): { target: string; stop: string } {
  const does = short ? 'Buys it all back' : 'Sells it all'
  const at = (way: string) => `${does} at this price or ${way}; empty for none`
  return short
    ? { target: at('below'), stop: at('above') }
    : { target: at('above'), stop: at('below') }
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
  auction: 'at the auction',
  margin_call: 'for want of margin',
}

/** Only the trader's own orders are changed; the app's are at the market. */
export const canChange = (o: ShareOrderOut) => o.state === 'open' && o.reason === 'hand'

/** The square-off and a sale for want of margin cannot be taken back. */
export const canWithdraw = (o: ShareOrderOut) =>
  o.state === 'open' && o.reason !== 'square_off' && o.reason !== 'margin_call'

/** What becomes of an order in each session (spec §8.16); nothing in continuous trading. */
export function sessionNote(phase: SharePhase, day: string): string | null {
  switch (phase) {
    case 'open':
      return null
    case 'overnight':
      return `The market is closed. The order waits for the opening auction on ${fmtDate(day)}, and what that does not take goes on to the market.`
    case 'opening':
    case 'opening_limits':
    case 'opening_match':
      return 'The opening auction: everyone it reaches trades at one price when it ends, and the rest go on to the market.'
    case 'closing_pause':
    case 'closing':
    case 'closing_limits':
    case 'closing_match':
      return 'The closing auction: everyone it reaches trades at one price when it ends, and the rest lapse.'
    case 'closed':
    case 'post_close':
      return 'After the close: an order trades at the closing price, as others do, until the session ends.'
  }
}

/** " for 13/11/2026" on an order placed for another day than the one it was placed on */
export function forDay(o: ShareOrderOut): string {
  return o.day > isoDay(o.placed_ts) ? ` for ${fmtDate(o.day)}` : ''
}

/** Shares typed on a ticket: a whole number from 1, or null when the box holds none. */
export function parseQty(text: string): number | null {
  const v = Number(text.trim())
  return text.trim() !== '' && Number.isInteger(v) && v >= 1 && v <= MOST_SHARES ? v : null
}

/** What a ticket starts with: all there is to close, or the default in whole lots. */
export function startQty({
  defaultQty,
  lot,
  closes,
}: {
  defaultQty: number
  lot: number
  closes: number
}): number {
  return closes > 0 ? closes : Math.ceil(defaultQty / lot) * lot
}

/** what shares sold count as: "Short sale", or how they were charged */
export function soldAs(x: ShareLotOut): string {
  return x.short ? 'Short sale' : PRODUCT_TEXT[x.intraday ? 'INTRADAY' : x.product].label
}

/** every share held, or sold short, in each product */
export function heldIn(book: ShareBookOut): PositionOut[] {
  return [...book.holdings, ...book.funded, ...book.positions]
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
  /** purchases sold: a sale of shares bought twice counts two; so do short sales closed */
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

/* Company events (spec §8.13). */

/** What the company does: "Final dividend of ₹27.00 a share", "Split: 5 shares for every 1". */
export function eventText(e: ShareEventOut): string {
  switch (e.kind) {
    case 'DIVIDEND': {
      const name = e.label === 'Dividend' ? e.label : `${e.label} dividend`
      return `${name} of ₹${fmtPrice(e.amount)} a share`
    }
    case 'BONUS':
    case 'SPLIT':
      return `${e.label}: ${fmtCount(e.gives)} shares for every ${fmtCount(e.per)}`
    case 'SUSPECT':
      return 'Split or bonus?'
    case 'HAND':
      return 'Corrected by hand'
    case 'OTHER':
      return e.label
  }
}

/** What it did to the shares held; for one that waits, what is known of it. */
export function eventResult(e: ShareEventOut): string {
  if (e.state === 'coming') return ''
  if (e.state !== 'applied' || e.kind === 'HAND') return e.note
  const money = `${fmtRupees(e.gross - e.tax)} on ${fmtDate(e.pays_on)}`
  if (e.kind === 'DIVIDEND') return e.tax > 0 ? `${money}, after ${fmtRupees(e.tax)} tax` : money
  const became = `${fmtCount(e.qty)} became ${fmtCount(e.qty + e.added)}`
  return e.gross > 0 ? `${became}, and ${money} for a part of one` : became
}

/** What the events done made, and the tax held back; null when they moved no money. */
export function eventFigures(events: ShareEventOut[]): { net: number; tax: number } | null {
  const paid = events.filter((e) => e.net !== 0)
  if (paid.length === 0) return null
  return { net: sum(paid.map((e) => e.net)) ?? 0, tax: sum(paid.map((e) => e.tax)) ?? 0 }
}

/** Shares held as typed: a whole number, 0 for none of them; null when the box holds neither. */
export function parseHeld(text: string): number | null {
  return text.trim() === '0' ? 0 : parseQty(text)
}
