import { useState } from 'react'

import {
  fmtCount,
  fmtMoney,
  fmtPrice,
  fmtRupees,
  fmtSigned,
  pnlColour,
} from '../../../../core/lib/format'
import { usePref } from '../../../../core/lib/usePref'
import { keptIn, portfolioOf, type PortfolioSort } from '../../lib/portfolio'
import { PRODUCT_TEXT } from '../../lib/shares'
import type { ShareBookOut } from '../../types'

interface Props {
  /** null until the server has sent it */
  book: ShareBookOut | null
  /** shows a share on its tab; absent: the symbols are plain text */
  onOpen?: (symbol: string) => void
}

const SORT_KEY = 'tradedisha.portfolioSort'
const SORTS: readonly PortfolioSort[] = ['symbol', 'worth', 'day', 'net', 'pct', 'weight']
const asSort = (v: unknown): PortfolioSort =>
  SORTS.includes(v as PortfolioSort) ? (v as PortfolioSort) : 'worth'

const pct = (v: number | null): string => (v === null ? '—' : `${fmtSigned(v, 2)}%`)

/** the columns that sort, in the table's order; the others have no button */
const HEADS: readonly { by: PortfolioSort; label: string; title: string }[] = [
  { by: 'worth', label: 'Worth', title: 'At what a buyer offers now' },
  { by: 'day', label: 'Today', title: 'Since yesterday’s close, or since bought today' },
  {
    by: 'net',
    label: 'Net P&L',
    title: 'What it would make if all of it were sold now, after charges',
  },
  { by: 'pct', label: 'Return', title: 'The net P&L as a part of what it cost' },
  { by: 'weight', label: 'Weight', title: 'Its part of what the whole portfolio is worth' },
]

/**
 * The portfolio (spec §30.6): every share kept from day to day in one table, at the price
 * now, with what each has made and how much of the whole it is. Display only: orders are
 * placed from the share itself, which a click on its symbol opens.
 */
export function SharePortfolio({ book, onOpen }: Props) {
  const [by, setBy] = usePref(SORT_KEY, asSort)
  /** the other way round: smallest first, or Z to A */
  const [flipped, setFlipped] = useState(false)
  if (book === null) return <p className="p-4 text-fg-muted">…</p>
  if (book.reason) return <p className="p-4 text-fg-muted">No shares here: {book.reason}.</p>
  const held = keptIn(book)
  const { rows, all } = portfolioOf(held, by, flipped)
  const sort = (next: PortfolioSort) => {
    if (next === by) setFlipped((f) => !f)
    else {
      setBy(next)
      setFlipped(false)
    }
  }
  /** rising: A to Z as it stands, or a figure flipped */
  const up = (by === 'symbol') !== flipped
  const head = (h: { by: PortfolioSort; label: string; title?: string }, left = false) => (
    <th
      key={h.by}
      className={`font-normal ${left ? 'text-left' : 'text-right'}`}
      aria-sort={by === h.by ? (up ? 'ascending' : 'descending') : 'none'}
    >
      <button
        type="button"
        className={`hover:text-fg ${by === h.by ? 'text-fg' : ''}`}
        title={h.title}
        onClick={() => {
          sort(h.by)
        }}
      >
        {h.label}
        {by === h.by ? (up ? ' ↑' : ' ↓') : ''}
      </button>
    </th>
  )
  return (
    <div className="flex min-h-0 flex-1 flex-col gap-4 overflow-auto p-4 text-xs">
      <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4" data-testid="portfolio-totals">
        <Figure label="Worth now" value={fmtRupees(all.value)} />
        <Figure label="Cost" value={fmtRupees(all.cost)} />
        <Figure label="Today" value={fmtMoney(all.day)} sub={pct(all.dayPct)} tone={all.day} />
        <Figure label="Net P&L" value={fmtMoney(all.net)} sub={pct(all.pct)} tone={all.net} />
      </dl>
      {rows.length === 0 ? (
        <p className="text-fg-muted">No shares held.</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full font-mono whitespace-nowrap [&_td+td]:pl-3 [&_th+th]:pl-3">
            <thead className="text-fg-muted">
              <tr className="h-6 font-sans">
                {head({ by: 'symbol', label: 'Share' }, true)}
                <th className="text-right font-normal">Quantity</th>
                <th className="text-right font-normal" title="What one share cost, before charges">
                  Average
                </th>
                <th className="text-right font-normal">Now</th>
                <th className="text-right font-normal">Cost</th>
                {HEADS.map((h) => head(h))}
              </tr>
            </thead>
            <tbody>
              {rows.map(({ held: p, dayPct, pct: made, weight }) => (
                <tr
                  key={`${p.symbol}-${p.product}`}
                  className="h-7 border-t border-border/60"
                  data-testid={`portfolio-${p.symbol}`}
                >
                  <td className="font-sans">
                    {onOpen ? (
                      <button
                        type="button"
                        className="font-mono hover:underline"
                        title={`Open ${p.name}`}
                        onClick={() => {
                          onOpen(p.symbol)
                        }}
                      >
                        {p.symbol}
                      </button>
                    ) : (
                      <span className="font-mono" title={p.name}>
                        {p.symbol}
                      </span>
                    )}
                    {p.product === 'DELIVERY' ? null : (
                      <span
                        className="ml-2 rounded border border-border px-1 text-[10px] text-fg-muted"
                        title={PRODUCT_TEXT[p.product].title}
                      >
                        {PRODUCT_TEXT[p.product].label}
                      </span>
                    )}
                  </td>
                  <td className="text-right">{fmtCount(p.qty)}</td>
                  <td className="text-right">{fmtPrice(p.average)}</td>
                  <td className="text-right">{fmtPrice(p.ltp)}</td>
                  <td className="text-right">{fmtRupees(p.cost)}</td>
                  <td className="text-right">{fmtRupees(p.value)}</td>
                  <td className={`text-right ${pnlColour(p.day_gross)}`}>
                    {fmtMoney(p.day_gross)} <span className="text-[10px]">{pct(dayPct)}</span>
                  </td>
                  <td className={`text-right ${pnlColour(p.net)}`}>{fmtMoney(p.net)}</td>
                  <td className={`text-right ${pnlColour(p.net)}`}>{pct(made)}</td>
                  <td className="text-right">
                    <Weight value={weight} />
                  </td>
                </tr>
              ))}
            </tbody>
            <tfoot>
              <tr className="h-7 border-t border-border font-semibold" data-testid="portfolio-all">
                <td className="font-sans">
                  {String(rows.length)} share{rows.length === 1 ? '' : 's'}
                </td>
                <td colSpan={3} />
                <td className="text-right">{fmtRupees(all.cost)}</td>
                <td className="text-right">{fmtRupees(all.value)}</td>
                <td className={`text-right ${pnlColour(all.day)}`}>
                  {fmtMoney(all.day)} <span className="text-[10px]">{pct(all.dayPct)}</span>
                </td>
                <td className={`text-right ${pnlColour(all.net)}`}>{fmtMoney(all.net)}</td>
                <td className={`text-right ${pnlColour(all.net)}`}>{pct(all.pct)}</td>
                <td />
              </tr>
            </tfoot>
          </table>
        </div>
      )}
      {book.positions.length > 0 ? (
        <p className="text-fg-muted">
          {String(book.positions.length)} intraday position
          {book.positions.length === 1 ? ' is' : 's are'} not counted here: they are closed today.
        </p>
      ) : null}
    </div>
  )
}

function Figure(props: { label: string; value: string; sub?: string; tone?: number | null }) {
  const { label, value, sub, tone } = props
  return (
    <div className="rounded border border-border bg-bg p-3">
      <dt className="text-[10px] tracking-wide text-fg-muted uppercase">{label}</dt>
      <dd className={`font-mono text-base ${tone === undefined ? '' : pnlColour(tone)}`}>
        {value}
        {sub ? <span className="ml-2 text-xs">{sub}</span> : null}
      </dd>
    </div>
  )
}

/** a share's part of the whole, as a figure and a bar of that length */
function Weight({ value }: { value: number | null }) {
  if (value === null) return '—'
  return (
    <span className="inline-flex items-center gap-2">
      <span className="h-1.5 w-16 rounded bg-bg-row" aria-hidden="true">
        <span
          className="block h-full rounded bg-accent/70"
          style={{ width: `${String(Math.min(100, Math.max(0, value)))}%` }}
        />
      </span>
      {value.toFixed(1)}%
    </span>
  )
}
