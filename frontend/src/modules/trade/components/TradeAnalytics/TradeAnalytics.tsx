import { memo, useMemo } from 'react'
import type { ReactNode } from 'react'

import { fetchPaperTrades } from '../../api'
import type { PaperTradeOut } from '../../types'
import { instrumentLabel, instrumentName, sideTag } from '../../../../core/lib/direction'
import { fmtDate, fmtDuration, fmtMoney, pnlColour } from '../../../../core/lib/format'
import { byEntryHour, byExpiry, byTimeHeld, byWeekday, topTrades } from '../../lib/tradePatterns'
import type { DayNet, PatternRow } from '../../lib/tradePatterns'
import { REASON_TEXT } from '../../lib/tradeText'
import { useTradeRows } from '../../lib/useTradeRows'
import type { LoadTrades } from '../../lib/useTradeRows'
import { useTradeStore } from '../../store'
import { TradeFilters } from '../TradeFilters/TradeFilters'
import { MarketBreakdown, TradeSummary } from '../TradeSummary/TradeSummary'

interface Props {
  /** the indices and metals to filter by */
  markets: string[]
  /** bumps when a trade changes, so the page refetches */
  revision: number | string
  /** the socket's copies of open and today's trades, newer than the page's fetch */
  latest?: PaperTradeOut[]
  /** today's section, first on the tab and apart from the filters */
  today?: ReactNode
  /** the shares sold, after the trades: a group of their own */
  shares?: ReactNode
  load?: LoadTrades
}

/**
 * The Trade page's Analytics tab: today, then the headline figures, the best and worst trades,
 * and how the closed trades did by weekday, expiry, hour of entry and time held, all for the
 * trades that pass the filters it shares with the Trades tab.
 */
export function TradeAnalytics({
  markets,
  revision,
  latest = [],
  today,
  shares,
  load = fetchPaperTrades,
}: Props) {
  const { loaded, error, open, closed } = useTradeRows(load, revision, latest)
  const shown = useMemo(() => [...open, ...closed], [open, closed])
  return (
    <section
      className="flex min-w-0 flex-1 flex-col gap-3 overflow-auto p-4 text-xs"
      data-testid="trade-analytics"
    >
      {today}
      <TradeFilters markets={markets} />
      {error ? (
        <div className="text-bear" role="alert">
          Could not load the trades: {error}
        </div>
      ) : null}
      {shown.length === 0 ? (
        <Box>
          <div className="text-fg-muted">{loaded ? 'No paper trades match.' : 'Loading…'}</div>
        </Box>
      ) : (
        <>
          <Box>
            <TradeSummary trades={shown} />
          </Box>
          {closed.length > 0 ? <Patterns closed={closed} /> : null}
          <MarketBox trades={shown} />
        </>
      )}
      {shares}
    </section>
  )
}

function Box({ children }: { children: ReactNode }) {
  return <div className="min-w-0 rounded border border-border bg-bg-elev p-3">{children}</div>
}

/** the by-market table brings its own box, as it shows nothing for one market */
function MarketBox({ trades }: { trades: PaperTradeOut[] }) {
  return (
    <div className="min-w-0 rounded border border-border bg-bg-elev p-3 empty:hidden">
      <MarketBreakdown trades={trades} />
    </div>
  )
}

/** The best and worst trades, and the closed trades by weekday, expiry, hour and time held. */
const Patterns = memo(function Patterns({ closed }: { closed: PaperTradeOut[] }) {
  const { gainers, losers } = useMemo(() => topTrades(closed), [closed])
  const tables = useMemo(
    () => ({
      weekday: byWeekday(closed),
      expiry: byExpiry(closed),
      hour: byEntryHour(closed),
      held: byTimeHeld(closed),
    }),
    [closed],
  )
  /** one market's expiry days say little beside another's, which expires on other days */
  const mixed = new Set(closed.map((t) => t.index)).size > 1
  return (
    <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
      <Box>
        <TopTrades id="gainers" title="Top gainers" trades={gainers} none="No winning trades." />
      </Box>
      <Box>
        <TopTrades id="losers" title="Top losers" trades={losers} none="No losing trades." />
      </Box>
      <Box>
        <PatternTable id="weekday" title="By weekday" head="Opened on" rows={tables.weekday} />
      </Box>
      <Box>
        <PatternTable
          id="expiry"
          title="By expiry"
          head="Opened on"
          rows={tables.expiry}
          note={
            mixed
              ? 'Each trade against its own contract’s expiry. Pick one market above to compare like with like.'
              : undefined
          }
        />
      </Box>
      <Box>
        <PatternTable id="hour" title="By entry time" head="Opened" rows={tables.hour} />
      </Box>
      <Box>
        <PatternTable id="held" title="By time held" head="Held" rows={tables.held} />
      </Box>
    </div>
  )
})

/** the best or worst trades; a row's name opens the trade's chart */
function TopTrades({
  id,
  title,
  trades,
  none,
}: {
  id: string
  title: string
  trades: PaperTradeOut[]
  none: string
}) {
  const show = useTradeStore((s) => s.showTradeChart)
  return (
    <div className="overflow-x-auto" data-testid={`top-${id}`}>
      <h3 className="mb-1 font-semibold">{title}</h3>
      {trades.length === 0 ? (
        <div className="text-fg-muted">{none}</div>
      ) : (
        <table className="w-full font-mono whitespace-nowrap">
          <thead className="text-fg-muted">
            <tr className="h-6 font-sans">
              <th className="text-left font-normal">Trade</th>
              <th className="pl-3 text-right font-normal">Date</th>
              <th className="pl-3 text-left font-normal">Exit</th>
              <th className="pl-3 text-right font-normal">Held</th>
              <th className="pl-3 text-right font-normal">Net</th>
            </tr>
          </thead>
          <tbody>
            {trades.map((t) => (
              <tr
                key={t.id}
                className="h-6 border-t border-border/60"
                data-testid={`top-trade-${t.id}`}
              >
                <td>
                  <button
                    type="button"
                    className="hover:underline"
                    aria-label={`Chart of ${t.index} ${instrumentLabel(t)}`}
                    title="Chart of this trade"
                    onClick={() => {
                      show(t.id)
                    }}
                  >
                    {t.index} {instrumentName(t)}{' '}
                    <span className="text-fg-muted">{sideTag(t.direction)}</span>
                  </button>
                </td>
                <td className="pl-3 text-right">{fmtDate(t.entry_ts)}</td>
                <td className="pl-3 font-sans">
                  {t.exit_reason ? REASON_TEXT[t.exit_reason] : '—'}
                </td>
                <td className="pl-3 text-right text-fg-muted">
                  {fmtDuration(t.exit_ts === null ? null : t.exit_ts - t.entry_ts)}
                </td>
                <td className={`pl-3 text-right ${pnlColour(t.net)}`}>{fmtMoney(t.net)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  )
}

const dayText = (d: DayNet) => `${fmtDate(d.ts)} ${fmtMoney(d.net)}`

/** the days behind a row, for its hover: one bad day can make a pattern */
const daysText = (r: PatternRow) =>
  r.days === 1
    ? `One day: ${dayText(r.bestDay)}`
    : `Best day ${dayText(r.bestDay)} · worst day ${dayText(r.worstDay)}`

function PatternTable({
  id,
  title,
  head,
  rows,
  note,
}: {
  id: string
  title: string
  /** the first column's heading */
  head: string
  rows: PatternRow[]
  note?: string | undefined
}) {
  const largest = Math.max(...rows.map((r) => Math.abs(r.net)))
  return (
    <div className="overflow-x-auto" data-testid={`pattern-${id}`}>
      <h3 className="mb-1 font-semibold">{title}</h3>
      <table className="w-full font-mono whitespace-nowrap">
        <thead className="text-fg-muted">
          <tr className="h-6 font-sans">
            <th className="text-left font-normal">{head}</th>
            <th
              className="pl-3 text-right font-normal"
              title="Different days behind the row: the fewer, the weaker the pattern"
            >
              Days
            </th>
            <th className="pl-3 text-right font-normal">Trades</th>
            <th className="pl-3 text-right font-normal">Hit</th>
            <th className="pl-3 text-right font-normal">Per trade</th>
            <th className="pl-3 text-right font-normal">Net</th>
            <th className="w-1/4 min-w-20 pl-3" aria-hidden="true" />
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr
              key={r.key}
              className="h-6 border-t border-border/60"
              title={daysText(r)}
              data-testid={`pattern-${id}-${r.key}`}
            >
              <td className="font-sans">{r.label}</td>
              <td className="pl-3 text-right text-fg-muted">{r.days}</td>
              <td className="pl-3 text-right">{r.trades}</td>
              <td className="pl-3 text-right">{((r.wins / r.trades) * 100).toFixed(0)}%</td>
              <td className={`pl-3 text-right ${pnlColour(r.perTrade)}`}>{fmtMoney(r.perTrade)}</td>
              <td className={`pl-3 text-right ${pnlColour(r.net)}`}>{fmtMoney(r.net)}</td>
              <td className="pl-3" aria-hidden="true">
                <NetBar net={r.net} largest={largest} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {note ? <div className="mt-1 whitespace-normal text-fg-muted">{note}</div> : null}
    </div>
  )
}

/** the net as a bar from a zero line: right for a gain, left for a loss, to the table's
 * largest */
function NetBar({ net, largest }: { net: number; largest: number }) {
  const width = largest > 0 ? `${((Math.abs(net) / largest) * 100).toFixed(1)}%` : '0%'
  return (
    <div className="flex h-2.5 items-stretch">
      <div className="flex flex-1 justify-end">
        {net < 0 ? <div className="rounded-l bg-bear" style={{ width }} /> : null}
      </div>
      <div className="w-px bg-border" />
      <div className="flex-1">
        {net > 0 ? <div className="h-full rounded-r bg-bull" style={{ width }} /> : null}
      </div>
    </div>
  )
}
