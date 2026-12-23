import type { QuoteOut } from '../core/api/types'
import type { Ticker } from '../core/lib/tickers'
import { makeQuote } from '../core/test/fixtures'
import { makeMetal } from '../modules/bullion/test/fixtures'
import { metalTickers } from '../modules/bullion/tickers'
import type { BullionOut } from '../modules/bullion/types'
import { makeStats } from '../modules/nse/test/fixtures'
import { indexTickers } from '../modules/nse/tickers'
import type { IndexPrices, IndexStatsOut } from '../modules/nse/types'

/* The open tab's tickers in the full app (E77.9b: across its markets) */

const NOW = 1_796_828_400_000

/** the open tab's tickers, from its market's module: an index's or a metal's */
function tabTickers(
  focus: string,
  onBullion: boolean,
  prices: Record<string, IndexPrices>,
  stats: Record<string, IndexStatsOut>,
  bullion: BullionOut | null,
  quotes: QuoteOut[],
  now: number,
): Ticker[] {
  return onBullion ? metalTickers(focus, bullion, quotes, now) : indexTickers(focus, prices, stats)
}

const prices: Record<string, IndexPrices> = {
  NIFTY: { index: 'NIFTY', spot_ltp: 25_100, spot_ts: 1, fut_ltp: 25_160, fut_ts: 1 },
}
const stats: Record<string, IndexStatsOut> = {
  NIFTY: makeStats({
    prev_close: 25_000,
    day_high: 25_100,
    day_low: 24_950,
    spot_ago_5m: 25_040,
    fut_day_high: 25_200,
    fut_day_low: 25_010,
    fut_change_pct: 0.4,
    fut_ago_5m: 25_150,
  }),
}
const bullion: BullionOut = {
  metals: [
    makeMetal({
      metal: 'SILVER',
      ltp: 170_000,
      change_pct: 1.2,
      day_high: 171_000,
      day_low: 168_000,
      ago_5m: 169_000,
    }),
  ],
  ratio: null,
}
const spot = (name: string, ageMs: number): QuoteOut =>
  makeQuote({
    name,
    ltp: 31.2,
    prev_close: 31,
    change: 0.2,
    change_pct: 0.65,
    updated_ts: NOW - ageMs,
    day_high: 31.5,
    day_low: 30.8,
    ago_5m: 31.1,
  })

describe('tabTickers', () => {
  it('shows an index tab’s spot and future, each with its own day', () => {
    const [s, f] = tabTickers('NIFTY', false, prices, stats, null, [], NOW)
    expect(s).toMatchObject({
      name: 'NIFTY',
      ltp: 25_100,
      changePct: 0.4,
      dayHigh: 25_100,
      dayLow: 24_950,
      ago5m: 25_040,
      family: 'index',
    })
    expect(f).toMatchObject({
      name: 'NIFTY FUT',
      ltp: 25_160,
      changePct: 0.4,
      dayHigh: 25_200,
      dayLow: 25_010,
      ago5m: 25_150,
    })
  })

  it('shows a metal tab’s contract and its spot price, a mini with its metal’s spot', () => {
    const quotes = [spot('XAUUSD', 0), spot('XAGUSD', 1_000)]
    const [c, x] = tabTickers('SILVER', true, prices, stats, bullion, quotes, NOW)
    expect(c).toMatchObject({ name: 'SILVER', ltp: 170_000, dayHigh: 171_000, family: 'silver' })
    expect(x).toMatchObject({ name: 'XAGUSD', ltp: 31.2, ago5m: 31.1, live: { state: 'live' } })
    const mini = tabTickers('GOLDM', true, prices, stats, bullion, quotes, NOW)
    expect(mini.map((t) => [t.name, t.family])).toEqual([
      ['GOLDM', 'gold'],
      ['XAUUSD', 'gold'],
    ])
    expect(mini[0]?.ltp).toBeNull() // no GOLDM in the snapshot yet
  })

  it('puts the metal’s world future between the contract and its spot price (enhancement 98)', () => {
    const futures = { gold: 'GOL-27JAN27', silver: 'SLR-24FEB27' }
    const quotes = [spot('XAGUSD', 0), spot('SLR-24FEB27', 1_000)]
    const got = tabTickers('SILVERM', true, prices, stats, { ...bullion, futures }, quotes, NOW)
    expect(got.map((t) => t.name)).toEqual(['SILVERM', 'XAGUSD-F', 'XAGUSD'])
    expect(got[1]).toMatchObject({ ltp: 31.2, family: 'silver', live: { state: 'live' } })
    expect(got[1]?.source).toContain('SLR-24FEB27')
  })

  it('leaves the spot price out until cTrader has one, and marks an old one', () => {
    expect(tabTickers('SILVER', true, prices, stats, bullion, [], NOW)).toHaveLength(1)
    const [, x] = tabTickers('SILVER', true, prices, stats, bullion, [spot('XAGUSD', 600_000)], NOW)
    expect(x?.live?.state).toBe('stale')
  })

  it('has empty tickers before any price', () => {
    const [s, f] = tabTickers('NIFTY', false, {}, {}, null, [], NOW)
    expect([s?.ltp, s?.changePct, f?.ltp, f?.dayHigh]).toEqual([null, null, null, null])
  })
})
