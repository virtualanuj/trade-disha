import { useCallback, useState } from 'react'

import type { PaperTradeOut, TicketTarget } from '../api/types'
import { useMarketStore } from '../state/store'

/** The ticket for a trade opened by hand (E23), and the trade it opens put in the store. */
export function useTicket() {
  const [ticket, setTicket] = useState<TicketTarget | null>(null)
  const applyTrades = useMarketStore((s) => s.applyTrades)
  const close = useCallback(() => {
    setTicket(null)
  }, [])
  const opened = useCallback(
    (t: PaperTradeOut) => {
      applyTrades([t])
    },
    [applyTrades],
  )
  return { ticket, setTicket, close, opened }
}
