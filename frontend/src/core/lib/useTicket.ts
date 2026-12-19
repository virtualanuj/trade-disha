import { useCallback, useState } from 'react'

import type { TicketTarget } from '../api/types'
import { useTrading } from './modules'

/**
 * A market's ticket for a trade by hand (E23): which contract it is for, and the app's
 * trading module, which shows it. `openTicket` is undefined in an app without trades, so
 * a market draws no trade buttons; its identity is stable, for memoised rows.
 */
export function useTicket() {
  const trading = useTrading()
  const [ticket, setTicket] = useState<TicketTarget | null>(null)
  const close = useCallback(() => {
    setTicket(null)
  }, [])
  return { trading, ticket, openTicket: trading ? setTicket : undefined, close }
}
