import { useEffect, useMemo, useState } from 'react'

import { fetchTicket, openManualTrade } from '../../api'
import type { TicketTarget } from '../../../../core/api/types'
import type { PaperTradeOut, Product, TicketOut } from '../../types'
import { directionLabel, instrumentLabel, isFuture, isLong } from '../../../../core/lib/direction'
import { fmtDate, fmtPrice, fmtRupees } from '../../../../core/lib/format'
import { nearestTick, parseLevel, parseLots, rememberLots, rememberedLots } from '../../lib/ticket'
import { Charges } from '../Charges/Charges'
import { LevelPnl } from '../LevelPnl/LevelPnl'
import { LevelInput } from '../LevelsEditor/LevelsEditor'
import { ProductChoice } from '../Product/Product'

interface Props {
  target: TicketTarget
  /** the instrument's price now, from the socket; the ticket's own until it has one */
  ltp: number | null
  /** the instrument has left the live feed (a strike gone from the chain's window): the
   * price shown is the ticket's, marked so, and no quote is sent with the order */
  ltpGone?: boolean
  onClose: () => void
  /** the trade the server opened */
  onOpened: (trade: PaperTradeOut) => void
  load?: (t: TicketTarget, signal?: AbortSignal) => Promise<TicketOut>
  open?: typeof openManualTrade
}

/** how often a ticket the server refuses is asked for again */
const REFUSED_RETRY_MS = 5_000

/** `requote`: why asking again (for typed lots) failed; the last ticket stays meanwhile */
type Loaded =
  | { kind: 'loading' }
  | { kind: 'error'; text: string }
  | { kind: 'ok'; ticket: TicketOut; requote?: string }

/**
 * Open a paper trade by hand, with no signal: an option from the chain, or a metal's
 * future either way, at the lots typed. The target and stop are the signal
 * rule's at the price now; left as they are, the server works them out again at the fill.
 * Typed ones are kept. Opening waits for the server, which fills at its price and may
 * refuse with a reason.
 */
export function TradeTicket({
  target,
  ltp,
  ltpGone = false,
  onClose,
  onOpened,
  load = fetchTicket,
  open = openManualTrade,
}: Props) {
  const [loaded, setLoaded] = useState<Loaded>({ kind: 'loading' })
  const [targetText, setTargetText] = useState<string | null>(null)
  const [stopText, setStopText] = useState<string | null>(null)
  /** a metal's mini names itself (GOLDM); otherwise the index or metal */
  const name = target.contract ?? target.index
  /** lots typed, first the market's last ones; null: the contract's default */
  const [lotsText, setLotsText] = useState<string | null>(() => {
    const last = rememberedLots(name)
    return last === undefined ? null : String(last)
  })
  const [product, setProduct] = useState<Product>('INTRADAY')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const typedLots = lotsText === null ? undefined : parseLots(lotsText)
  /** what is asked of the server: the target, with the lots once a valid number is typed */
  const asked = useMemo(
    () => (typeof typedLots === 'number' ? { ...target, lots: typedLots } : target),
    [target, typedLots],
  )

  /** a refusal can pass (the feed comes back, money is freed, the market opens): while one
   * shows, the ticket is asked for again, so the trader need not close and reopen it */
  const refused = loaded.kind === 'ok' && loaded.ticket.refusal !== null
  const [again, setAgain] = useState(0)
  useEffect(() => {
    if (!refused) return
    const timer = setInterval(() => {
      setAgain((n) => n + 1)
    }, REFUSED_RETRY_MS)
    return () => {
      clearInterval(timer)
    }
  }, [refused])

  useEffect(() => {
    if (typedLots === null) return // not a number yet: keep the last ticket
    const ctl = new AbortController()
    load(asked, ctl.signal).then(
      (ticket) => {
        if (!ctl.signal.aborted) setLoaded({ kind: 'ok', ticket })
      },
      (e: unknown) => {
        if (ctl.signal.aborted) return
        const text = e instanceof Error ? e.message : String(e)
        // a re-quote that fails keeps the form, so the lots can be changed or the ticket closed
        setLoaded((was) =>
          was.kind === 'ok' ? { ...was, requote: text } : { kind: 'error', text },
        )
      },
    )
    return () => {
      ctl.abort()
    }
  }, [load, asked, typedLots, again])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => {
      window.removeEventListener('keydown', onKey)
    }
  }, [onClose])

  const ticket = loaded.kind === 'ok' ? loaded.ticket : null
  const price = ltp ?? ticket?.ltp ?? null
  /** the fill at the price now: as far from it as the ticket's fill was from the ticket's */
  const spread = ticket?.fill != null && ticket.ltp !== null ? ticket.fill - ticket.ltp : 0
  const fill = price === null ? null : Math.round((price + spread) * 100) / 100
  const short = directionLabel(target.direction) === 'SELL'
  const label = instrumentLabel({ direction: target.direction, strike: target.strike ?? 0 })

  const submit = () => {
    if (!ticket) return
    const typedTarget = targetText === null ? null : parseLevel(targetText)
    const typedStop = stopText === null ? null : parseLevel(stopText)
    if (
      (targetText !== null && typedTarget === null) ||
      (stopText !== null && typedStop === null)
    ) {
      setError('enter a number, or leave the box as it was')
      return
    }
    if (typedLots === null) {
      setError('lots must be a whole number from 1 to 100')
      return
    }
    setBusy(true)
    setError(null)
    open(asked, { quoted: ltpGone ? null : fill, target: typedTarget, stop: typedStop }, product)
      .then((trade) => {
        if (typeof typedLots === 'number') rememberLots(name, typedLots)
        onOpened(trade)
        onClose()
      })
      .catch((e: unknown) => {
        setError(e instanceof Error ? e.message : 'could not open the trade')
      })
      .finally(() => {
        setBusy(false)
      })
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
        aria-label={`Paper trade ${name} ${label}`}
        className="fixed left-1/2 top-24 z-40 w-[min(380px,calc(100vw-2rem))] -translate-x-1/2 rounded border border-border bg-bg-elev p-4 text-xs shadow-xl"
        data-testid="trade-ticket"
      >
        <div className="mb-3 flex items-baseline justify-between gap-2">
          <h2 className="text-sm font-semibold">
            <span className={isLong(target.direction) ? 'text-bull' : 'text-bear'}>
              {directionLabel(target.direction)}
            </span>{' '}
            {name} {label}
          </h2>
          <span className="text-fg-muted">opened by hand</span>
        </div>

        {loaded.kind === 'loading' ? <p className="text-fg-muted">Loading…</p> : null}
        {loaded.kind === 'error' ? (
          <p className="text-bear" role="alert">
            {loaded.text}
          </p>
        ) : null}
        {loaded.kind === 'ok' && loaded.requote ? (
          <p className="mb-2 text-bear" role="alert">
            {loaded.requote}
          </p>
        ) : null}
        {ticket ? (
          <form
            noValidate // the server rounds to the tick; the step only sets the arrows
            className="flex flex-col gap-3"
            onSubmit={(e) => {
              e.preventDefault()
              submit()
            }}
          >
            <div className="font-mono text-fg-muted">
              {ticket.trading_symbol}
              {ticket.expiry ? ` · exp ${fmtDate(ticket.expiry)}` : ''}
            </div>
            <dl className="grid grid-cols-2 gap-x-4 gap-y-1">
              <dt className="text-fg-muted">Price now</dt>
              <dd className="text-right font-mono text-sm" data-testid="ticket-ltp">
                {fmtPrice(price)}
                {ltpGone ? (
                  <span className="ml-1 text-xs text-warn" data-testid="ticket-ltp-gone">
                    (not live)
                  </span>
                ) : null}
              </dd>
              <dt
                className="text-fg-muted"
                title={
                  short ? 'The best bid: what a buyer offers' : 'The best ask: what a seller wants'
                }
              >
                {short ? 'You sell at' : 'You buy at'}
              </dt>
              <dd className="text-right font-mono" data-testid="ticket-fill">
                {fmtPrice(fill)}
              </dd>
              <dt className="text-fg-muted">Quantity</dt>
              <dd className="text-right font-mono">
                {ticket.lots} lot{ticket.lots === 1 ? '' : 's'} · {ticket.qty}
              </dd>
              <Charges
                label="Charges, in and out"
                title="Both orders, if it closed at the price it opens at"
                charges={ticket.charges}
                total={ticket.cost}
                className="col-span-2"
              />
              <dt
                className="text-fg-muted"
                title={
                  isFuture(target.direction)
                    ? 'The margin held while it is open, plus the charges going in'
                    : 'The premium, plus the charges going in'
                }
              >
                Needed to open
              </dt>
              <dd className="text-right font-mono">{fmtRupees(ticket.needed)}</dd>
              {ticket.available !== null ? (
                <>
                  <dt
                    className="text-fg-muted"
                    title={
                      isFuture(target.direction)
                        ? 'In the paper bank now; money still on its way does not count'
                        : 'In the paper bank now, with what options were sold for'
                    }
                  >
                    {isFuture(target.direction) ? 'Free in the bank' : 'Free for options'}
                  </dt>
                  <dd className="text-right font-mono">{fmtRupees(ticket.available)}</dd>
                </>
              ) : null}
            </dl>
            <label className="flex items-center gap-1" title="Lots for this trade, 1 to 100">
              <span className="text-fg-muted">Lots</span>
              <input
                type="number"
                inputMode="numeric"
                step="1"
                min="1"
                max="100"
                aria-label="Lots"
                value={lotsText ?? String(ticket.lots)}
                onChange={(e) => {
                  setLotsText(e.target.value)
                }}
                className="w-16 rounded border border-border bg-bg px-1 py-0.5 text-right font-mono text-fg"
              />
              <span className="text-fg-muted">
                {lotsText === null ? 'default for the contract' : ''}
              </span>
            </label>
            <ProductChoice
              value={product}
              onChange={setProduct}
              until={ticket.carry_until}
              refusal={ticket.carry_refusal}
              intradayRefusal={ticket.intraday_refusal}
            />
            <div className="flex flex-wrap gap-3">
              <LevelInput
                label="Target"
                hint={short ? 'below the price' : 'above the price'}
                value={targetText ?? (ticket.target === null ? '' : String(ticket.target))}
                tick={ticket.tick}
                onChange={setTargetText}
                cls="text-bull"
              />
              <LevelInput
                label="Stop"
                hint={short ? 'above the price' : 'below the price'}
                value={stopText ?? (ticket.stop === null ? '' : String(ticket.stop))}
                tick={ticket.tick}
                onChange={setStopText}
                cls="text-bear"
              />
            </div>
            {fill !== null &&
            ticket.entry_charges !== null &&
            ticket.exit_fixed !== null &&
            ticket.exit_pct !== null ? (
              <LevelPnl
                basis={{
                  direction: target.direction,
                  entry: fill,
                  qty: ticket.qty,
                  entry_charges: ticket.entry_charges,
                  exit_fixed: ticket.exit_fixed,
                  exit_pct: ticket.exit_pct,
                  tick: ticket.tick,
                }}
                target={targetText ?? (ticket.target === null ? '' : String(ticket.target))}
                stop={stopText ?? (ticket.stop === null ? '' : String(ticket.stop))}
                from="if filled at the price now"
              />
            ) : null}
            <p className="text-fg-muted" data-testid="ticket-levels-note">
              {targetText === null && stopText === null
                ? 'Signal rule: worked out again at the fill.'
                : targetText !== null && stopText !== null
                  ? `Your levels, ${nearestTick(ticket.tick)}.`
                  : `Your level ${nearestTick(ticket.tick)}; the other set at the fill.`}
            </p>
            {ticket.refusal ? (
              <p className="text-warn" role="status" data-testid="ticket-refusal">
                Cannot open now: {ticket.refusal}
              </p>
            ) : null}
            {error ? (
              <p className="text-bear" role="alert">
                Not opened: {error}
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
                disabled={
                  busy ||
                  ticket.refusal !== null ||
                  // the trader picks Carry: the ticket never changes the product by itself
                  (product === 'INTRADAY' && ticket.intraday_refusal !== null)
                }
              >
                {busy ? 'Opening…' : 'Open paper trade'}
              </button>
            </div>
          </form>
        ) : null}
      </div>
    </>
  )
}
