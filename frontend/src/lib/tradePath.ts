import type { BiasPoint, HintChangeOut, PaperTradeOut, PathPointOut } from '../api/types'

/** The trade chart's Underlying and Hints boxes (E74), remembered in this browser; both
 * shown unless turned off. */
export const SHOW_UNDERLYING_KEY = 'tradedisha.tradeChartUnderlying'
export const SHOW_HINTS_KEY = 'tradedisha.tradeChartHints'
export const asShown = (v: unknown): boolean => v !== false

/** More than this with no tick (a strike gone from the chain's window, a feed gap) breaks a
 * trade chart's line rather than drawing across it (E74). */
export const GAP_MS = 60_000

/** A point on a trade's chart, or (no `p`) where its line breaks. */
export interface PathSlot {
  t: number
  p?: number
}

const second = (ms: number) => Math.floor(ms / 1000)

/** The path with the live price added: a new point once a later second starts, the last
 * point replaced within its second, an older or missing price ignored. */
export function withLive(
  points: PathPointOut[],
  t: number | null | undefined,
  p: number | null | undefined,
): PathPointOut[] {
  if (t == null || p == null) return points
  const last = points.at(-1)
  if (last === undefined) return [{ t, p }]
  if (t <= last.t) return points
  if (second(t) === second(last.t)) return [...points.slice(0, -1), { t, p }]
  return [...points, { t, p }]
}

/** Every stretch longer than `gapMs` with no tick, from the tick before it to the one after. */
export function gapsIn(points: PathPointOut[], gapMs = GAP_MS): { from: number; to: number }[] {
  const out: { from: number; to: number }[] = []
  for (let i = 1; i < points.length; i++) {
    const a = points[i - 1]
    const b = points[i]
    if (a && b && b.t - a.t > gapMs) out.push({ from: a.t, to: b.t })
  }
  return out
}

/** The path with a break (a slot with no price) a second after the last tick before each
 * gap, so the chart leaves the gap empty. */
export function withGapBreaks(points: PathPointOut[], gapMs = GAP_MS): PathSlot[] {
  const out: PathSlot[] = []
  points.forEach((pt, i) => {
    const prev = points[i - 1]
    if (prev && pt.t - prev.t > gapMs) out.push({ t: (second(prev.t) + 1) * 1000 })
    out.push(pt)
  })
  return out
}

/** How the underlying is moving for the trade at a point: its way (towards the target),
 * against it (towards the stop), or not yet known. */
export type Trend = 'with' | 'against' | 'flat'

/** Each point's trend over the `windowMs` before it (E74): `up` is the trade's way (+1 for
 * a call or long future, the underlying rising; -1 for a put or short future). A point with
 * no earlier price in the window compares with the first; no change keeps the last trend,
 * and before any change it is `flat`. */
export function trendOf(points: PathPointOut[], up: 1 | -1, windowMs = GAP_MS): Trend[] {
  const out: Trend[] = []
  let j = 0 // the first point inside the window
  let last: Trend = 'flat'
  for (const [i, pt] of points.entries()) {
    while (j < i && (points[j + 1]?.t ?? Infinity) <= pt.t - windowMs) j++
    const ref = points[j]
    const move = ref === undefined ? 0 : up * (pt.p - ref.p)
    if (move > 0) last = 'with'
    else if (move < 0) last = 'against'
    out.push(last)
  }
  return out
}

/** The last point at or before `t`, by binary search; undefined before the first. */
export function atOrBefore(points: PathPointOut[], t: number): PathPointOut | undefined {
  let lo = 0
  let hi = points.length - 1
  let found: PathPointOut | undefined
  while (lo <= hi) {
    const mid = (lo + hi) >> 1
    const pt = points[mid]
    if (pt === undefined) break
    if (pt.t <= t) {
      found = pt
      lo = mid + 1
    } else {
      hi = mid - 1
    }
  }
  return found
}

/** The hints to mark on a trade's chart (E74): each change of hint, a run of the same hint
 * shown once (a new reason alone is not a change). */
export function hintChanges(hints: HintChangeOut[]): HintChangeOut[] {
  return hints.filter((x, i) => x.hint !== hints[i - 1]?.hint)
}

/** The hint history with an open trade's live hint added, at the moment it first showed: only
 * when it differs from the last one and is newer than it, so a later frame carrying the same
 * hint (a new reason) never moves or repeats it. */
export function withLiveHint(
  hints: HintChangeOut[],
  live: Pick<PaperTradeOut, 'hint' | 'hint_ts' | 'hint_reason' | 'ltp'>,
): HintChangeOut[] {
  if (!live.hint || live.hint_ts == null) return hints
  const last = hints.at(-1)
  if (last && (live.hint_ts <= last.ts || last.hint === live.hint)) return hints
  return [
    ...hints,
    { ts: live.hint_ts, hint: live.hint, reason: live.hint_reason ?? '', price: live.ltp ?? 0 },
  ]
}

/** The row each hint pill sits in above a trade's chart (E74), so none overlaps another:
 * by x from the left, each takes the first row whose last pill ends `minGap` px before it.
 * `xs` are the pills' centres, in any order; the rows come back in the same order. */
export function stackPins(xs: number[], minGap = 84): number[] {
  const order = xs.map((x, i) => ({ x, i })).sort((a, b) => a.x - b.x)
  const lastX: number[] = []
  const rows = new Array<number>(xs.length).fill(0)
  for (const { x, i } of order) {
    let row = lastX.findIndex((l) => x - l >= minGap)
    if (row === -1) row = lastX.length
    lastX[row] = x
    rows[i] = row
  }
  return rows
}

/** The trade chart's Bias box (E74), as the other two. */
export const SHOW_BIAS_KEY = 'tradedisha.tradeChartBias'

const MINUTE_MS = 60_000

/** A stretch of the bias bar: one minute's bias, from its close until the next close. */
export interface BiasSegment {
  from: number
  to: number
  point: BiasPoint
}

/** The bias bar over a trade's chart (E74): each minute's bias in force from its close (`t` is
 * the minute's start) to the next minute's close, at most `holdMs` (so a silent engine is not
 * painted across), cut to [from, to). `points` are oldest first. */
export function biasSegments(
  points: BiasPoint[],
  from: number,
  to: number,
  holdMs = 2 * MINUTE_MS,
): BiasSegment[] {
  const out: BiasSegment[] = []
  points.forEach((point, i) => {
    const close = point.t + MINUTE_MS
    const next = points[i + 1]
    const until = Math.min(next ? next.t + MINUTE_MS : to, close + holdMs)
    const a = Math.max(close, from)
    const b = Math.min(until, to)
    if (b > a) out.push({ from: a, to: b, point })
  })
  return out
}

/** The loaded bias minutes with the live ones added, one per minute (the live one wins),
 * oldest first. */
export function mergeBias(loaded: BiasPoint[], live: BiasPoint[]): BiasPoint[] {
  const byMinute = new Map(loaded.map((p) => [p.t, p]))
  for (const p of live) byMinute.set(p.t, p)
  return [...byMinute.values()].sort((a, b) => a.t - b.t)
}

/** How strongly a bias is painted: a quarter at zero, full at ±1. */
export function biasAlpha(bias: number): number {
  return 0.25 + 0.75 * Math.min(1, Math.abs(bias))
}

/** How far the bias must move from the last stamped number for the bar to stamp it again:
 * 0.10, ten points of strength (E74). */
export const BIAS_STAMP_MOVE = 0.1

/** Which minutes of the bias bar carry their number (E74): the first, then each whose bias,
 * as shown to two places, is `move` or more from the last one stamped. */
export function biasStamps(biases: number[], move = BIAS_STAMP_MOVE): boolean[] {
  const step = Math.round(move * 100)
  let last: number | undefined
  return biases.map((b) => {
    const shown = Math.round(b * 100)
    if (last !== undefined && Math.abs(shown - last) < step) return false
    last = shown
    return true
  })
}
