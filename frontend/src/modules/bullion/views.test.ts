import { makeMetal } from './test/fixtures'
import type { BullionOut } from './types'
import { newestBullionTs } from './views'

describe('bullion views', () => {
  it('finds the newest bullion tick', () => {
    const bullion = (stamps: (number | null)[]): BullionOut => ({
      metals: stamps.map((updated_ts) => makeMetal({ updated_ts })),
      ratio: null,
    })
    expect(newestBullionTs(null)).toBeNull()
    expect(newestBullionTs(bullion([null]))).toBeNull()
    expect(newestBullionTs(bullion([5, null, 9]))).toBe(9)
  })
})
