import type { BullionOut, IndexPrices, IndexStatsOut, QuoteOut } from '../api/types'
import { stripRates, usRead, visibleRates } from './rates'

const nifty: IndexPrices = {
  index: 'NIFTY',
  spot_ltp: 24_512.3,
  spot_ts: 1,
  fut_ltp: 24_560,
  fut_ts: 1,
}
const niftyStats = { index: 'NIFTY', prev_close: 24_409.9 } as IndexStatsOut
const sensex: QuoteOut = {
  name: 'SENSEX',
  ltp: 80_911.05,
  prev_close: 80_605.95,
  change: 305.1,
  change_pct: 0.38,
  updated_ts: 1,
}
const bullion = {
  metals: [
    { metal: 'GOLD', ltp: 134_914, change_pct: -1.31 },
    { metal: 'SILVER', ltp: 170_115, change_pct: 0.2 },
  ],
  ratio: 79.31,
  etfs: [
    { metal: 'SILVER', symbol: 'SILVERBEES', ltp: 150.1, change_pct: 0.31 },
    { metal: 'GOLD', symbol: 'GOLDBEES', ltp: 108.42, change_pct: 0.57 },
  ],
} as unknown as BullionOut

describe('visibleRates', () => {
  const rates = stripRates(undefined, undefined, [{ name: 'GLD', ltp: 1 } as QuoteOut], null, [])

  it('drops a hidden exchange’s rates and keeps the US prices', () => {
    expect(visibleRates(rates, ['NSE']).map((r) => r.name)).toEqual(['GOLD', 'SILVER', 'GLD'])
    expect(visibleRates(rates, ['MCX']).map((r) => r.name)).toEqual([
      'NIFTY',
      'SENSEX',
      'GOLDBEES',
      'SILVERBEES',
      'GLD',
    ])
    expect(visibleRates(rates, [])).toBe(rates)
  })
})

describe('stripRates', () => {
  it('lists the six rates in order, each opening its tab; the ETFs have none (E62)', () => {
    const tabs = ['NIFTY', 'FINNIFTY', 'GOLD', 'SILVER']
    const got = stripRates(nifty, niftyStats, [sensex], bullion, tabs)
    expect(got).toEqual([
      { name: 'NIFTY', ltp: 24_512.3, changePct: 0.42, tab: 'NIFTY', exchange: 'NSE' },
      { name: 'SENSEX', ltp: 80_911.05, changePct: 0.38, tab: null, exchange: 'NSE' },
      { name: 'GOLDBEES', ltp: 108.42, changePct: 0.57, tab: null, exchange: 'NSE' },
      { name: 'SILVERBEES', ltp: 150.1, changePct: 0.31, tab: null, exchange: 'NSE' },
      { name: 'GOLD', ltp: 134_914, changePct: -1.31, tab: 'GOLD', exchange: 'MCX' },
      { name: 'SILVER', ltp: 170_115, changePct: 0.2, tab: 'SILVER', exchange: 'MCX' },
    ])
  })

  it('keeps every entry with nothing known, and offers no tab without its data', () => {
    const got = stripRates(undefined, undefined, [], null, ['NIFTY', 'FINNIFTY'])
    expect(got.map((r) => r.name)).toEqual([
      'NIFTY',
      'SENSEX',
      'GOLDBEES',
      'SILVERBEES',
      'GOLD',
      'SILVER',
    ])
    expect(got.every((r) => r.ltp == null && r.changePct == null)).toBe(true)
    expect(got.map((r) => r.tab)).toEqual(['NIFTY', null, null, null, null, null])
  })

  it('has no NIFTY change before the previous close is known', () => {
    const [n] = stripRates(nifty, undefined, [], null, ['NIFTY'])
    expect(n).toMatchObject({ ltp: 24_512.3, changePct: null })
  })
})

describe('US prices (E30)', () => {
  const NOW = 1_796_828_400_000
  const quote = (name: string, ltp: number | null, ageMs: number): QuoteOut => ({
    name,
    ltp,
    prev_close: 100,
    change: ltp == null ? null : ltp - 100,
    change_pct: ltp == null ? null : ltp - 100,
    updated_ts: ltp == null ? null : NOW - ageMs,
  })

  it('adds GLD, SLV and UUP after the ETFs once priced, dimmed when not live', () => {
    const quotes = [
      sensex,
      quote('GLD', 101, 5_000),
      quote('SLV', 99, 600_000),
      quote('UUP', null, 0),
    ]
    const got = stripRates(nifty, niftyStats, quotes, bullion, [], NOW)
    expect(got.slice(6)).toEqual([
      { name: 'GLD', ltp: 101, changePct: 1, tab: null, live: true },
      { name: 'SLV', ltp: 99, changePct: -1, tab: null, live: false },
    ])
  })

  it('adds cTrader’s spot XAUUSD and XAGUSD after the US ETFs once priced (E65)', () => {
    const quotes = [
      sensex,
      quote('XAGUSD', null, 0),
      quote('XAUUSD', 102, 1_000),
      quote('UUP', 99, 1_000),
    ]
    const got = stripRates(nifty, niftyStats, quotes, bullion, [], NOW)
    expect(got.slice(6).map((r) => r.name)).toEqual(['UUP', 'XAUUSD'])
    expect(got[7]).toEqual({ name: 'XAUUSD', ltp: 102, changePct: 2, tab: null, live: true })
  })

  it('reads a metal’s US ETF for its card, minis too', () => {
    const quotes = [quote('GLD', 101, 5_000), quote('SLV', 99, 600_000)]
    expect(usRead(quotes, 'GOLDM', NOW)).toEqual({
      symbol: 'GLD',
      ltp: 101,
      changePct: 1,
      live: true,
      others: [],
    })
    expect(usRead(quotes, 'SILVER', NOW)?.live).toBe(false)
    expect(usRead([], 'GOLD', NOW)).toBeNull()
  })

  it('adds TIP and the metal’s own miners once priced (E31)', () => {
    const quotes = [
      quote('GLD', 101, 5_000),
      quote('SLV', 99, 5_000),
      { ...quote('TIP', 100.1, 5_000), change_pct: 0.1 },
      quote('GDX', 102, 5_000),
      quote('SIL', 98, 5_000),
    ]
    expect(usRead(quotes, 'GOLD', NOW)?.others.map((o) => o.symbol)).toEqual(['TIP', 'GDX'])
    expect(usRead(quotes, 'SILVERM', NOW)?.others).toEqual([
      { symbol: 'TIP', changePct: 0.1 },
      { symbol: 'SIL', changePct: -2 },
    ])
  })
})
