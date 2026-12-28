import { makeCandle } from '../../core/test/fixtures'
import { useNseStore } from './store'
import { makeChain, makeFlow, makeLeg } from './test/fixtures'

describe('NSE’s store', () => {
  it('keeps the latest order-flow reading per index (NSE’s store)', () => {
    const flow = makeFlow({ score: 0.2 })
    useNseStore.getState().applyFlow(flow)
    useNseStore.getState().applyFlow({ ...flow, index: 'FINNIFTY' })
    useNseStore.getState().applyFlow({ ...flow, score: 0.5 })

    const s = useNseStore.getState()
    expect(s.flow.NIFTY?.score).toBe(0.5)
    expect(s.flow.FINNIFTY?.score).toBe(0.2)
  })
})

describe('futures candles for net volume', () => {
  it('keeps the futures candles from frames, apart from the spot ones', () => {
    useNseStore.setState({ candles: {}, futCandles: {} })
    const { applyCandle } = useNseStore.getState()
    const k = (t: number) => makeCandle({ t, v: 5, bv: 3, sv: 2 })
    applyCandle('NIFTY', 'spot', k(1))
    applyCandle('NIFTY', 'fut', k(1))
    applyCandle('NIFTY', 'fut', k(2))
    const s = useNseStore.getState()
    expect(s.candles.NIFTY?.map((x) => x.t)).toEqual([1])
    expect(s.futCandles.NIFTY?.map((x) => x.t)).toEqual([1, 2])
  })
})

describe('a frame that resends what did not move', () => {
  beforeEach(() => {
    useNseStore.setState({ chains: {}, prices: {}, flow: {}, stats: {} })
  })

  it('keeps the rows of a chain that did not move, and takes the one that did', () => {
    const rows = (ltp: number) => [
      { strike: 24_950, ce: makeLeg(), pe: makeLeg() },
      { strike: 25_000, ce: makeLeg({ ltp }), pe: makeLeg() },
    ]
    useNseStore.getState().applyChain(makeChain({ rows: rows(100) }))
    const before = useNseStore.getState().chains.NIFTY
    useNseStore.getState().applyChain(makeChain({ rows: rows(105) }))
    const after = useNseStore.getState().chains.NIFTY
    expect(after?.rows[1]?.ce.ltp).toBe(105)
    expect(after?.rows[0]).toBe(before?.rows[0])
    expect(after?.rows[1]?.pe).toBe(before?.rows[1]?.pe)
    expect(after?.rows[1]).not.toBe(before?.rows[1])
  })

  it('wakes nobody when nothing in it moved', () => {
    useNseStore.getState().applyChain(makeChain())
    useNseStore.getState().applyFlow(makeFlow())
    const woken = vi.fn()
    const stop = useNseStore.subscribe(woken)
    useNseStore.getState().applyChain(makeChain())
    useNseStore.getState().applyFlow(makeFlow())
    expect(woken).not.toHaveBeenCalled()
    useNseStore.getState().applyFlow(makeFlow({ score: 0.9 }))
    expect(woken).toHaveBeenCalledOnce()
    stop()
  })
})
