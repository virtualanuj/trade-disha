import { Fragment, useState } from 'react'

import { changeShareOrder, withdrawShareOrder } from '../../api'
import { fmtCount, fmtDate, fmtIstTime, fmtPrice, fmtRupees } from '../../../../core/lib/format'
import {
  PRODUCT_TEXT,
  REASON_NOTE,
  STATE_TEXT,
  canChange,
  canWithdraw,
  forDay,
  parseQty,
  sideText,
} from '../../lib/shares'
import { NOT_A_NUMBER, mistyped, parseLevel } from '../../lib/ticket'
import { QUALITY_TEXT } from '../../lib/tradeText'
import { useInFlight } from '../../lib/useInFlight'
import type { FillOut, ShareOrderOut } from '../../types'
import { LevelInput } from '../LevelsEditor/LevelsEditor'

export type ChangeOrder = (id: string, qty: number, limit: number | null) => Promise<unknown>

const COLUMNS = 10
const BUTTON =
  'ml-1 rounded border border-border px-2 py-0.5 text-fg-muted hover:text-fg disabled:opacity-50'

/** "4 at 1,279.50, 6 at 1,280.00" */
const fillsText = (fills: FillOut[] | undefined) =>
  fills?.map((f) => `${fmtCount(f.qty)} at ${fmtPrice(f.price)}`).join(', ')

/** Orders for shares, newest first; one of the trader's still waiting can be changed or taken
 * back. */
export function ShareOrders({
  orders,
  fills = {},
  dated = false,
  change = changeShareOrder,
  withdraw = withdrawShareOrder,
}: {
  orders: ShareOrderOut[]
  /** by order, where they are known */
  fills?: Record<string, FillOut[]>
  /** show each order's day, not only its time */
  dated?: boolean
  change?: ChangeOrder | undefined
  withdraw?: ((id: string) => Promise<unknown>) | undefined
}) {
  const [editing, setEditing] = useState<string | null>(null)
  const { busy, errors, run } = useInFlight()
  return (
    <div className="overflow-x-auto">
      <table className="w-full font-mono whitespace-nowrap [&_td+td]:pl-3 [&_th+th]:pl-3">
        <thead className="text-fg-muted">
          <tr className="h-6 font-sans">
            <th className="text-left font-normal">{dated ? 'Placed' : 'Time'}</th>
            <th className="text-left font-normal">Share</th>
            <th className="text-left font-normal">Order</th>
            <th className="text-right font-normal">Quantity</th>
            <th className="text-right font-normal">Price</th>
            <th className="text-right font-normal">Filled at</th>
            <th className="text-right font-normal">Charges</th>
            <th className="text-left font-normal">State</th>
            <th className="text-left font-normal">For</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {orders.map((o) => {
            const waiting = o.state === 'open'
            const partly = o.filled > 0 && o.filled < o.qty
            const does = sideText(o.side, o.short)
            return (
              <Fragment key={o.id}>
                <tr className="h-7 border-t border-border/60" data-testid={`order-${o.id}`}>
                  <td className="text-fg-muted">
                    {dated ? `${fmtDate(o.placed_ts)} ` : ''}
                    {fmtIstTime(o.placed_ts)}
                  </td>
                  <td>{o.symbol}</td>
                  <td className="font-sans">
                    <span className={does.cls}>{does.label}</span>
                  </td>
                  <td className="text-right">
                    {partly ? `${fmtCount(o.filled)} of ` : ''}
                    {fmtCount(o.qty)}
                  </td>
                  <td className="text-right">{o.limit === null ? 'Market' : fmtPrice(o.limit)}</td>
                  <td className="text-right" title={fillsText(fills[o.id])}>
                    {fmtPrice(o.average)}
                  </td>
                  <td className="text-right text-fg-muted">
                    {o.filled > 0 ? fmtRupees(o.charged) : '—'}
                  </td>
                  <td className="font-sans" title={STATE_TEXT[o.state].title}>
                    <span className={waiting ? 'text-accent' : ''}>
                      {STATE_TEXT[o.state].label}
                      {forDay(o)}
                    </span>
                    {o.quality === 'live' ? null : (
                      <span className="ml-2 text-warn" title={QUALITY_TEXT[o.quality].title}>
                        {QUALITY_TEXT[o.quality].label}
                      </span>
                    )}
                  </td>
                  <td className="font-sans text-fg-muted">
                    {PRODUCT_TEXT[o.product].label}
                    {o.product === 'AUCTION' ? null : ` ${REASON_NOTE[o.reason]}`}
                  </td>
                  <td className="text-right font-sans">
                    {canChange(o) ? (
                      <button
                        type="button"
                        className={BUTTON}
                        aria-label={`Change ${o.symbol} order`}
                        aria-expanded={editing === o.id}
                        onClick={() => {
                          setEditing(editing === o.id ? null : o.id)
                        }}
                      >
                        Change
                      </button>
                    ) : null}
                    {canWithdraw(o) ? (
                      <button
                        type="button"
                        className={BUTTON}
                        aria-label={`Withdraw ${o.symbol} order`}
                        disabled={busy.has(o.id)}
                        onClick={() => {
                          run(o.id, () => withdraw(o.id), 'could not take it back')
                        }}
                      >
                        Withdraw
                      </button>
                    ) : null}
                  </td>
                </tr>
                {o.note !== null ? (
                  <tr>
                    <td colSpan={COLUMNS} className="font-sans text-fg-muted">
                      {STATE_TEXT[o.state].label}: {o.note}
                    </td>
                  </tr>
                ) : null}
                {waiting && errors[o.id] !== undefined ? (
                  <tr>
                    <td colSpan={COLUMNS} className="font-sans text-bear">
                      <span role="alert">Not withdrawn: {errors[o.id]}</span>
                    </td>
                  </tr>
                ) : null}
                {waiting && editing === o.id ? (
                  <tr>
                    <td colSpan={COLUMNS}>
                      <OrderForm
                        order={o}
                        save={change}
                        onDone={() => {
                          setEditing(null)
                        }}
                      />
                    </td>
                  </tr>
                ) : null}
              </Fragment>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

/** Change a waiting order's quantity and limit; an empty limit makes it a market order. */
function OrderForm({
  order,
  save,
  onDone,
}: {
  order: ShareOrderOut
  save: ChangeOrder
  onDone: () => void
}) {
  const [qty, setQty] = useState(String(order.qty))
  const [limit, setLimit] = useState(order.limit === null ? '' : String(order.limit))
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const submit = () => {
    const n = parseQty(qty)
    if (n === null) {
      setError('enter a whole number of shares')
      return
    }
    setBusy(true)
    setError(null)
    save(order.id, n, parseLevel(limit))
      .then(onDone)
      .catch((e: unknown) => {
        setError(e instanceof Error ? e.message : 'could not change the order')
      })
      .finally(() => {
        setBusy(false)
      })
  }
  return (
    <form
      noValidate
      className="flex flex-wrap items-center gap-2 py-1 font-sans"
      aria-label={`Change ${order.symbol} order`}
      onSubmit={(e) => {
        e.preventDefault()
        if (mistyped(e.currentTarget)) setError(NOT_A_NUMBER)
        else submit()
      }}
    >
      <label className="flex items-center gap-1" title="All of it, what has filled included">
        <span className="text-fg-muted">Quantity</span>
        <input
          type="number"
          inputMode="numeric"
          min="1"
          value={qty}
          onChange={(e) => {
            setQty(e.target.value)
          }}
          className="w-20 rounded border border-border bg-bg px-1 py-0.5 text-right font-mono text-fg"
        />
      </label>
      <LevelInput
        label="Limit price"
        hint="Empty: at the market"
        value={limit}
        tick={null}
        onChange={setLimit}
        cls="text-fg-muted"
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

/** Save and Cancel, at the end of a form in a row */
export function FormButtons({ busy, onCancel }: { busy: boolean; onCancel: () => void }) {
  return (
    <>
      <button
        type="submit"
        className="rounded border border-accent px-2 py-0.5 text-accent hover:bg-accent/10 disabled:opacity-50"
        disabled={busy}
      >
        {busy ? 'Saving…' : 'Save'}
      </button>
      <button
        type="button"
        className="rounded border border-border px-2 py-0.5 text-fg-muted hover:text-fg"
        onClick={onCancel}
      >
        Cancel
      </button>
    </>
  )
}
