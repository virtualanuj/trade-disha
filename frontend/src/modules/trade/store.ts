import { create } from 'zustand'

import type { BankOut, PaperTradeOut, TradeHello } from './types'

interface TradeStore {
  /** open trades plus today's, newest first */
  trades: PaperTradeOut[]
  /** the paper bank (spec §8.5); null until the first hello */
  bank: BankOut | null
  /** the trade whose chart drawer is open (E74); null: none */
  chartTradeId: string | null

  /** the trades' part of a hello, which replaces all live state */
  applyHello: (p: Partial<TradeHello>) => void
  /** trades opened, closed or moved, over the ones held */
  applyTrades: (t: PaperTradeOut[]) => void
  applyBank: (bank: BankOut) => void
  showTradeChart: (tradeId: string | null) => void
}

/** The trade module's live state: its part of hello, then the `paper_trade` and `bank` frames. */
export const useTradeStore = create<TradeStore>((set) => ({
  trades: [],
  bank: null,
  chartTradeId: null,

  applyHello: (p) => {
    set({ trades: p.paper_trades ?? [], bank: p.bank ?? null })
  },
  applyTrades: (incoming) => {
    set((s) => {
      const byId = new Map(s.trades.map((t) => [t.id, t]))
      for (const t of incoming) byId.set(t.id, t)
      return { trades: [...byId.values()].sort((a, b) => b.entry_ts - a.entry_ts) }
    })
  },
  applyBank: (bank) => {
    set({ bank })
  },
  showTradeChart: (chartTradeId) => {
    set({ chartTradeId })
  },
}))
