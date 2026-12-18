import type { IndexPrices } from './types'
import { newestIndexTickTs } from './views'

const price = (index: string, spot: number | null, fut: number | null): IndexPrices => ({
  index,
  spot_ltp: 1,
  spot_ts: spot,
  fut_ltp: 1,
  fut_ts: fut,
})

describe('NSE views', () => {
  it('finds the newest index tick across spot and future', () => {
    expect(newestIndexTickTs({})).toBeNull()
    expect(
      newestIndexTickTs({ NIFTY: price('NIFTY', 10, 30), FINNIFTY: price('FINNIFTY', 20, null) }),
    ).toBe(30)
  })
})
