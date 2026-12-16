import type { Time, UTCTimestamp } from 'lightweight-charts'

const IST_OFFSET_S = 5.5 * 3600

/** lightweight-charts renders times as UTC; shift so the axis reads IST. */
export function toTime(ms: number): UTCTimestamp {
  return (Math.floor(ms / 1000) + IST_OFFSET_S) as UTCTimestamp
}

/** The chart's time back to epoch ms, the inverse of `toTime`. */
export function fromTime(t: Time): number {
  return ((t as number) - IST_OFFSET_S) * 1000
}
