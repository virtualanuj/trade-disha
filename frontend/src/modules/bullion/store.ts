import { create } from 'zustand'

import type { BullionCandlesOut, BullionChainOut, BullionHello, BullionOut } from './types'
import type { CandleOut, OverlayOut } from '../../core/api/types'
import { keepSame } from '../../core/lib/keep'
import { MAX_DAY_MINUTES, pushCapped } from '../../core/state/store'

/** MCX's tabs, one per contract: each metal and its mini; the bullion markets of
 * `tradedisha.bullion` */
export const METAL_TABS: readonly string[] = ['GOLD', 'GOLDM', 'SILVER', 'SILVERM']

/** the bullion snapshot of an app without bullion (its hello has none) */
const NO_BULLION: BullionOut = { metals: [], ratio: null }

/**
 * The bullion module's live state: the four MCX contracts, their candles and lines,
 * and the metals' MCX options. Fed by bullion's part of `hello` and its frames
 * (`modules/bullion/module.ts`).
 */
export interface BullionStore {
  /** the contracts on their MCX tabs; null until the first hello */
  bullion: BullionOut | null
  bullionCandles: Record<string, CandleOut[]>
  bullionOverlays: Record<string, OverlayOut[]>
  /** each metal's MCX options, GOLD and SILVER; a mini's tab reads its metal's */
  bullionChains: Record<string, BullionChainOut>

  /** bullion's part of a hello: replaces everything (an absent key reads as empty) */
  applyHello: (p: BullionHello) => void
  /** the snapshot; with candles (from hello) the chart series are replaced too */
  applyBullion: (b: BullionOut, candles?: BullionCandlesOut[]) => void
  applyBullionChains: (chains: BullionChainOut[]) => void
  applyBullionCandle: (metal: string, c: CandleOut, o: OverlayOut) => void
}

export const useBullionStore = create<BullionStore>((set, get) => ({
  bullion: null,
  bullionCandles: {},
  bullionOverlays: {},
  bullionChains: {},

  applyHello: (p) => {
    get().applyBullion(p.bullion ?? NO_BULLION, p.bullion_candles ?? [])
    get().applyBullionChains(p.bullion_chains ?? [])
  },
  // a frame resends every contract and strike: one that did not move keeps its object, and a
  // frame that moved nothing wakes nobody (spec §12.4)
  applyBullion: (next, candles) => {
    set((s) => {
      const bullion = keepSame(s.bullion, next)
      if (!candles) return bullion === s.bullion ? s : { bullion }
      return {
        bullion,
        bullionCandles: Object.fromEntries(candles.map((c) => [c.metal, c.candles])),
        bullionOverlays: Object.fromEntries(candles.map((c) => [c.metal, c.overlays])),
      }
    })
  },
  applyBullionChains: (chains) => {
    set((s) => {
      const next = Object.fromEntries(chains.map((c) => [c.metal, c]))
      const bullionChains = keepSame(s.bullionChains, next)
      return bullionChains === s.bullionChains ? s : { bullionChains }
    })
  },
  applyBullionCandle: (metal, c, o) => {
    set((s) => ({
      bullionCandles: {
        ...s.bullionCandles,
        [metal]: pushCapped(s.bullionCandles[metal] ?? [], c, MAX_DAY_MINUTES),
      },
      bullionOverlays: {
        ...s.bullionOverlays,
        [metal]: pushCapped(s.bullionOverlays[metal] ?? [], o, MAX_DAY_MINUTES),
      },
    }))
  },
}))
