import { makeBook, makeFunded, makePosition } from '../test/fixtures'
import { keptIn, portfolioOf } from './portfolio'

const A = makePosition({ symbol: 'AAA', cost: 1000, value: 1500, net: 480, day_gross: 15 })
const B = makePosition({ symbol: 'BBB', cost: 2000, value: 1500, net: -520, day_gross: -30 })
const C = makePosition({ symbol: 'CCC', cost: 1000, value: 1000, net: -10, day_gross: 0 })

describe('the portfolio', () => {
  it('is the shares kept from day to day, the funded with those paid for in full', () => {
    const book = makeBook({
      holdings: [A],
      funded: [makeFunded({ symbol: 'BBB' })],
      positions: [makePosition({ symbol: 'DAY', product: 'INTRADAY' })],
    })
    expect(keptIn(book).map((p) => p.symbol)).toEqual(['AAA', 'BBB'])
  })

  it('gives each share its return, today’s move and its part of the whole', () => {
    const { rows, all } = portfolioOf([A, B, C], 'symbol')
    expect(rows.map((r) => r.held.symbol)).toEqual(['AAA', 'BBB', 'CCC'])
    expect(rows.map((r) => r.pct)).toEqual([48, -26, -1])
    expect(rows.map((r) => r.weight)).toEqual([37.5, 37.5, 25])
    // 15 on what was 1,485 yesterday
    expect(rows[0]?.dayPct).toBeCloseTo(1.0101, 4)
    expect(all).toMatchObject({ cost: 4000, value: 4000, day: -15, net: -50, pct: -1.25 })
    expect(all.dayPct).toBeCloseTo(-0.3736, 4)
  })

  it('sorts a figure largest first, flipped smallest first, the symbol settling a tie', () => {
    const order = (
      ...args: Parameters<typeof portfolioOf> extends [unknown, ...infer R] ? R : never
    ) => portfolioOf([C, B, A], ...args).rows.map((r) => r.held.symbol)
    expect(order('worth')).toEqual(['AAA', 'BBB', 'CCC'])
    expect(order('net')).toEqual(['AAA', 'CCC', 'BBB'])
    expect(order('net', true)).toEqual(['BBB', 'CCC', 'AAA'])
    expect(order('pct')).toEqual(['AAA', 'CCC', 'BBB'])
    expect(order('day')).toEqual(['AAA', 'CCC', 'BBB'])
    expect(order('symbol', true)).toEqual(['CCC', 'BBB', 'AAA'])
  })

  it('keeps a share without a price last, and says no total it cannot add up', () => {
    const none = makePosition({ symbol: 'NOP', value: null, net: null, day_gross: null })
    const { rows, all } = portfolioOf([none, A], 'worth', true)
    expect(rows.map((r) => r.held.symbol)).toEqual(['AAA', 'NOP'])
    expect(rows.map((r) => r.weight)).toEqual([null, null])
    expect(all).toMatchObject({ value: null, net: null, pct: null, dayPct: null })
  })

  it('is empty with nothing held', () => {
    expect(portfolioOf([])).toMatchObject({ rows: [], all: { cost: 0, value: 0, pct: null } })
  })
})
