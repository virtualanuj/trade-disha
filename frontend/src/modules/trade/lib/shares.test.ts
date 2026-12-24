import {
  makeBook,
  makeFunded,
  makeLot,
  makePosition,
  makeShareEvent,
  soldLot,
} from '../test/fixtures'
import {
  eventFigures,
  eventResult,
  eventText,
  heldIn,
  liveNet,
  longTerm,
  parseQty,
  soldAs,
  soldFigures,
  startQty,
  totals,
} from './shares'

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

  it('starts at the default, in whole lots, or at all there is to close', () => {
    expect(startQty({ defaultQty: 1, lot: 1, closes: 0 })).toBe(1)
    expect(startQty({ defaultQty: 30, lot: 25, closes: 0 })).toBe(50)
    expect(startQty({ defaultQty: 1, lot: 1, closes: 40 })).toBe(40)
  })
})

describe('the shares held, added up', () => {
  it('takes those bought with borrowed money in', () => {
    const book = makeBook({ holdings: [makePosition()], funded: [makeFunded()] })
    expect(heldIn(book).map((p) => p.product)).toEqual(['DELIVERY', 'MTF'])
  })

  it.each([
    [{}, 'Delivery'],
    [{ product: 'MTF' as const }, 'MTF'],
    [{ product: 'MTF' as const, intraday: true }, 'Intraday'],
    [{ product: 'INTRADAY' as const, intraday: true, short: true }, 'Short sale'],
  ])('says what a sale of %j was charged as', (over, name) => {
    expect(soldAs(soldLot(over))).toBe(name)
  })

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

describe('a company event in words', () => {
  const split = makeShareEvent({
    kind: 'SPLIT',
    label: 'Split',
    gives: 5,
    added: 40,
    gross: 0,
    net: 0,
    pays_on: null,
  })

  it('says what the company does', () => {
    expect(eventText(makeShareEvent())).toBe('Final dividend of ₹27.00 a share')
    expect(eventText(makeShareEvent({ label: 'Dividend' }))).toBe('Dividend of ₹27.00 a share')
    expect(eventText(split)).toBe('Split: 5 shares for every 1')
    expect(eventText(makeShareEvent({ kind: 'BONUS', label: 'Bonus', gives: 3, per: 2 }))).toBe(
      'Bonus: 3 shares for every 2',
    )
    expect(eventText(makeShareEvent({ kind: 'OTHER', label: 'Rights' }))).toBe('Rights')
    expect(eventText(makeShareEvent({ kind: 'SUSPECT', label: 'price' }))).toBe('Split or bonus?')
    expect(eventText(makeShareEvent({ kind: 'HAND', label: '1' }))).toBe('Corrected by hand')
  })

  it('says what it did to what was held', () => {
    expect(eventResult(makeShareEvent())).toBe('₹270 on 14/12/2026')
    expect(eventResult(makeShareEvent({ gross: 12_000, tax: 1_200 }))).toBe(
      '₹10,800 on 14/12/2026, after ₹1,200 tax',
    )
    expect(eventResult(split)).toBe('10 became 50')
    expect(eventResult({ ...split, gross: 260, pays_on: '2026-12-14' })).toBe(
      '10 became 50, and ₹260 on 14/12/2026 for a part of one',
    )
    const hand = makeShareEvent({ kind: 'HAND', note: '25 at 1,300.00', pays_on: null })
    expect(eventResult(hand)).toBe('25 at 1,300.00')
    expect(eventResult(makeShareEvent({ state: 'coming' }))).toBe('')
    expect(eventResult(makeShareEvent({ state: 'by_hand', note: 'as announced' }))).toBe(
      'as announced',
    )
  })

  it('adds up what the events made', () => {
    const taxed = makeShareEvent({ id: 2, gross: 12_000, tax: 1_200, net: 10_800 })
    expect(eventFigures([makeShareEvent(), taxed, split])).toEqual({ net: 11_070, tax: 1_200 })
    expect(eventFigures([split])).toBeNull()
  })
})
