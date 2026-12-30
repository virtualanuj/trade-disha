import { useState, type MouseEvent } from 'react'

import { fmtDate, fmtSigned } from '../../../../core/lib/format'
import { nearest, pathOf, scalesOf, type Frame, type ReturnPoint } from '../../lib/returnChart'

interface Props {
  points: readonly ReturnPoint[]
  /** the first line's name, and the second's; empty: there is no second */
  name: string
  compared: string
}

const FRAME: Frame = { width: 760, height: 280, left: 44, right: 112, top: 14, bottom: 26 }

const pct = (v: number | null): string => (v === null ? '—' : `${fmtSigned(v, 2)}%`)

/**
 * Two returns over the same days on one axis of per cent (spec §30.7): the portfolio's, and
 * the index's it is compared with, dashed. Each is named at its end and in the legend, and the
 * day under the pointer is read out beside the plot's top.
 */
export function ReturnChart({ points, name, compared }: Props) {
  const [at, setAt] = useState<number | null>(null)
  const s = scalesOf(points, FRAME)
  const second = compared !== '' && points.some((p) => p.benchmark_pct !== null)
  const last = points.at(-1)
  const lastSecond = points.filter((p) => p.benchmark_pct !== null).at(-1)
  const shown = at !== null && at < points.length ? points[at] : undefined
  const move = (e: MouseEvent<SVGSVGElement>) => {
    const box = e.currentTarget.getBoundingClientRect()
    if (box.width === 0) return
    setAt(nearest(points.length, ((e.clientX - box.left) / box.width) * FRAME.width, s))
  }
  // the two names at the lines' ends, kept from sitting on each other
  const endY = last ? s.y(last.pct) : 0
  let secondY = lastSecond?.benchmark_pct == null ? 0 : s.y(lastSecond.benchmark_pct)
  if (Math.abs(secondY - endY) < 24) secondY = endY + (secondY >= endY ? 24 : -24)
  const right = FRAME.width - FRAME.right
  return (
    <figure className="flex flex-col gap-1" data-testid="return-chart">
      <figcaption className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs">
        <span className="inline-flex items-center gap-1.5">
          <span className="h-0.5 w-4 bg-accent" aria-hidden="true" />
          {name}
        </span>
        {second ? (
          <span className="inline-flex items-center gap-1.5">
            <span className="w-4 border-t-2 border-dashed border-compared" aria-hidden="true" />
            {compared}
          </span>
        ) : null}
        <span
          className="ml-auto font-mono text-fg-muted"
          aria-live="polite"
          data-testid="return-at"
        >
          {shown
            ? `${fmtDate(shown.day)} · ${name} ${pct(shown.pct)}${
                second ? ` · ${compared} ${pct(shown.benchmark_pct)}` : ''
              }`
            : 'Since the first day shown'}
        </span>
      </figcaption>
      <svg
        viewBox={`0 0 ${String(FRAME.width)} ${String(FRAME.height)}`}
        className="w-full text-fg-muted"
        role="img"
        aria-label={`${name}${second ? ` and ${compared}` : ''}: return in per cent, by day`}
        onMouseMove={move}
        onMouseLeave={() => {
          setAt(null)
        }}
      >
        {s.ticks.map((t) => (
          <g key={t}>
            <line
              x1={FRAME.left}
              x2={right}
              y1={s.y(t)}
              y2={s.y(t)}
              stroke="currentColor"
              strokeOpacity={t === 0 ? 0.6 : 0.18}
              strokeWidth={1}
            />
            <text
              x={FRAME.left - 6}
              y={s.y(t) + 3.5}
              textAnchor="end"
              fontSize={9}
              fill="currentColor"
            >
              {t}%
            </text>
          </g>
        ))}
        {points.length > 0 ? (
          <>
            <text x={FRAME.left} y={FRAME.height - 6} fontSize={9} fill="currentColor">
              {fmtDate(points[0]?.day)}
            </text>
            {points.length > 1 ? (
              <text
                x={right}
                y={FRAME.height - 6}
                textAnchor="end"
                fontSize={9}
                fill="currentColor"
              >
                {fmtDate(last?.day)}
              </text>
            ) : null}
          </>
        ) : null}
        {second ? (
          <path
            d={pathOf(
              points.map((p) => p.benchmark_pct),
              s,
            )}
            fill="none"
            stroke="var(--compared)"
            strokeWidth={2}
            strokeDasharray="5 4"
            strokeLinejoin="round"
          />
        ) : null}
        <path
          d={pathOf(
            points.map((p) => p.pct),
            s,
          )}
          fill="none"
          stroke="var(--accent)"
          strokeWidth={2}
          strokeLinejoin="round"
          strokeLinecap="round"
        />
        {points.length === 1 && last ? (
          <circle cx={s.x(0)} cy={s.y(last.pct)} r={4} fill="var(--accent)" />
        ) : null}
        {last ? (
          <text x={right + 8} y={endY + 4} fontSize={9} className="fill-fg">
            {name} {pct(last.pct)}
          </text>
        ) : null}
        {second && lastSecond ? (
          <text x={right + 8} y={secondY + 4} fontSize={9} className="fill-fg">
            {compared} {pct(lastSecond.benchmark_pct)}
          </text>
        ) : null}
        {shown && at !== null ? (
          <g pointerEvents="none">
            <line
              x1={s.x(at)}
              x2={s.x(at)}
              y1={FRAME.top}
              y2={FRAME.height - FRAME.bottom}
              stroke="currentColor"
              strokeOpacity={0.5}
              strokeWidth={1}
            />
            {shown.benchmark_pct !== null && second ? (
              <circle
                cx={s.x(at)}
                cy={s.y(shown.benchmark_pct)}
                r={4}
                fill="var(--compared)"
                stroke="var(--bg-elev)"
                strokeWidth={2}
              />
            ) : null}
            <circle
              cx={s.x(at)}
              cy={s.y(shown.pct)}
              r={4}
              fill="var(--accent)"
              stroke="var(--bg-elev)"
              strokeWidth={2}
            />
          </g>
        ) : null}
      </svg>
    </figure>
  )
}
