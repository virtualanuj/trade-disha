import { asChartSource, type ChartSource as Source } from '../../chartSource'

interface Props {
  value: Source
  /** the metal's spot symbol: XAUUSD or XAGUSD */
  spot: string
  /** the spot symbol has a price: until then the option is off and MCX is shown */
  spotReady: boolean
  /** the metal's world future has a price: the same */
  futureReady: boolean
  onChange: (next: Source) => void
}

/** The bullion chart's source (E67): the MCX future from Upstox, the metal's world future
 * from Coinbase (enhancement 98), or its spot price from cTrader. First in the chart's side
 * column (E52), on MCX tabs only. */
export function ChartSource({ value, spot, spotReady, futureReady, onChange }: Props) {
  const ready: Record<Source, boolean> = { mcx: true, spot: spotReady, future: futureReady }
  const shown = ready[value] ? value : 'mcx'
  return (
    <select
      aria-label="Chart source"
      className="mb-1 w-full rounded border border-border bg-bg-elev px-1 py-0.5 text-[11px] text-fg"
      value={shown}
      onChange={(e) => {
        onChange(asChartSource(e.target.value))
      }}
    >
      <option value="mcx" title="The near-month MCX future, from Upstox">
        MCX · Upstox
      </option>
      <option
        value="future"
        disabled={!futureReady}
        title={
          futureReady
            ? `${spot} future from Coinbase, its most traded month (USD/oz, no volume)`
            : `Coinbase: no ${spot} future price yet`
        }
      >
        {`Future ${spot}-F · Coinbase`}
      </option>
      <option
        value="spot"
        disabled={!spotReady}
        title={
          spotReady
            ? `${spot} spot from cTrader (USD/oz, no volume)`
            : `cTrader: no ${spot} price yet (Admin → cTrader)`
        }
      >
        {`Spot ${spot} · cTrader`}
      </option>
    </select>
  )
}
