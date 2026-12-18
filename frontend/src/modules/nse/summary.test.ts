import { chainSummary, tilesSummary } from './summary'
import type { ChainOut, IndexPrices, IndexStatsOut } from './types'

describe('NSE panel summaries', () => {
  it('index: spot and change on the day', () => {
    const prices = { spot_ltp: 24812.4 } as IndexPrices
    const stats = { change_pct: 0.42 } as IndexStatsOut
    expect(tilesSummary(prices, stats)).toBe('24,812.40 · +0.42%')
    expect(tilesSummary(prices, undefined)).toBe('24,812.40')
    expect(tilesSummary(undefined, undefined)).toBe('—')
  })

  it('option chain: PCR and max pain', () => {
    expect(chainSummary({ pcr: 1.024, max_pain: 24800 } as ChainOut)).toBe(
      'PCR 1.02 · max pain 24800',
    )
    expect(chainSummary({ pcr: null, max_pain: null } as ChainOut)).toBe('PCR — · max pain —')
    expect(chainSummary(undefined)).toBe('—')
  })
})
