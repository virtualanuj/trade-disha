import { useEffect, useId, useMemo, useState } from 'react'

import { fetchShareQuote, submitShareOrder } from '../../api'
import type { ShareOrderAsk } from '../../api'
import { fmtCount, fmtDate, fmtPrice, fmtRupees } from '../../../../core/lib/format'
import { PRODUCT_TEXT, SIDE_TEXT, parseQty, startQty } from '../../lib/shares'
import { NOT_A_NUMBER, mistyped, parseLevel } from '../../lib/ticket'
import { useEverySecond } from '../../lib/useEverySecond'
import type { ShareOrderOut, ShareProduct, ShareQuoteOut, ShareSide } from '../../types'
import { Charges } from '../Charges/Charges'
import { LevelInput } from '../LevelsEditor/LevelsEditor'

/** what can be sold of a share, by product */
export type Sellable = Record<ShareProduct, number>

interface Props {
  symbol: string
  /** what it opens on; both can be changed on the ticket, and a sale without a product opens
   * on the one with shares to sell */
  side: ShareSide
  product?: ShareProduct
  /** the share's price now, from the socket; the quote's until it has one */
  ltp: number | null
  sellable: Sellable
  defaultQty: number
  onClose: () => void
  load?: (ask: ShareOrderAsk, signal: AbortSignal) => Promise<ShareQuoteOut>
  submit?: (ask: ShareOrderAsk) => Promise<ShareOrderOut>
}

const PRODUCTS: ShareProduct[] = ['DELIVERY', 'INTRADAY']

/** a price box's number; an empty one is null, "none" */
const price = (text: string) => parseLevel(text)

/**
 * A paper order for shares (spec §8.12): buy or sell, for delivery or intraday, at the market
 * or at a limit. The server says what it would cost now and why it would refuse it; what does
 * not fill at once waits until the day ends.
 */
export function ShareTicket({
  symbol,
  side: firstSide,
  product: firstProduct,
  ltp,
  sellable,
  defaultQty,
  onClose,
  load = fetchShareQuote,
  submit = submitShareOrder,
}: Props) {
  const [side, setSide] = useState(firstSide)
  const [product, setProduct] = useState<ShareProduct>(
    firstProduct ??
      (firstSide === 'SELL' && sellable.DELIVERY === 0 && sellable.INTRADAY > 0
        ? 'INTRADAY'
        : 'DELIVERY'),
  )
  /** as typed; null: what the ticket starts with */
  const [qtyText, setQtyText] = useState<string | null>(null)
  /** null: at the market */
  const [limitText, setLimitText] = useState<string | null>(null)
  const [targetText, setTargetText] = useState('')
  const [stopText, setStopText] = useState('')
  const [quote, setQuote] = useState<ShareQuoteOut | null>(null)
  const [failed, setFailed] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const names = useId()

  const lot = quote?.lot ?? 1
  const starts = startQty(side, { defaultQty, lot, sellable: sellable[product] })
  const qty = qtyText === null ? starts : parseQty(qtyText)
  const limit = limitText === null ? null : price(limitText)
  /** what is missing before there is an order to ask about */
  const missing =
    qty === null
      ? 'enter a whole number of shares'
      : limitText !== null && limit === null
        ? 'enter a limit price, or choose Market'
        : null
  const target = side === 'BUY' ? price(targetText) : null
  const stop = side === 'BUY' ? price(stopText) : null
  const asked = useMemo(
    () =>
      missing === null && qty !== null ? { symbol, side, product, qty, limit, target, stop } : null,
    [missing, symbol, side, product, qty, limit, target, stop],
  )

  /** the quote is worked out again as the price moves */
  const priced = useEverySecond(ltp)
  useEffect(() => {
    if (asked === null) return // not an order yet: keep the last quote
    const ctl = new AbortController()
    load(asked, ctl.signal).then(
      (q) => {
        if (ctl.signal.aborted) return
        setQuote(q)
        setFailed(null)
      },
      (e: unknown) => {
        if (!ctl.signal.aborted) setFailed(e instanceof Error ? e.message : String(e))
      },
    )
    return () => {
      ctl.abort()
    }
  }, [load, asked, priced])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => {
      window.removeEventListener('keydown', onKey)
    }
  }, [onClose])

  const place = () => {
    if (asked === null) {
      setError(missing)
      return
    }
    setBusy(true)
    setError(null)
    submit(asked)
      .then(onClose)
      .catch((e: unknown) => {
        setError(e instanceof Error ? e.message : 'could not place the order')
      })
      .finally(() => {
        setBusy(false)
      })
  }

  const now = ltp ?? quote?.ltp ?? null
  const selling = side === 'SELL'
  const canSell = sellable.DELIVERY > 0 || sellable.INTRADAY > 0
  /** a sale is of shares held in the product; a purchase needs the share to have intraday */
  const barred = (p: ShareProduct) =>
    selling ? sellable[p] === 0 : p === 'INTRADAY' && quote !== null && quote.margin_pct === null
  const choose = (next: ShareSide) => {
    setSide(next)
    setQtyText(null)
    if (next === 'SELL' && sellable[product] === 0) {
      setProduct(product === 'DELIVERY' ? 'INTRADAY' : 'DELIVERY')
    }
  }

  return (
    <>
      <div
        className="fixed inset-0 z-30 bg-black/30"
        aria-hidden="true"
        data-testid="ticket-backdrop"
        onClick={onClose}
      />
      <div
        role="dialog"
        aria-label={`Paper order ${symbol}`}
        className="fixed left-1/2 top-24 z-40 w-[min(380px,calc(100vw-2rem))] -translate-x-1/2 rounded border border-border bg-bg-elev p-4 text-xs shadow-xl"
        data-testid="share-ticket"
      >
        <div className="mb-3 flex items-baseline justify-between gap-2">
          <h2 className="text-sm font-semibold">
            <span className={SIDE_TEXT[side].cls}>{SIDE_TEXT[side].label}</span> {symbol}
          </h2>
          <span className="truncate text-fg-muted">{quote?.name}</span>
        </div>
        <form
          noValidate // the server checks the price step; the step only sets the arrows
          className="flex flex-col gap-3"
          onSubmit={(e) => {
            e.preventDefault()
            if (mistyped(e.currentTarget)) setError(NOT_A_NUMBER)
            else place()
          }}
        >
          <div className="flex flex-wrap gap-x-6 gap-y-2">
            <Choice label="Buy or sell">
              {(['BUY', 'SELL'] as const).map((s) => (
                <Option
                  key={s}
                  group={`${names}-side`}
                  label={SIDE_TEXT[s].label}
                  title={s === 'SELL' && !canSell ? `No ${symbol} to sell` : ''}
                  checked={side === s}
                  disabled={s === 'SELL' && !canSell}
                  onChoose={() => {
                    choose(s)
                  }}
                />
              ))}
            </Choice>
            <Choice label="Delivery or intraday">
              {PRODUCTS.map((p) => (
                <Option
                  key={p}
                  group={`${names}-product`}
                  label={PRODUCT_TEXT[p].label}
                  title={PRODUCT_TEXT[p].title}
                  checked={product === p}
                  disabled={barred(p)}
                  onChoose={() => {
                    setProduct(p)
                    setQtyText(null)
                  }}
                />
              ))}
            </Choice>
          </div>
          {!selling && quote !== null && quote.margin_pct === null ? (
            <p className="text-fg-muted">No intraday: {quote.no_intraday ?? 'not on the list'}</p>
          ) : null}
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
            <label className="flex items-center gap-1">
              <span className="text-fg-muted">Quantity</span>
              <input
                type="number"
                inputMode="numeric"
                step={lot}
                min={lot}
                value={qtyText ?? String(starts)}
                onChange={(e) => {
                  setQtyText(e.target.value)
                }}
                className="w-20 rounded border border-border bg-bg px-1 py-0.5 text-right font-mono text-fg"
              />
            </label>
            <Choice label="Market or limit">
              <Option
                group={`${names}-kind`}
                label="Market"
                title="At what the other side asks now"
                checked={limitText === null}
                onChoose={() => {
                  setLimitText(null)
                }}
              />
              <Option
                group={`${names}-kind`}
                label="Limit"
                title={`At your price or better: it waits until ${selling ? 'a buyer pays' : 'a seller takes'} it, or the day ends`}
                checked={limitText !== null}
                onChoose={() => {
                  setLimitText(now === null ? '' : String(now))
                }}
              />
            </Choice>
            {limitText !== null ? (
              <LevelInput
                label="Limit price"
                hint={
                  quote?.lower_circuit != null && quote.upper_circuit != null
                    ? `${fmtPrice(quote.lower_circuit)} to ${fmtPrice(quote.upper_circuit)} today`
                    : ''
                }
                value={limitText}
                tick={quote?.tick ?? null}
                onChange={setLimitText}
                cls="text-fg-muted"
              />
            ) : null}
          </div>
          {selling ? null : (
            <div className="flex flex-wrap gap-3">
              <LevelInput
                label="Target"
                hint="Sells it all at this price or above; empty for none"
                value={targetText}
                tick={quote?.tick ?? null}
                onChange={setTargetText}
                cls="text-bull"
              />
              <LevelInput
                label="Stop"
                hint="Sells it all at this price or below; empty for none"
                value={stopText}
                tick={quote?.tick ?? null}
                onChange={setStopText}
                cls="text-bear"
              />
            </div>
          )}
          {quote ? <Quote quote={quote} now={now} /> : null}
          {quote === null && failed === null ? <p className="text-fg-muted">Loading…</p> : null}
          {failed ? (
            <p className="text-bear" role="alert">
              {failed}
            </p>
          ) : null}
          {quote?.refusal ? (
            <p className="text-warn" role="status">
              Cannot place it now: {quote.refusal}
            </p>
          ) : null}
          {error ? (
            <p className="text-bear" role="alert">
              Not placed: {error}
            </p>
          ) : null}
          <div className="flex justify-end gap-2">
            <button
              type="button"
              className="rounded border border-border px-3 py-1 text-fg-muted hover:text-fg"
              onClick={onClose}
            >
              Cancel
            </button>
            <button
              type="submit"
              className="rounded border border-accent px-3 py-1 font-medium text-accent hover:bg-accent/10 disabled:opacity-50"
              disabled={busy || quote?.refusal !== null}
            >
              {busy ? 'Placing…' : 'Place paper order'}
            </button>
          </div>
        </form>
      </div>
    </>
  )
}

/** What the order comes to at the prices the book shows. */
function Quote({ quote: q, now }: { quote: ShareQuoteOut; now: number | null }) {
  const selling = q.side === 'SELL'
  return (
    <dl className="grid grid-cols-2 gap-x-4 gap-y-1">
      <Line label="Price now" value={fmtPrice(now)} />
      <Line
        label={selling ? 'You sell at' : 'You buy at'}
        title={
          q.limit === null
            ? `The average over the ${selling ? 'buyers' : 'sellers'} the book shows for this quantity`
            : 'Your limit; it may fill at a better price'
        }
        value={fmtPrice(q.price)}
      />
      <Line label="Comes to" value={fmtRupees(q.value)} />
      <Charges label="Charges" charges={q.charges} total={q.cost} className="col-span-2" />
      {selling ? (
        <Line
          label="You get"
          title={
            q.product === 'DELIVERY'
              ? 'Less charges. It is in the bank the next settlement day; from settled shares it can buy again at once.'
              : 'Less charges: the margin is freed, a loss is paid at once and a profit arrives the next settlement day.'
          }
          value={q.value === null || q.cost === null ? '—' : fmtRupees(q.value - q.cost)}
        />
      ) : (
        <>
          <Line
            label="Needed"
            title={
              q.product === 'INTRADAY'
                ? `The margin, ${String(q.margin_pct ?? 0)}% of the value, and the charges`
                : 'The whole value, and the charges'
            }
            value={fmtRupees(q.needed)}
          />
          <Line label="Free in the bank" value={fmtRupees(q.available)} />
        </>
      )}
      {q.held > 0 ? (
        <Line label="You hold" value={`${fmtCount(q.held)} at ${fmtPrice(q.average)}`} />
      ) : null}
      {!selling && q.product === 'DELIVERY' ? (
        <div className="col-span-2 text-fg-muted">in your account on {fmtDate(q.settles_on)}</div>
      ) : null}
    </dl>
  )
}

function Line({ label, value, title }: { label: string; value: string; title?: string }) {
  return (
    <>
      <dt className="text-fg-muted" title={title}>
        {label}
      </dt>
      <dd className="text-right font-mono">{value}</dd>
    </>
  )
}

function Choice({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div role="radiogroup" aria-label={label} className="flex items-center gap-3">
      {children}
    </div>
  )
}

function Option({
  group,
  label,
  title,
  checked,
  disabled = false,
  onChoose,
}: {
  group: string
  label: string
  title: string
  checked: boolean
  disabled?: boolean
  onChoose: () => void
}) {
  return (
    <label className={`flex items-center gap-1 ${disabled ? 'opacity-50' : ''}`} title={title}>
      <input type="radio" name={group} checked={checked} disabled={disabled} onChange={onChoose} />
      {label}
    </label>
  )
}
