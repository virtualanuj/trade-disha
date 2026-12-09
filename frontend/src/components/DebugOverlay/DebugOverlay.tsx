import { useEffect, useState } from 'react'

import { fetchMetrics } from '../../api/client'
import type { HopOut, MetricsResponse } from '../../api/types'
import { fmtMs } from '../../lib/format'
import { clientLatency, LAT_MARKETS, splitHop } from '../../lib/latency'
import type { LatMarket } from '../../lib/latency'

/** The hops kept per market, in the order a price travels; then the shared loop lag. */
const MARKET_HOPS = ['src_to_in', 'in_to_out', 'out_to_recv', 'recv_to_paint'] as const
const MARKET_NAME: Record<LatMarket, string> = { nse: 'NSE', mcx: 'MCX', us: 'US' }

const HOP_LABEL: Record<string, string> = {
  src_to_in: 'source → app (not budgeted)',
  in_to_out: 'app ingest → WS sent',
  out_to_recv: 'WS sent → browser recv',
  recv_to_paint: 'browser recv → painted',
  bullion_eval_lag: 'MCX close → bullion worked out (not budgeted)',
  loop_lag: 'backend event-loop lag',
}

/** Where the source clock is: Upstox stamps its send time; Alpaca the US trade (enh. 43). */
const SRC_LABEL: Record<LatMarket, string> = {
  nse: 'Upstox → app (not budgeted)',
  mcx: 'Upstox → app (not budgeted)',
  us: 'US exchange → app, IEX (not budgeted)',
}

const label = (base: string, market: LatMarket): string =>
  base === 'src_to_in' ? SRC_LABEL[market] : (HOP_LABEL[base] ?? base)

/** The same budget for every market (spec §14a); the source hop has none. */
const BUDGET_P95: Record<string, number> = {
  in_to_out: 50,
  out_to_recv: 20,
  recv_to_paint: 16,
  loop_lag: 20,
}

const overBudget = (base: string, h: HopOut | undefined): boolean => {
  const budget = BUDGET_P95[base]
  return budget !== undefined && h !== undefined && h.n > 0 && h.p95 > budget
}

/** `/metrics` hops by base hop and market. */
function byMarket(hops: HopOut[]): Map<string, Partial<Record<LatMarket, HopOut>>> {
  const out = new Map<string, Partial<Record<LatMarket, HopOut>>>()
  for (const h of hops) {
    const { base, market } = splitHop(h.hop)
    out.set(base, { ...out.get(base), [market]: h })
  }
  return out
}

const p95Text = (h: HopOut | undefined): string => (h && h.n > 0 ? fmtMs(h.p95) : '—')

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
function LiveLine() {
  return (
    <>
      live recv / paint:{' '}
      {LAT_MARKETS.map((m, i) => {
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

/** The backend's latency figures, fetched now and every 2 s while mounted. */
function useMetrics(): MetricsResponse | null {
  const [m, setM] = useState<MetricsResponse | null>(null)
  const [, tick] = useState(0) // re-render for the browser's live figures too

  useEffect(() => {
    const ctrl = new AbortController()
    const load = () => {
      fetchMetrics(ctrl.signal)
        .then(setM)
        .catch(() => undefined)
      tick((n) => n + 1)
    }
    load()
    const id = setInterval(load, 2000)
    return () => {
      clearInterval(id)
      ctrl.abort()
    }
  }, [])
  return m
}

/** The Latency button's hover card (E27): p95 per hop for NSE, MCX and US (enhancement 43)
 * against the budget, and the live figures. */
export function LatencyPeek() {
  const m = useMetrics()
  const grid = byMarket(m?.last_1m ?? [])
  return (
    <div data-testid="latency-peek">
      <div className="mb-1 font-semibold">Latency, last 1 min: p95 (ms)</div>
      <table className="font-mono">
        <thead className="font-sans text-fg-muted">
          <tr>
            <th />
            {LAT_MARKETS.map((mk) => (
              <th key={mk} className="pr-2 text-right font-normal">
                {MARKET_NAME[mk]}
              </th>
            ))}
            <th className="text-right font-normal">budget</th>
          </tr>
        </thead>
        <tbody>
          {m
            ? [...MARKET_HOPS, 'loop_lag'].map((base) => {
                const row = grid.get(base) ?? {}
                const budget = BUDGET_P95[base]
                const markets = base === 'loop_lag' ? (['nse'] as const) : LAT_MARKETS
                return (
                  <tr key={base}>
                    <td className="pr-3 text-left font-sans text-fg-muted">
                      {HOP_LABEL[base] ?? base}
                    </td>
                    {LAT_MARKETS.map((mk) => (
                      <td
                        key={mk}
                        data-testid={`lat-${base}-${mk}`}
                        className={`pr-2 text-right ${overBudget(base, row[mk]) ? 'text-bear' : ''}`}
                      >
                        {markets.includes(mk) ? p95Text(row[mk]) : ''}
                      </td>
                    ))}
                    <td className="text-right text-fg-muted">
                      {budget === undefined ? '' : `/ ${String(budget)}`}
                    </td>
                  </tr>
                )
              })
            : null}
        </tbody>
      </table>
      <div className="mt-2 font-mono text-fg-muted">
        <LiveLine />
      </div>
      <div className="mt-1 text-fg-muted">
        US source time is the trade on the exchange; NSE and MCX, Upstox&apos;s send.
      </div>
      <div className="mt-1 text-fg-muted">Click to keep the full table on screen.</div>
    </div>
  )
}

/** One section per market (enhancement 43), its four hops (MCX's then the bullion
 * evaluation lag); the shared loop lag last. */
function OverlayBody({ grid }: { grid: Map<string, Partial<Record<LatMarket, HopOut>>> }) {
  return (
    <>
      {LAT_MARKETS.map((mk) => (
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

export function DebugOverlay() {
  const m = useMetrics()

  return (
    <div className="fixed right-4 bottom-4 z-10 rounded border border-border bg-bg-elev p-3 text-xs shadow-lg">
      <div className="mb-2 flex items-baseline justify-between gap-6">
        <span className="font-semibold">Latency, last 1 min (ms)</span>
        <span className="font-mono text-fg-muted">
          <LiveLine />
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
        {m ? <OverlayBody grid={byMarket(m.last_1m)} /> : <tbody />}
      </table>
    </div>
  )
}
