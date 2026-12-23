import { visibleRates, type Rate } from './rates'

const rate = (name: string, exchange?: string): Rate => ({
  name,
  family: 'index',
  ltp: null,
  changePct: null,
  tab: null,
  ...(exchange === undefined ? {} : { exchange }),
})

describe('visibleRates', () => {
  const rates = [rate('NIFTY', 'NSE'), rate('GOLD', 'MCX'), rate('XAUUSD')]

  it('drops a hidden exchange’s rates and keeps those of no exchange (the spot prices)', () => {
    expect(visibleRates(rates, ['NSE']).map((r) => r.name)).toEqual(['GOLD', 'XAUUSD'])
    expect(visibleRates(rates, ['MCX']).map((r) => r.name)).toEqual(['NIFTY', 'XAUUSD'])
    expect(visibleRates(rates, [])).toBe(rates)
  })
})
