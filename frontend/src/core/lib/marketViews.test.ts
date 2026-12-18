import type { PaperTradeOut } from '../api/types'
import { trade } from '../test/fixtures'
import { openTradeCount, tradeRevision } from './marketViews'

describe('market views', () => {
  it('counts open trades, and moves the revision on each open and close', () => {
    const closed: PaperTradeOut = { ...trade, id: 'c', status: 'closed' }
    expect(openTradeCount([trade, closed])).toBe(1)
    const opened = tradeRevision([trade])
    const thenClosed = tradeRevision([{ ...trade, status: 'closed' }])
    const another = tradeRevision([
      { ...trade, status: 'closed' },
      { ...trade, id: 't2' },
    ])
    expect(new Set([0, opened, thenClosed, another]).size).toBe(4)
    expect(tradeRevision([{ ...trade, live_net: 999 }])).toBe(opened) // live P&L is no change
  })
})
