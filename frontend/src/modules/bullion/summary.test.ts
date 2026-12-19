import { bullionSummary } from './summary'
import { makeMetal } from './test/fixtures'
import type { BullionOut } from './types'

const at = (prices: Record<string, number | null>): BullionOut => ({
  metals: Object.entries(prices).map(([metal, ltp]) => makeMetal({ metal, ltp })),
  ratio: 79.51,
})

describe('bullion panel summaries', () => {
  it('bullion: the price of each metal and the ratio', () => {
    expect(bullionSummary(at({ GOLD: 135312, SILVER: null }))).toBe(
      'GOLD 1,35,312.00 · SILVER — · ratio 79.51',
    )
    expect(bullionSummary(null)).toBe('—')
  })

  it('an MCX tab: its contract and the ratio (E32)', () => {
    const b = at({ GOLD: 135312, GOLDM: 135320, SILVER: 170115 })
    expect(bullionSummary(b, 'GOLD')).toBe('GOLD 1,35,312.00 · ratio 79.51')
    expect(bullionSummary(b, 'GOLDM')).toBe('GOLDM 1,35,320.00 · ratio 79.51')
    expect(bullionSummary(b, 'SILVER')).toBe('SILVER 1,70,115.00 · ratio 79.51')
  })
})
