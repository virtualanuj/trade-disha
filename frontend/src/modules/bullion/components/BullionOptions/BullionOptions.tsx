import { memo } from 'react'

import type { BullionChainOut, OptionRowOut, OptionSideOut } from '../../types'
import {
  fmtCount,
  fmtDate,
  fmtIstTime,
  fmtOi,
  fmtPrice,
  fmtSigned,
} from '../../../../core/lib/format'

/** OI change with its sign: +40, -15. */
function fmtChange(v: number | null): string {
  if (v == null) return '—'
  return v > 0 ? `+${fmtCount(v)}` : fmtCount(v)
}

/** one side's OI, OI change over `minutes`, LTP and IV; puts mirrored so the strike is central */
const Side = memo(function Side({
  s,
  side,
  minutes,
}: {
  s: OptionSideOut
  side: 'call' | 'put'
  minutes: number
}) {
  const chgCls = s.oi_chg == null || s.oi_chg === 0 ? '' : s.oi_chg > 0 ? 'text-bull' : 'text-bear'
  const cells = [
    <td key="oi" className="px-1 text-right" title={`${side} OI`}>
      {fmtOi(s.oi)}
    </td>,
    <td
      key="chg"
      className={`px-1 text-right ${chgCls}`}
      title={`${side} OI change over ${String(minutes)} min`}
    >
      {fmtChange(s.oi_chg)}
    </td>,
    <td key="ltp" className="px-1 text-right" title={`${side} LTP`}>
      {fmtPrice(s.ltp)}
    </td>,
    <td key="iv" className="px-1 text-right text-fg-muted" title={`${side} IV`}>
      {s.iv?.toFixed(1) ?? '—'}
    </td>,
  ]
  return <>{side === 'call' ? cells : cells.reverse()}</>
})

/** the wall at `strike`: resistance above (calls), support below (puts) */
function wallAt(chain: BullionChainOut, strike: number): 'call-wall' | 'put-wall' | null {
  return strike === chain.call_wall ? 'call-wall' : strike === chain.put_wall ? 'put-wall' : null
}

/** One strike, call and put either side of it; the ATM row and the two walls are marked. It
 * takes the chain's values it shows, never the chain: that is new whenever any strike moves. */
const Row = memo(function Row({
  row,
  isAtm,
  wall,
  minutes,
}: {
  row: OptionRowOut
  isAtm: boolean
  wall: 'call-wall' | 'put-wall' | null
  minutes: number
}) {
  const testId = isAtm ? 'atm-row' : (wall ?? undefined)
  return (
    <tr
      className={`h-7 border-b border-border/60 font-mono ${isAtm ? 'bg-accent/15 font-semibold' : 'odd:bg-bg-row/40'}`}
      data-testid={testId}
    >
      <Side s={row.call} side="call" minutes={minutes} />
      <td className="px-2 text-center font-sans font-semibold">
        {fmtCount(row.strike)}
        {wall ? (
          <span
            className={`ml-1 rounded px-1 text-[10px] font-normal ${wall === 'call-wall' ? 'bg-bear/15 text-bear' : 'bg-bull/15 text-bull'}`}
          >
            {wall === 'call-wall' ? 'resistance' : 'support'}
          </span>
        ) : null}
      </td>
      <Side s={row.put} side="put" minutes={minutes} />
    </tr>
  )
})

/**
 * A metal's MCX options: the series read, its strikes around the future's price with
 * OI, its change over the votes' window, premium and IV, and the walls the votes read.
 * Display only: bullion signals stay on the future.
 */
export function BullionOptions({
  chain,
  metal,
}: {
  chain: BullionChainOut | undefined
  /** the metal, for the empty text */
  metal?: string
}) {
  if (!chain) {
    return <p className="text-xs text-fg-muted">No option data for {metal ?? 'this metal'}</p>
  }
  const pcrChange = chain.pcr_change == null ? '' : ` (${fmtSigned(chain.pcr_change, 2)})`
  return (
    <div className="flex h-full flex-col text-xs" data-testid="bullion-options">
      <div className="mb-2 flex items-baseline justify-between gap-2">
        <span className="text-sm font-semibold">
          {chain.metal} options
          <span className="font-normal text-fg-muted">
            {' · expiring '}
            {fmtDate(chain.expiry)}
            {' · on '}
            {chain.underlying_symbol ?? '—'} {fmtPrice(chain.price)}
          </span>
        </span>
        <span className="font-mono text-fg-muted">
          {chain.updated_ts ? fmtIstTime(chain.updated_ts) : '—'}
        </span>
      </div>
      <p className="mb-2 font-mono text-fg-muted" data-testid="bullion-options-summary">
        PCR {chain.pcr?.toFixed(2) ?? '—'}
        {pcrChange} · skew {fmtSigned(chain.skew)} pts · ΔOI over {chain.window_minutes} min
      </p>
      {chain.rows.length === 0 ? (
        <p className="text-fg-muted">Waiting for the future’s first price to place the strikes…</p>
      ) : (
        <div className="min-h-0 flex-1 overflow-auto">
          <table className="w-full border-collapse">
            <thead className="sticky top-0 bg-bg-elev text-fg-muted">
              <tr className="h-7">
                <th className="px-1 text-right font-normal">OI</th>
                <th className="px-1 text-right font-normal">ΔOI</th>
                <th className="px-1 text-right font-normal">LTP</th>
                <th className="px-1 text-right font-normal">IV</th>
                <th className="px-2 text-center font-normal">Strike</th>
                <th className="px-1 text-right font-normal">IV</th>
                <th className="px-1 text-right font-normal">LTP</th>
                <th className="px-1 text-right font-normal">ΔOI</th>
                <th className="px-1 text-right font-normal">OI</th>
              </tr>
              <tr className="h-5 text-[10px] uppercase tracking-wide">
                <th colSpan={4} className="text-left font-normal text-bull">
                  Calls
                </th>
                <th />
                <th colSpan={4} className="text-right font-normal text-bear">
                  Puts
                </th>
              </tr>
            </thead>
            <tbody>
              {chain.rows.map((r) => (
                <Row
                  key={r.strike}
                  row={r}
                  isAtm={r.strike === chain.atm}
                  wall={wallAt(chain, r.strike)}
                  minutes={chain.window_minutes}
                />
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
