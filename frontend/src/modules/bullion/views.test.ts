import type { BullionOut } from './types'
import { newestBullionTs } from './views'

describe('bullion views', () => {
  it('finds the newest bullion tick', () => {
    const bullion = (stamps: (number | null)[]) =>
      ({ metals: stamps.map((updated_ts) => ({ updated_ts })) }) as unknown as BullionOut
    expect(newestBullionTs(null)).toBeNull()
    expect(newestBullionTs(bullion([null]))).toBeNull()
    expect(newestBullionTs(bullion([5, null, 9]))).toBe(9)
  })
})
