import { nearest, niceStep, pathOf, scalesOf, type Frame } from './returnChart'

const FRAME: Frame = { width: 120, height: 120, left: 10, right: 10, top: 10, bottom: 10 }
const point = (pct: number, benchmark_pct: number | null = null) => ({
  day: '2026-12-21',
  pct,
  benchmark_pct,
})

describe('a chart of returns', () => {
  it('has both lines on one axis, with zero and a few round values', () => {
    const s = scalesOf([point(0, 0), point(8, 3), point(-3, 12)], FRAME)
    expect(s.ticks).toEqual([-5, 0, 5, 10, 15])
    expect(s.y(15)).toBe(10)
    expect(s.y(-5)).toBe(110)
    expect(s.y(0)).toBe(85)
    expect([s.x(0), s.x(1), s.x(2)]).toEqual([10, 60, 110])
  })

  it('keeps zero in view when every day is a gain, and a flat line has a range', () => {
    expect(scalesOf([point(3), point(4)], FRAME).ticks).toEqual([0, 1, 2, 3, 4])
    expect(scalesOf([point(0), point(0)], FRAME).ticks).toEqual([0, 0.1])
    // one day alone sits in the middle
    expect(scalesOf([point(2)], FRAME).x(0)).toBe(60)
  })

  it('picks a step that gives about four lines', () => {
    expect([0.3, 4, 9, 40, 180].map(niceStep)).toEqual([0.1, 1, 2, 10, 50])
  })

  it('draws a line through the days that have a value, starting again after a gap', () => {
    const points = [point(0, 0), point(10, null), point(0, 10), point(10, 0)]
    const s = scalesOf(points, FRAME)
    const second = pathOf(
      points.map((p) => p.benchmark_pct),
      s,
    )
    expect(second.match(/M/g)).toHaveLength(2)
    expect(second.match(/L/g)).toHaveLength(1)
    expect(pathOf([], s)).toBe('')
  })

  it('finds the day nearest the pointer', () => {
    const s = scalesOf([point(0), point(1), point(2)], FRAME)
    expect([0, 34, 36, 500].map((x) => nearest(3, x, s))).toEqual([0, 0, 1, 2])
  })
})
