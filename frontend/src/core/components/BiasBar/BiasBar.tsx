import { memo, useState } from 'react'

import type { BiasPoint } from '../../api/types'
import { biasAlpha } from '../../lib/biasBar'
import { biasHoverText, fmtIstTime, fmtSigned, labelColour } from '../../lib/format'

export const BAR_TOP = 4 // px from the chart's top to the bias bar
export const BAR_H = 14 // the bias bar's height, room for a stamped number
const STAMP_GAP = 36 // px a stamp needs from the last one shown

/** A stretch of the bias bar placed over a chart, in px. */
export interface Bar {
  key: string
  x0: number
  x1: number
  point: BiasPoint
  /** its number is stamped on the bar: it moved enough from the last stamped (`biasStamps`) */
  stamp: boolean
}

/** the stamps there is room for: each `STAMP_GAP` px or more after the last one shown */
function roomy(bars: Bar[]): Bar[] {
  let last = -Infinity
  return bars.filter((b) => {
    if (!b.stamp || b.x0 - last < STAMP_GAP) return false
    last = b.x0
    return true
  })
}

/** a bias label's bar colour, whole class names so the stylesheet has them */
const BAR_TONE: Record<BiasPoint['label'], string> = {
  Bullish: 'bg-bull',
  Neutral: 'bg-neutral',
  Bearish: 'bg-bear',
}

/** The market's bias along the top of the chart: each minute's colour by its label, deeper
 * the larger the bias, its number stamped where it has moved 0.10; hovering a stretch shows
 * its value. Drawn again only when its stretches move, not with the chart's crosshair. */
export const BiasBar = memo(function BiasBar({
  bars,
  clipLeft = 0,
  clipRight = 0,
}: {
  /** x in px from the chart's left edge */
  bars: Bar[]
  /** px kept clear at each side, the price scales', so a stretch scrolled out of the plot
   * never lies over them */
  clipLeft?: number
  clipRight?: number
}) {
  const [tip, setTip] = useState<{ x: number; point: BiasPoint } | null>(null)
  return (
    <div
      className="pointer-events-none absolute inset-x-0 top-0 z-10"
      style={{ height: BAR_TOP + BAR_H }}
      data-testid="bias-bar"
    >
      <div
        className="absolute top-0 overflow-hidden"
        style={{ left: clipLeft, right: clipRight, height: BAR_TOP + BAR_H }}
        data-testid="bias-bar-plot"
      >
        {bars.map((b) => (
          <div
            key={b.key}
            className={`pointer-events-auto absolute ${BAR_TONE[b.point.label]}`}
            style={{
              left: b.x0 - clipLeft,
              width: b.x1 - b.x0,
              top: BAR_TOP,
              height: BAR_H,
              opacity: biasAlpha(b.point.bias),
            }}
            aria-label={biasHoverText(b.point)}
            data-testid="bias-seg"
            data-x0={b.x0}
            data-x1={b.x1}
            data-label={b.point.label}
            onMouseEnter={() => {
              setTip({ x: (b.x0 + b.x1) / 2, point: b.point })
            }}
            onMouseLeave={() => {
              setTip(null)
            }}
          />
        ))}
        {roomy(bars).map((b) => (
          <span
            key={`stamp-${b.key}`}
            className="pointer-events-none absolute font-mono text-[10px] font-semibold text-fg"
            style={{
              left: b.x0 - clipLeft + 2,
              top: BAR_TOP,
              lineHeight: `${String(BAR_H)}px`,
              textShadow: '0 0 2px var(--bg), 0 0 2px var(--bg)',
            }}
            data-testid="bias-stamp"
            data-x={b.x0}
          >
            {fmtSigned(b.point.bias, 2)}
          </span>
        ))}
      </div>
      {tip ? (
        <div
          data-testid="bias-bar-tip"
          className={`absolute -translate-x-1/2 whitespace-nowrap rounded border border-border bg-bg-elev px-2 py-0.5 text-[12px] font-medium shadow-md ${labelColour(tip.point.label)}`}
          style={{ left: tip.x, top: BAR_TOP + BAR_H + 4 }}
        >
          {fmtIstTime(tip.point.t + 60_000)} · {biasHoverText(tip.point)}
        </div>
      ) : null}
    </div>
  )
})
