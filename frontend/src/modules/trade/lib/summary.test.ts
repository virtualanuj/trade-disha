import { trade } from '../test/fixtures'
import { liveTotal, openPnl, tradesSummary } from './summary'

describe('the open trades panel, minimised', () => {
  it('says how many are open and their live profit or loss', () => {
    const at = (live_net: number | null) => ({ ...trade, live_net })
    expect(tradesSummary([at(1000), at(240.4)])).toBe('2 open · +₹1,240')
    expect(tradesSummary([at(null)])).toBe('1 open · —')
    expect(tradesSummary([])).toBe('None open')
  })
})

describe('the profit or loss not yet taken', () => {
  it('is known only when every trade has a price', () => {
    const at = (live_net: number | null) => ({ ...trade, live_net })
    expect(openPnl([at(1000), at(-240)])).toBe(760)
    expect(openPnl([at(1000), at(null)])).toBeNull()
    expect(openPnl([])).toBeNull()
  })

  it('adds up any live figures the same way', () => {
    expect(liveTotal([100, -40, 0])).toBe(60)
    expect(liveTotal([100, null])).toBeNull()
    expect(liveTotal([100, undefined])).toBeNull()
    expect(liveTotal([])).toBeNull()
  })
})
