import { create } from 'zustand'

import type { BankOut, ExitReason, FillQuality, PaperTradeOut, TradeHello } from './types'

/** What the Trade page's Trades and Analytics tabs are narrowed to; '' is no filter. */
export interface TradeFilters {
  market: string
  /** ISO days of entry */
  from: string
  to: string
  reason: ExitReason | ''
  quality: FillQuality | ''
}

export const NO_FILTERS: TradeFilters = { market: '', from: '', to: '', reason: '', quality: '' }

interface TradeStore {
  /** open trades plus today's, newest first */
  trades: PaperTradeOut[]
  /** the paper bank (spec §8.5); null until the first hello */
  bank: BankOut | null
  /** the trade whose chart drawer is open (E74); null: none */
  chartTradeId: string | null
  /** shared by the two tabs, until the page is reloaded (enhancement 87) */
  filters: TradeFilters

  /** the trades' part of a hello, which replaces all live state */
  applyHello: (p: Partial<TradeHello>) => void
  /** trades opened, closed or moved, over the ones held */
  applyTrades: (t: PaperTradeOut[]) => void
  applyBank: (bank: BankOut) => void
  showTradeChart: (tradeId: string | null) => void
  setFilters: (change: Partial<TradeFilters>) => void
}

/** The trade module's live state: its part of hello, then the `paper_trade` and `bank` frames. */
export const useTradeStore = create<TradeStore>((set) => ({
  trades: [],
  bank: null,
  chartTradeId: null,
  filters: NO_FILTERS,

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
  setFilters: (change) => {
    set((s) => ({ filters: { ...s.filters, ...change } }))
  },
}))
