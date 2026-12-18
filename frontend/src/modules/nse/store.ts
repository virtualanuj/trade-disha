import { create } from 'zustand'

import type { CandleOut } from '../../core/api/types'
import type {
  ChainOut,
  FlowOut,
  IndexPrices,
  IndexStatsOut,
  NseHello,
  ResolvedIndexOut,
} from './types'
import { pushCapped } from '../../core/state/store'

/**
 * The NSE module's live state (E77.9): the indices, their prices, chains, candles, order
 * flow and day statistics. Fed by NSE's part of `hello` and its frames (`lib/modules/nse.ts`).
 * Core's store keeps what every market shares (bias, signals, trades, charts).
 */
export interface NseStore {
  instruments: ResolvedIndexOut[]
  prices: Record<string, IndexPrices>
  chains: Record<string, ChainOut>
  candles: Record<string, CandleOut[]>
  /** the near-month future's candles per index: their buy/sell split is the net volume */
  futCandles: Record<string, CandleOut[]>
  /** latest order-flow reading per index */
  flow: Record<string, FlowOut>
  /** day statistics per index, for the details view */
  stats: Record<string, IndexStatsOut>

  /** NSE's part of a hello: replaces everything (an absent key reads as empty) */
  applyHello: (p: NseHello) => void
  applyTick: (p: IndexPrices) => void
  applyChain: (c: ChainOut) => void
  applyCandle: (index: string, role: 'spot' | 'fut', c: CandleOut) => void
  applyFlow: (f: FlowOut) => void
  applyStats: (s: IndexStatsOut) => void
}

export const useNseStore = create<NseStore>((set) => ({
  instruments: [],
  prices: {},
  chains: {},
  candles: {},
  futCandles: {},
  flow: {},
  stats: {},

  applyHello: (p) => {
    const candles = p.candles ?? []
    set({
      instruments: p.instruments ?? [],
      prices: Object.fromEntries((p.prices ?? []).map((x) => [x.index, x])),
      chains: Object.fromEntries((p.chains ?? []).map((x) => [x.index, x])),
      candles: Object.fromEntries(candles.map((c) => [c.index, c.candles])),
      futCandles: Object.fromEntries(candles.map((c) => [c.index, c.fut_candles])),
      flow: Object.fromEntries((p.flow ?? []).map((x) => [x.index, x])),
      stats: Object.fromEntries((p.stats ?? []).map((x) => [x.index, x])),
    })
  },
  applyTick: (p) => {
    set((s) => ({ prices: { ...s.prices, [p.index]: p } }))
  },
  applyChain: (c) => {
    set((s) => ({ chains: { ...s.chains, [c.index]: c } }))
  },
  applyCandle: (index, role, c) => {
    if (role === 'fut') {
      set((s) => ({
        futCandles: { ...s.futCandles, [index]: pushCapped(s.futCandles[index] ?? [], c) },
      }))
      return
    }
    set((s) => ({ candles: { ...s.candles, [index]: pushCapped(s.candles[index] ?? [], c) } }))
  },
  applyFlow: (f) => {
    set((s) => ({ flow: { ...s.flow, [f.index]: f } }))
  },
  applyStats: (x) => {
    set((s) => ({ stats: { ...s.stats, [x.index]: x } }))
  },
}))
