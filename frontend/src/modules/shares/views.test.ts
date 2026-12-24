import { makeCandle, T0 } from '../../core/test/fixtures'
import { makeDetail, makeOwnShare, makeShare, makeShareLive } from './test/fixtures'
import { change, circuitAt, matching, mergeBars, seriesNote, withToday } from './views'

const MIN = 60_000
const DAY = 86_400_000
/** 14/11/2023 00:00 IST, the day `T0` (15/11 03:43 IST) comes after */
const midnight = (ms: number) => Math.floor((ms + 19_800_000) / DAY) * DAY - 19_800_000

describe('change', () => {
  it('is the day’s move in rupees and percent, from the previous close', () => {
    expect(change(makeShareLive({ ltp: 110, prev_close: 100 }))).toEqual({ points: 10, pct: 10 })
    expect(change(makeShareLive({ ltp: 99, prev_close: 100 }))).toEqual({ points: -1, pct: -1 })
  })

  it.each([
    [{ ltp: null }],
    [{ prev_close: null }],
    [{ prev_close: 0 }], // a first day's trading has no previous close
  ])('is unknown with %j', (over) => {
    expect(change(makeShareLive(over))).toBeNull()
  })
})

describe('circuitAt', () => {
  it.each([
    [1415.8, 'upper'],
    [1158.4, 'lower'],
    [1300, null],
    [null, null],
  ])('says which limit a price of %s is at', (ltp, side) => {
    expect(circuitAt(makeShareLive({ ltp }))).toBe(side)
  })

  it('knows none before the limits have come', () => {
    expect(circuitAt(makeShareLive({ lower_circuit: null, upper_circuit: null }))).toBeNull()
  })
})

describe('seriesNote', () => {
  it.each([
    ['EQ', null],
    ['BE', 'Trade to trade: delivery only'],
    ['BZ', 'Trade to trade: delivery only'],
    ['SM', 'Small company: traded in lots'],
    ['ST', 'Small company, trade to trade: delivery only, in lots'],
  ])('explains %s', (series, note) => {
    expect(seriesNote(series)).toBe(note)
  })
})

describe('matching', () => {
  const list = [makeOwnShare(), makeShare(), makeShare({ symbol: 'TCS', name: 'TATA CONSULTANCY' })]

  it('finds by symbol or company, any case, and shows all with nothing typed', () => {
    expect(matching(list, 'tata').map((s) => s.symbol)).toEqual(['TCS'])
    expect(matching(list, ' cds ').map((s) => s.symbol)).toEqual(['CDSL'])
    expect(matching(list, '  ')).toBe(list)
  })
})

describe('mergeBars', () => {
  const at = (n: number, c: number) => makeCandle({ t: T0 + n * MIN, c })

  it('replaces the minute in progress and adds the next', () => {
    const day = [at(0, 1), at(1, 2)]
    expect(mergeBars(day, [at(1, 5), at(2, 6)])).toEqual([at(0, 1), at(1, 5), at(2, 6)])
  })

  it('puts a late minute in its place and leaves the day alone for none', () => {
    const day = [at(0, 1), at(2, 3)]
    expect(mergeBars(day, [at(1, 2)]).map((c) => c.c)).toEqual([1, 2, 3])
    expect(mergeBars(day, [])).toBe(day)
  })
})

describe('withToday', () => {
  const days = [makeCandle({ t: midnight(T0) - DAY, c: 1287 })]

  it('adds the day in progress from the share as it stands', () => {
    const got = withToday(days, makeDetail())
    expect(got).toHaveLength(2)
    expect(got[1]).toMatchObject({
      t: midnight(T0),
      o: 1290,
      h: 1305,
      l: 1284.5,
      c: 1300,
      v: 4_500_000,
    })
  })

  it('adds nothing on a closed day, whose prices are the last session’s', () => {
    const upToToday = [...days, makeCandle({ t: midnight(T0) })]
    expect(withToday(upToToday, makeDetail())).toBe(upToToday)
  })

  it.each([
    ['no share', null],
    ['no tick yet', makeDetail({ live: makeShareLive({ ts: null }) })],
    ['no trade today', makeDetail({ day_open: null })],
  ])('adds nothing with %s', (_, detail) => {
    expect(withToday(days, detail)).toBe(days)
  })
})
