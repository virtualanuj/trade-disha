import type { QuoteOut } from '../core/api/types'
import { visibleRates, type Rate } from '../core/lib/rates'
import { makeQuote } from '../core/test/fixtures'
import { bullionRates, futureRead, spotRead } from '../modules/bullion/rates'
import { makeMetal } from '../modules/bullion/test/fixtures'
import type { BullionOut } from '../modules/bullion/types'
import { nseRates } from '../modules/nse/rates'
import { makeStats } from '../modules/nse/test/fixtures'
import type { IndexPrices, IndexStatsOut } from '../modules/nse/types'

/* The full app's rates strip (E77.9b: across its markets, so the full app's test) */

const nifty: IndexPrices = {
  index: 'NIFTY',
  spot_ltp: 24_512.3,
  spot_ts: 1,
  fut_ltp: 24_560,
  fut_ts: 1,
}
const niftyStats = makeStats({ prev_close: 24_409.9 })
const sensex = makeQuote({ updated_ts: 1 })
const bullion: BullionOut = {
  metals: [
    makeMetal({ metal: 'GOLD', ltp: 134_914, change_pct: -1.31 }),
    makeMetal({ metal: 'SILVER', ltp: 170_115, change_pct: 0.2 }),
  ],
  ratio: 79.31,
}

/** the full app's strip: NSE's rates, then bullion's */
function stripRates(
  nifty: IndexPrices | undefined,
  niftyStats: IndexStatsOut | undefined,
  quotes: QuoteOut[],
  bullion: BullionOut | null,
  tabs: readonly string[],
  now = 0,
): Rate[] {
  return [...nseRates(nifty, niftyStats, quotes, tabs), ...bullionRates(bullion, quotes, tabs, now)]
}

describe('visibleRates', () => {
  const rates = stripRates(undefined, undefined, [makeQuote({ name: 'XAUUSD', ltp: 1 })], null, [])

  it('drops a hidden exchange’s rates and keeps the spot prices', () => {
    expect(visibleRates(rates, ['NSE']).map((r) => r.name)).toEqual(['GOLD', 'XAUUSD', 'SILVER'])
    expect(visibleRates(rates, ['MCX']).map((r) => r.name)).toEqual(['NIFTY', 'SENSEX', 'XAUUSD'])
    expect(visibleRates(rates, [])).toBe(rates)
  })
})

describe('stripRates', () => {
  it('lists the four rates in order, each opening its tab', () => {
    const tabs = ['NIFTY', 'FINNIFTY', 'GOLD', 'SILVER']
    const got = stripRates(nifty, niftyStats, [sensex], bullion, tabs)
    expect(got).toMatchObject([
      { name: 'NIFTY', ltp: 24_512.3, changePct: 0.42, tab: 'NIFTY', exchange: 'NSE' },
      { name: 'SENSEX', ltp: 80_911.05, changePct: 0.38, tab: null, exchange: 'NSE' },
      { name: 'GOLD', ltp: 134_914, changePct: -1.31, tab: 'GOLD', exchange: 'MCX' },
      { name: 'SILVER', ltp: 170_115, changePct: 0.2, tab: 'SILVER', exchange: 'MCX' },
    ])
  })

  it('keeps every entry with nothing known, and offers no tab without its data', () => {
    const got = stripRates(undefined, undefined, [], null, ['NIFTY', 'FINNIFTY'])
    expect(got.map((r) => r.name)).toEqual(['NIFTY', 'SENSEX', 'GOLD', 'SILVER'])
    expect(got.every((r) => r.ltp == null && r.changePct == null)).toBe(true)
    expect(got.map((r) => r.tab)).toEqual(['NIFTY', null, null, null])
  })

  it('has no NIFTY change before the previous close is known', () => {
    const [n] = stripRates(nifty, undefined, [], null, ['NIFTY'])
    expect(n).toMatchObject({ ltp: 24_512.3, changePct: null, family: 'index' })
  })
})

describe('spot prices (E65)', () => {
  const NOW = 1_796_828_400_000
  const quote = (name: string, ltp: number | null, ageMs: number): QuoteOut =>
    makeQuote({
      name,
      ltp,
      prev_close: 100,
      change: ltp == null ? null : ltp - 100,
      change_pct: ltp == null ? null : ltp - 100,
      updated_ts: ltp == null ? null : NOW - ageMs,
    })

  it('adds each metal’s spot price after its MCX future once priced, dimmed when not live', () => {
    const quotes = [
      sensex,
      quote('XAGUSD', 99, 600_000),
      quote('XAUUSD', 102, 1_000),
      quote('GLD', 101, 1_000), // no longer shown (E66)
    ]
    const got = stripRates(nifty, niftyStats, quotes, bullion, [], NOW)
    expect(got.slice(2)).toMatchObject([
      { name: 'GOLD' },
      { name: 'XAUUSD', ltp: 102, changePct: 2, tab: null, live: { state: 'live' } },
      { name: 'SILVER' },
      { name: 'XAGUSD', ltp: 99, changePct: -1, tab: null, live: { state: 'stale' } },
    ])
  })

  it('groups the prices by metal: MCX, future, spot (enhancement 98)', () => {
    const quotes = [
      quote('XAUUSD', 102, 1_000),
      quote('GOL-27JAN27', 103, 1_000),
      quote('XAGUSD', 99, 1_000),
      quote('SLR-24FEB27', 98, 1_000),
    ]
    const futures = { gold: 'GOL-27JAN27', silver: 'SLR-24FEB27' }
    const got = bullionRates({ metals: [], ratio: null, futures }, quotes, [], NOW)
    expect(got.map((r) => r.name)).toEqual([
      'GOLD',
      'XAUUSD-F',
      'XAUUSD',
      'SILVER',
      'XAGUSD-F',
      'XAGUSD',
    ])
    expect(got.map((r) => r.family)).toEqual(['gold', 'gold', 'gold', 'silver', 'silver', 'silver'])
    expect(got[1]).toMatchObject({
      ltp: 103,
      changePct: 3,
      tab: null,
      source: 'GOL-27JAN27 future, Coinbase',
      live: { state: 'live' },
    })
  })

  it('leaves a world future out until it has a price, a mini reading its metal’s', () => {
    const quotes = [quote('GOL-27JAN27', 103, 1_000), quote('SLR-24FEB27', null, 0)]
    const futures = { gold: 'GOL-27JAN27', silver: 'SLR-24FEB27' }
    const got = bullionRates({ metals: [], ratio: null, futures }, quotes, [], NOW)
    expect(got.map((r) => r.name)).toEqual(['GOLD', 'XAUUSD-F', 'SILVER'])
    expect(futureRead(quotes, futures, 'GOLDM', NOW)?.symbol).toBe('GOL-27JAN27')
    expect(futureRead(quotes, futures, 'SILVER', NOW)).toBeNull()
    expect(futureRead(quotes, undefined, 'GOLD', NOW)).toBeNull()
  })

  it('says how live each metal is on its own tick, and nothing for the indices (E97)', () => {
    const metals = [
      makeMetal({ metal: 'GOLD', updated_ts: NOW - 60_000 }),
      makeMetal({ metal: 'SILVER', updated_ts: NOW - 1_000 }),
    ]
    const states = (shut: boolean) =>
      bullionRates({ metals, ratio: null }, [], [], NOW, shut).map((r) => r.live?.state)
    expect(states(false)).toEqual(['stale', 'live'])
    expect(states(true)).toEqual(['closed', 'closed'])
    expect(nseRates(nifty, niftyStats, [sensex], []).every((r) => r.live === undefined)).toBe(true)
  })

  it('reads a metal’s spot price for its card, minis too', () => {
    const quotes = [quote('XAUUSD', 101, 2_000), quote('XAGUSD', 99, 600_000)]
    expect(spotRead(quotes, 'GOLDM', NOW)).toEqual({
      symbol: 'XAUUSD',
      ltp: 101,
      changePct: 1,
      live: { state: 'live', text: 'live' },
    })
    expect(spotRead(quotes, 'SILVER', NOW)?.live?.state).toBe('stale')
    expect(spotRead([], 'GOLD', NOW)).toBeNull()
  })
})
