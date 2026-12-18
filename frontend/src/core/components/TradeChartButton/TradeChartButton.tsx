import type { PaperTradeOut } from '../../api/types'
import { instrumentLabel } from '../../lib/direction'
import { useMarketStore } from '../../state/store'
import { ChartIcon } from '../Icons/Icons'

/** The chart icon on a trade's row (E74): opens the trade's chart drawer (`TradeChart`). */
export function TradeChartButton({ trade }: { trade: PaperTradeOut }) {
  const show = useMarketStore((s) => s.showTradeChart)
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
