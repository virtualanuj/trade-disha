import { loadedModules, marketsOf, moduleFor, tradingOf } from './modules'
import { APP } from '../../apps/full'

describe('the full app’s modules and connectors', () => {
  it('lists the markets, features and connectors in the backend’s order', () => {
    expect(APP.modules.map((m) => m.name)).toEqual(['nse', 'shares', 'bullion', 'macro', 'trade'])
    expect(APP.connectors.map((c) => c.name)).toEqual(['upstox', 'ctrader', 'coinbase'])
    expect(marketsOf(APP.modules).map((m) => m.exchange)).toEqual(['NSE', 'Shares', 'MCX'])
  })
})

describe('loadedModules', () => {
  it('keeps only the modules the backend runs, in the app’s order', () => {
    expect(loadedModules(APP.modules, ['macro', 'bullion']).map((m) => m.name)).toEqual([
      'bullion',
      'macro',
    ])
  })

  it('keeps them all before the backend has said (no health yet)', () => {
    expect(loadedModules(APP.modules, [])).toBe(APP.modules)
    expect(loadedModules(APP.modules, undefined)).toBe(APP.modules)
  })
})

describe('tradingOf', () => {
  it('is the trade module’s part of the page, or none in an app without it', () => {
    expect(tradingOf(APP.modules)?.pages.map((p) => p.id)).toEqual(['trades'])
    expect(tradingOf(loadedModules(APP.modules, ['nse', 'macro']))).toBeUndefined()
  })
})

describe('moduleFor', () => {
  it('gives a metal to bullion and any other name to NSE, the market for the rest', () => {
    expect(moduleFor(APP.modules, 'GOLDM')?.name).toBe('bullion')
    expect(moduleFor(APP.modules, 'NIFTY')?.name).toBe('nse')
    expect(moduleFor(APP.modules, 'FINNIFTY')?.name).toBe('nse')
  })

  it('gives nothing for a name no loaded market claims', () => {
    expect(moduleFor(loadedModules(APP.modules, ['bullion', 'macro']), 'NIFTY')).toBeUndefined()
  })

  it('gives nothing for no name: the focus before the first hello', () => {
    expect(moduleFor(APP.modules, '')).toBeUndefined()
  })
})
