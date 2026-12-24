import { useEffect, useMemo, useState } from 'react'

import { fetchShareHistory } from '../../api'
import type { ShareDays } from '../../api'
import { fmtMoney, fmtRupees, pnlColour } from '../../../../core/lib/format'
import { PRODUCT_TEXT, eventFigures, soldFigures } from '../../lib/shares'
import { useTradeStore } from '../../store'
import type { ShareEventOut, ShareHistoryOut, ShareLotOut } from '../../types'
import { Figure } from '../TradeSummary/TradeSummary'

/**
 * The shares sold, on the Analytics tab as a group of their own (spec §8.11, §8.12): each
 * purchase sold counts once. The tab's dates apply, by the day sold; a share has no market,
 * exit or fill to filter by, so the group is left out while one of those is picked. What company
 * events made is a figure apart (spec §8.13).
 */
export function ShareAnalytics({
  revision,
  load = fetchShareHistory,
}: {
  /** changes when shares are sold: refetches */
  revision: number | string
  load?: (days: ShareDays, signal: AbortSignal) => Promise<ShareHistoryOut>
}) {
  const { market, from, to, reason, quality } = useTradeStore((s) => s.filters)
  const shown = market === '' && reason === '' && quality === ''
  const [found, setFound] = useState<Pick<ShareHistoryOut, 'closed' | 'events'>>(NOTHING)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    if (!shown) return
    const ctl = new AbortController()
    load({ from, to }, ctl.signal)
      .then((h) => {
        setFound(h)
        setError(null)
      })
      .catch((e: unknown) => {
        if (!ctl.signal.aborted) setError(e instanceof Error ? e.message : 'failed to load')
      })
    return () => {
      ctl.abort()
    }
  }, [shown, from, to, revision, load])
  if (!shown) return null
  if (error) {
    return (
      <p className="text-bear" role="alert">
        Could not load the shares sold: {error}
      </p>
    )
  }
  const { closed, events } = found
  if (closed.length === 0 && eventFigures(events) === null) return null
  return (
    <section
      aria-label="Shares"
      className="flex min-w-0 flex-col gap-3 rounded border border-border bg-bg-elev p-3"
    >
      <h3 className="text-sm font-semibold">Shares</h3>
      {closed.length > 0 ? <Sold lots={closed} /> : null}
      <Events events={events} />
    </section>
  )
}

const NOTHING = { closed: [], events: [] }

/** dividends, and the other events that moved money, on the shares held */
function Events({ events }: { events: ShareEventOut[] }) {
  const all = eventFigures(events)
  if (all === null) return null
  return (
    <Figure
      label="Company events"
      value={fmtMoney(all.net)}
      cls={pnlColour(all.net)}
      sub={all.tax > 0 ? `after ${fmtRupees(all.tax)} tax` : 'on the shares held'}
      help="Dividends and other events, by their ex-date; not in the net of the shares sold"
      id="shares-events"
    />
  )
}

function Sold({ lots }: { lots: ShareLotOut[] }) {
  const all = useMemo(() => soldFigures(lots), [lots])
  return (
    <>
      <div className="grid grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-4">
        <Figure
          label="Net of those sold"
          value={fmtMoney(all.net)}
          cls={pnlColour(all.net)}
          sub={`gross ${fmtMoney(all.gross)}`}
          help="After the charges of buying and selling"
          id="shares-net"
        />
        <Figure
          label="Hit rate"
          value={`${((all.won / all.count) * 100).toFixed(0)}%`}
          sub={`${String(all.won)} won · ${String(all.lost)} lost`}
          help="Share of the purchases sold that made money after charges"
          id="shares-hit"
        />
        <Figure label="Purchases sold" value={String(all.count)} id="shares-count" />
        <Figure
          label="Charges"
          value={fmtMoney(-all.charges)}
          sub="already in the net"
          id="shares-charges"
        />
      </div>
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
        <Groups
          id="by"
          head="Charged as"
          lots={lots}
          group={(x) => PRODUCT_TEXT[x.intraday ? 'INTRADAY' : 'DELIVERY'].label}
        />
        <Groups id="in" head="Share" lots={lots} group={(x) => x.symbol} />
      </div>
    </>
  )
}

/** the shares sold in groups, the one that made the most first */
function Groups({
  id,
  head,
  lots,
  group,
}: {
  id: string
  head: string
  lots: ShareLotOut[]
  group: (x: ShareLotOut) => string
}) {
  const groups = new Map<string, ShareLotOut[]>()
  for (const x of lots) groups.set(group(x), [...(groups.get(group(x)) ?? []), x])
  const rows = [...groups]
    .map(([name, own]) => ({ name, ...soldFigures(own) }))
    .sort((a, b) => b.net - a.net)
  return (
    <table className="w-full self-start font-mono whitespace-nowrap">
      <thead className="text-fg-muted">
        <tr className="h-6 font-sans">
          <th className="text-left font-normal">{head}</th>
          <th className="pl-3 text-right font-normal">Purchases</th>
          <th className="pl-3 text-right font-normal">Hit</th>
          <th className="pl-3 text-right font-normal">Net</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <tr
            key={r.name}
            className="h-6 border-t border-border/60"
            data-testid={`sold-${id}-${r.name}`}
          >
            <td className="font-sans">{r.name}</td>
            <td className="pl-3 text-right">{r.count}</td>
            <td className="pl-3 text-right">{((r.won / r.count) * 100).toFixed(0)}%</td>
            <td className={`pl-3 text-right ${pnlColour(r.net)}`}>{fmtMoney(r.net)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}
