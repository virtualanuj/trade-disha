import type { Theme } from '../../core/theme/useTheme'
import type { LineOut } from './types'

/* The expiry week's chart of the middle strikes: its colours, its days and its
 * readings. */

/**
 * Ten colours, one a strike. The order is worked out so that neighbours, the last and the first
 * included, are the furthest apart, to normal and colour-blind eyes alike; ten is more than hue
 * alone can carry, so they differ in lightness too, and each line is named at its end.
 */
const COLOURS: Record<Theme, readonly string[]> = {
  dark: [
    '#1fc7b0',
    '#ff5a4f',
    '#e4a6ff',
    '#4cc94a',
    '#ffe14d',
    '#b98a5a',
    '#d9dde6',
    '#ff6fae',
    '#ff9838',
    '#a98bff',
  ],
  light: [
    '#8a5a2b',
    '#1f6fe0',
    '#e8690b',
    '#009e8a',
    '#b02fd0',
    '#c81e1e',
    '#2b3240',
    '#7a8a00',
    '#6b3fd4',
    '#dd3c86',
  ],
}

/** a colour per strike, ascending. It goes with the strike, not its place in the row, so a
 * strike keeps its own when a refresh moves the ten. */
export function strikeColours(strikes: readonly number[], theme: Theme): string[] {
  const palette = COLOURS[theme]
  const steps = strikes.slice(1).map((k, i) => k - (strikes[i] ?? 0))
  const step = Math.min(...steps.filter((s) => s > 0))
  return strikes.map((k, i) => {
    const at = Number.isFinite(step) ? Math.round(k / step) : i
    return palette[at % palette.length] ?? ''
  })
}

const MINUTE = 60_000
const DAY = 86_400_000
const IST = 5.5 * 3_600_000
/** past this time of day, IST, the last price of a day is its close (15:30 or 15:45 the end) */
const CLOSE_FROM = (15 * 60 + 25) * MINUTE
/** empty minutes drawn before the first day and between two, so each open stands clear */
const GAP_MINUTES = 20

const dayText = new Intl.DateTimeFormat('en-GB', {
  timeZone: 'Asia/Kolkata',
  weekday: 'short',
  day: '2-digit',
  month: '2-digit',
})

/** the IST day a moment is on, as a number that grows by one a day */
export const dayOf = (ms: number) => Math.floor((ms + IST) / DAY)

export interface ChartDay {
  day: number
  /** its first and last candle over all the lines, epoch ms */
  first: number
  last: number
  /** "Thu 17/12" */
  label: string
}

/** the days the lines have candles on, oldest first */
export function daysOf(lines: readonly LineOut[]): ChartDay[] {
  const days = new Map<number, ChartDay>()
  for (const { t } of lines) {
    for (const ms of t) {
      const day = dayOf(ms)
      const d = days.get(day)
      if (!d) {
        const label = dayText.format(new Date(ms)).replace(',', '')
        days.set(day, { day, first: ms, last: ms, label })
      } else {
        if (ms < d.first) d.first = ms
        if (ms > d.last) d.last = ms
      }
    }
  }
  return [...days.values()].sort((a, b) => a.day - b.day)
}

/** a line's candles of one day alone */
export function onDay<L extends LineOut>(line: L, day: number): L {
  const from = line.t.findIndex((ms) => dayOf(ms) === day)
  if (from < 0) return { ...line, t: [], o: [], h: [], l: [], c: [], v: [] }
  const after = line.t.findIndex((ms) => dayOf(ms) > day)
  const cut = <T>(xs: T[]) => xs.slice(from, after < 0 ? undefined : after)
  const { t, o, h, l, c, v } = line
  return { ...line, t: cut(t), o: cut(o), h: cut(h), l: cut(l), c: cut(c), v: cut(v) }
}

export interface Point {
  t: number
  price: number
}

/** one line's day: where it opened, its high and low, and where it closed */
export interface DayLevels {
  day: number
  open: Point
  high: Point
  low: Point
  close: Point
  /** the day is over, so `close` is its close and not only the newest price */
  over: boolean
}

/** Each day's open, high, low and close on a line, in day order. */
export function levelsOf(line: LineOut): DayLevels[] {
  const out: DayLevels[] = []
  line.t.forEach((t, i) => {
    const [o = 0, h = 0, l = 0, c = 0] = [line.o[i], line.h[i], line.l[i], line.c[i]]
    const day = dayOf(t)
    let d = out.at(-1)
    if (d?.day !== day) {
      if (d) d.over = true // another day has come since
      const open = { t, price: o }
      d = { day, open, high: { t, price: h }, low: { t, price: l }, close: open, over: false }
      out.push(d)
    }
    if (h > d.high.price) d.high = { t, price: h }
    if (l < d.low.price) d.low = { t, price: l }
    d.close = { t, price: c }
  })
  const last = out.at(-1)
  if (last && (last.close.t + IST) % DAY >= CLOSE_FROM) last.over = true
  return out
}

/** the empty minutes before the first day and between the days, epoch ms */
export function gapMinutes(days: readonly ChartDay[]): number[] {
  const minutes = Array.from({ length: GAP_MINUTES }, (_, i) => (i + 1) * MINUTE)
  const first = days[0]
  return [
    ...(first ? minutes.map((m) => first.first - m).reverse() : []),
    ...days.slice(0, -1).flatMap((d) => minutes.map((m) => d.last + m)),
  ]
}

/** the switch for the index's line, kept in this browser; on until turned off */
export const SHOW_INDEX_KEY = 'tradedisha.optionWeek.index'
export const asShowIndex = (v: unknown) => v !== false

export interface Reading {
  price: number | null
  /** % since the first price shown */
  change: number | null
}

/** a line's price at a moment (its last candle by then; null: its newest) and its change
 * since the chart's start */
export function readingAt(line: LineOut, ms: number | null): Reading {
  let i = line.t.length - 1
  if (ms !== null) {
    let lo = 0
    let hi = line.t.length
    while (lo < hi) {
      const m = (lo + hi) >> 1
      if ((line.t[m] ?? 0) <= ms) lo = m + 1
      else hi = m
    }
    i = lo - 1
  }
  const price = line.c[i] ?? null
  const first = line.o[0]
  return {
    price,
    change: price === null || !first ? null : ((price - first) / first) * 100,
  }
}
