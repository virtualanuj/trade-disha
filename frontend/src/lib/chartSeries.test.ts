import { extendsSeries, withForming } from './chartSeries'

const bars = (...ts: number[]) => ts.map((t) => ({ t }))

describe('extendsSeries: whether a chart may update its last bar instead of redrawing', () => {
  it('takes the last bar replaced or one bar added, capped or not', () => {
    expect(extendsSeries(bars(1, 2, 3), 3)).toBe(true) // the last bar again
    expect(extendsSeries(bars(1, 2, 3, 4), 3)).toBe(true) // one added
    expect(extendsSeries(bars(2, 3, 4), 3)).toBe(true) // one added at the cap: one off the front
  })

  it('redraws a series replaced by one of the same length that has moved on', () => {
    // a reconnect's hello: still 3 bars (the cap), but 4 and 5 were missed meanwhile
    expect(extendsSeries(bars(4, 5, 6), 3)).toBe(false)
  })

  it('redraws a first load, an emptied series and an older one', () => {
    expect(extendsSeries(bars(1, 2), null)).toBe(false)
    expect(extendsSeries([], 3)).toBe(false)
    expect(extendsSeries(bars(1, 2), 3)).toBe(false)
  })
})

describe('withForming: the bar still open after the closed ones (E59)', () => {
  const closed = [
    { t: 0, c: 1 },
    { t: 60, c: 2 },
  ]

  it('adds a bar newer than the last closed one', () => {
    expect(withForming(closed, { t: 120, c: 3 })).toEqual([...closed, { t: 120, c: 3 }])
  })

  it('drops one its close has already replaced, or an older one', () => {
    expect(withForming(closed, { t: 60, c: 9 })).toBe(closed)
    expect(withForming(closed, { t: 0, c: 9 })).toBe(closed)
  })

  it('takes it alone before any bar has closed, and leaves the bars as they are without one', () => {
    expect(withForming([], { t: 0, c: 1 })).toEqual([{ t: 0, c: 1 }])
    expect(withForming(closed, undefined)).toBe(closed)
  })
})
