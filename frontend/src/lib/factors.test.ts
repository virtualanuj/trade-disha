import { factorSwitches, offNames, type FactorScope } from './factors'
import { paramGroup } from './params'

const params = {
  core: { bank: { opening_balance: 2_500_000 } },
  nse: { factors: { pcr: 'off', crude: 'on' }, bias: { neutral_band: 0.2 } },
  bullion: { factors: { gold: { peer_metal: 'off' }, goldm: { peer_metal: 'on' } } },
}

const scope = (name: string, ...path: string[]): FactorScope => ({ scope: name, path, label: name })
const NIFTY = scope('NIFTY', 'nse', 'factors')
const GOLD = scope('GOLD', 'bullion', 'factors', 'gold')
const GOLDM = scope('GOLDM', 'bullion', 'factors', 'goldm')
const SILVER = scope('SILVER', 'bullion', 'factors', 'silver')

describe('factorSwitches', () => {
  it('finds an index’s switches in its section and a metal’s under its contract', () => {
    expect(factorSwitches(params, NIFTY)).toEqual({ pcr: 'off', crude: 'on' })
    expect(offNames(factorSwitches(params, GOLD))).toEqual(['peer_metal'])
    expect(offNames(factorSwitches(params, GOLDM))).toEqual([])
  })

  it('has none for a market the app does not load, or an unknown scope', () => {
    expect(factorSwitches({ core: {}, bullion: params.bullion }, NIFTY)).toBeUndefined()
    expect(factorSwitches(params, SILVER)).toBeUndefined()
    expect(factorSwitches(params, undefined)).toBeUndefined()
    expect(factorSwitches(undefined, NIFTY)).toBeUndefined()
  })
})

describe('paramGroup', () => {
  it('reads one group of a section, if there is one', () => {
    expect(paramGroup(params, 'nse', 'bias')).toEqual({ neutral_band: 0.2 })
    expect(paramGroup(params, 'bullion', 'bias')).toBeUndefined()
    expect(paramGroup(params, 'macro', 'bias')).toBeUndefined()
    expect(paramGroup(undefined, 'nse', 'bias')).toBeUndefined()
  })
})
