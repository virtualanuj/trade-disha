import { useNseStore } from './store'
import type { FlowOut } from './types'

describe('NSE’s store', () => {
  it('keeps the latest order-flow reading per index (NSE’s store)', () => {
    const flow = { index: 'NIFTY', score: 0.2 } as FlowOut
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
    const k = (t: number) => ({ t, o: 1, h: 1, l: 1, c: 1, v: 5, synthetic: false, bv: 3, sv: 2 })
    applyCandle('NIFTY', 'spot', k(1))
    applyCandle('NIFTY', 'fut', k(1))
    applyCandle('NIFTY', 'fut', k(2))
    const s = useNseStore.getState()
    expect(s.candles.NIFTY?.map((x) => x.t)).toEqual([1])
    expect(s.futCandles.NIFTY?.map((x) => x.t)).toEqual([1, 2])
  })
})
