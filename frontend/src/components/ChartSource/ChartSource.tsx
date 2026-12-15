import type { ChartSource as Source } from '../../lib/chartSource'

interface Props {
  value: Source
  /** the metal's spot symbol: XAUUSD or XAGUSD */
  spot: string
  /** the spot symbol has a price: until then the option is off and MCX is shown */
  spotReady: boolean
  onChange: (next: Source) => void
}

/** The bullion chart's source (E67): the MCX future from Upstox, or the metal's spot price
 * from cTrader. First in the chart's side column (E52), on MCX tabs only. */
export function ChartSource({ value, spot, spotReady, onChange }: Props) {
  const shown = value === 'spot' && spotReady ? 'spot' : 'mcx'
  return (
    <select
      aria-label="Chart source"
      className="mb-1 w-full rounded border border-border bg-bg-elev px-1 py-0.5 text-[11px] text-fg"
      value={shown}
      onChange={(e) => {
        onChange(e.target.value === 'spot' ? 'spot' : 'mcx')
      }}
    >
      <option value="mcx" title="The near-month MCX future, from Upstox">
        MCX · Upstox
      </option>
      <option
        value="spot"
        disabled={!spotReady}
        title={
          spotReady
            ? `${spot} spot from cTrader (USD/oz, no volume)`
            : `cTrader: no ${spot} price yet (Tools → cTrader)`
        }
      >
        {`Spot ${spot} · cTrader`}
      </option>
    </select>
  )
}
