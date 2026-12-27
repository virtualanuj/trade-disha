import { useId } from 'react'

import { setTradeProduct } from '../../api'
import { fmtDate, fmtIstTime } from '../../../../core/lib/format'
import { useInFlight } from '../../lib/useInFlight'
import { useTradeStore } from '../../store'
import type { PaperTradeOut, Product } from '../../types'

const PRODUCT_TEXT: Record<Product, { label: string; title: string }> = {
  INTRADAY: { label: 'Intraday', title: 'Squared off the same day if you have not closed it' },
  CARRY: { label: 'Carry', title: 'Held overnight, until you close it or its contract ends' },
}

/** Intraday or Carry for a trade about to open (spec §8.10). */
export function ProductChoice({
  value,
  onChange,
  until,
  refusal,
  intradayRefusal,
}: {
  value: Product
  onChange: (p: Product) => void
  /** the last day it may be carried to, ISO; left out where it is not known */
  until?: string | null
  /** why it cannot be carried, when it cannot */
  refusal?: string | null
  /** why it cannot be an intraday trade, when it cannot: one to carry still may open */
  intradayRefusal?: string | null
}) {
  const name = useId()
  return (
    <div
      className="flex flex-wrap items-center gap-x-3 gap-y-1"
      role="radiogroup"
      aria-label="Intraday or carry"
    >
      {(Object.keys(PRODUCT_TEXT) as Product[]).map((p) => (
        <label key={p} className="flex items-center gap-1" title={PRODUCT_TEXT[p].title}>
          <input
            type="radio"
            name={name}
            checked={value === p}
            disabled={p === 'CARRY' ? refusal != null : intradayRefusal != null}
            onChange={() => {
              onChange(p)
            }}
          />
          {PRODUCT_TEXT[p].label}
        </label>
      ))}
      {intradayRefusal != null ? (
        <span className="text-fg-muted" data-testid="intraday-note">
          {intradayRefusal}
        </span>
      ) : null}
      {refusal != null ? (
        <span className="text-fg-muted" data-testid="carry-note">
          {refusal}
        </span>
      ) : value === 'CARRY' && until ? (
        <span className="text-fg-muted" data-testid="carry-note">
          until {fmtDate(until)} at the latest
        </span>
      ) : null}
    </div>
  )
}

/** On a trade held overnight: until when, and a margin call if there is one. */
export function CarryBadge({ trade }: { trade: PaperTradeOut }) {
  const { product, last_day, call_due } = trade
  return (
    <>
      {product === 'CARRY' ? (
        <span
          className="ml-2 rounded bg-accent/15 px-1 font-sans text-accent"
          title={`Held overnight${last_day ? `, until ${fmtDate(last_day)} at the latest` : ''}`}
        >
          carry
        </span>
      ) : null}
      {call_due !== null ? (
        <span
          className="ml-2 rounded bg-warn/20 px-1 font-sans text-warn"
          title={`The paper bank is short of money: closed from ${fmtDate(call_due)} ${fmtIstTime(call_due).slice(0, 5)} unless it is covered`}
        >
          margin call
        </span>
      ) : null}
    </>
  )
}

/** Switches an open trade to the other product; the server may refuse, with its reason. */
export function ProductSwitch({
  trade,
  save = setTradeProduct,
}: {
  trade: PaperTradeOut
  save?: (tradeId: string, product: Product) => Promise<PaperTradeOut>
}) {
  const { busy, errors, run } = useInFlight()
  const applyTrades = useTradeStore((s) => s.applyTrades)
  const other: Product = trade.product === 'CARRY' ? 'INTRADAY' : 'CARRY'
  const error = errors[trade.id]
  return (
    <>
      <button
        type="button"
        className="mr-1 rounded border border-border px-2 py-0.5 text-fg-muted hover:text-fg disabled:opacity-50"
        disabled={busy.has(trade.id)}
        title={
          other === 'CARRY'
            ? 'Hold it overnight instead of squaring it off'
            : 'Square it off at the next square-off instead of holding it overnight'
        }
        onClick={() => {
          run(
            trade.id,
            async () => {
              applyTrades([await save(trade.id, other)])
            },
            'could not change it',
          )
        }}
      >
        {PRODUCT_TEXT[other].label}
      </button>
      {error !== undefined ? (
        <span className="mr-1 whitespace-normal text-bear" role="alert">
          Not changed: {error}
        </span>
      ) : null}
    </>
  )
}
