import type { ParametersOut, TicketTarget } from '../api/types'
import { paramGroup } from './params'

/** A number typed by the trader, or null when the box does not hold one. */
export function parseLevel(text: string): number | null {
  const v = Number(text.trim())
  return text.trim() === '' || !Number.isFinite(v) ? null : v
}

/** Lots typed on a ticket: a whole number from 1 to 100, or null when the box holds none. */
export function parseLots(text: string): number | null {
  const v = Number(text.trim())
  return Number.isInteger(v) && v >= 1 && v <= 100 ? v : null
}

/** The lots each market (NIFTY, GOLD, GOLDM, …) last opened a paper trade with (E73), so
 * the signal card and a ticket start from them; kept until the page reloads, never stored:
 * the default in Config is the lasting one. */
const lastLots = new Map<string, number>()

export function rememberedLots(market: string): number | undefined {
  return lastLots.get(market)
}

export function rememberLots(market: string, lots: number): void {
  lastLots.set(market, lots)
}

/** forget every market's lots (tests) */
export function forgetLots(): void {
  lastLots.clear()
}

/** The index paper trades' default lots in force (`nse.paper.lots`), once the config is known. */
export function defaultPaperLots(p: ParametersOut | null): number | undefined {
  const lots = paramGroup(p?.params, 'nse', 'paper')?.lots
  return typeof lots === 'number' ? lots : undefined
}

/** The ticket an option-chain cell opens: a call or a put at that strike (E23). */
export function chainTicket(index: string, strike: number, side: 'ce' | 'pe'): TicketTarget {
  return { index, direction: side === 'ce' ? 'BUY_CE' : 'BUY_PE', strike }
}
