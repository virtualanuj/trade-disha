/* The geometry of a chart of returns over days (spec §30.7): pure, so it is tested as numbers. */

export interface ReturnPoint {
  day: string
  pct: number
  benchmark_pct: number | null
}

export interface Frame {
  width: number
  height: number
  left: number
  right: number
  top: number
  bottom: number
}

export interface Scales {
  /** a point's place across, by its index */
  x: (i: number) => number
  y: (pct: number) => number
  /** the grid's values, zero among them, lowest first */
  ticks: number[]
}

const STEPS = [0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100, 200, 500, 1000]

/** a step that gives about four lines over `span` */
export function niceStep(span: number): number {
  return STEPS.find((s) => span / s <= 5) ?? 2000
}

/** Both lines on one axis of per cent, zero always in view. */
export function scalesOf(points: readonly ReturnPoint[], f: Frame): Scales {
  const values = points.flatMap((p) =>
    p.benchmark_pct === null ? [p.pct] : [p.pct, p.benchmark_pct],
  )
  const low = Math.min(0, ...values)
  const high = Math.max(0, ...values)
  const step = niceStep(Math.max(high - low, 0.1))
  const from = Math.floor(low / step) * step
  const to = Math.max(Math.ceil(high / step) * step, from + step)
  const ticks: number[] = []
  for (let v = from; v <= to + step / 2; v += step) ticks.push(Math.round(v * 100) / 100)
  const across = f.width - f.left - f.right
  const down = f.height - f.top - f.bottom
  const last = Math.max(points.length - 1, 1)
  return {
    x: (i) => f.left + (points.length === 1 ? across / 2 : (i / last) * across),
    y: (pct) => f.top + ((to - pct) / (to - from)) * down,
    ticks,
  }
}

/** an SVG path through the points that have a value; a gap starts the line again */
export function pathOf(values: readonly (number | null)[], s: Scales): string {
  let d = ''
  let pen = false
  values.forEach((v, i) => {
    if (v === null) {
      pen = false
      return
    }
    d += `${pen ? 'L' : 'M'}${s.x(i).toFixed(1)},${s.y(v).toFixed(1)}`
    pen = true
  })
  return d
}

/** the point nearest a place across the plot */
export function nearest(count: number, x: number, s: Scales): number {
  let best = 0
  for (let i = 1; i < count; i++) {
    if (Math.abs(s.x(i) - x) < Math.abs(s.x(best) - x)) best = i
  }
  return best
}
