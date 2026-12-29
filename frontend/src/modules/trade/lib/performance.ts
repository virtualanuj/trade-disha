/* The Performance pane's choice of days (spec §8.18). */

export type PerformanceRange = '1M' | '3M' | '6M' | '1Y' | 'ALL'

export const RANGES: readonly { id: PerformanceRange; label: string; months: number | null }[] = [
  { id: '1M', label: '1 month', months: 1 },
  { id: '3M', label: '3 months', months: 3 },
  { id: '6M', label: '6 months', months: 6 },
  { id: '1Y', label: '1 year', months: 12 },
  { id: 'ALL', label: 'All', months: null },
]

/** the first day of a range that ends on `today` (ISO); null: every day there is */
export function rangeStart(range: PerformanceRange, today: string): string | null {
  const months = RANGES.find((r) => r.id === range)?.months ?? null
  if (months === null) return null
  const [y = 0, m = 1, d = 1] = today.split('-').map(Number)
  const from = new Date(Date.UTC(y, m - 1 - months, d))
  // a day the earlier month has not got (the 31st) is its last
  if (from.getUTCDate() !== d) from.setUTCDate(0)
  return from.toISOString().slice(0, 10)
}
