import type { BullionOut } from '../api/bullionTypes'
import type { IndexPrices, IndexStatsOut } from '../api/nseTypes'
import type { QuoteOut } from '../api/types'
import {
  atExtreme,
  EXTREME_HOLD_MS,
  FAST_MOVE_PCT,
  fastMove,
  heldExtreme,
  type Ticker,
} from './tickers'
import { makeMetal, makeQuote, makeStats } from '../test/fixtures'
import { metalTickers } from './bullion/tickers'
import { indexTickers } from './nse/tickers'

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

const ticker = (over: Partial<Ticker>): Ticker => ({
  name: 'T',
  source: '',
  ltp: 100,
  changePct: null,
  dayHigh: 110,
  dayLow: 90,
  ago5m: 100,
  family: 'index',
  ...over,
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
    expect(x).toMatchObject({ name: 'XAGUSD', ltp: 31.2, ago5m: 31.1, live: true })
    const mini = tabTickers('GOLDM', true, prices, stats, bullion, quotes, NOW)
    expect(mini.map((t) => [t.name, t.family])).toEqual([
      ['GOLDM', 'gold'],
      ['XAUUSD', 'gold'],
    ])
    expect(mini[0]?.ltp).toBeNull() // no GOLDM in the snapshot yet
  })

  it('leaves the spot price out until cTrader has one, and marks an old one', () => {
    expect(tabTickers('SILVER', true, prices, stats, bullion, [], NOW)).toHaveLength(1)
    const [, x] = tabTickers('SILVER', true, prices, stats, bullion, [spot('XAGUSD', 600_000)], NOW)
    expect(x?.live).toBe(false)
  })

  it('has empty tickers before any price', () => {
    const [s, f] = tabTickers('NIFTY', false, {}, {}, null, [], NOW)
    expect([s?.ltp, s?.changePct, f?.ltp, f?.dayHigh]).toEqual([null, null, null, null])
  })
})

describe('fastMove', () => {
  it('needs the family’s threshold in five minutes, and is strong from twice it', () => {
    expect(FAST_MOVE_PCT).toEqual({ index: 0.2, gold: 0.25, silver: 0.4 })
    expect(fastMove(ticker({ ltp: 100.19, ago5m: 100 }))).toBeNull()
    expect(fastMove(ticker({ ltp: 100.2, ago5m: 100 }))).toMatchObject({
      dir: 'up',
      strong: false,
    })
    expect(fastMove(ticker({ ltp: 99.6, ago5m: 100 }))).toMatchObject({ dir: 'down', strong: true })
    expect(fastMove(ticker({ ltp: 100.3, ago5m: 100, family: 'silver' }))).toBeNull()
    expect(fastMove(ticker({ ltp: 100.4, ago5m: 100, family: 'silver' }))?.pct).toBeCloseTo(0.4)
  })

  it('is nothing without a price or the price five minutes ago', () => {
    expect(fastMove(ticker({ ltp: null }))).toBeNull()
    expect(fastMove(ticker({ ago5m: null }))).toBeNull()
  })
})

describe('atExtreme', () => {
  it('is the high or low when the price touches or passes it', () => {
    expect(atExtreme(ticker({ ltp: 110 }))).toBe('high')
    expect(atExtreme(ticker({ ltp: 111 }))).toBe('high') // ahead of the stats frame
    expect(atExtreme(ticker({ ltp: 90 }))).toBe('low')
    expect(atExtreme(ticker({ ltp: 100 }))).toBeNull()
  })

  it('is nothing before the day has a range', () => {
    expect(atExtreme(ticker({ ltp: 100, dayHigh: 100, dayLow: 100 }))).toBeNull()
    expect(atExtreme(ticker({ dayHigh: null, dayLow: null }))).toBeNull()
    expect(atExtreme(ticker({ ltp: null }))).toBeNull()
  })
})

describe('heldExtreme', () => {
  it('keeps the last touch for a while after the price leaves it', () => {
    const touched = { side: 'high' as const, ts: NOW }
    expect(heldExtreme(touched, NOW + EXTREME_HOLD_MS - 1)).toBe('high')
    expect(heldExtreme(touched, NOW + EXTREME_HOLD_MS)).toBeNull()
    expect(heldExtreme(null, NOW)).toBeNull()
  })
})
