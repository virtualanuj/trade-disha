import { makeCandle, makeOverlay, T0 } from '../../core/test/fixtures'
import { openSymbol, useSharesStore } from './store'
import { makeDetail, makeOwnShare, makeShare, makeShareLive, makeShares } from './test/fixtures'

const INITIAL = useSharesStore.getState()
const store = () => useSharesStore.getState()
const MIN = 60_000

describe('the shares store', () => {
  beforeEach(() => {
    localStorage.clear()
    useSharesStore.setState(INITIAL, true)
    store().applyList(makeShares([makeOwnShare(), makeShare()]))
  })

  it('moves the prices that came and keeps the other rows as they were', () => {
    const before = store().live
    store().applyPrices([makeShareLive({ ltp: 1301, ts: T0 + 1 })])
    expect(store().live.RELIANCE?.ltp).toBe(1301)
    expect(store().live.CDSL).toBe(before.CDSL)
    expect(store().lastTs).toBe(T0 + 1)
  })

  it('drops the prices of a share taken off the list', () => {
    store().applyList(makeShares([makeShare()]))
    expect(Object.keys(store().live)).toEqual(['RELIANCE'])
  })

  it('opens the first share until one is chosen, and remembers the choice', () => {
    expect(openSymbol(store())).toBe('CDSL')
    store().open('RELIANCE')
    expect(openSymbol(store())).toBe('RELIANCE')
    expect(localStorage.getItem('tradedisha.openShare')).toBe('"RELIANCE"')
  })

  it('goes back to the first when the chosen share leaves the list', () => {
    store().open('CDSL')
    store().applyList(makeShares([makeShare()]))
    expect(openSymbol(store())).toBe('RELIANCE')
  })

  it('has none open with an empty list', () => {
    store().applyList({ ...makeShares([]), reason: 'shares have not started yet' })
    expect(openSymbol(store())).toBeNull()
  })

  it('takes the open share’s day, then its minutes as they come', () => {
    store().beginShare('RELIANCE')
    store().applyDay({ symbol: 'RELIANCE', candles: [makeCandle({ c: 1 })], lines: [] })
    store().applyDetail(makeDetail({ bars: [makeCandle({ t: T0 + MIN, c: 2 })] }))
    expect(store().minutes.map((c) => c.c)).toEqual([1, 2])
    const held = store().minutes
    store().applyDetail(makeDetail({ bars: [] }))
    expect(store().minutes).toBe(held) // the chart is not drawn again for a price
  })

  it('takes the chart’s lines with the day, then each closed minute’s as it comes', () => {
    const first = makeOverlay({ t: T0, vwap: 1 })
    const second = makeOverlay({ t: T0 + MIN, vwap: 2 })
    store().beginShare('RELIANCE')
    store().applyDay({ symbol: 'RELIANCE', candles: [makeCandle()], lines: [first] })
    store().applyDetail(makeDetail({ lines: [first, second] }))
    expect(store().lines.map((x) => x.vwap)).toEqual([1, 2])
    const held = store().lines
    store().applyDetail(makeDetail({ lines: [second] })) // the last closed minute's, again
    expect(store().lines).toBe(held) // the chart is not given its lines anew for a price
    store().beginShare('CDSL')
    expect(store().lines).toEqual([])
  })

  it('shows its list row at the open share’s own, newer price', () => {
    store().beginShare('RELIANCE')
    store().applyDetail(makeDetail({ live: makeShareLive({ ltp: 1310, ts: T0 + 5 }) }))
    expect(store().live.RELIANCE?.ltp).toBe(1310)
  })

  it('forgets the last share when another is begun, and ignores its late frames', () => {
    store().beginShare('RELIANCE')
    store().applyDay({ symbol: 'RELIANCE', candles: [makeCandle()], lines: [] })
    store().applyDetail(makeDetail())
    store().beginShare('CDSL')
    expect(store()).toMatchObject({ detail: null, minutes: [], unavailable: null })
    store().applyDetail(makeDetail())
    store().applyDay({ symbol: 'RELIANCE', candles: [makeCandle()], lines: [] })
    expect(store()).toMatchObject({ detail: null, minutes: [] })
  })
})
