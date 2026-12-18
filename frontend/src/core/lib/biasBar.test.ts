import type { BiasPoint } from '../api/types'
import { biasAlpha, biasRuns, biasStamps } from './biasBar'

const S = 1_000
const M = 60 * S
const pt = (t: number, bias: number): BiasPoint => ({
  t,
  bias,
  label: bias > 0.2 ? 'Bullish' : bias < -0.2 ? 'Bearish' : 'Neutral',
  strength: Math.round(Math.abs(bias) * 100),
})

describe('biasAlpha', () => {
  it('is fainter the nearer the bias is to zero', () => {
    expect(biasAlpha(0)).toBeCloseTo(0.25)
    expect(biasAlpha(-0.5)).toBeCloseTo(0.625)
    expect(biasAlpha(1)).toBeCloseTo(1)
    expect(biasAlpha(1.4)).toBeCloseTo(1)
    expect(biasAlpha(0.3)).toBeGreaterThan(biasAlpha(0.1))
  })
})

describe('biasStamps (E74)', () => {
  it('stamps the first bias and then each that has moved 0.10 from the last stamped', () => {
    expect(biasStamps([0.3, 0.35, 0.4, 0.42, 0.29, 0.31, -0.2])).toEqual([
      true, // the first
      false,
      true, // 0.10 from 0.30, a slow drift counts once it adds up
      false, // 0.02 from 0.40
      true, // 0.11 down
      false,
      true, // through zero
    ])
  })

  it('takes the numbers as shown, to two places, so 0.42 to 0.52 is a move', () => {
    expect(biasStamps([0.42, 0.52])).toEqual([true, true])
    expect(biasStamps([0.424, 0.514])).toEqual([true, false]) // 0.42 to 0.51
  })

  it('is empty with no minutes', () => {
    expect(biasStamps([])).toEqual([])
  })
})

describe('biasRuns (E75)', () => {
  const bias = [pt(0, 0.4), pt(M, -0.3), pt(3 * M, 0.1)]
  const runs = (times: number[], barMs: number) =>
    biasRuns(times, barMs, bias).map((r) => [r.first, r.last, r.point.t])

  it('gives each 1-minute bar its own minute, and none to a minute without one', () => {
    expect(runs([0, M, 2 * M, 3 * M, 4 * M], M)).toEqual([
      [0, 0, 0],
      [M, M, M],
      [3 * M, 3 * M, 3 * M],
    ])
  })

  it('runs the bars inside one minute together', () => {
    const tenSeconds = Array.from({ length: 12 }, (_, i) => i * 10 * S) // two minutes
    expect(runs(tenSeconds, 10 * S)).toEqual([
      [0, 50 * S, 0],
      [M, 110 * S, M],
    ])
  })

  it('gives a 5-minute bar the newest minute recorded in it', () => {
    expect(runs([0, 5 * M], 5 * M)).toEqual([[0, 0, 3 * M]])
    expect(biasRuns([0], 5 * M, [pt(0, 0.4)]).map((r) => r.point.t)).toEqual([0]) // forming
  })

  it('is empty with no bars or no bias', () => {
    expect(biasRuns([], M, bias)).toEqual([])
    expect(biasRuns([0, M], M, [])).toEqual([])
  })
})
