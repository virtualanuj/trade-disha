import type { PaperTradeOut } from '../../types'
import { instrumentLabel } from '../../../../core/lib/direction'
import { useTradeStore } from '../../store'
import { ChartIcon } from '../../../../core/components/Icons/Icons'

/** The chart icon on a trade's row (E74): opens the trade's chart drawer (`TradeChart`). */
export function TradeChartButton({ trade }: { trade: PaperTradeOut }) {
  const show = useTradeStore((s) => s.showTradeChart)
  return (
    <button
      type="button"
      className="mr-1 inline-flex items-center rounded border border-border px-1.5 py-1 align-middle text-fg-muted hover:text-fg"
      aria-label={`Chart of ${trade.index} ${instrumentLabel(trade)}`}
      title="Chart of this trade"
      data-testid={`trade-chart-button-${trade.id}`}
      onClick={() => {
        show(trade.id)
      }}
    >
      <ChartIcon />
    </button>
  )
}
