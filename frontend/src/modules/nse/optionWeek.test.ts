import { describe, expect, it } from 'vitest'

import { daysOf, gapMinutes, levelsOf, onDay, readingAt, strikeColours } from './optionWeek'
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
  const ten = (from: number) => Array.from({ length: 10 }, (_, i) => from + i * 50)

  it.each(['dark', 'light'] as const)('gives each of the ten its own, on %s', (theme) => {
    expect(new Set(strikeColours(ten(25_250), theme)).size).toBe(10)
  })

  it('keeps a strike’s colour when the ten move', () => {
    const before = strikeColours(ten(25_250), 'dark')
    expect(strikeColours(ten(25_350), 'dark').slice(0, 8)).toEqual(before.slice(2))
  })

  it('has a colour for a strike on its own', () => {
    expect(strikeColours([25_250], 'light')[0]).toMatch(/^#/)
  })
})

describe('the days of a strike', () => {
  const at = (iso: string) => Date.parse(`${iso}+05:30`)
  // Thursday whole, Friday so far
  const line = {
    ...makeOptionLine(25_000, []),
    t: ['2026-12-17T09:15', '2026-12-17T11:00', '2026-12-17T15:44', '2026-12-18T09:16'].map(at),
    o: [100, 105, 95, 120],
    h: [110, 130, 99, 125],
    l: [98, 101, 90, 118],
    c: [105, 102, 96, 121],
    v: [1, 2, 3, 4],
  }

  it('reads each day’s open, high, low and close, and whether it is over', () => {
    const [thu, fri] = levelsOf(line)
    expect(thu).toMatchObject({
      open: { t: line.t[0], price: 100 },
      high: { t: line.t[1], price: 130 },
      low: { t: line.t[2], price: 90 },
      close: { t: line.t[2], price: 96 },
      over: true,
    })
    expect(fri).toMatchObject({ open: { price: 120 }, close: { price: 121 }, over: false })
    expect(levelsOf(onDay(line, thu?.day ?? 0))[0]?.over).toBe(true) // alone, still over
  })

  it('takes one day out of the week', () => {
    const [thu, fri] = daysOf([line])
    expect([thu?.label, fri?.label]).toEqual(['Thu 17/12', 'Fri 18/12'])
    expect(onDay(line, fri?.day ?? 0)).toMatchObject({ strike: 25_000, c: [121], v: [4] })
    expect(onDay(line, thu?.day ?? 0).c).toEqual([105, 102, 96])
    expect(onDay(line, 1).t).toEqual([])
  })

  it('takes a day’s edges from the strike that traded first and last', () => {
    const early = { ...makeOptionLine(25_050, [1]), t: [at('2026-12-18T09:15')] }
    expect(daysOf([line, early])[1]).toMatchObject({ first: early.t[0], last: line.t[3] })
  })

  it('leaves room before the first day and between two, and none after the last', () => {
    const gaps = gapMinutes(daysOf([line]))
    expect(gaps).toEqual([...gaps].sort((a, b) => a - b))
    expect(gaps).toContain(at('2026-12-17T09:14'))
    expect(gaps).toContain(at('2026-12-17T15:45'))
    expect(gaps.some((t) => line.t.includes(t))).toBe(false)
    expect(Math.max(...gaps)).toBeLessThan(at('2026-12-18T09:15'))
  })
})
