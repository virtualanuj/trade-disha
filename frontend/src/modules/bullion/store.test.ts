import { useBullionStore } from './store'
import { makeCandle, makeOverlay } from '../../core/test/fixtures'
import { makeBullionChain, makeMetal } from './test/fixtures'

describe('bullion’s store', () => {
  it('adds closed candles, replacing one for the same minute', () => {
    const s = useBullionStore.getState()
    const c = (t: number, close: number) => makeCandle({ t, c: close })
    const o = (t: number) => makeOverlay({ t, vwap: 1 })
    s.applyBullionCandle('GOLD', c(1, 10), o(1))
    s.applyBullionCandle('GOLD', c(1, 11), o(1))
    s.applyBullionCandle('GOLD', c(2, 12), o(2))
    expect(useBullionStore.getState().bullionCandles.GOLD?.map((x) => x.c)).toEqual([11, 12])
  })
})

describe('MCX options in the store', () => {
  it('keeps each metal’s chain from the hello and from a frame', () => {
    const silver = makeBullionChain({ metal: 'SILVER' })
    const s = useBullionStore.getState()
    s.applyBullionChains([silver])
    expect(useBullionStore.getState().bullionChains).toEqual({ SILVER: silver })
    s.applyBullionChains([])
    expect(useBullionStore.getState().bullionChains).toEqual({})
  })
})

describe('a snapshot that resends what did not move', () => {
  beforeEach(() => {
    useBullionStore.setState({ bullion: null, bullionChains: {} })
  })

  it('keeps the contract that did not move, and takes the one that did', () => {
    const snap = (gold: number) => ({
      metals: [makeMetal({ metal: 'GOLD', ltp: gold }), makeMetal({ metal: 'SILVER' })],
      ratio: 80,
    })
    useBullionStore.getState().applyBullion(snap(100))
    const before = useBullionStore.getState().bullion
    useBullionStore.getState().applyBullion(snap(101))
    const after = useBullionStore.getState().bullion
    expect(after?.metals[0]?.ltp).toBe(101)
    expect(after?.metals[1]).toBe(before?.metals[1])
  })

  it('wakes nobody when nothing in it moved', () => {
    const snap = () => ({ metals: [makeMetal()], ratio: null })
    useBullionStore.getState().applyBullion(snap())
    useBullionStore.getState().applyBullionChains([makeBullionChain()])
    const woken = vi.fn()
    const stop = useBullionStore.subscribe(woken)
    useBullionStore.getState().applyBullion(snap())
    useBullionStore.getState().applyBullionChains([makeBullionChain()])
    expect(woken).not.toHaveBeenCalled()
    stop()
  })
})
