import { fmtDate } from '../../../core/lib/format'
import type { PaperTradeOut, TradeDayOut } from '../types'
import { eventFigures, soldFigures } from './shares'
import type { SoldFigures } from './shares'
import { openPnl } from './summary'
import { summarise } from './tradeStats'
import type { TradeSummary } from './tradeStats'

export interface DayFigures {
  /** still held when the day ended, or now if it is today; the newest first */
  held: PaperTradeOut[]
  /** closed on the day, whichever day they were opened; the last to close first */
  closed: PaperTradeOut[]
  summary: TradeSummary
  /** the held trades' result so far; null on a past day, which kept no such figure, and until
   * every one has a price */
  heldNet: number | null
  /** the shares sold on the day; null with none */
  sold: SoldFigures | null
  /** what company events on shares made that day, less tax; null when none did */
  events: { net: number; tax: number } | null
  /** the closed trades' and the sold shares' net and the events', with the held trades' so far
   * when it is today; null while a held one has no price */
  net: number | null
}

/** A day's trades as its section shows them. A trade counts on the day it closed, with its
 * whole result: one closed after `day` was still held then. */
export function dayFigures(d: TradeDayOut): DayFigures {
  const day = fmtDate(d.day)
  const isClosed = (t: PaperTradeOut) => t.exit_ts !== null && fmtDate(t.exit_ts) === day
  const closed = d.trades.filter(isClosed).sort((a, b) => (b.exit_ts ?? 0) - (a.exit_ts ?? 0))
  const held = d.trades.filter((t) => !isClosed(t)).sort((a, b) => b.entry_ts - a.entry_ts)
  const summary = summarise(closed)
  const heldNet = d.today ? openPnl(held) : null
  const unpriced = d.today && held.length > 0 && heldNet === null
  const sold = d.shares.length > 0 ? soldFigures(d.shares) : null
  const events = eventFigures(d.share_events)
  const net = unpriced ? null : summary.net + (heldNet ?? 0) + (sold?.net ?? 0) + (events?.net ?? 0)
  return { held, closed, summary, heldNet, sold, events, net }
}
