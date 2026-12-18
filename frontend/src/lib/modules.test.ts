import { BULLION } from './bullion/module'
import { loadedModules, marketsOf, moduleFor } from './modules'
import { NSE } from './nse/module'
import { CONNECTORS, MODULES } from './registry'

describe('the full app’s registry (E77.9)', () => {
  it('lists the markets and connectors in the backend’s order', () => {
    expect(MODULES.map((m) => m.name)).toEqual(['nse', 'bullion', 'macro'])
    expect(CONNECTORS.map((c) => c.name)).toEqual(['upstox', 'ctrader'])
    expect(marketsOf(MODULES).map((m) => m.exchange)).toEqual(['NSE', 'MCX'])
  })
})

describe('loadedModules', () => {
  it('keeps only the modules the backend runs, in the app’s order', () => {
    expect(loadedModules(MODULES, ['macro', 'bullion']).map((m) => m.name)).toEqual([
      'bullion',
      'macro',
    ])
  })

  it('keeps them all before the backend has said (no health yet)', () => {
    expect(loadedModules(MODULES, [])).toBe(MODULES)
    expect(loadedModules(MODULES, undefined)).toBe(MODULES)
  })
})

describe('moduleFor', () => {
  it('gives a metal to bullion and any other name to NSE, the market for the rest', () => {
    expect(moduleFor(MODULES, 'GOLDM')).toBe(BULLION)
    expect(moduleFor(MODULES, 'NIFTY')).toBe(NSE)
    expect(moduleFor(MODULES, 'FINNIFTY')).toBe(NSE)
  })

  it('gives nothing for a name no loaded market claims', () => {
    expect(moduleFor(loadedModules(MODULES, ['bullion', 'macro']), 'NIFTY')).toBeUndefined()
  })
})
