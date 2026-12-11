import { logicalAt } from './sessionBands'

const M = 60_000
// bars at minutes 0, 1, 2, then a gap (closed), then 10, 11
const TIMES = [0, M, 2 * M, 10 * M, 11 * M]

describe('logicalAt', () => {
  it.each([
    ['a bar’s start', M, 1],
    ['half-way through a bar', 2.5 * M, 2.5],
    ['in a gap: the end of the bar before it', 5 * M, 3],
    ['the first bar after a gap', 10 * M, 3],
    ['before the first bar, at the bar size', -2 * M, -2],
    ['after the last bar, at the bar size', 14 * M, 7],
  ])('%s', (_, ms, want) => {
    expect(logicalAt(TIMES, M, ms)).toBeCloseTo(want)
  })

  it('is 0 with no bars', () => {
    expect(logicalAt([], M, 5 * M)).toBe(0)
  })
})
