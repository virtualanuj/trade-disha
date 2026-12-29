import { useCallback, useState } from 'react'

import { withdrawShareOrder } from '../../api'
import { fmtCount, fmtMoney, fmtPrice, pnlColour } from '../../../../core/lib/format'
import { forDay, heldIn, orderText, sideText } from '../../lib/shares'
import { useInFlight } from '../../lib/useInFlight'
import { SHARES_HASH } from '../../lib/views'
import type { ShareBookOut, ShareProduct, ShareSide } from '../../types'
import { ShareTicket } from '../ShareTicket/ShareTicket'

interface Props {
  symbol: string
  ltp: number | null
  book: ShareBookOut
  /** in a row of a list (a watchlist's): the two buttons and the ticket alone */
  compact?: boolean
  withdraw?: (id: string) => Promise<unknown>
}

const HELD_AS: Record<ShareProduct, string> = {
  DELIVERY: 'held',
  MTF: 'on a loan',
  INTRADAY: 'intraday',
  AUCTION: 'to the auction',
}

/**
 * Under the open share: buy or sell it on paper, what is held of it or sold short (spec §8.14),
 * and its orders still waiting (spec §8.12). Everything held is on the Trade page's Shares view.
 */
export function ShareActions({
  symbol,
  ltp,
  book,
  compact = false,
  withdraw = withdrawShareOrder,
}: Props) {
  const [ticket, setTicket] = useState<ShareSide | null>(null)
  const close = useCallback(() => {
    setTicket(null)
  }, [])
  const { busy, errors, run } = useInFlight()
  const held = heldIn(book).filter((p) => p.symbol === symbol)
  const auctions = book.auctions.filter((p) => p.symbol === symbol)
  const waiting = book.orders.filter((o) => o.symbol === symbol && o.state === 'open')
  const refused = waiting.flatMap((o) => errors[o.id] ?? [])
  const short = held.some((p) => p.short)
  const canSell = held.some((p) => !p.short && p.sellable > 0)
  const size = compact ? 'px-2 py-0.5' : 'px-4 py-1'
  const ticketShown = ticket ? (
    <ShareTicket
      symbol={symbol}
      side={ticket}
      ltp={ltp}
      held={held}
      defaultQty={book.default_qty ?? 1}
      onClose={close}
    />
  ) : null
  const buttons = (
    <div className="flex gap-2">
      <button
        type="button"
        aria-label={compact ? `Buy ${symbol}` : undefined}
        className={`rounded border border-bull/60 ${size} font-medium text-bull hover:bg-bull/10`}
        title={
          short ? `Buy ${symbol} back, or buy more to keep, on paper` : `Buy ${symbol} on paper`
        }
        onClick={() => {
          setTicket('BUY')
        }}
      >
        Buy
      </button>
      <button
        type="button"
        aria-label={compact ? `Sell ${symbol}` : undefined}
        className={`rounded border border-bear/60 ${size} font-medium text-bear hover:bg-bear/10`}
        title={
          canSell
            ? `Sell ${symbol} on paper`
            : `Sell ${symbol} short on paper: sold first, and bought back the same day`
        }
        onClick={() => {
          setTicket('SELL')
        }}
      >
        Sell
      </button>
    </div>
  )
  if (compact)
    return (
      <span className="inline-flex text-xs" data-testid="share-actions">
        {buttons}
        {ticketShown}
      </span>
    )
  return (
    <div
      className="flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-border pt-3 text-xs"
      data-testid="share-actions"
    >
      {buttons}
      {held.map((p) => (
        <span key={p.product} data-testid="share-held">
          <span className="font-mono">{fmtCount(p.qty)}</span>{' '}
          {p.short ? 'sold short' : HELD_AS[p.product]} at{' '}
          <span className="font-mono">{fmtPrice(p.average)}</span>{' '}
          <span
            className={`font-mono ${pnlColour(p.net)}`}
            title={`What it would make if ${p.short ? 'bought back' : 'sold'} now, after charges`}
          >
            {fmtMoney(p.net)}
          </span>
        </span>
      ))}
      {auctions.map((p) => (
        <span
          key="auction"
          className="text-warn"
          title="Nobody sold them back before the close, so the exchange buys them in"
          data-testid="share-held"
        >
          <span className="font-mono">{fmtCount(p.qty)}</span> to the auction, sold at{' '}
          <span className="font-mono">{fmtPrice(p.average)}</span>
        </span>
      ))}
      {waiting.map((o) => (
        <span
          key={o.id}
          className="flex items-center gap-2 text-fg-muted"
          data-testid="share-waiting"
        >
          <span>
            {sideText(o.side, o.short).doing} {orderText(o)}
            {forDay(o)}
            {o.filled > 0 ? `, ${fmtCount(o.filled)} filled` : ''}
          </span>
          <button
            type="button"
            className="rounded border border-border px-2 py-0.5 hover:text-fg disabled:opacity-50"
            disabled={busy.has(o.id)}
            onClick={() => {
              run(o.id, () => withdraw(o.id), 'could not take it back')
            }}
          >
            Withdraw
          </button>
        </span>
      ))}
      {held.length > 0 || waiting.length > 0 || auctions.length > 0 ? (
        <a href={`#${SHARES_HASH}`} className="text-accent hover:underline">
          All shares
        </a>
      ) : null}
      {refused.map((text) => (
        <span key={text} className="text-bear" role="alert">
          Not withdrawn: {text}
        </span>
      ))}
      {ticketShown}
    </div>
  )
}
