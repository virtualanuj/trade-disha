import { useEffect, useMemo, useState } from 'react'

import { instrumentLabel, instrumentName, sideTag } from '../../../../core/lib/direction'
import {
  fmtDate,
  fmtDuration,
  fmtMoney,
  fmtPrice,
  fmtRupees,
  pnlColour,
} from '../../../../core/lib/format'
import { fetchTradeDay } from '../../api'
import { dayFigures } from '../../lib/tradeDay'
import type { DayFigures } from '../../lib/tradeDay'
import { REASON_TEXT, timeOn } from '../../lib/tradeText'
import { useTradeStore } from '../../store'
import type { DayCashOut, PaperTradeOut, TradeDayOut } from '../../types'
import { ShareEvents } from '../ShareEvents/ShareEvents'
import { SoldShares } from '../SoldShares/SoldShares'
import { Figure } from '../TradeSummary/TradeSummary'

export type LoadDay = (day: string, signal: AbortSignal) => Promise<TradeDayOut>

interface Props {
  /** the market clock's day, ISO: a new one refetches */
  marketDay: string
  /** bumps when a trade or the bank's cash changes, so the section refetches */
  revision: string
  /** the socket's copies of the trades, newer than the fetch */
  latest?: PaperTradeOut[]
  load?: LoadDay
}

/**
 * Today at the head of the Analytics tab (spec §8.11): what the day made, what
 * it did to the cash, and each of its trades. Apart from the page's filters, whose dates are of
 * entry: a trade counts here on the day it closed. An earlier day can be picked.
 */
export function TradeDay({ marketDay, revision, latest = [], load = fetchTradeDay }: Props) {
  /** '' follows the market's day */
  const [picked, setPicked] = useState('')
  const [fetched, setFetched] = useState<TradeDayOut | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    const ctl = new AbortController()
    load(picked, ctl.signal)
      .then((d) => {
        setFetched(d)
        setError(null)
      })
      .catch((e: unknown) => {
        if (!ctl.signal.aborted) setError(e instanceof Error ? e.message : 'failed to load')
      })
    return () => {
      ctl.abort()
    }
  }, [picked, marketDay, revision, load])

  const figures = useMemo(() => {
    if (!fetched) return null
    const byId = new Map(latest.map((t) => [t.id, t]))
    return dayFigures({ ...fetched, trades: fetched.trades.map((t) => byId.get(t.id) ?? t) })
  }, [fetched, latest])

  return (
    <section
      className="flex min-w-0 flex-col gap-3 rounded border border-border bg-bg-elev p-3"
      aria-label="The day"
      data-testid="trade-day"
    >
      <div className="flex flex-wrap items-center gap-3">
        <h3 className="text-sm font-semibold">
          {fetched?.today === false ? null : 'Today '}
          {fmtDate(fetched?.day ?? marketDay)}
        </h3>
        <input
          type="date"
          aria-label="Day"
          title="Show another day"
          className="rounded border border-border bg-bg px-2 py-0.5 text-fg"
          value={picked || marketDay}
          max={marketDay}
          onChange={(e) => {
            setPicked(e.target.value === marketDay ? '' : e.target.value)
          }}
        />
        {picked ? (
          <button
            type="button"
            className="text-accent hover:underline"
            onClick={() => {
              setPicked('')
            }}
          >
            Back to today
          </button>
        ) : null}
      </div>
      {error ? (
        <div className="text-bear" role="alert">
          Could not load the day: {error}
        </div>
      ) : null}
      {fetched && figures ? (
        <>
          <Results f={figures} today={fetched.today} />
          <Cash cash={fetched.cash} today={fetched.today} />
          <DayTrades f={figures} day={fetched.day} today={fetched.today} />
          {figures.sold ? <SoldShares lots={fetched.shares} /> : null}
          {fetched.share_events.length > 0 ? (
            <ShareEvents events={fetched.share_events} holdings={[]} />
          ) : null}
        </>
      ) : error ? null : (
        <div className="text-fg-muted">Loading…</div>
      )}
    </section>
  )
}

const count = (n: number, what: string) => `${String(n)} ${what}`

/** The day's result: closed and open trades apart, the hit rate and the charges. */
function Results({ f, today }: { f: DayFigures; today: boolean }) {
  const s = f.summary
  return (
    <div className="grid grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-6">
      <Figure
        label="Net profit / loss"
        value={fmtMoney(f.net)}
        cls={pnlColour(f.net)}
        sub={today ? 'closed and open together' : 'trades closed that day'}
        help="After charges. A trade held overnight, or a share, counts whole on the day it is closed or sold; the shares still held are on the Shares view."
        id="day-net"
      />
      <Figure
        label="Closed"
        value={fmtMoney(s.net)}
        cls={pnlColour(s.net)}
        sub={count(s.closed, s.closed === 1 ? 'trade' : 'trades')}
        id="day-closed"
      />
      <Figure
        label={today ? 'Open now' : 'Held overnight'}
        value={fmtMoney(f.heldNet)}
        cls={pnlColour(f.heldNet)}
        sub={count(f.held.length, f.held.length === 1 ? 'trade' : 'trades')}
        help={
          today
            ? 'Net so far, since each was opened, at the price now'
            : 'Still open when that day ended; their result is on the day they closed'
        }
        id="day-open"
      />
      {f.sold ? (
        <Figure
          label="Shares sold"
          value={fmtMoney(f.sold.net)}
          cls={pnlColour(f.sold.net)}
          sub={`${count(f.sold.count, f.sold.count === 1 ? 'purchase' : 'purchases')} sold · charges ${fmtRupees(f.sold.charges)}`}
          help="Net, after the charges of buying and selling"
          id="day-shares"
        />
      ) : null}
      {f.events ? (
        <Figure
          label="Company events"
          value={fmtMoney(f.events.net)}
          cls={pnlColour(f.events.net)}
          sub={f.events.tax > 0 ? `after ${fmtRupees(f.events.tax)} tax` : 'on shares held'}
          help="Dividends and other events on the shares held, on their ex-date; the money comes later"
          id="day-events"
        />
      ) : null}
      <Figure
        label="Hit rate"
        value={s.hitRate === null ? '—' : `${(s.hitRate * 100).toFixed(0)}%`}
        sub={`${count(s.wins, 'won')} · ${count(s.losses, 'lost')}`}
        help="Share of the day's closed trades with a positive net"
        id="day-hit"
      />
      <Figure
        label="Charges"
        value={fmtMoney(-s.cost)}
        sub="of the closed trades, in their net"
        id="day-charges"
      />
    </div>
  )
}

/** The day's cash: what it began with, what came in and went out, and what arrives later. */
function Cash({ cash, today }: { cash: DayCashOut; today: boolean }) {
  return (
    <div className="grid grid-cols-2 gap-x-4 gap-y-3 border-t border-border/60 pt-3 sm:grid-cols-5">
      <Figure label="Cash at start" value={fmtRupees(cash.start)} id="day-cash-start" />
      <Figure
        label="Cash in"
        value={fmtMoney(cash.paid_in)}
        cls={pnlColour(cash.paid_in)}
        help="Money arrived from earlier days' trades, and deposits"
        id="day-cash-in"
      />
      <Figure
        label="Cash out"
        value={fmtMoney(cash.paid_out)}
        cls={pnlColour(cash.paid_out)}
        help="Option premiums, shares bought, futures losses, charges and withdrawals"
        id="day-cash-out"
      />
      <Figure
        label={today ? 'Cash now' : 'Cash at end'}
        value={fmtRupees(cash.end)}
        help="Before the margin held, which is not spent"
        id="day-cash-end"
      />
      <Figure
        label="Arriving later"
        value={fmtMoney(cash.arriving)}
        cls={pnlColour(cash.arriving)}
        sub="not in the cash yet"
        help="What the day's sales of options and shares, and futures gains, bring in the next working day. This is why the cash does not move by the day's profit."
        id="day-cash-later"
      />
    </div>
  )
}

/** The day's trades, those still held first. */
function DayTrades({ f, day, today }: { f: DayFigures; day: string; today: boolean }) {
  const trades = [...f.held, ...f.closed]
  if (trades.length === 0) {
    if (f.sold ?? f.events) return null
    return (
      <div className="border-t border-border/60 pt-3 text-fg-muted">
        {today ? 'No trades today.' : 'No trades that day.'}
      </div>
    )
  }
  return (
    <div className="overflow-x-auto">
      <table className="w-full font-mono whitespace-nowrap">
        <thead className="text-fg-muted">
          <tr className="h-6 font-sans">
            <th className="text-left font-normal">Trade</th>
            <th className="pl-3 text-right font-normal">Opened</th>
            <th className="pl-3 text-right font-normal">Closed</th>
            <th className="pl-3 text-right font-normal">Held</th>
            <th className="pl-3 text-right font-normal">In</th>
            <th className="pl-3 text-right font-normal">{today ? 'Out / now' : 'Out'}</th>
            <th className="pl-3 text-left font-normal">Exit</th>
            <th className="pl-3 text-right font-normal">Net</th>
          </tr>
        </thead>
        <tbody>
          {trades.map((t) => (
            <DayTrade key={t.id} t={t} day={day} today={today} held={f.held.includes(t)} />
          ))}
        </tbody>
      </table>
    </div>
  )
}

/** one trade of the day; its name opens its chart. A trade held past the day has no exit yet,
 * and its result only when the day is today */
function DayTrade({
  t,
  day,
  today,
  held,
}: {
  t: PaperTradeOut
  day: string
  today: boolean
  held: boolean
}) {
  const show = useTradeStore((s) => s.showTradeChart)
  /** a time on another day than this shows its date */
  const noon = Date.parse(`${day}T12:00:00+05:30`)
  const net = held ? (today ? t.live_net : null) : t.net
  const out = held ? (today ? t.close_price : null) : t.exit_price
  const exit = t.exit_reason ? REASON_TEXT[t.exit_reason] : '—'
  return (
    <tr className="h-6 border-t border-border/60" data-testid={`day-trade-${t.id}`}>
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
      <td className="pl-3 text-right">{timeOn(t.entry_ts, noon)}</td>
      <td className="pl-3 text-right">
        {held || t.exit_ts === null ? '—' : timeOn(t.exit_ts, noon)}
      </td>
      <td className="pl-3 text-right text-fg-muted">
        {held || t.exit_ts === null ? '—' : fmtDuration(t.exit_ts - t.entry_ts)}
      </td>
      <td className="pl-3 text-right">{fmtPrice(t.entry_price)}</td>
      <td className="pl-3 text-right">{fmtPrice(out)}</td>
      <td className={`pl-3 font-sans ${held ? 'text-accent' : ''}`}>
        {held ? (today ? 'Open' : 'Held overnight') : exit}
      </td>
      <td className={`pl-3 text-right ${pnlColour(net)}`}>{fmtMoney(net)}</td>
    </tr>
  )
}
