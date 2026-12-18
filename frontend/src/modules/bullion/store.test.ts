import type { CandleOut, OverlayOut } from '../../core/api/types'
import { useBullionStore } from './store'
import type { BullionChainOut } from './types'

describe('bullion’s store', () => {
  it('adds closed candles, replacing one for the same minute', () => {
    const s = useBullionStore.getState()
    const c = (t: number, close: number) => ({ t, c: close }) as CandleOut
    const o = (t: number) => ({ t, vwap: 1 }) as OverlayOut
    s.applyBullionCandle('GOLD', c(1, 10), o(1))
    s.applyBullionCandle('GOLD', c(1, 11), o(1))
    s.applyBullionCandle('GOLD', c(2, 12), o(2))
    expect(useBullionStore.getState().bullionCandles.GOLD?.map((x) => x.c)).toEqual([11, 12])
  })
})

describe('MCX options in the store (E53)', () => {
  it('keeps each metal’s chain from the hello and from a frame', () => {
    const silver = { metal: 'SILVER', rows: [] } as unknown as BullionChainOut
    const s = useBullionStore.getState()
    s.applyBullionChains([silver])
    expect(useBullionStore.getState().bullionChains).toEqual({ SILVER: silver })
    s.applyBullionChains([])
    expect(useBullionStore.getState().bullionChains).toEqual({})
  })
})
