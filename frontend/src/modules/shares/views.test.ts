import { makeCandle, makeOverlay, T0 } from '../../core/test/fixtures'
import {
  makeDetail,
  makeOwnShare,
  makeShare,
  makeShareEvent,
  makeShareLive,
  makeYear,
} from './test/fixtures'
import type { ShareLiveOut, ShareOut } from './types'
import {
  asSort,
  change,
  circuitAt,
  dayBeforeLevels,
  eventsShown,
  eventText,
  matching,
  mergeBars,
  mergeLines,
  rankOf,
  rankText,
  seriesNote,
  sessionGone,
  sortShares,
  withToday,
  type ShareSort,
} from './views'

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

describe('ranking the list (spec §32.6)', () => {
  const SESSION = { start: 1_000, end: 2_000 }
  const share = (symbol: string, live: Partial<ShareLiveOut>, year = makeYear()): ShareOut =>
    makeShare({ symbol, year, live: makeShareLive({ symbol, ...live }) })
  const symbols = (list: ShareOut[]) => list.map((s) => s.symbol)
  const lives = (list: ShareOut[]) => Object.fromEntries(list.map((s) => [s.symbol, s.live]))

  it('knows how much of the session has gone, and nothing before it begins', () => {
    expect(sessionGone(1_000, SESSION)).toBeNull()
    expect(sessionGone(1_250, SESSION)).toBe(0.25)
    expect(sessionGone(9_000, SESSION)).toBe(1)
    expect(sessionGone(1_500, null)).toBeNull()
  })

  it.each<[ShareSort, Partial<ShareLiveOut>, number | null, number | null]>([
    ['change', { ltp: 110, prev_close: 100 }, null, 10],
    ['gap', { day_open: 102, prev_close: 100 }, 0.5, 2],
    ['gap', { day_open: 102, prev_close: 100 }, null, null], // the open is not a trade yet
    // 4.5 of a usual 9 million by half the session: as much as usual
    ['volume', { volume: 4_500_000 }, 0.5, 1],
    ['volume', { volume: 4_500_000 }, null, null],
    ['high', { ltp: 1278, day_high: 1300 }, null, -10], // 10 % under 1,420
    ['high', { ltp: 1500, day_high: 1500 }, null, 0], // a new high today
    ['low', { ltp: 1221, day_low: 1200 }, null, 10], // 10 % over 1,110
    ['low', { ltp: 1000, day_low: 1000 }, null, 0],
  ])('ranks by %s', (by, live, gone, want) => {
    const got = rankOf(by, share('X', live), makeShareLive(live), gone)
    if (want === null) expect(got).toBeNull()
    else expect(got).toBeCloseTo(want, 6)
  })

  it('has no figure for a share whose year is not read', () => {
    const bare = makeShare({ year: null })
    expect(rankOf('volume', bare, bare.live, 0.5)).toBeNull()
    expect(rankOf('high', bare, bare.live, 0.5)).toBeNull()
  })

  it('puts the biggest first, the nearest to a low first, and the unknown last', () => {
    const list = [
      share('A', { ltp: 101, prev_close: 100 }),
      share('B', { ltp: null }),
      share('C', { ltp: 105, prev_close: 100 }),
      share('D', { ltp: 95, prev_close: 100 }),
    ]
    expect(symbols(sortShares(list, lives(list), 'change', null))).toEqual(['C', 'A', 'D', 'B'])
    expect(symbols(sortShares(list, lives(list), 'change', null, true))).toEqual([
      'D',
      'A',
      'C',
      'B',
    ])
    expect(sortShares(list, lives(list), 'list', null)).toBe(list)
    const lows = [
      share('FAR', { ltp: 1400, day_low: 1390 }),
      share('NEAR', { ltp: 1120, day_low: 1115 }),
    ]
    expect(symbols(sortShares(lows, lives(lows), 'low', null))).toEqual(['NEAR', 'FAR'])
  })

  it('ranks on the prices as they stand, not the list’s own', () => {
    const list = [
      share('A', { ltp: 101, prev_close: 100 }),
      share('B', { ltp: 100, prev_close: 100 }),
    ]
    const now = { ...lives(list), B: makeShareLive({ symbol: 'B', ltp: 109, prev_close: 100 }) }
    expect(symbols(sortShares(list, now, 'change', null))).toEqual(['B', 'A'])
  })

  it('writes the volume as a multiple and the rest in per cent', () => {
    expect(rankText('volume', 2.34)).toBe('2.3×')
    expect(rankText('gap', -1.26)).toBe('−1.3%')
    expect(rankText('high', null)).toBe('—')
    expect(asSort('nonsense')).toBe('list')
  })
})

describe('the chart’s lines (spec §32.7)', () => {
  it('adds the points that came, replaces one it has, and stays itself for the same again', () => {
    const a = makeOverlay({ t: 1, vwap: 10 })
    const b = makeOverlay({ t: 2, vwap: 11 })
    const lines = [a, b]
    expect(mergeLines(lines, [b])).toBe(lines)
    expect(mergeLines(lines, [makeOverlay({ t: 3, vwap: 12 })]).map((x) => x.vwap)).toEqual([
      10, 11, 12,
    ])
    expect(mergeLines(lines, [makeOverlay({ t: 2, vwap: 99 })]).map((x) => x.vwap)).toEqual([
      10, 99,
    ])
    expect(mergeLines(lines, [makeOverlay({ t: 1, vwap: 5 })]).map((x) => x.vwap)).toEqual([5, 11])
  })

  it('marks the day before’s high, close and low, and nothing without a year', () => {
    expect(dayBeforeLevels(makeYear())).toEqual([
      { price: 1295, title: 'Prev high' },
      { price: 1287.13, title: 'Prev close' },
      { price: 1270, title: 'Prev low' },
    ])
    expect(dayBeforeLevels(null)).toEqual([])
  })
})

describe("the open share's company events", () => {
  const day = (ex_day: string) => makeShareEvent({ ex_day })

  it("shows those to come, the nearest first, then the year's past ones, the latest first", () => {
    const all = ['2027-02-01', '2026-12-30', '2026-06-01', '2025-12-30', '2025-12-29', '2027-01-05']
    const { coming, past } = eventsShown(all.map(day), '2026-12-30')
    expect(coming.map((e) => e.ex_day)).toEqual(['2026-12-30', '2027-01-05', '2027-02-01'])
    expect(past.map((e) => e.ex_day)).toEqual(['2026-06-01', '2025-12-30'])
  })

  it('says each in a few words', () => {
    expect(eventText(makeShareEvent())).toBe('Dividend ₹19.50 · Interim')
    expect(eventText(makeShareEvent({ kind: 'BONUS', gives: 4, per: 1 }))).toBe('Bonus 3:1')
    expect(eventText(makeShareEvent({ kind: 'SPLIT', gives: 5, per: 1 }))).toBe('Split 1 into 5')
    expect(eventText(makeShareEvent({ kind: 'OTHER', label: 'Rights' }))).toBe('Rights')
  })
})
