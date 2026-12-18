import { bullionSummary } from './summary'
import type { BullionOut } from './types'

describe('bullion panel summaries', () => {
  it('bullion: the price of each metal and the ratio', () => {
    const b = {
      metals: [
        { metal: 'GOLD', ltp: 135312 },
        { metal: 'SILVER', ltp: null },
      ],
      ratio: 79.51,
    } as BullionOut
    expect(bullionSummary(b)).toBe('GOLD 1,35,312.00 · SILVER — · ratio 79.51')
    expect(bullionSummary(null)).toBe('—')
  })

  it('an MCX tab: its contract and the ratio (E32)', () => {
    const b = {
      metals: [
        { metal: 'GOLD', ltp: 135312 },
        { metal: 'GOLDM', ltp: 135320 },
        { metal: 'SILVER', ltp: 170115 },
      ],
      ratio: 79.51,
    } as BullionOut
    expect(bullionSummary(b, 'GOLD')).toBe('GOLD 1,35,312.00 · ratio 79.51')
    expect(bullionSummary(b, 'GOLDM')).toBe('GOLDM 1,35,320.00 · ratio 79.51')
    expect(bullionSummary(b, 'SILVER')).toBe('SILVER 1,70,115.00 · ratio 79.51')
  })
})
