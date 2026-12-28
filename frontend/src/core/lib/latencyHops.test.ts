import type { HopOut } from '../api/types'
import { byMarket, loadedMarkets, overBudget, total } from './latencyHops'

const hop = (name: string, p95: number, n = 100): HopOut => ({
  hop: name,
  n,
  p50: p95 / 2,
  p95,
  p99: p95,
  max: p95,
})

describe('latencyHops', () => {
  it('files each hop under its market, and lists the markets that have hops', () => {
    const grid = byMarket([hop('in_to_out', 10), hop('in_to_out_mcx', 20), hop('loop_lag', 1)])
    expect(grid.get('in_to_out')?.mcx?.p95).toBe(20)
    expect(loadedMarkets(grid)).toEqual(['nse', 'mcx'])
  })

  it('marks a p95 past its budget, never a hop without samples or without a budget', () => {
    expect(overBudget('in_to_out', hop('in_to_out', 51))).toBe(true)
    expect(overBudget('in_to_out', hop('in_to_out', 50))).toBe(false)
    expect(overBudget('in_to_out', hop('in_to_out', 500, 0))).toBe(false)
    expect(overBudget('src_to_in', hop('src_to_in', 5000))).toBe(false)
  })

  it.each([
    ['within every budget', [10, 5, 8], 23, 'ok'],
    ['one hop past its own budget', [60, 5, 8], 73, 'over'],
  ] as const)('adds the three budgeted hops up: %s', (_name, [a, b, c], sum, state) => {
    const grid = byMarket([
      hop('src_to_in', 900), // the source's part is not counted
      hop('in_to_out', a),
      hop('out_to_recv', b),
      hop('recv_to_paint', c),
    ])
    expect(total(grid, 'nse')).toEqual({ p95: sum, missing: [], state })
  })

  it('says which hops the sum leaves out, and nothing at all with no samples', () => {
    const some = byMarket([hop('in_to_out', 10), hop('out_to_recv', 5, 0)])
    expect(total(some, 'nse')).toEqual({
      p95: 10,
      missing: ['out_to_recv', 'recv_to_paint'],
      state: 'ok',
    })
    expect(total(some, 'mcx').state).toBe('none')
    expect(total(some, 'mcx').p95).toBeNull()
  })
})
