import type { BiasPoint } from '../../../core/api/types'
import type { HintChangeOut } from '../types'
import { trade } from '../test/fixtures'
import {
  BREAK_SLOTS,
  GAP_MS,
  atOrBefore,
  biasSegments,
  gapsIn,
  hintChanges,
  mergeBias,
  stackPins,
  trendOf,
  withLiveHint,
  withGapBreaks,
  withLive,
} from './tradePath'

const S = 1_000

describe('withLive (E74)', () => {
  const points = [
    { t: 10 * S, p: 100 },
    { t: 11 * S, p: 101 },
  ]

  it('adds a later price as a new point', () => {
    expect(withLive(points, 12 * S + 300, 102)).toEqual([...points, { t: 12 * S + 300, p: 102 }])
  })

  it('replaces the last point within the same second, and ignores an older price', () => {
    expect(withLive(points, 11 * S + 900, 105)).toEqual([points[0], { t: 11 * S + 900, p: 105 }])
    expect(withLive(points, 9 * S, 99)).toBe(points)
  })

  it('starts a path with no points and leaves it alone with no price', () => {
    expect(withLive([], 5 * S, 1)).toEqual([{ t: 5 * S, p: 1 }])
    expect(withLive(points, null, null)).toBe(points)
  })
})

describe('gaps (E74)', () => {
  const points = [
    { t: 0, p: 1 },
    { t: 30 * S, p: 2 },
    { t: 30 * S + GAP_MS + 1, p: 3 }, // more than a minute with no tick
    { t: 30 * S + GAP_MS + 2 * S, p: 4 },
  ]

  it('finds every stretch of more than a minute with no tick', () => {
    expect(gapsIn(points)).toEqual([{ from: 30 * S, to: 30 * S + GAP_MS + 1 }])
    expect(gapsIn(points.slice(0, 2))).toEqual([])
  })

  it('breaks the line at the last tick before a gap, with empty room across it', () => {
    const [first, last, ...rest] = withGapBreaks(points)
    expect(first).toEqual({ t: 0, p: 1 })
    expect(last).toEqual({ t: 30 * S, p: 2, ends: true })
    expect(rest.slice(-2)).toEqual(points.slice(2))
    const room = rest.slice(0, -2)
    expect(room).toHaveLength(BREAK_SLOTS)
    expect(room.every((x) => x.p === undefined)).toBe(true)
    // each in a second of its own, between the two ticks, as the chart needs
    const seconds = [last, ...room, rest.at(-2)].map((x) => Math.floor((x?.t ?? 0) / S))
    expect(new Set(seconds).size).toBe(seconds.length)
    expect(seconds).toEqual([...seconds].sort((a, b) => a - b))
  })

  it('draws a lone tick between two gaps as a short dash, which a point alone would not be', () => {
    const lone = { t: 10 * 60 * S, p: 5 }
    const slots = withGapBreaks([{ t: 0, p: 1 }, lone, { t: 20 * 60 * S, p: 2 }])
    const i = slots.findIndex((x) => x.t === lone.t)
    expect(slots[i]).toEqual(lone) // its line is drawn, as far as the next slot
    expect(slots[i + 1]).toEqual({ t: lone.t + S, p: 5, ends: true })
    expect(slots.slice(i + 2, -1).every((x) => x.p === undefined)).toBe(true)
    const seconds = slots.map((x) => Math.floor(x.t / S))
    expect(seconds).toEqual([...new Set(seconds)].sort((a, b) => a - b))
  })

  it('leaves a path with no gap as it is', () => {
    expect(withGapBreaks(points.slice(0, 2))).toEqual(points.slice(0, 2))
  })
})

describe('trendOf (E74)', () => {
  const at = (sec: number, p: number) => ({ t: sec * S, p })

  it('is the move over the last minute, the trade’s way or against it', () => {
    const points = [at(0, 100), at(30, 102), at(60, 103), at(90, 101), at(120, 99)]
    // 0: nothing before; 30 vs 0 up; 60 vs 0 up; 90 vs 30 down; 120 vs 60 down
    expect(trendOf(points, 1)).toEqual(['flat', 'with', 'with', 'against', 'against'])
    expect(trendOf(points, -1)).toEqual(['flat', 'against', 'against', 'with', 'with']) // a put
  })

  it('looks back a minute, not one step: a dip inside a rising minute stays green', () => {
    const points = [at(0, 100), at(20, 105), at(40, 104), at(59, 106)]
    expect(trendOf(points, 1)).toEqual(['flat', 'with', 'with', 'with'])
  })

  it('keeps the last trend through no change, and is empty for no points', () => {
    expect(trendOf([at(0, 100), at(10, 101), at(80, 101)], 1)).toEqual(['flat', 'with', 'with'])
    expect(trendOf([], 1)).toEqual([])
  })
})

describe('atOrBefore (E74)', () => {
  const points = [
    { t: 10, p: 1 },
    { t: 20, p: 2 },
    { t: 30, p: 3 },
  ]

  it('is the last point at or before a moment', () => {
    expect(atOrBefore(points, 25)).toEqual({ t: 20, p: 2 })
    expect(atOrBefore(points, 30)).toEqual({ t: 30, p: 3 })
    expect(atOrBefore(points, 99)).toEqual({ t: 30, p: 3 })
    expect(atOrBefore(points, 5)).toBeUndefined()
    expect(atOrBefore([], 5)).toBeUndefined()
  })
})

describe('hintChanges (E74)', () => {
  const h = (sec: number, hint: HintChangeOut['hint'], reason = 'r'): HintChangeOut => ({
    ts: sec * S,
    hint,
    reason,
    price: 100,
  })

  it('keeps a hint only where it differs from the one before', () => {
    const hints = [
      h(1, 'HOLD', 'Bias backs it'),
      h(2, 'HOLD', 'Stop 85'), // the same hint, a new reason: not shown again
      h(3, 'BOOK_PROFIT'),
      h(4, 'BOOK_PROFIT'),
      h(5, 'HOLD'),
      h(6, 'CUT_LOSS'),
    ]
    expect(hintChanges(hints).map((x) => [x.ts, x.hint])).toEqual([
      [1 * S, 'HOLD'],
      [3 * S, 'BOOK_PROFIT'],
      [5 * S, 'HOLD'],
      [6 * S, 'CUT_LOSS'],
    ])
    expect(hintChanges([])).toEqual([])
  })

  it('adds an open trade’s live hint when it changes, at the moment it first showed', () => {
    const hints = [h(1, 'HOLD')]
    const live = { ...trade, hint: 'BOOK_PROFIT' as const, hint_ts: 9 * S, hint_reason: 'Near' }
    const added = withLiveHint(hints, live)
    expect(added.map((x) => [x.ts, x.hint, x.reason])).toEqual([
      [1 * S, 'HOLD', 'r'],
      [9 * S, 'BOOK_PROFIT', 'Near'],
    ])
    // a later frame with the same hint and a new reason: kept where it first showed
    expect(withLiveHint(added, { ...live, hint_ts: 12 * S, hint_reason: 'Past 80%' })).toBe(added)
    expect(withLiveHint(hints, { ...live, hint: 'HOLD', hint_ts: 9 * S })).toBe(hints)
    expect(withLiveHint(hints, { ...live, hint_ts: 1 * S })).toBe(hints) // not newer
    expect(withLiveHint(hints, { ...live, hint: null, hint_ts: null })).toBe(hints)
    expect(withLiveHint([], live)).toHaveLength(1)
  })
})

describe('stackPins (E74)', () => {
  it('keeps pills apart: one row while they are far apart, another where they would overlap', () => {
    expect(stackPins([0, 100, 200])).toEqual([0, 0, 0])
    expect(stackPins([0, 40, 90, 130])).toEqual([0, 1, 0, 1])
    expect(stackPins([0, 10, 20])).toEqual([0, 1, 2])
  })

  it('answers in the order asked, whatever the order of x', () => {
    expect(stackPins([90, 0, 40])).toEqual([0, 0, 1])
    expect(stackPins([])).toEqual([])
  })
})

describe('the bias bar (E74)', () => {
  const M = 60 * S
  const pt = (t: number, bias: number, label: BiasPoint['label'] = 'Neutral'): BiasPoint => ({
    t,
    bias,
    label,
    strength: Math.round(Math.abs(bias) * 100),
  })

  it('holds each minute from its close to the next close, cut to the window', () => {
    const points = [pt(0, 0.5, 'Bullish'), pt(M, 0.1), pt(2 * M, -0.4, 'Bearish')]
    const segs = biasSegments(points, M + 30 * S, 3 * M + 20 * S)
    expect(segs.map((s) => [s.from, s.to, s.point.bias])).toEqual([
      [M + 30 * S, 2 * M, 0.5], // in force at the start of the window
      [2 * M, 3 * M, 0.1],
      [3 * M, 3 * M + 20 * S, -0.4], // the last runs to the end
    ])
  })

  it('drops minutes outside the window and never paints across a long silence', () => {
    const points = [pt(-5 * M, 0.9, 'Bullish'), pt(0, 0.3, 'Bullish'), pt(10 * M, -0.3, 'Bearish')]
    const segs = biasSegments(points, 30 * S, 20 * M)
    expect(segs.map((s) => [s.from, s.to])).toEqual([
      [M, 3 * M], // at most two minutes after its close
      [11 * M, 13 * M],
    ])
  })

  it('is empty with no points or no window', () => {
    expect(biasSegments([], 0, M)).toEqual([])
    expect(biasSegments([pt(0, 0.4)], 2 * M, 2 * M)).toEqual([])
  })

  it('merges the live minutes into the loaded ones by minute, the live one winning', () => {
    const merged = mergeBias([pt(0, 0.1), pt(M, 0.2)], [pt(M, 0.3), pt(2 * M, 0.4)])
    expect(merged.map((p) => [p.t, p.bias])).toEqual([
      [0, 0.1],
      [M, 0.3],
      [2 * M, 0.4],
    ])
  })
})
