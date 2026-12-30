import { useState } from 'react'

import type { HopOut } from '../../api/types'
import { fmtCount, fmtMs } from '../../lib/format'
import { clientLatency } from '../../lib/latency'
import type { LatMarket } from '../../lib/latency'
import {
  BUDGET_P95,
  byMarket,
  loadedMarkets,
  MARKET_HOPS,
  MARKET_NAME,
  overBudget,
  total,
  TOTAL_BUDGET,
} from '../../lib/latencyHops'
import type { MarketGrid, Total } from '../../lib/latencyHops'
import { Drawer } from '../Drawer/Drawer'
import { NotRead, Section } from '../StorageDrawer/Section'
import { useMetrics } from './useMetrics'
import type { AskMetrics } from './useMetrics'

type Window = '1m' | '15m'
const WINDOWS: readonly { id: Window; label: string }[] = [
  { id: '1m', label: 'Last minute' },
  { id: '15m', label: 'Last 15 minutes' },
]

/** whose clock stamps a market's ticks: Upstox its send time, cTrader its spot event */
const SOURCE: Record<LatMarket, string> = {
  nse: 'Upstox',
  shares: 'Upstox',
  mcx: 'Upstox',
  spot: 'cTrader',
}

/** each hop in plain words: where the time goes, then from what to what */
const HOP: Readonly<Record<string, { where: string; what: string }>> = {
  in_to_out: { where: 'App', what: 'tick taken in → frame sent' },
  out_to_recv: { where: 'Network', what: 'frame sent → browser has it' },
  recv_to_paint: { where: 'Browser', what: 'received → painted' },
  bullion_eval_lag: { where: 'App', what: 'minute close → bullion worked out' },
  loop_lag: { where: 'App', what: 'event-loop lag' },
}

const hopWords = (base: string, market: LatMarket): { where: string; what: string } =>
  base === 'src_to_in'
    ? { where: SOURCE[market], what: 'its stamp → app' }
    : (HOP[base] ?? { where: '', what: base })

const STATE: Record<Total['state'], { text: string; tone: string }> = {
  ok: { text: 'Within budget', tone: 'text-bull' },
  over: { text: 'Over budget', tone: 'text-bear' },
  none: { text: 'No samples', tone: 'text-fg-muted' },
}

/** a figure in ms: the overlay's form, with the thousands apart from 1,000 on (a lag of seconds) */
const ms = (v: number | null | undefined): string => {
  if (v === null || v === undefined) return '—'
  return v >= 1000 ? fmtCount(Math.round(v)) : fmtMs(v)
}

interface Props {
  onClose: () => void
  /** in place of the backend's `/metrics`, for a test */
  ask?: AskMetrics
}

/**
 * Admin → Latency: how long a price takes from the app taking its tick in to the page
 * painting it, per market, against the budget (spec §12.2). One card per market with the three
 * budgeted hops added up, then each market's hops (samples, p50, p95, p99, the worst, and the
 * p95 as a bar against its budget), the app's event-loop lag and this browser's newest frame.
 * Read every 2 s while open, over the last minute or the last 15.
 */
export function LatencyDrawer({ onClose, ask }: Props) {
  const [win, setWin] = useState<Window>('1m')
  const { data, error } = useMetrics(ask)
  const grid = data ? byMarket(win === '1m' ? data.last_1m : data.last_15m) : null
  // which markets the app has is said by the last minute's list: both hold the same hops
  const markets = data ? loadedMarkets(byMarket(data.last_1m)) : []

  return (
    <Drawer
      name="Latency"
      subtitle="how long a price takes to reach the screen"
      actions={<Windows win={win} onPick={setWin} />}
      onClose={onClose}
    >
      <div className="flex min-h-0 flex-1 flex-col gap-4 overflow-auto p-4">
        {error !== null ? <NotRead what="the latency figures" error={error} /> : null}
        {grid === null ? (
          error === null ? (
            <div className="py-6 text-center text-fg-muted">Reading…</div>
          ) : null
        ) : (
          <>
            <Summary grid={grid} markets={markets} />
            {markets.map((mk) => (
              <Market key={mk} grid={grid} market={mk} />
            ))}
            <TheApp grid={grid} />
            <ThisBrowser markets={markets} />
          </>
        )}
      </div>
    </Drawer>
  )
}

function Windows({ win, onPick }: { win: Window; onPick: (w: Window) => void }) {
  return (
    <div
      role="group"
      aria-label="Period"
      className="flex overflow-hidden rounded border border-border text-xs"
    >
      {WINDOWS.map((w) => (
        <button
          key={w.id}
          type="button"
          aria-pressed={win === w.id}
          className={`px-2 py-0.5 ${win === w.id ? 'bg-bg-row text-fg' : 'text-fg-muted hover:text-fg'}`}
          onClick={() => {
            onPick(w.id)
          }}
        >
          {w.label}
        </button>
      ))}
    </div>
  )
}

/** the p95 against its budget: full width is the budget, red past it */
function Bar({ value, budget, over }: { value: number; budget: number; over: boolean }) {
  const pct = Math.min(100, (value / budget) * 100)
  return (
    <div className="h-1.5 w-full overflow-hidden rounded bg-bg-row" aria-hidden="true">
      <div
        className={`h-full rounded ${over ? 'bg-bear' : 'bg-bull'}`}
        style={{ width: `${pct.toFixed(1)}%` }}
      />
    </div>
  )
}

/** one card per market: the three budgeted hops' p95 added up, against 250 ms */
function Summary({ grid, markets }: { grid: MarketGrid; markets: readonly LatMarket[] }) {
  return (
    <Section
      title="Tick in to painted"
      note={`p95 of the app, the network and the browser added up; the budget is ${String(TOTAL_BUDGET)} ms`}
      testId="latency-summary"
    >
      {markets.length === 0 ? (
        <p className="text-fg-muted">This app times no market's prices.</p>
      ) : (
        <ul className="grid grid-cols-[repeat(auto-fit,minmax(150px,1fr))] gap-3">
          {markets.map((mk) => (
            <Card key={mk} market={mk} t={total(grid, mk)} />
          ))}
        </ul>
      )}
    </Section>
  )
}

function Card({ market, t }: { market: LatMarket; t: Total }) {
  const state = STATE[t.state]
  return (
    <li className="rounded border border-border p-3" data-testid={`latency-card-${market}`}>
      <div className="flex items-baseline justify-between gap-2">
        <span className="font-semibold">{MARKET_NAME[market]}</span>
        <span className={`text-xs ${state.tone}`}>{state.text}</span>
      </div>
      <div className="mt-1 font-mono text-xl">
        {ms(t.p95)}
        {t.p95 === null ? null : <span className="ml-1 text-xs text-fg-muted">ms</span>}
      </div>
      <div className="mt-2">
        <Bar value={t.p95 ?? 0} budget={TOTAL_BUDGET} over={t.state === 'over'} />
      </div>
      {t.p95 !== null && t.missing.length > 0 ? (
        <p className="mt-1 text-xs text-fg-muted">
          without {t.missing.map((b) => HOP[b]?.where.toLowerCase() ?? b).join(', ')}: no samples
        </p>
      ) : null}
    </li>
  )
}

const TH = 'pr-3 text-right font-normal'
const TD = 'pr-3 text-right font-mono'
const COLS = ['samples', 'p50', 'p95', 'p99', 'worst', 'budget'] as const

/** the same columns in every part, so the figures line up down the pane */
function Head() {
  return (
    <>
      <colgroup>
        <col />
        {COLS.map((c) => (
          <col key={c} className="w-16" />
        ))}
        <col className="w-28" />
      </colgroup>
      <thead className="text-fg-muted">
        <tr>
          <th className="pr-3 text-left font-normal">hop</th>
          {COLS.map((c) => (
            <th key={c} className={TH}>
              {c}
            </th>
          ))}
          <th className="text-left font-normal">p95 of budget</th>
        </tr>
      </thead>
    </>
  )
}

/** one hop: samples, p50 / p95 / p99, the worst, its budget and the p95 as a bar; red over budget */
function Row({ base, market, h }: { base: string; market: LatMarket; h: HopOut | undefined }) {
  const budget = BUDGET_P95[base]
  const n = h?.n ?? 0
  const over = overBudget(base, h)
  const cell = (v: number | undefined) => (n > 0 ? ms(v) : '—')
  const words = hopWords(base, market)
  return (
    <tr className={over ? 'text-bear' : ''} data-testid={`latency-hop-${base}`}>
      <td className="py-0.5 pr-3 text-left">
        <span className={over ? '' : 'text-fg'}>{words.where}</span>
        <span className="ml-2 text-xs text-fg-muted">{words.what}</span>
      </td>
      <td className={TD}>{fmtCount(n)}</td>
      <td className={TD}>{cell(h?.p50)}</td>
      <td className={`${TD} font-semibold`}>{cell(h?.p95)}</td>
      <td className={TD}>{cell(h?.p99)}</td>
      <td className={TD}>{cell(h?.max)}</td>
      <td className={`${TD} text-fg-muted`}>{budget ?? 'none'}</td>
      <td>
        {budget !== undefined && h !== undefined && n > 0 ? (
          <Bar value={h.p95} budget={budget} over={over} />
        ) : null}
      </td>
    </tr>
  )
}

/** a market's four hops in the order a price travels; MCX's bullion evaluation after them */
function Market({ grid, market }: { grid: MarketGrid; market: LatMarket }) {
  return (
    <Section
      title={MARKET_NAME[market]}
      note={`${SOURCE[market]}'s part is reported, not budgeted: it is not the app's to shorten`}
      testId={`latency-${market}`}
    >
      <table className="w-full table-fixed text-xs">
        <Head />
        <tbody>
          {MARKET_HOPS.map((base) => (
            <Row key={base} base={base} market={market} h={grid.get(base)?.[market]} />
          ))}
          {market === 'mcx' ? (
            // unsuffixed, so `splitHop` files it under NSE; it is MCX's
            <Row base="bullion_eval_lag" market="mcx" h={grid.get('bullion_eval_lag')?.nse} />
          ) : null}
        </tbody>
      </table>
    </Section>
  )
}

/** what every market shares: how late the app's event loop runs */
function TheApp({ grid }: { grid: MarketGrid }) {
  return (
    <Section title="The app" note="shared by every market" testId="latency-app">
      <table className="w-full table-fixed text-xs">
        <Head />
        <tbody>
          <Row base="loop_lag" market="nse" h={grid.get('loop_lag')?.nse} />
        </tbody>
      </table>
    </Section>
  )
}

/** this page's newest frame per market: the figures above are every open page's together */
function ThisBrowser({ markets }: { markets: readonly LatMarket[] }) {
  if (markets.length === 0) return null
  return (
    <Section
      title="This browser, now"
      note="its newest frame; the figures above are the app's, from every open page"
      testId="latency-browser"
    >
      <table className="text-xs">
        <thead className="text-fg-muted">
          <tr>
            <th className="pr-3 text-left font-normal">market</th>
            <th className={TH}>network</th>
            <th className={TH}>paint</th>
          </tr>
        </thead>
        <tbody>
          {markets.map((m) => {
            const l = clientLatency.latest[m]
            return (
              <tr key={m}>
                <td className="pr-3 text-left">{MARKET_NAME[m]}</td>
                <td className={TD}>{ms(l.out_to_recv)}</td>
                <td className={TD}>{ms(l.recv_to_paint)}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </Section>
  )
}
