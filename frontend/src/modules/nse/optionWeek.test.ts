import { describe, expect, it } from 'vitest'

import { readingAt, strikeColours } from './optionWeek'
import { makeOptionLine } from './test/fixtures'

describe('readingAt', () => {
  // opens at 100, then closes 110, 90, 120 a minute apart
  const line = makeOptionLine(25_000, [110, 90, 120])
  const [t0 = 0, t1 = 0] = line.t

  it.each([
    ['the newest when nothing is hovered', null, 120, 20],
    ['the candle of that minute', t1, 90, -10],
    ['the last one before a minute with none', t1 + 30_000, 90, -10],
    ['nothing before the first', t0 - 1, null, null],
  ])('%s', (_, ms, price, change) => {
    const got = readingAt(line, ms)
    expect(got.price).toBe(price)
    if (change === null) expect(got.change).toBeNull()
    else expect(got.change).toBeCloseTo(change)
  })

  it('has nothing for a strike with no candles', () => {
    expect(readingAt(makeOptionLine(25_000, []), null)).toEqual({ price: null, change: null })
  })
})

describe('strikeColours', () => {
  it.each(['dark', 'light'] as const)('gives every strike its own, on %s', (theme) => {
    expect(new Set(strikeColours(10, theme)).size).toBe(10)
  })
})
