import {
  atExtreme,
  EXTREME_HOLD_MS,
  FAST_MOVE_PCT,
  fastMove,
  heldExtreme,
  type Ticker,
} from './tickers'

const NOW = 1_796_828_400_000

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
