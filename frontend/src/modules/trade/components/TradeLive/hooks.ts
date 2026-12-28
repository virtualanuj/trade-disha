import { useMemo } from 'react'

import { heldIn } from '../../lib/shares'
import { useTradeStore } from '../../store'
import type { PaperTradeOut, PositionOut } from '../../types'

/* What the trade module's live pieces read of its store, on the dashboard and on the Trade page. */

/** the open trades, a new list only when the trades slice changes, so memos on it hold */
export function useOpenTrades(): PaperTradeOut[] {
  const trades = useTradeStore((s) => s.trades)
  return useMemo(() => trades.filter((t) => t.status === 'open'), [trades])
}

const NONE: PositionOut[] = []

/** every share held, for delivery and intraday; a new list only when the book changes */
export function useSharesHeld(): PositionOut[] {
  const book = useTradeStore((s) => s.shareBook)
  return useMemo(() => (book ? heldIn(book) : NONE), [book])
}

/** changes when shares are sold, so what counts them refetches */
export function useSoldRevision(): string {
  return useTradeStore((s) => {
    const sold = s.shareBook?.closed ?? []
    return `${String(sold.length)}:${sold[0]?.id ?? ''}`
  })
}
