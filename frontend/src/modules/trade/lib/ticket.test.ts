import { forgetLots, parseLots, rememberLots, rememberedLots } from './ticket'

afterEach(forgetLots)

describe('parseLots', () => {
  it.each([
    ['1', 1],
    [' 7 ', 7],
    ['100', 100],
    ['0', null],
    ['101', null],
    ['2.5', null],
    ['', null],
    ['x', null],
  ])('%j is %j', (text, lots) => {
    expect(parseLots(text)).toBe(lots)
  })
})

describe('the lots remembered for a market (E73)', () => {
  it('keeps the last lots each market opened with, until the page reloads', () => {
    expect(rememberedLots('NIFTY')).toBeUndefined()
    rememberLots('NIFTY', 3)
    rememberLots('GOLDM', 5)
    rememberLots('NIFTY', 4)
    expect(rememberedLots('NIFTY')).toBe(4)
    expect(rememberedLots('GOLDM')).toBe(5)
    expect(rememberedLots('GOLD')).toBeUndefined() // a mini is its own market
    forgetLots()
    expect(rememberedLots('NIFTY')).toBeUndefined()
  })
})
