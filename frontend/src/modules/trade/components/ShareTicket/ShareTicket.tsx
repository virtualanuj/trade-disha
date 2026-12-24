import { useEffect, useId, useMemo, useState } from 'react'

import { fetchShareQuote, submitShareOrder } from '../../api'
import type { ShareOrderAsk } from '../../api'
import { fmtCount, fmtDate, fmtPrice, fmtRupees } from '../../../../core/lib/format'
import { useNow } from '../../../../core/lib/useNow'
import {
  PRODUCT_TEXT,
  SIDE_TEXT,
  levelHints,
  parseQty,
  sessionNote,
  sideText,
  startQty,
} from '../../lib/shares'
import { NOT_A_NUMBER, mistyped, parseLevel } from '../../lib/ticket'
import type {
  PositionOut,
  ShareOrderOut,
  ShareQuoteOut,
  ShareSide,
  TradedProduct,
} from '../../types'
import { Charges } from '../Charges/Charges'
import { LevelInput } from '../LevelsEditor/LevelsEditor'

interface Props {
  symbol: string
  /** what it opens on; both can be changed on the ticket. Without a product it opens on the one
   * with something to close, and a sale with nothing held is a short one, intraday */
  side: ShareSide
  product?: TradedProduct
  /** the share's price now, from the socket; the quote's until it has one */
  ltp: number | null
  /** what is held of this share, or sold short */
  held: PositionOut[]
  defaultQty: number
  onClose: () => void
  load?: (ask: ShareOrderAsk, signal: AbortSignal) => Promise<ShareQuoteOut>
  submit?: (ask: ShareOrderAsk) => Promise<ShareOrderOut>
}

const PRODUCTS: TradedProduct[] = ['DELIVERY', 'MTF', 'INTRADAY']

/** a price box's number; an empty one is null, "none" */
const price = (text: string) => parseLevel(text)

/**
 * A paper order for shares (spec §8.12): buy or sell, for delivery, with borrowed money (spec
 * §8.15) or intraday, at the market or at a limit. Intraday, a sale with nothing held sells short, and a purchase after it buys
 * back (spec §8.14). The server says what it would cost now and why it would refuse it; what does
 * not fill at once waits until the day ends. Outside continuous trading (spec §8.16) it says what
 * the order would wait for.
 */
export function ShareTicket({
  symbol,
  side: firstSide,
  product: firstProduct,
  ltp,
  held,
  defaultQty,
  onClose,
  load = fetchShareQuote,
  submit = submitShareOrder,
}: Props) {
  const [side, setSide] = useState(firstSide)
  const { intraday, kept } = useMemo(() => {
    const free = (product: TradedProduct) => held.find((p) => p.product === product)?.sellable ?? 0
    return {
      intraday: held.find((p) => p.product === 'INTRADAY'),
      /** what can be sold of the shares held from day to day */
      kept: { DELIVERY: free('DELIVERY'), MTF: free('MTF') },
    }
  }, [held])
  /** what a sale closes when nothing else is chosen; with nothing kept it is intraday */
  const toSell = kept.DELIVERY > 0 ? 'DELIVERY' : kept.MTF > 0 ? 'MTF' : 'INTRADAY'
  const [product, setProduct] = useState<TradedProduct>(
    firstProduct ?? (firstSide === 'SELL' ? toSell : intraday?.short ? 'INTRADAY' : 'DELIVERY'),
  )
  /** the order sells short, or buys back; intraday it goes with what is there */
  const short = product === 'INTRADAY' && (intraday ? intraday.short : side === 'SELL')
  const opens = (side === 'BUY') !== short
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
  const closes = opens ? 0 : product === 'INTRADAY' ? (intraday?.sellable ?? 0) : kept[product]
  const starts = startQty({ defaultQty, lot, closes })
  const qty = qtyText === null ? starts : parseQty(qtyText)
  const limit = limitText === null ? null : price(limitText)
  /** what is missing before there is an order to ask about */
  const missing =
    qty === null
      ? 'enter a whole number of shares'
      : limitText !== null && limit === null
        ? 'enter a limit price, or choose Market'
        : null
  const target = opens ? price(targetText) : null
  const stop = opens ? price(stopText) : null
  const asked = useMemo(
    () =>
      missing === null && qty !== null ? { symbol, side, product, qty, limit, target, stop } : null,
    [missing, symbol, side, product, qty, limit, target, stop],
  )

  /** the quote is worked out again every second, not only when the price moves: in an auction
   * the last price stands still while the session and the auction's own price change */
  const second = useNow(1_000)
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
  }, [load, asked, second])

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
  const does = sideText(side, short)
  const hints = levelHints(short)
  const phase = quote?.phase ?? 'open'
  const note = quote ? sessionNote(phase, quote.day) : null
  const limitsOnly = phase === 'opening_limits' || phase === 'closing_limits'
  /** none of a share that has no intraday, or that the broker does not lend on; and of those
   * kept from day to day only what is held is sold */
  const barred = (p: TradedProduct) => {
    if (p === 'INTRADAY') {
      return intraday === undefined && quote !== null && quote.margin_pct === null
    }
    if (selling) return kept[p] === 0
    return p === 'MTF' && quote !== null && quote.mtf_pct === null
  }
  const choose = (next: ShareSide) => {
    setSide(next)
    setQtyText(null)
    if (next !== 'SELL') return
    // a sale is of what is held; a short one is chosen, or there is nothing else to sell
    if (product === 'INTRADAY' ? intraday === undefined : kept[product] === 0) setProduct(toSell)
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
            <span className={does.cls}>{does.label}</span> {symbol}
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
                  title=""
                  checked={side === s}
                  onChoose={() => {
                    choose(s)
                  }}
                />
              ))}
            </Choice>
            <Choice label="Delivery, MTF or intraday">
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
          {opens && quote !== null && quote.margin_pct === null ? (
            <p className="text-fg-muted">No intraday: {quote.no_intraday ?? 'not on the list'}</p>
          ) : null}
          {opens && !selling && quote !== null && quote.mtf_pct === null ? (
            <p className="text-fg-muted">No margin funding: {quote.no_mtf ?? 'not on the list'}</p>
          ) : null}
          {opens && short ? (
            <p className="text-fg-muted">
              Sold first, and bought back at the square-off if you have not by then.
            </p>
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
                title={
                  limitsOnly
                    ? 'The auction takes limit orders only by now'
                    : phase === 'open'
                      ? 'At what the other side asks now'
                      : 'At whatever everyone trades at'
                }
                checked={limitText === null}
                disabled={limitsOnly && limitText !== null}
                onChoose={() => {
                  setLimitText(null)
                }}
              />
              <Option
                group={`${names}-kind`}
                label="Limit"
                title={`At your price or better: it waits until ${selling ? 'a buyer pays' : 'a seller takes'} it, or the day ends`}
                checked={limitText !== null}
                disabled={phase === 'post_close' && limitText === null}
                onChoose={() => {
                  setLimitText(now === null ? '' : String(now))
                }}
              />
            </Choice>
            {limitText !== null ? (
              <LevelInput
                label="Limit price"
                hint={
                  // at night the limits of its day are not known, and an auction has its own
                  (phase === 'open' || phase.startsWith('opening')) &&
                  quote?.lower_circuit != null &&
                  quote.upper_circuit != null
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
          {!opens ? null : (
            <div className="flex flex-wrap gap-3">
              <LevelInput
                label="Target"
                hint={hints.target}
                value={targetText}
                tick={quote?.tick ?? null}
                onChange={setTargetText}
                cls="text-bull"
              />
              <LevelInput
                label="Stop"
                hint={hints.stop}
                value={stopText}
                tick={quote?.tick ?? null}
                onChange={setStopText}
                cls="text-bear"
              />
            </div>
          )}
          {note ? (
            <p className="text-fg-muted" data-testid="ticket-session">
              {note}
            </p>
          ) : null}
          {quote ? <Quote quote={quote} now={now} opens={opens} /> : null}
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
function Quote({
  quote: q,
  now,
  opens,
}: {
  quote: ShareQuoteOut
  now: number | null
  /** it adds to what is held or sold short, so it needs money; else it closes it */
  opens: boolean
}) {
  const selling = q.side === 'SELL'
  /** at the market with no market open: the price is not known yet */
  const waits = q.phase !== 'open' && q.limit === null
  return (
    <dl className="grid grid-cols-2 gap-x-4 gap-y-1">
      <Line label="Price now" value={fmtPrice(now)} />
      {q.iep !== null ? (
        <Line
          label="The auction's price"
          title="What it would trade at as its orders stand now"
          value={`${fmtPrice(q.iep)}, ${fmtCount(q.ieq)} shares`}
        />
      ) : null}
      <Line
        label={`${selling ? 'You sell at' : 'You buy at'}${waits ? ' about' : ''}`}
        title={
          waits
            ? 'Everyone trades at one price, which is not known yet'
            : q.limit === null
              ? `The average over the ${selling ? 'buyers' : 'sellers'} the book shows for this quantity`
              : 'Your limit; it may fill at a better price'
        }
        value={fmtPrice(q.price)}
      />
      <Line label="Comes to" value={fmtRupees(q.value)} />
      <Charges label="Charges" charges={q.charges} total={q.cost} className="col-span-2" />
      {!opens && !selling ? (
        <Line
          label="You pay"
          title="With charges: the margin is freed, and the difference from what they were sold for is paid at once if it is a loss, or arrives the next settlement day."
          value={q.value === null || q.cost === null ? '—' : fmtRupees(q.value + q.cost)}
        />
      ) : !opens ? (
        <Line
          label="You get"
          title={
            q.product === 'MTF'
              ? 'Less charges. The loan is repaid out of it, and what is left arrives the next settlement day with your margin.'
              : q.product === 'DELIVERY'
                ? 'Less charges. It is in the bank the next settlement day; from settled shares it can buy again at once.'
                : 'Less charges: the margin is freed, a loss is paid at once and a profit arrives the next settlement day.'
          }
          value={q.value === null || q.cost === null ? '—' : fmtRupees(q.value - q.cost)}
        />
      ) : (
        <>
          {q.borrowed !== null ? (
            <Line
              label="Borrowed"
              title="From the broker, until you sell the shares or pay it off. More is asked of you if the price falls, and the shares are sold if it is not there."
              value={fmtRupees(q.borrowed)}
            />
          ) : null}
          {q.interest !== null ? (
            <Line
              label="Interest a day"
              title="What this adds to what you owe already, from the day the purchase settles; weekends and holidays count"
              value={fmtRupees(q.interest)}
            />
          ) : null}
          <Line
            label="Needed"
            title={
              waits
                ? 'Kept free at the most it can cost; what it does not take is free again when it trades'
                : q.product === 'MTF'
                  ? `Your part, ${String(q.mtf_pct ?? 0)}% of the value, and the charges`
                  : q.product === 'INTRADAY'
                    ? `The margin, ${String(q.margin_pct ?? 0)}% of the value, and the charges`
                    : 'The whole value, and the charges'
            }
            value={fmtRupees(q.needed)}
          />
          <Line label="Free in the bank" value={fmtRupees(q.available)} />
        </>
      )}
      {q.held > 0 ? (
        <Line
          label={q.short ? 'You sold' : 'You hold'}
          value={`${fmtCount(q.held)} at ${fmtPrice(q.average)}`}
        />
      ) : null}
      {!selling && q.product !== 'INTRADAY' ? (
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
