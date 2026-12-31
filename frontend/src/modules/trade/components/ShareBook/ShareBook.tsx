import { Fragment, useCallback, useEffect, useState } from 'react'
import type { ReactNode } from 'react'

import { fetchShareHistory, payOffLoan, setShareLevels } from '../../api'
import type { ShareDays, ShareLevels } from '../../api'
import {
  fmtCount,
  fmtDate,
  fmtMoney,
  fmtPrice,
  fmtRupees,
  pnlColour,
} from '../../../../core/lib/format'
import { heldIn, levelHints, longTerm, totals } from '../../lib/shares'
import { NOT_A_NUMBER, mistyped, parseLevel } from '../../lib/ticket'
import type {
  PositionOut,
  ShareBookOut,
  ShareHistoryOut,
  ShareSide,
  TradedProduct,
} from '../../types'
import { BonusMark } from '../BonusMark/BonusMark'
import { LevelInput } from '../LevelsEditor/LevelsEditor'
import { CorrectForm, ShareEvents } from '../ShareEvents/ShareEvents'
import type { CorrectHolding } from '../ShareEvents/ShareEvents'
import { FormButtons, ShareOrders } from '../ShareOrders/ShareOrders'
import type { ChangeOrder } from '../ShareOrders/ShareOrders'
import { ShareTicket } from '../ShareTicket/ShareTicket'
import { SoldShares } from '../SoldShares/SoldShares'

type PayOff = (symbol: string) => Promise<unknown>
type SaveLevels = (symbol: string, product: TradedProduct, levels: ShareLevels) => Promise<unknown>

interface Props {
  book: ShareBookOut
  /** the market's day, ISO */
  today: string
  change?: ChangeOrder
  withdraw?: (id: string) => Promise<unknown>
  saveLevels?: SaveLevels
  correct?: CorrectHolding
  payOff?: PayOff
  dismiss?: (id: number) => Promise<unknown>
  loadDays?: (days: ShareDays, signal: AbortSignal) => Promise<ShareHistoryOut>
}

/**
 * The Trade page's Shares view (spec §30.1): the shares held at the price now, those bought with
 * borrowed money (spec §30.4) and those traded intraday apart, the ones sold short that wait for
 * the auction (spec §30.3), the company events on them (spec §30.2), today's orders and sales,
 * and any earlier days asked for.
 */
export function ShareBook({
  book,
  today,
  change,
  withdraw,
  saveLevels = setShareLevels,
  correct,
  payOff = payOffLoan,
  dismiss,
  loadDays = fetchShareHistory,
}: Props) {
  const [ticket, setTicket] = useState<{ held: PositionOut; side: ShareSide } | null>(null)
  const close = useCallback(() => {
    setTicket(null)
  }, [])
  const trade = useCallback((held: PositionOut, side: ShareSide) => {
    setTicket({ held, side })
  }, [])
  const held = heldIn(book).filter((p) => p.symbol === ticket?.held.symbol)
  const table = { today, onTrade: trade, saveLevels, correct }
  return (
    <section
      className="flex min-w-0 flex-1 flex-col gap-3 overflow-auto p-4 text-xs"
      data-testid="share-book"
    >
      {book.reason ? (
        <p className="text-fg-muted">No share trades here: {book.reason}.</p>
      ) : (
        <>
          <Box title="Holdings">
            {book.holdings.length > 0 ? (
              <Held rows={book.holdings} {...table} />
            ) : (
              <p className="text-fg-muted">No shares held.</p>
            )}
          </Box>
          {book.funded.length > 0 ? (
            <Box
              title="Bought with borrowed money"
              note={`interest is ${fmtRupees(book.interest)} a day`}
            >
              <MarginCalls rows={book.funded} />
              <Held rows={book.funded} {...table} payOff={payOff} />
            </Box>
          ) : null}
          {book.positions.length > 0 ? (
            <Box title="Intraday" note="closed at the square-off if you have not closed them">
              <Held rows={book.positions} {...table} />
            </Box>
          ) : null}
          {book.auctions.length > 0 ? (
            <Box
              title="Waiting for the auction"
              note="sold short, and nobody sold them back: the exchange buys them in"
            >
              <Auctions rows={book.auctions} />
            </Box>
          ) : null}
          {book.events.length > 0 ? (
            <Box title="Company events" note="dividends, bonuses and splits on what you hold">
              <ShareEvents
                events={book.events}
                holdings={book.holdings}
                correct={correct}
                dismiss={dismiss}
              />
            </Box>
          ) : null}
          <Box title="Orders">
            {book.orders.length > 0 ? (
              <ShareOrders orders={book.orders} change={change} withdraw={withdraw} />
            ) : (
              <p className="text-fg-muted">No orders today.</p>
            )}
          </Box>
          {book.closed.length > 0 ? (
            <Box title="Sold today">
              <SoldShares lots={book.closed} />
            </Box>
          ) : null}
        </>
      )}
      <Earlier load={loadDays} />
      {ticket ? (
        <ShareTicket
          symbol={ticket.held.symbol}
          side={ticket.side}
          product={traded(ticket.held)}
          ltp={held[0]?.ltp ?? null}
          held={held}
          defaultQty={book.default_qty ?? 1}
          onClose={close}
        />
      ) : null}
    </section>
  )
}

function Box({ title, note, children }: { title: string; note?: string; children: ReactNode }) {
  return (
    <section aria-label={title} className="min-w-0 rounded border border-border bg-bg-elev p-3">
      <h3 className="mb-1 font-semibold">
        {title}
        {note ? <span className="ml-2 font-normal text-fg-muted">{note}</span> : null}
      </h3>
      {children}
    </section>
  )
}

/** those waiting for the auction have no buttons, so an order is always of the other three */
function traded(p: PositionOut): TradedProduct {
  return p.product === 'AUCTION' ? 'INTRADAY' : p.product
}

/** the shares whose loan wants more margin than the bank had (spec §30.4) */
function MarginCalls({ rows }: { rows: PositionOut[] }) {
  return rows.map((p) =>
    p.call_due === null ? null : (
      <p key={p.symbol} className="my-1 rounded bg-warn/15 px-2 py-1 text-warn" role="status">
        Margin call on {p.symbol}: {fmtRupees(p.call_short)} short. Sold on {fmtDate(p.call_due)} at
        the square-off unless the bank has it by then: add money (Config, opening balance), sell
        some, or pay the loan off.
      </p>
    ),
  )
}

const COLUMNS = 11
const BUTTON = 'ml-1 rounded border border-border px-2 py-0.5 text-fg-muted hover:text-fg'

/** Shares held in one product, and what they come to; a row opens into its purchases. */
function Held({
  rows,
  today,
  onTrade,
  saveLevels,
  correct,
  payOff,
}: {
  rows: PositionOut[]
  today: string
  onTrade: (held: PositionOut, side: ShareSide) => void
  saveLevels: SaveLevels
  correct?: CorrectHolding | undefined
  /** for those with a loan */
  payOff?: PayOff
}) {
  const [opened, setOpened] = useState<string | null>(null)
  const [paying, setPaying] = useState<string | null>(null)
  const [editing, setEditing] = useState<string | null>(null)
  const all = totals(rows)
  /** what some cost and others were sold for do not add up to anything */
  const mixed = rows.some((p) => p.short)
  return (
    <div className="overflow-x-auto">
      <table className="w-full font-mono whitespace-nowrap [&_td+td]:pl-3 [&_th+th]:pl-3">
        <thead className="text-fg-muted">
          <tr className="h-6 font-sans">
            <th className="text-left font-normal">Share</th>
            <th className="text-right font-normal">Quantity</th>
            <th className="text-right font-normal" title="What one share cost, before charges">
              Average
            </th>
            <th className="text-right font-normal">Now</th>
            <th
              className="text-right font-normal"
              title="What they were bought for; sold short, what they were sold for"
            >
              Cost
            </th>
            <th
              className="text-right font-normal"
              title="At what a buyer offers now; sold short, at what a seller asks"
            >
              Worth
            </th>
            <th
              className="text-right font-normal"
              title="Since yesterday’s close, or since bought today"
            >
              Today
            </th>
            <th
              className="text-right font-normal"
              title="What it would make if all of it were sold, or bought back, now, after charges"
            >
              Net P&amp;L
            </th>
            <th className="text-right font-normal">Target</th>
            <th className="text-right font-normal">Stop</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {rows.map((p) => (
            <Fragment key={p.symbol}>
              <tr className="h-7 border-t border-border/60" data-testid={`held-${p.symbol}`}>
                <td>
                  <button
                    type="button"
                    className="hover:underline"
                    title={p.name}
                    aria-label={`${p.short ? 'Sales' : 'Purchases'} of ${p.symbol}`}
                    aria-expanded={opened === p.symbol}
                    onClick={() => {
                      setOpened(opened === p.symbol ? null : p.symbol)
                    }}
                  >
                    {p.symbol}
                  </button>
                  <Note p={p} />
                </td>
                <td className="text-right">{fmtCount(p.qty)}</td>
                <td className="text-right">{fmtPrice(p.average)}</td>
                <td className="text-right">{fmtPrice(p.ltp)}</td>
                <td className="text-right">{fmtRupees(p.cost)}</td>
                <td className="text-right">{fmtRupees(p.value)}</td>
                <td className={`text-right ${pnlColour(p.day_gross)}`}>{fmtMoney(p.day_gross)}</td>
                <td className={`text-right ${pnlColour(p.net)}`}>{fmtMoney(p.net)}</td>
                <td className="text-right text-bull">{fmtPrice(p.target)}</td>
                <td className="text-right text-bear">{fmtPrice(p.stop)}</td>
                <td className="text-right font-sans">
                  <TradeButton held={p} side="BUY" onTrade={onTrade} />
                  <TradeButton held={p} side="SELL" onTrade={onTrade} />
                  <button
                    type="button"
                    className={BUTTON}
                    aria-label={`Levels of ${p.symbol}`}
                    aria-expanded={editing === p.symbol}
                    title="Change the target and the stop"
                    onClick={() => {
                      setEditing(editing === p.symbol ? null : p.symbol)
                    }}
                  >
                    Levels
                  </button>
                  {payOff ? (
                    <button
                      type="button"
                      className={BUTTON}
                      aria-label={`Pay off the loan on ${p.symbol}`}
                      aria-expanded={paying === p.symbol}
                      title="Repay what is borrowed from the bank, and hold the shares in full"
                      onClick={() => {
                        setPaying(paying === p.symbol ? null : p.symbol)
                      }}
                    >
                      Pay off
                    </button>
                  ) : null}
                </td>
              </tr>
              {payOff && paying === p.symbol ? (
                <tr>
                  <td colSpan={COLUMNS}>
                    <PayOffForm
                      held={p}
                      payOff={payOff}
                      onDone={() => {
                        setPaying(null)
                      }}
                    />
                  </td>
                </tr>
              ) : null}
              {editing === p.symbol ? (
                <tr>
                  <td colSpan={COLUMNS}>
                    <LevelsForm
                      held={p}
                      save={saveLevels}
                      onDone={() => {
                        setEditing(null)
                      }}
                    />
                  </td>
                </tr>
              ) : null}
              {opened === p.symbol ? (
                <tr>
                  <td colSpan={COLUMNS} className="pb-2 pl-4">
                    <Lots held={p} today={today} correct={correct} />
                  </td>
                </tr>
              ) : null}
            </Fragment>
          ))}
          {rows.length > 1 ? (
            <tr className="h-7 border-t border-border font-semibold" data-testid="held-total">
              <td className="font-sans" colSpan={4}>
                Together
              </td>
              <td className="text-right">{mixed ? '—' : fmtRupees(all.cost)}</td>
              <td className="text-right">{mixed ? '—' : fmtRupees(all.value)}</td>
              <td className={`text-right ${pnlColour(all.day)}`}>{fmtMoney(all.day)}</td>
              <td className={`text-right ${pnlColour(all.net)}`}>{fmtMoney(all.net)}</td>
              <td colSpan={3} />
            </tr>
          ) : null}
        </tbody>
      </table>
    </div>
  )
}

/** Buy or sell from a row. The one that closes it needs shares that are not on an order yet. */
function TradeButton({
  held: p,
  side,
  onTrade,
}: {
  held: PositionOut
  side: ShareSide
  onTrade: (held: PositionOut, side: ShareSide) => void
}) {
  const closes = (side === 'BUY') === p.short
  const label = side === 'SELL' ? 'Sell' : p.short ? 'Buy back' : 'Buy'
  const none = p.short
    ? 'A purchase of all of it is waiting'
    : 'All of it is on a sale, or not settled yet'
  return (
    <button
      type="button"
      className={`${BUTTON} disabled:opacity-50`}
      aria-label={`${label} ${p.symbol}`}
      disabled={closes && (p.sellable === 0 || p.paused !== null)}
      title={closes ? (p.paused ?? (p.sellable === 0 ? none : '')) : ''}
      onClick={() => {
        onTrade(p, side)
      }}
    >
      {label}
    </button>
  )
}

/** Shares sold short that nobody sold back before the close (spec §30.3). */
function Auctions({ rows }: { rows: PositionOut[] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full font-mono whitespace-nowrap [&_td+td]:pl-3 [&_th+th]:pl-3">
        <thead className="text-fg-muted">
          <tr className="h-6 font-sans">
            <th className="text-left font-normal">Share</th>
            <th className="text-right font-normal">Quantity</th>
            <th className="text-right font-normal">Sold at</th>
            <th className="text-right font-normal">Now</th>
            <th className="text-right font-normal">Sold on</th>
            <th className="text-right font-normal">Auction on</th>
            <th
              className="text-right font-normal"
              title="What the auction may cost, less what they were sold for. The price is known once that day’s closing prices are out."
            >
              Kept aside
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map((p) => (
            <tr
              key={p.symbol}
              className="h-7 border-t border-border/60"
              data-testid={`auction-${p.symbol}`}
            >
              <td title={p.name}>{p.symbol}</td>
              <td className="text-right">{fmtCount(p.qty)}</td>
              <td className="text-right">{fmtPrice(p.average)}</td>
              <td className="text-right">{fmtPrice(p.ltp)}</td>
              <td className="text-right">{fmtDate(p.lots[0]?.day)}</td>
              <td className="text-right">{fmtDate(p.lots[0]?.settles_on)}</td>
              <td className="text-right">{fmtRupees(p.margin)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/** Repaying the loan on a share: said once more, as it takes the money at once. */
function PayOffForm({
  held: p,
  payOff,
  onDone,
}: {
  held: PositionOut
  payOff: PayOff
  onDone: () => void
}) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const pay = () => {
    setBusy(true)
    setError(null)
    payOff(p.symbol)
      .then(onDone)
      .catch((e: unknown) => {
        setError(e instanceof Error ? e.message : 'could not reach the server')
      })
      .finally(() => {
        setBusy(false)
      })
  }
  return (
    <div className="flex flex-wrap items-center gap-2 py-1 font-sans" data-testid="pay-off">
      <span>
        Repay {fmtRupees(p.cost - p.margin)} from the bank, and the fee to free the shares if they
        are pledged. {p.symbol} is then a holding, with no more interest.
      </span>
      <button
        type="button"
        className="rounded border border-accent px-2 py-0.5 text-accent hover:bg-accent/10 disabled:opacity-50"
        disabled={busy}
        onClick={pay}
      >
        {busy ? 'Paying…' : 'Pay it off'}
      </button>
      <button type="button" className={BUTTON} onClick={onDone}>
        Cancel
      </button>
      {error ? (
        <span className="text-bear" role="alert">
          Not paid off: {error}
        </span>
      ) : null}
    </div>
  )
}

/** beside a share: that it was sold short, the margin an intraday one holds, the loan on it, the
 * shares still on their way, the bonus shares not on sale yet, or that it waits for news of a
 * company event */
function Note({ p }: { p: PositionOut }) {
  if (p.product === 'INTRADAY') {
    return (
      <span className="ml-2 font-sans text-fg-muted">
        {p.short ? <span className="text-bear">sold short</span> : null}
        {p.short ? ', ' : null}margin {fmtRupees(p.margin)}
      </span>
    )
  }
  const coming = p.qty - p.settled - p.locked
  const listed = p.lots
    .filter((x) => x.bonus)
    .map((x) => x.settles_on)
    .sort()
    .at(-1)
  return (
    <>
      {p.product === 'MTF' ? (
        <span
          className="ml-2 font-sans text-fg-muted"
          title="What you have put in, what the broker lent, and what that has cost; it is in the net P&L"
        >
          yours {fmtRupees(p.margin)}, borrowed {fmtRupees(p.borrowed)}, interest so far{' '}
          {fmtRupees(p.interest)}
        </span>
      ) : null}
      {p.paused !== null ? (
        <span className="ml-2 font-sans text-warn" title={p.paused}>
          paused
        </span>
      ) : null}
      {coming > 0 ? (
        <span className="ml-2 font-sans text-fg-muted" title="Bought, and not in the account yet">
          {fmtCount(coming)} on the way
        </span>
      ) : null}
      {p.locked > 0 ? (
        <span className="ml-2 font-sans text-fg-muted" title="Bonus shares are listed a day later">
          {fmtCount(p.locked)} on sale from {fmtDate(listed)}
        </span>
      ) : null}
    </>
  )
}

/** A share's purchases as they came into the account: the order a sale takes them in. What is held
 * for delivery can be set by hand, for an event the broker never listed. */
function Lots({
  held,
  today,
  correct,
}: {
  held: PositionOut
  today: string
  correct?: CorrectHolding | undefined
}) {
  const [editing, setEditing] = useState(false)
  const done = () => {
    setEditing(false)
  }
  return (
    <>
      <Purchases held={held} today={today} />
      {held.product !== 'DELIVERY' ? null : editing ? (
        <CorrectForm symbol={held.symbol} held={held} save={correct} onDone={done} />
      ) : (
        <button
          type="button"
          className="mt-1 font-sans text-accent hover:underline"
          title="Set what you hold, after a company event the app does not know of"
          onClick={() => {
            setEditing(true)
          }}
        >
          Correct by hand
        </button>
      )}
    </>
  )
}

function Purchases({ held, today }: { held: PositionOut; today: string }) {
  return (
    <table className="[&_td+td]:pl-4 [&_th+th]:pl-4">
      <thead className="font-sans text-fg-muted">
        <tr>
          <th className="text-left font-normal">{held.short ? 'Sold on' : 'Bought on'}</th>
          <th className="text-right font-normal">Quantity</th>
          <th className="text-right font-normal">At</th>
          <th className="text-right font-normal">{held.short ? 'For' : 'Cost'}</th>
          <th
            className="text-left font-normal"
            title="How its gain is taxed: long term after a year"
          >
            Held
          </th>
        </tr>
      </thead>
      <tbody>
        {held.lots.map((x) => (
          <tr key={x.id} data-testid={`lot-${x.id}`}>
            <td>
              {fmtDate(x.day)}
              {x.settles_on > today ? null : <BonusMark lot={x} />}
            </td>
            <td className="text-right">{fmtCount(x.qty)}</td>
            <td className="text-right">{fmtPrice(x.price)}</td>
            <td className="text-right">{fmtRupees(x.cost)}</td>
            <td className="font-sans text-fg-muted">
              {held.product === 'INTRADAY'
                ? 'today'
                : x.settles_on > today
                  ? `${x.bonus ? 'bonus, on sale from' : 'in the account on'} ${fmtDate(x.settles_on)}`
                  : longTerm(x.bonus ? x.settles_on : x.day, today)
                    ? 'long term'
                    : 'short term'}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

/** The target and the stop on a share held; an empty box takes one off. */
function LevelsForm({
  held,
  save,
  onDone,
}: {
  held: PositionOut
  save: SaveLevels
  onDone: () => void
}) {
  const hints = levelHints(held.short)
  const [target, setTarget] = useState(held.target === null ? '' : String(held.target))
  const [stop, setStop] = useState(held.stop === null ? '' : String(held.stop))
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const submit = () => {
    setBusy(true)
    setError(null)
    save(held.symbol, traded(held), { target: parseLevel(target), stop: parseLevel(stop) })
      .then(onDone)
      .catch((e: unknown) => {
        setError(e instanceof Error ? e.message : 'could not change the levels')
      })
      .finally(() => {
        setBusy(false)
      })
  }
  return (
    <form
      noValidate
      className="flex flex-wrap items-center gap-2 py-1 font-sans"
      aria-label={`Levels for ${held.symbol}`}
      onSubmit={(e) => {
        e.preventDefault()
        if (mistyped(e.currentTarget)) setError(NOT_A_NUMBER)
        else submit()
      }}
    >
      <LevelInput
        label="Target"
        hint={hints.target}
        value={target}
        tick={null}
        onChange={setTarget}
        cls="text-bull"
      />
      <LevelInput
        label="Stop"
        hint={hints.stop}
        value={stop}
        tick={null}
        onChange={setStop}
        cls="text-bear"
      />
      <FormButtons busy={busy} onCancel={onDone} />
      {error ? (
        <span className="text-bear" role="alert">
          Not changed: {error}
        </span>
      ) : null}
    </form>
  )
}

/** The orders and sales of earlier days, once a day is picked. */
function Earlier({ load }: { load: NonNullable<Props['loadDays']> }) {
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  const [found, setFound] = useState<ShareHistoryOut | null>(null)
  const [error, setError] = useState<string | null>(null)
  const picked = from !== '' || to !== ''
  useEffect(() => {
    if (!picked) return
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
  }, [picked, from, to, load])
  const field = 'rounded border border-border bg-bg px-2 py-0.5 text-fg'
  return (
    <Box title="Earlier days">
      <div className="flex flex-wrap gap-3">
        <label className="flex items-center gap-1 text-fg-muted">
          From
          <input
            type="date"
            className={field}
            value={from}
            onChange={(e) => {
              setFrom(e.target.value)
            }}
          />
        </label>
        <label className="flex items-center gap-1 text-fg-muted">
          To
          <input
            type="date"
            className={field}
            value={to}
            onChange={(e) => {
              setTo(e.target.value)
            }}
          />
        </label>
      </div>
      {picked && error ? (
        <p className="mt-2 text-bear" role="alert">
          Could not load the orders: {error}
        </p>
      ) : null}
      {picked && found ? (
        <div className="mt-2 flex flex-col gap-3">
          {found.orders.length > 0 ? (
            <ShareOrders orders={found.orders} fills={found.fills} dated />
          ) : (
            <p className="text-fg-muted">No orders on those days.</p>
          )}
          {found.closed.length > 0 ? <SoldShares lots={found.closed} /> : null}
          {found.events.length > 0 ? <ShareEvents events={found.events} holdings={[]} /> : null}
        </div>
      ) : null}
    </Box>
  )
}
