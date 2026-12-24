import { makeLot, makePosition, soldLot } from '../test/fixtures'
import { liveNet, longTerm, parseQty, soldFigures, startQty, totals } from './shares'

describe('a quantity of shares', () => {
  it.each([
    ['10', 10],
    [' 7 ', 7],
    ['0', null],
    ['-5', null],
    ['1.5', null],
    ['', null],
    ['10000001', null],
  ])('reads %j as %j', (text, qty) => {
    expect(parseQty(text)).toBe(qty)
  })

  it('starts a purchase at the default, in whole lots, and a sale at all that can be sold', () => {
    expect(startQty('BUY', { defaultQty: 1, lot: 1, sellable: 0 })).toBe(1)
    expect(startQty('BUY', { defaultQty: 30, lot: 25, sellable: 0 })).toBe(50)
    expect(startQty('SELL', { defaultQty: 1, lot: 1, sellable: 40 })).toBe(40)
    expect(startQty('SELL', { defaultQty: 1, lot: 1, sellable: 0 })).toBe(1)
  })
})

describe('the shares held, added up', () => {
  const tcs = makePosition({ symbol: 'TCS', cost: 30_000, value: 29_000, net: -1100, day_gross: 0 })

  it('adds the money in, the worth, the day and the net', () => {
    expect(totals([makePosition(), tcs])).toEqual({
      cost: 42_900,
      value: 41_999,
      day: 128.7,
      net: -1096,
    })
  })

  it('has no figure while a share has no price, so a part is never read as the whole', () => {
    const waiting = makePosition({ symbol: 'TCS', value: null, net: null, day_gross: null })
    expect(totals([makePosition(), waiting])).toEqual({
      cost: 25_800,
      value: null,
      day: null,
      net: null,
    })
    expect(liveNet([makePosition(), waiting])).toBeNull()
    expect(liveNet([])).toBeNull()
  })
})

describe('the shares sold, added up', () => {
  it('counts each purchase sold as one', () => {
    const lost = soldLot({ id: 'l2', gross: -50, net: -120, charges: 70, intraday: true })
    expect(soldFigures([soldLot(), lost])).toEqual({
      count: 2,
      won: 1,
      lost: 1,
      gross: 50,
      net: -115,
      charges: 165,
    })
  })
})

it('calls a gain long term once the share is held for more than a year', () => {
  expect(longTerm(makeLot({ day: '2025-12-24' }).day, '2026-12-24')).toBe(false)
  expect(longTerm('2025-12-23', '2026-12-24')).toBe(true)
  expect(longTerm('2024-02-29', '2025-02-28')).toBe(false)
  expect(longTerm('2024-02-29', '2025-03-02')).toBe(true)
})
