import type { HopOut } from '../../api/types'
import { fmtMs } from '../../lib/format'
import { clientLatency, LAT_MARKETS } from '../../lib/latency'
import type { LatMarket } from '../../lib/latency'
import {
  BUDGET_P95,
  byMarket,
  loadedMarkets,
  MARKET_HOPS,
  MARKET_NAME,
  overBudget,
} from '../../lib/latencyHops'
import type { MarketGrid } from '../../lib/latencyHops'
import { useMetrics } from '../LatencyDrawer/useMetrics'

const HOP_LABEL: Record<string, string> = {
  src_to_in: 'source → app (not budgeted)',
  in_to_out: 'app ingest → WS sent',
  out_to_recv: 'WS sent → browser recv',
  recv_to_paint: 'browser recv → painted',
  bullion_eval_lag: 'MCX close → bullion worked out (not budgeted)',
  loop_lag: 'backend event-loop lag',
}

/** Where the source clock is: Upstox stamps its send time; cTrader its spot event. */
const SRC_LABEL: Record<LatMarket, string> = {
  nse: 'Upstox → app (not budgeted)',
  shares: 'Upstox → app (not budgeted)',
  mcx: 'Upstox → app (not budgeted)',
  spot: 'cTrader → app (not budgeted)',
}

/** a hop's row label; the source hop's says whose clock stamps the tick */
const label = (base: string, market: LatMarket): string =>
  base === 'src_to_in' ? SRC_LABEL[market] : (HOP_LABEL[base] ?? base)

/** one hop for one market: sample count, p50 / p95 / p99 and budget, red when over budget */
function Row({ base, market, h }: { base: string; market: LatMarket; h: HopOut | undefined }) {
  const budget = BUDGET_P95[base]
  const n = h?.n ?? 0
  const cell = (v: number | undefined) => (n > 0 && v !== undefined ? fmtMs(v) : '—')
  return (
    <tr className={overBudget(base, h) ? 'text-bear' : ''}>
      <td className="pr-3 pl-2 text-left text-fg-muted">{label(base, market)}</td>
      <td className="pr-3 text-right font-mono">{n}</td>
      <td className="pr-3 text-right font-mono">{cell(h?.p50)}</td>
      <td className="pr-3 text-right font-mono">{cell(h?.p95)}</td>
      <td className="pr-3 text-right font-mono">{cell(h?.p99)}</td>
      <td className="text-right font-mono text-fg-muted">{budget ?? '—'}</td>
    </tr>
  )
}

/** The browser's newest receive and paint times per market, as "recv 2.0 · paint 5.0". */
function LiveLine({ markets }: { markets: readonly LatMarket[] }) {
  return (
    <>
      live recv / paint:{' '}
      {markets.map((m, i) => {
        const l = clientLatency.latest[m]
        const ms = (v: number | null) => (v === null ? '—' : fmtMs(v))
        return (
          <span key={m}>
            {i > 0 ? ' · ' : ''}
            {MARKET_NAME[m]} {ms(l.out_to_recv)} / {ms(l.recv_to_paint)}
          </span>
        )
      })}
    </>
  )
}

/** One section per market the app loads, its four hops (MCX's then the
 * bullion evaluation lag); the shared loop lag last. */
function OverlayBody({ grid, markets }: { grid: MarketGrid; markets: readonly LatMarket[] }) {
  return (
    <>
      {markets.map((mk) => (
        <tbody key={mk} data-testid={`lat-section-${mk}`}>
          <tr>
            <th colSpan={6} className="pt-1 text-left font-semibold">
              {MARKET_NAME[mk]}
            </th>
          </tr>
          {MARKET_HOPS.map((base) => (
            <Row key={base} base={base} market={mk} h={grid.get(base)?.[mk]} />
          ))}
          {mk === 'mcx' ? (
            // unsuffixed, so `splitHop` files it under NSE; it is MCX's
            <Row base="bullion_eval_lag" market="mcx" h={grid.get('bullion_eval_lag')?.nse} />
          ) : null}
        </tbody>
      ))}
      <tbody>
        <Row base="loop_lag" market="nse" h={grid.get('loop_lag')?.nse} />
      </tbody>
    </>
  )
}

/** the latency table per market and hop, the backend's last minute, in a corner of the page
 * while it is used: `?debug=1`. Admin → Latency is the pane (`LatencyDrawer`). */
export function DebugOverlay() {
  const { data } = useMetrics()
  const grid = data ? byMarket(data.last_1m) : null
  const markets = grid ? loadedMarkets(grid) : LAT_MARKETS

  return (
    <div className="fixed right-4 bottom-4 z-10 rounded border border-border bg-bg-elev p-3 text-xs shadow-lg">
      <div className="mb-2 flex items-baseline justify-between gap-6">
        <span className="font-semibold">Latency, last 1 min (ms)</span>
        <span className="font-mono text-fg-muted">
          <LiveLine markets={markets} />
        </span>
      </div>
      <table>
        <thead className="text-fg-muted">
          <tr>
            <th className="pr-3 text-left font-normal">hop</th>
            <th className="pr-3 text-right font-normal">n</th>
            <th className="pr-3 text-right font-normal">p50</th>
            <th className="pr-3 text-right font-normal">p95</th>
            <th className="pr-3 text-right font-normal">p99</th>
            <th className="text-right font-normal">budget</th>
          </tr>
        </thead>
        {grid ? <OverlayBody grid={grid} markets={markets} /> : <tbody />}
      </table>
    </div>
  )
}
