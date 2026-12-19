import { trade } from '../test/fixtures'
import { tradesSummary } from './summary'

describe('the open trades panel, minimised', () => {
  it('says how many are open and their live profit or loss', () => {
    const at = (live_net: number | null) => ({ ...trade, live_net })
    expect(tradesSummary([at(1000), at(240.4)])).toBe('2 open · +₹1,240')
    expect(tradesSummary([at(null)])).toBe('1 open · —')
    expect(tradesSummary([])).toBe('None open')
  })
})
