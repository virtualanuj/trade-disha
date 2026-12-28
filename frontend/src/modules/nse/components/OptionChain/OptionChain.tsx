import { memo, type ReactNode } from 'react'

import type { BuildUp, ChainOut, ChainRowOut, LegOut } from '../../types'
import { oiHeat } from '../../chain'
import { fmtDate, fmtIstTime, fmtOi, fmtPrice, fmtSigned } from '../../../../core/lib/format'
import { usePref } from '../../../../core/lib/usePref'

/** what the chain's columns show beside the price */
type View = 'oi' | 'greeks'
const VIEWS: readonly { id: View; label: string; title: string }[] = [
  { id: 'oi', label: 'OI', title: 'Open interest, its change, IV and the price change' },
  { id: 'greeks', label: 'Greeks', title: 'Delta, gamma, theta, vega and rho' },
]
const VIEW_KEY = 'tradedisha.chainView'
const asView = (v: unknown): View => (v === 'greeks' ? 'greeks' : 'oi')

/** the greeks view's columns, the calls' left to right; the puts' are mirrored */
const GREEKS = [
  { key: 'delta', label: 'Delta', digits: 2, title: 'Premium change per index point' },
  { key: 'gamma', label: 'Gamma', digits: 4, title: 'Delta change per index point' },
  { key: 'theta', label: 'Theta', digits: 1, title: '₹ a calendar day costs one unit' },
  { key: 'vega', label: 'Vega', digits: 1, title: '₹ per point of IV, for one unit' },
  { key: 'rho', label: 'Rho', digits: 1, title: '₹ per point of the interest rate, for one unit' },
] as const

const BUILDUP_LABEL: Record<BuildUp, string> = {
  long_buildup: 'Long build-up',
  short_buildup: 'Short build-up',
  short_covering: 'Short covering',
  long_unwinding: 'Long unwinding',
  none: '',
}

/** an OI cell's tint: green for OI added since the open, red for shed, at most 28% strong */
function heatStyle(leg: LegOut, maxAbs: number): React.CSSProperties {
  const h = oiHeat(leg.oi_chg_open, maxAbs)
  if (h === 0) return {}
  const colour = (leg.oi_chg_open ?? 0) > 0 ? 'var(--bull)' : 'var(--bear)'
  return { background: `color-mix(in srgb, ${colour} ${String(Math.round(h * 28))}%, transparent)` }
}

/** opens the ticket for a trade by hand on one leg */
type OnTrade = (strike: number, side: 'ce' | 'pe') => void

/**
 * One side of a strike, its cells mirrored for puts so the strike sits in the middle. With
 * `onTrade` the LTP is a button that opens the ticket; the build-up is the OI cells' title.
 * `view` picks the cells beside the LTP.
 */
const Leg = memo(function Leg({
  leg,
  side,
  strike,
  maxAbs,
  view,
  onTrade,
}: {
  leg: LegOut
  side: 'ce' | 'pe'
  strike: number
  maxAbs: number
  view: View
  onTrade: OnTrade | undefined
}) {
  const title = BUILDUP_LABEL[leg.buildup]
  const chgCls =
    leg.chg_pct == null ? '' : leg.chg_pct > 0 ? 'text-bull' : leg.chg_pct < 0 ? 'text-bear' : ''
  const oiCell = (
    <td className="px-1 text-right" style={heatStyle(leg, maxAbs)} title={title}>
      {fmtOi(leg.oi)}
    </td>
  )
  const dOiCell = (
    <td className="px-1 text-right text-fg-muted" style={heatStyle(leg, maxAbs)} title={title}>
      {leg.oi_chg_open == null ? '—' : fmtOi(leg.oi_chg_open)}
    </td>
  )
  const ivCell = <td className="px-1 text-right text-fg-muted">{leg.iv?.toFixed(1) ?? '—'}</td>
  const ltpCell = (
    <td className="px-1 text-right">
      {onTrade ? (
        <button
          type="button"
          className="w-full rounded px-0.5 text-right hover:bg-accent/20 hover:text-accent focus-visible:bg-accent/20"
          title={`Paper trade ${String(strike)} ${side.toUpperCase()}`}
          aria-label={`Paper trade ${String(strike)} ${side.toUpperCase()}`}
          onClick={() => {
            onTrade(strike, side)
          }}
        >
          {fmtPrice(leg.ltp)}
        </button>
      ) : (
        fmtPrice(leg.ltp)
      )}
    </td>
  )
  if (view === 'greeks') {
    const cells = GREEKS.map((g) => (
      <td key={g.key} className="px-1 text-right text-fg-muted">
        {leg[g.key]?.toFixed(g.digits) ?? '—'}
      </td>
    ))
    return side === 'ce' ? (
      <>
        {cells}
        {ltpCell}
      </>
    ) : (
      <>
        {ltpCell}
        {cells.reverse()}
      </>
    )
  }
  const chgCell = <td className={`px-1 text-right ${chgCls}`}>{fmtSigned(leg.chg_pct)}</td>
  return side === 'ce' ? (
    <>
      {oiCell}
      {dOiCell}
      {ivCell}
      {ltpCell}
      {chgCell}
    </>
  ) : (
    <>
      {chgCell}
      {ltpCell}
      {ivCell}
      {dOiCell}
      {oiCell}
    </>
  )
})

const Row = memo(function Row({
  row,
  atm,
  maxAbs,
  view,
  onTrade,
}: {
  row: ChainRowOut
  atm: number
  maxAbs: number
  view: View
  onTrade: OnTrade | undefined
}) {
  const isAtm = row.strike === atm
  const common = { strike: row.strike, maxAbs, view, onTrade }
  return (
    <tr
      className={`h-7 border-b border-border/60 font-mono ${isAtm ? 'bg-accent/15 font-semibold' : 'odd:bg-bg-row/40'}`}
      data-testid={isAtm ? 'atm-row' : undefined}
    >
      <Leg {...common} leg={row.ce} side="ce" />
      <td className="px-2 text-center font-sans font-semibold">{row.strike}</td>
      <Leg {...common} leg={row.pe} side="pe" />
    </tr>
  )
})

/**
 * The option chain. With `onTrade`, each LTP is a button that opens a paper-trade ticket
 * for that strike and side; it must be stable, so the memoised rows do not redraw.
 * `expiry` takes the place of the expiry date beside the index name (the expiry dropdown).
 * The OI / Greeks switch changes the columns and is remembered in this browser.
 */
export function OptionChain({
  chain,
  onTrade,
  expiry,
}: {
  chain: ChainOut | undefined
  onTrade?: OnTrade
  expiry?: ReactNode
}) {
  const [view, setView] = usePref(VIEW_KEY, asView)
  if (!chain) {
    return <p className="text-fg-muted">Waiting for option chain…</p>
  }
  return (
    <div className="flex h-full flex-col text-xs">
      <div className="mb-2 flex items-baseline justify-between">
        <span className="text-sm font-semibold">
          {chain.index}{' '}
          {expiry ?? <span className="font-normal text-fg-muted">{fmtDate(chain.expiry)}</span>}
        </span>
        <span className="flex items-baseline gap-2">
          <ViewSwitch view={view} onChange={setView} />
          <span className="font-mono text-fg-muted">
            {chain.updated_ts ? fmtIstTime(chain.updated_ts) : '—'}
          </span>
        </span>
      </div>
      <div className="mb-2 grid grid-cols-3 gap-2" data-testid="chain-summary">
        <Stat label="PCR" value={chain.pcr?.toFixed(2) ?? '—'} />
        <Stat label="Max pain" value={chain.max_pain != null ? String(chain.max_pain) : '—'} />
        <Stat label="ATM" value={String(chain.atm)} />
      </div>
      {chain.oi_baseline === 'partial' ? (
        <p className="mb-2 text-warn">OI change is measured from app start, not market open.</p>
      ) : null}
      <div className="min-h-0 flex-1 overflow-auto">
        <table className="w-full border-collapse">
          <thead className="sticky top-0 bg-bg-elev text-fg-muted">
            <tr className="h-7">
              {view === 'greeks' ? (
                <GreekHeadings side="ce" />
              ) : (
                <>
                  <th className="px-1 text-right font-normal">OI</th>
                  <th className="px-1 text-right font-normal">ΔOI</th>
                  <th className="px-1 text-right font-normal">IV</th>
                  <th className="px-1 text-right font-normal">LTP</th>
                  <th className="px-1 text-right font-normal">chg%</th>
                </>
              )}
              <th className="px-2 text-center font-normal">Strike</th>
              {view === 'greeks' ? (
                <GreekHeadings side="pe" />
              ) : (
                <>
                  <th className="px-1 text-right font-normal">chg%</th>
                  <th className="px-1 text-right font-normal">LTP</th>
                  <th className="px-1 text-right font-normal">IV</th>
                  <th className="px-1 text-right font-normal">ΔOI</th>
                  <th className="px-1 text-right font-normal">OI</th>
                </>
              )}
            </tr>
            <tr className="h-5 text-[10px] uppercase tracking-wide">
              <th colSpan={view === 'greeks' ? 6 : 5} className="text-left font-normal text-bull">
                Calls · {fmtOi(chain.total_ce_oi)}
              </th>
              <th />
              <th colSpan={view === 'greeks' ? 6 : 5} className="text-right font-normal text-bear">
                {fmtOi(chain.total_pe_oi)} · Puts
              </th>
            </tr>
          </thead>
          <tbody>
            {chain.rows.map((r) => (
              <Row
                key={r.strike}
                row={r}
                atm={chain.atm}
                maxAbs={chain.max_abs_oi_chg}
                view={view}
                onTrade={onTrade}
              />
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

/** which columns the chain shows */
function ViewSwitch({ view, onChange }: { view: View; onChange: (next: View) => void }) {
  return (
    <span
      role="radiogroup"
      aria-label="Option chain columns"
      className="inline-flex overflow-hidden rounded border border-border text-[11px]"
    >
      {VIEWS.map((v) => (
        <button
          key={v.id}
          type="button"
          role="radio"
          aria-checked={v.id === view}
          title={v.title}
          className={`px-2 py-0.5 ${
            v.id === view ? 'bg-accent/20 text-fg' : 'text-fg-muted hover:text-fg'
          }`}
          onClick={() => {
            onChange(v.id)
          }}
        >
          {v.label}
        </button>
      ))}
    </span>
  )
}

/** the greeks view's column headings for one side */
function GreekHeadings({ side }: { side: 'ce' | 'pe' }) {
  const greeks = GREEKS.map((g) => (
    <th key={g.key} className="px-1 text-right font-normal" title={g.title}>
      {g.label}
    </th>
  ))
  const ltp = (
    <th key="ltp" className="px-1 text-right font-normal">
      LTP
    </th>
  )
  return <>{side === 'ce' ? [...greeks, ltp] : [ltp, ...greeks.reverse()]}</>
}

/** a boxed figure in the chain's header */
function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded border border-border bg-bg px-2 py-1">
      <div className="text-[10px] uppercase tracking-wide text-fg-muted">{label}</div>
      <div className="font-mono text-sm">{value}</div>
    </div>
  )
}
