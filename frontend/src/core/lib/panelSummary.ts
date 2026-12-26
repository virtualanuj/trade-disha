import type { BiasOut, CandleOut, SignalBriefOut, SignalOut } from '../api/types'
import { instrumentLabel } from './direction'
import { countdown, fmtPrice } from './format'

/** One line per panel, shown on its title bar while it is minimised. Unknowns read "—". */

/** the bias panel: strength, then label */
export function biasSummary(bias: BiasOut | undefined): string {
  return bias ? `${String(bias.strength)} ${bias.label}` : '—'
}

/** the signal card: instrument, entry and time left; `now` is market time (`useMarketNow`) */
export function signalSummary(signal: SignalOut | undefined, now: number): string {
  if (!signal) return 'No signal'
  return `${instrumentLabel(signal)} · entry ${fmtPrice(signal.entry_price)} · ${countdown(signal.expires_at, now)} left`
}

/** the price chart: the last candle's close */
export function chartSummary(candles: CandleOut[]): string {
  const last = candles.at(-1)
  return last ? `last ${fmtPrice(last.c)}` : '—'
}

/** the signal history: today's signals for `index`; the shadow rule's, and those the entry
 * ceiling held back, counted apart */
export function historySummary(signals: SignalBriefOut[], index: string): string {
  const mine = signals.filter((s) => s.index === index)
  const over = mine.filter((s) => s.above_ceiling).length
  const shadow = mine.filter((s) => s.shadow).length - over
  return (
    `${String(mine.length - shadow - over)} today` +
    (shadow ? ` · ${String(shadow)} shadow` : '') +
    (over ? ` · ${String(over)} over limit` : '')
  )
}
