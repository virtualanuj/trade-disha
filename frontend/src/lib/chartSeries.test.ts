import { extendsSeries } from './chartSeries'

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
