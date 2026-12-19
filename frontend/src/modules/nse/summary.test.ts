import { chainSummary, tilesSummary } from './summary'
import { makeChain, makeStats } from './test/fixtures'
import type { IndexPrices } from './types'

describe('NSE panel summaries', () => {
  it('index: spot and change on the day', () => {
    const prices: IndexPrices = {
      index: 'NIFTY',
      spot_ltp: 24812.4,
      spot_ts: 1,
      fut_ltp: null,
      fut_ts: null,
    }
    const stats = makeStats({ change_pct: 0.42 })
    expect(tilesSummary(prices, stats)).toBe('24,812.40 · +0.42%')
    expect(tilesSummary(prices, undefined)).toBe('24,812.40')
    expect(tilesSummary(undefined, undefined)).toBe('—')
  })

  it('option chain: PCR and max pain', () => {
    expect(chainSummary(makeChain({ pcr: 1.024, max_pain: 24800 }))).toBe(
      'PCR 1.02 · max pain 24800',
    )
    expect(chainSummary(makeChain({ pcr: null, max_pain: null }))).toBe('PCR — · max pain —')
    expect(chainSummary(undefined)).toBe('—')
  })
})
