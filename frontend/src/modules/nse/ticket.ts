import type { ParamValues, TicketTarget } from '../../core/api/types'
import { paramGroup } from '../../core/lib/params'

/** The ticket an option-chain cell opens: a call or a put at that strike (E23). */
export function chainTicket(index: string, strike: number, side: 'ce' | 'pe'): TicketTarget {
  return { index, direction: side === 'ce' ? 'BUY_CE' : 'BUY_PE', strike }
}

/** The index paper trades' default lots in force (`nse.paper.lots`), once the config is known. */
export function defaultPaperLots(params: ParamValues | undefined): number | undefined {
  const lots = paramGroup(params, 'nse', 'paper')?.lots
  return typeof lots === 'number' ? lots : undefined
}
