import type { Theme } from '../../core/theme/useTheme'
import type { OptionLineOut } from './types'

/* The expiry week's chart of the middle strikes (E89): its colours and its readings. */

type Rgb = readonly [number, number, number]

/** one blue from the lowest strike to the highest, every step readable on the theme's panel */
const RAMP: Record<Theme, readonly [Rgb, Rgb, Rgb]> = {
  dark: [
    [222, 236, 255],
    [116, 170, 255],
    [44, 102, 214],
  ],
  light: [
    [104, 160, 240],
    [37, 99, 235],
    [12, 36, 97],
  ],
}

/** `n` colours in strike order, as the canvas takes them */
export function strikeColours(n: number, theme: Theme): string[] {
  const [low, mid, high] = RAMP[theme]
  return Array.from({ length: n }, (_, i) => {
    const x = n < 2 ? 0 : (i / (n - 1)) * 2
    const [a, b, f] = x <= 1 ? [low, mid, x] : [mid, high, x - 1]
    const mix = (k: 0 | 1 | 2) => String(Math.round(a[k] + (b[k] - a[k]) * f))
    return `rgb(${mix(0)}, ${mix(1)}, ${mix(2)})`
  })
}

export interface Reading {
  price: number | null
  /** % since the first price shown */
  change: number | null
}

/** a strike's price at a moment (its last candle by then; null: its newest) and its change
 * since the chart's start */
export function readingAt(line: OptionLineOut, ms: number | null): Reading {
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
