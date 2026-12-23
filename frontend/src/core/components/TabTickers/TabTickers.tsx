import { useState } from 'react'

import { fmtPrice, fmtSigned } from '../../lib/format'
import { isOld } from '../../lib/liveness'
import {
  atExtreme,
  EXTREME_HOLD_MS,
  FAMILY_TEXT,
  fastMove,
  heldExtreme,
  type Extreme,
  type FastMove,
  type Ticker,
  type Touch,
} from '../../lib/tickers'
import { useFlash } from '../../lib/useFlash'
import { PriceDot } from '../PriceDot/PriceDot'

/** Green up, red down, muted flat or unknown. */
function signColour(v: number | null): string {
  if (v == null || v === 0) return 'text-fg-muted'
  return v > 0 ? 'text-bull' : 'text-bear'
}

const EXTREME_RING: Record<Extreme, string> = {
  high: 'ring-bull bg-bull/10',
  low: 'ring-bear bg-bear/10',
}

/**
 * The open tab's tickers in the top bar: each one's price and day change, marked
 * when it touches the day's high or low (held for `EXTREME_HOLD_MS`), with a chip while it
 * makes a fast move. `now` is the market clock.
 */
export function TabTickers({ tickers, now }: { tickers: Ticker[]; now: number }) {
  if (tickers.length === 0) return null
  return (
    <div className="flex items-center gap-1.5" role="group" aria-label="Tickers">
      {tickers.map((t) => (
        <TickerBlock key={t.name} t={t} now={now} />
      ))}
    </div>
  )
}

/** One ticker: its price, change, and its day-high, day-low and fast-move marks. */
function TickerBlock({ t, now }: { t: Ticker; now: number }) {
  const touching = atExtreme(t)
  // the last touch, so the mark outlives a price that touches and falls back
  const [touch, setTouch] = useState<Touch | null>(null)
  if (touching !== null && (touch?.side !== touching || touch.ts !== now)) {
    setTouch({ side: touching, ts: now })
  }
  const extreme = touching ?? heldExtreme(touch, now)
  const move = fastMove(t)
  const flash = useFlash(t.ltp)
  const priceColour = flash === 'up' ? 'text-bull' : flash === 'down' ? 'text-bear' : 'text-fg'
  const stale = isOld(t.live)
  const range =
    t.dayHigh == null || t.dayLow == null
      ? ''
      : ` · day ${fmtPrice(t.dayLow)} – ${fmtPrice(t.dayHigh)}`
  return (
    <span
      className={`flex items-center gap-1.5 rounded-md bg-bg px-2 py-0.5 whitespace-nowrap ring-1 transition-colors ${
        extreme ? EXTREME_RING[extreme] : 'ring-transparent'
      }`}
      data-testid={`ticker-${t.name}`}
      data-extreme={extreme ?? undefined}
      data-stale={stale ? 'true' : undefined}
      title={`${t.name} (${t.source})${range}${t.live ? `; ${t.live.text}` : ''}`}
    >
      {t.live ? <PriceDot live={t.live} /> : null}
      {/* the dot keeps its full colour: red has to stand out beside an old price */}
      <span className={`flex items-center gap-1.5 ${stale ? 'opacity-50' : ''}`}>
        <span className="text-[11px] font-medium text-fg-muted">{t.name}</span>
        <span
          className={`font-mono text-sm font-semibold tabular-nums transition-colors duration-150 ${priceColour}`}
        >
          {fmtPrice(t.ltp)}
        </span>
        <span className={`font-mono tabular-nums ${signColour(t.changePct)}`}>
          {t.changePct == null ? '' : `${fmtSigned(t.changePct, 2)}%`}
        </span>
        {extreme ? <ExtremeBadge side={extreme} held={touching === null} /> : null}
        {move ? <MoveChip name={t.name} move={move} family={t.family} /> : null}
      </span>
    </span>
  )
}

/** spelt out in full, so Tailwind sees each class */
const BADGE: Record<Extreme, { at: string; held: string }> = {
  high: { at: 'border border-bull bg-bull text-bg', held: 'border border-bull text-bull' },
  low: { at: 'border border-bear bg-bear text-bg', held: 'border border-bear text-bear' },
}

/** "Day high" / "Day low": solid while the price is there, outlined while it is held. */
function ExtremeBadge({ side, held }: { side: Extreme; held: boolean }) {
  const cls = BADGE[side][held ? 'held' : 'at']
  return (
    <span
      className={`rounded px-1 text-[10px] leading-4 font-semibold uppercase ${cls}`}
      title={
        held
          ? `Touched the day's ${side} in the last ${String(EXTREME_HOLD_MS / 1000)} s`
          : `At the day's ${side}`
      }
    >
      {side === 'high' ? 'Day high' : 'Day low'}
    </span>
  )
}

/** The fast move: tinted from the threshold, solid (and a double arrow) from twice it. */
function MoveChip({
  name,
  move,
  family,
}: {
  name: string
  move: FastMove
  family: Ticker['family']
}) {
  const up = move.dir === 'up'
  const arrow = up ? (move.strong ? '▲▲' : '▲') : move.strong ? '▼▼' : '▼'
  const cls = up
    ? move.strong
      ? 'bg-bull text-bg'
      : 'bg-bull/15 text-bull'
    : move.strong
      ? 'bg-bear text-bg'
      : 'bg-bear/15 text-bear'
  return (
    <span
      className={`rounded px-1.5 font-mono text-[11px] leading-4 font-semibold tabular-nums ${cls}`}
      data-testid={`fast-move-${name}`}
      data-strong={move.strong ? 'true' : 'false'}
      title={
        `Fast move: ${fmtSigned(move.pct, 2)}% in the last 5 minutes; ` +
        `fast from ${move.threshold.toFixed(2)}% for ${FAMILY_TEXT[family]}` +
        `, strong from ${(2 * move.threshold).toFixed(2)}%`
      }
    >
      {arrow} {fmtSigned(move.pct, 2)}% · 5m
    </span>
  )
}
