import type { ReactNode } from 'react'

/** The column left of the chart: its controls, then the legend (E52), so neither takes a
 * row above the chart. */
export function ChartSide({ side, children }: { side?: ReactNode; children?: ReactNode }) {
  return (
    <div
      className="flex w-24 shrink-0 flex-col gap-0.5 overflow-hidden px-2 py-1 text-[10px] leading-tight text-fg-muted"
      data-testid="chart-side"
    >
      {side ? <div className="mb-1.5">{side}</div> : null}
      {children}
    </div>
  )
}
