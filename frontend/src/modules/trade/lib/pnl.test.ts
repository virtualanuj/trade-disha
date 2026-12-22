import { levelPnl, netAt } from './pnl'

describe('netAt', () => {
  it.each([
    ['a bought option up', 'BUY_CE', 100, 130, 65, 60, 1890],
    ['a bought option down', 'BUY_PE', 100, 85, 65, 60, -1035],
    ['a long future', 'BUY_FUT', 1000, 1010, 100, 200, 800],
    ['a short future gains as the price falls', 'SELL_FUT', 1000, 990, 100, 200, 800],
    ['a short future loses as the price rises', 'SELL_FUT', 1000, 1010, 100, 200, -1200],
  ] as const)('%s', (_, direction, entry, price, qty, cost, want) => {
    const charges = { entry_charges: cost, exit_fixed: 0, exit_pct: 0, tick: null }
    expect(netAt({ direction, entry, qty, ...charges }, price)).toBe(want)
  })

  it('charges the closing order on the price it closes at', () => {
    // sold at 130: 65 x 30 gained, less 26.56 in, 23.60 flat and 0.2 % of 8,450
    const t = { direction: 'BUY_CE', entry: 100, qty: 65 } as const
    const charges = { entry_charges: 26.56, exit_fixed: 23.6, exit_pct: 0.2, tick: 0.05 }
    expect(netAt({ ...t, ...charges }, 130)).toBe(1882.94)
  })
})

describe('levelPnl', () => {
  const t = {
    direction: 'BUY_CE',
    entry: 101,
    qty: 65,
    entry_charges: 60,
    exit_fixed: 0,
    exit_pct: 0,
    tick: 0.05,
  } as const

  it('gives the net at the target and at the stop', () => {
    expect(levelPnl(t, 130, 85)).toEqual({ target: 1825, stop: -1100 })
  })

  it.each([
    ['on the tick', 0.05, 95.45, 95.45],
    ['between ticks', 0.05, 95.43, 95.45],
    ['half a tick, up', 0.05, 86.275, 86.3],
    ['a price floating point gets wrong', 0.05, 100.35, 100.35],
    ['an MCX future', 1, 129.6, 130],
    ['no tick known', null, 95.43, 95.43],
  ])('rounds a typed level to the tick as the server will: %s', (_, tick, typed, kept) => {
    const basis = { ...t, tick }
    expect(levelPnl(basis, typed, typed)).toEqual({
      target: netAt(basis, kept),
      stop: netAt(basis, kept),
    })
  })

  it('has no figure for a level that is missing', () => {
    expect(levelPnl(t, null, 85)).toEqual({ target: null, stop: -1100 })
  })
})
