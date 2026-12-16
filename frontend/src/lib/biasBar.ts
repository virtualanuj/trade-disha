import type { BiasPoint } from '../api/types'

/** The bias bar along the top of a chart (E74 on a trade's chart, E75 on the price chart):
 * each stretch coloured by its label, deeper the larger the bias, its number stamped where it
 * has moved enough. */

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

const MINUTE_MS = 60_000

/** A run of the price chart's bars that show the same minute's bias. */
export interface BiasRun {
  /** the first and last bars' times, epoch ms */
  first: number
  last: number
  point: BiasPoint
}

/** The price chart's bias bar (E75): each bar's bias is the latest minute recorded within it
 * (its own minute for a 1-minute bar, the minute it is in for a shorter one, the newest so far
 * for a 5-minute bar), and bars in a row that show the same minute make one run. `barTimes`
 * are oldest first; a bar with no bias starts none. */
export function biasRuns(barTimes: number[], barMs: number, bias: BiasPoint[]): BiasRun[] {
  const byMinute = new Map(bias.map((p) => [p.t, p]))
  const out: BiasRun[] = []
  let run: BiasRun | undefined
  for (const t of barTimes) {
    let point: BiasPoint | undefined
    const from = Math.floor(t / MINUTE_MS) * MINUTE_MS
    for (let m = Math.floor((t + barMs - 1) / MINUTE_MS) * MINUTE_MS; m >= from; m -= MINUTE_MS) {
      point = byMinute.get(m)
      if (point) break
    }
    if (point && run?.point === point) {
      run.last = t
    } else {
      run = point ? { first: t, last: t, point } : undefined
      if (run) out.push(run)
    }
  }
  return out
}

/** The price chart's Bias box (E75), remembered in this browser: on unless turned off. */
export const CHART_BIAS_KEY = 'tradedisha.chartBias'
export const asShowBias = (v: unknown): boolean => v !== false
