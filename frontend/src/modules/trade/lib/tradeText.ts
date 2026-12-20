import { fmtDate, fmtIstTime } from '../../../core/lib/format'
import type { ExitReason, FillQuality, HintKind } from '../types'

/** a time of day, with its date when that is not the day the reader expects: a trade held
 * overnight closes on another day than it opened */
export function timeOn(ts: number, expected: number): string {
  const day = fmtDate(ts)
  return day === fmtDate(expected) ? fmtIstTime(ts) : `${day.slice(0, 5)} ${fmtIstTime(ts)}`
}

/** How a paper trade ended, as the Trade page words it. */
export const REASON_TEXT: Record<ExitReason, string> = {
  TARGET: 'Target',
  STOP: 'Stop',
  SQUARE_OFF: 'Square-off',
  MANUAL: 'Manual',
  EXPIRY: 'Expiry',
  DELIVERY: 'Before delivery',
  MARGIN_CALL: 'Margin call',
}

/** The badge for an exit that was not filled on a live price (spec §4). */
export const QUALITY_TEXT: Record<
  Exclude<FillQuality, 'live'>,
  { label: string; title: string }
> = {
  after_gap: {
    label: 'after gap',
    title: 'The feed was down; this exit used the first price after it came back.',
  },
  stale: {
    label: 'stale price',
    title: 'Closed while the feed was down or the app was off, at the last price it had.',
  },
}

/** a trade hint's words and badge colours (E64) */
export const HINT_TEXT: Record<HintKind, string> = {
  BOOK_PROFIT: 'Book profit',
  CUT_LOSS: 'Cut loss',
  HOLD: 'Hold',
}

export const HINT_STYLE: Record<HintKind, string> = {
  BOOK_PROFIT: 'border-bull/60 bg-bull/20 text-bull',
  CUT_LOSS: 'border-bear/60 bg-bear/20 text-bear',
  HOLD: 'border-accent/50 bg-accent/15 text-accent',
}

/** the hint badge's shape, with `HINT_STYLE` for its colours: bold and bordered, to stand out */
export const HINT_BADGE =
  'inline-block whitespace-nowrap rounded border px-1.5 font-sans text-[12px] font-semibold leading-[18px]'
