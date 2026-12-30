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
import { keptIn } from '../../core/lib/keep'
import { pushCapped } from '../../core/state/store'

/**
 * The NSE module's live state: the indices, their prices, chains, candles, order
 * flow and day statistics. Fed by NSE's part of `hello` and its frames (`modules/nse/module.ts`).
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

/** the store with `slice` as `map`; the store itself, so nobody is woken, when it is the same.
 * A frame resends what did not move: a row keeps its object until it does (spec §12.4) */
function kept<K extends 'prices' | 'chains' | 'flow' | 'stats'>(
  s: NseStore,
  slice: K,
  map: NseStore[K],
): NseStore | Pick<NseStore, K> {
  return map === s[slice] ? s : ({ [slice]: map } as Pick<NseStore, K>)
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
    set((s) => kept(s, 'prices', keptIn(s.prices, p.index, p)))
  },
  applyChain: (c) => {
    set((s) => kept(s, 'chains', keptIn(s.chains, c.index, c)))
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
    set((s) => kept(s, 'flow', keptIn(s.flow, f.index, f)))
  },
  applyStats: (x) => {
    set((s) => kept(s, 'stats', keptIn(s.stats, x.index, x)))
  },
}))
