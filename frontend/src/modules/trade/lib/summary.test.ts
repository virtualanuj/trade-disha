import type { PaperTradeOut } from '../types'
import { tradesSummary } from './summary'

describe('the open trades panel, minimised', () => {
  it('says how many are open and their live profit or loss', () => {
    const trades = [{ live_net: 1000 }, { live_net: 240.4 }] as PaperTradeOut[]
    expect(tradesSummary(trades)).toBe('2 open · +₹1,240')
    expect(tradesSummary([{ live_net: null }] as PaperTradeOut[])).toBe('1 open · —')
    expect(tradesSummary([])).toBe('None open')
  })
})
