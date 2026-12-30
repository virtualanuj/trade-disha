import { useEffect, useState } from 'react'

import { fetchBankStatement } from '../../api'
import type { StatementQuery } from '../../api'
import type { BankStatementOut, StatementKind, StatementRowOut } from '../../types'
import { instrumentLabel } from '../../../../core/lib/direction'
import {
  fmtCount,
  fmtDate,
  fmtIstTime,
  fmtMoney,
  fmtRupees,
  pnlColour,
} from '../../../../core/lib/format'
import { SHARES_HASH } from '../../lib/views'
import { usePref } from '../../../../core/lib/usePref'

/** The statement's date order, remembered in this browser. */
export const ORDER_KEY = 'tradedisha.bankOrder'
type Order = 'asc' | 'desc'
/** newest first unless `asc` was stored */
const asOrder = (v: unknown): Order => (v === 'asc' ? 'asc' : 'desc')
const ORDER_TEXT: Record<Order, string> = { desc: 'Newest first', asc: 'Oldest first' }

const KIND_TEXT: Record<StatementKind, string> = {
  OPEN: 'Opening deposit',
  DEPOSIT: 'Deposit',
  WITHDRAW: 'Withdrawal',
  PREMIUM: 'Premium paid',
  SALE: 'Option sold',
  MARGIN: 'Margin held',
  DAILY: 'Evening settlement',
  RELEASE: 'Margin freed',
  ARRIVE: 'Money arrived',
  BUY: 'Shares bought',
  SELL: 'Shares sold',
  SHORTAGE: 'Kept for the auction',
  AUCTION: 'Bought at the auction',
  DIVIDEND: 'Dividend',
  FRACTION: 'Part of a share',
  CORRECTION: 'Correction',
  FUNDED: 'Shares bought on a loan',
  REPAID: 'Shares sold, loan repaid',
  INTEREST: 'Interest',
  TOPUP: 'Margin changed',
  PAYOFF: 'Loan paid off',
  BLOCK: 'Blocked',
  SETTLE: 'Settled',
}

const KIND_HELP: Record<StatementKind, string> = {
  OPEN: 'The cash first put in: the opening balance when the bank was opened.',
  DEPOSIT: 'The opening balance was raised in Config: the difference is cash in.',
  WITHDRAW: 'The opening balance was lowered in Config: the difference is cash out.',
  PREMIUM: 'An option was bought: its premium and charges are paid at once.',
  SALE: 'An option was sold: the money, less charges, arrives the next working day.',
  MARGIN:
    'A future was opened, or shares were bought or sold short intraday: the margin is held, and the charges are paid.',
  DAILY:
    'A future held overnight: the day’s loss is paid at once, its gain arrives the next working day, and the margin follows the price.',
  RELEASE:
    'A future was closed, or intraday shares were sold or bought back: the margin is free again. A loss and the charges are paid at once; a profit arrives the next working day.',
  ARRIVE: 'What a trade brought in reached the account.',
  BUY: 'Shares were bought for delivery: their cost and charges are paid at once.',
  SELL: 'Shares were sold: the money, less charges, arrives the next settlement day. From settled shares it can buy again before that.',
  SHORTAGE:
    'Shares sold short were not bought back by the close: what the auction may cost, less what they were sold for, is kept aside.',
  AUCTION:
    'The exchange bought in shares that were sold short: what they cost above the sale is paid with its penalty, and what was kept aside is free again.',
  DIVIDEND:
    'A share held went ex-dividend: the money, less the tax held back, arrives some weeks later.',
  FRACTION:
    'A bonus or a split left a part of a share, which is paid in cash and arrives some weeks later.',
  CORRECTION: 'Cash that came or went with a holding the trader corrected by hand.',
  FUNDED:
    'Shares were bought with borrowed money: your part of the cost is held as margin, and the charges are paid.',
  REPAID:
    'They were sold: the loan is repaid, and your margin with what they made, less charges, arrives the next settlement day.',
  INTEREST: 'A day’s interest on all that is borrowed.',
  TOPUP:
    'The evening’s closing price changed the margin that shares bought with borrowed money need: more is held, or some is free again.',
  PAYOFF: 'The loan on a share was repaid from the cash: it is held in full from then on.',
  BLOCK: 'A trade opened, when the bank still held premiums: its premium or margin, plus charges.',
  SETTLE: 'That trade closed: the held money was freed and its net P&L settled at once.',
}

interface Props {
  /** the indices and metals to filter by */
  markets: string[]
  /** the app trades shares: they are a market to filter by */
  shares?: boolean
  /** bumps when a trade changes, so the statement refetches */
  revision: number
  /** changes when money moves with no trade (a deposit, or a new day's arrivals): refetches */
  cashMoves: string
  load?: (q: StatementQuery, signal: AbortSignal) => Promise<BankStatementOut>
}

/**
 * The paper bank's statement, a view of the Trade page: every cash move with the
 * cash, the margin held, the money arriving and what is free after it (spec §29.1); newest first
 * unless the trader flips the order.
 */
export function BankStatement({
  markets,
  shares = false,
  revision,
  cashMoves,
  load = fetchBankStatement,
}: Props) {
  const [index, setIndex] = useState('')
  const [kind, setKind] = useState<StatementKind | ''>('')
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  const [statement, setStatement] = useState<BankStatementOut | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [order, setOrder] = usePref(ORDER_KEY, asOrder)
  const flip = () => {
    setOrder(order === 'desc' ? 'asc' : 'desc')
  }

  useEffect(() => {
    const ctl = new AbortController()
    load({ index, kind, from, to }, ctl.signal)
      .then((s) => {
        setStatement(s)
        setError(null)
      })
      .catch((e: unknown) => {
        if (!ctl.signal.aborted) setError(e instanceof Error ? e.message : 'failed to load')
      })
    return () => {
      ctl.abort()
    }
  }, [index, kind, from, to, revision, cashMoves, load])

  const field = 'rounded border border-border bg-bg px-2 py-1 text-fg'
  // the server sends oldest first, each row with the figures after it: only the display flips
  const sent = statement?.rows ?? []
  const rows = order === 'desc' ? [...sent].reverse() : sent
  return (
    <section
      className="flex min-w-0 flex-1 flex-col gap-3 overflow-auto p-4 text-xs"
      data-testid="statement"
    >
      <div className="flex flex-wrap items-end gap-3">
        <label className="flex flex-col gap-1 text-fg-muted">
          Market
          <select
            className={field}
            value={index}
            onChange={(e) => {
              setIndex(e.target.value)
            }}
          >
            <option value="">All</option>
            {markets.map((m) => (
              <option key={m} value={m}>
                {m}
              </option>
            ))}
            {shares ? <option value={SHARES}>Shares</option> : null}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-fg-muted">
          Kind
          <select
            className={field}
            value={kind}
            onChange={(e) => {
              setKind(e.target.value as StatementKind | '')
            }}
          >
            <option value="">Any</option>
            {(Object.keys(KIND_TEXT) as StatementKind[]).map((k) => (
              <option key={k} value={k}>
                {KIND_TEXT[k]}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-fg-muted">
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
        <label className="flex flex-col gap-1 text-fg-muted">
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
        <button
          type="button"
          className={`${field} hover:border-accent`}
          title="Flip the date order"
          onClick={flip}
        >
          {ORDER_TEXT[order]}
        </button>
      </div>

      {error ? (
        <div className="text-bear" role="alert">
          Could not load the statement: {error}
        </div>
      ) : null}

      <div className="rounded border border-border bg-bg-elev p-3">
        {rows.length === 0 ? (
          <div className="text-fg-muted">
            {statement ? 'No cash moves match.' : error ? '' : 'Loading…'}
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full font-mono whitespace-nowrap" data-testid="bank-statement">
              <thead className="text-fg-muted">
                <tr className="h-6 font-sans">
                  <td colSpan={3} />
                  <th className={GROUP} colSpan={4} scope="colgroup">
                    This move
                  </th>
                  <th className={`${GROUP} pl-6`} colSpan={4} scope="colgroup">
                    The bank after it
                  </th>
                </tr>
                <tr className="h-6 font-sans">
                  <th
                    className="text-left font-normal"
                    aria-sort={order === 'desc' ? 'descending' : 'ascending'}
                  >
                    <button
                      type="button"
                      className="hover:text-fg"
                      title={`${ORDER_TEXT[order]}: click to flip`}
                      onClick={flip}
                    >
                      Date {order === 'desc' ? '↓' : '↑'}
                    </button>
                  </th>
                  <th className="pl-3 text-left font-normal">Kind</th>
                  <th className="pl-3 text-left font-normal">Trade</th>
                  <th className={FIGURE}>Cash</th>
                  <th className={FIGURE} title="Held for an open future, or freed">
                    Margin
                  </th>
                  <th className={FIGURE} title="On its way to the bank, or arrived">
                    Arriving
                  </th>
                  <th className={FIGURE} title="The order's charges, already in the other figures">
                    Charges
                  </th>
                  <th className={`${FIGURE} pl-6`}>Cash</th>
                  <th className={FIGURE}>Margin held</th>
                  <th className={FIGURE}>Arriving</th>
                  <th className={FIGURE} title="Cash less the margin held">
                    Balance
                  </th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r, i) => (
                  <Row
                    key={`${r.kind}-${r.trade_id ?? r.order_id ?? ''}-${String(r.ts)}-${String(i)}`}
                    r={r}
                  />
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </section>
  )
}

const FIGURE = 'pl-3 text-right font-normal'
const GROUP = 'text-right text-[10px] font-normal uppercase tracking-wide'

/** a signed figure; blank when the move leaves it alone */
const moved = (v: number) => (v === 0 ? '' : fmtMoney(v))

/** the market the server files every share's rows under */
const SHARES = 'SHARES'

/** the trade a row belongs to, e.g. `NIFTY 24500 CE`, or the shares, `RELIANCE ×10`; empty
 * for a cash move with neither */
function tradeText(r: StatementRowOut): string {
  if (r.index === SHARES) {
    return r.qty ? `${r.trading_symbol ?? ''} ×${fmtCount(r.qty)}` : (r.trading_symbol ?? '')
  }
  if (r.direction === null || r.index === null) return ''
  const label = instrumentLabel({
    direction: r.direction,
    strike: r.strike ?? 0,
    index: r.index,
    ...(r.trading_symbol === null ? {} : { trading_symbol: r.trading_symbol }),
  })
  return `${r.index} ${label}`
}

/** a trade of a market this app does not run: its Trade page is in the app that does */
const OTHER_APP = "Another app's market: its detail is on that app's Trade page"

/**
 * One statement line. Another app's market's trade (`own` false; one account per
 * database) is a plain ledger line: its money as any other, so the balance adds up, but no
 * link, since this app's Trade page does not hold it. A figure the move leaves alone is blank;
 * the opening deposit is shown unsigned, every other move signed. Money arrives on a day, so
 * that row shows no time.
 */
function Row({ r }: { r: StatementRowOut }) {
  const trade = tradeText(r)
  return (
    <tr className="h-6 border-t border-border" data-testid="statement-row">
      <td className="text-fg-muted">
        {fmtDate(r.ts)}
        {r.kind === 'ARRIVE' ? '' : ` ${fmtIstTime(r.ts)}`}
      </td>
      <td className="pl-3 font-sans" title={KIND_HELP[r.kind]}>
        {KIND_TEXT[r.kind]}
      </td>
      <td className="pl-3 font-sans">
        {!trade ? null : r.own ? (
          <a
            href={r.index === SHARES ? `#${SHARES_HASH}` : '#trades'}
            className="hover:underline"
            title={r.index === SHARES ? 'Show the shares' : 'Show the trades'}
          >
            {trade}
          </a>
        ) : (
          <span className="text-fg-muted" title={OTHER_APP}>
            {trade}
          </span>
        )}
      </td>
      <td className={`pl-3 text-right ${pnlColour(r.cash)}`}>
        {r.kind === 'OPEN' ? fmtRupees(r.cash) : moved(r.cash)}
      </td>
      <td className="pl-3 text-right text-fg-muted">{moved(r.held)}</td>
      <td className="pl-3 text-right text-fg-muted">{moved(r.due)}</td>
      <td className="pl-3 text-right text-fg-muted">
        {r.charges === 0 ? '' : fmtRupees(r.charges)}
      </td>
      <td className="pl-6 text-right">{fmtRupees(r.balance)}</td>
      <td className="pl-3 text-right text-fg-muted">{fmtRupees(r.blocked)}</td>
      <td className="pl-3 text-right text-fg-muted">{fmtRupees(r.arriving)}</td>
      <td className={`pl-3 text-right ${r.available <= 0 ? 'text-bear' : ''}`}>
        {fmtRupees(r.available)}
      </td>
    </tr>
  )
}
