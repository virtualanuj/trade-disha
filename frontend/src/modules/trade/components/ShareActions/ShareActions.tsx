import { useCallback, useState } from 'react'

import { withdrawShareOrder } from '../../api'
import { fmtCount, fmtMoney, fmtPrice, pnlColour } from '../../../../core/lib/format'
import { orderText } from '../../lib/shares'
import { useInFlight } from '../../lib/useInFlight'
import { SHARES_HASH } from '../../lib/views'
import type { ShareBookOut, ShareSide } from '../../types'
import { ShareTicket } from '../ShareTicket/ShareTicket'

interface Props {
  symbol: string
  ltp: number | null
  book: ShareBookOut
  withdraw?: (id: string) => Promise<unknown>
}

/**
 * Under the open share: buy or sell it on paper, what is held of it, and its orders still
 * waiting (spec §8.12). Everything held is on the Trade page's Shares view.
 */
export function ShareActions({ symbol, ltp, book, withdraw = withdrawShareOrder }: Props) {
  const [ticket, setTicket] = useState<ShareSide | null>(null)
  const close = useCallback(() => {
    setTicket(null)
  }, [])
  const { busy, errors, run } = useInFlight()
  const held = [...book.holdings, ...book.positions].filter((p) => p.symbol === symbol)
  const waiting = book.orders.filter((o) => o.symbol === symbol && o.state === 'open')
  const refused = waiting.flatMap((o) => errors[o.id] ?? [])
  const sellable = (product: string) => held.find((p) => p.product === product)?.sellable ?? 0
  const canSell = held.some((p) => p.sellable > 0)
  return (
    <div
      className="flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-border pt-3 text-xs"
      data-testid="share-actions"
    >
      <div className="flex gap-2">
        <button
          type="button"
          className="rounded border border-bull/60 px-4 py-1 font-medium text-bull hover:bg-bull/10"
          title={`Buy ${symbol} on paper`}
          onClick={() => {
            setTicket('BUY')
          }}
        >
          Buy
        </button>
        <button
          type="button"
          className="rounded border border-bear/60 px-4 py-1 font-medium text-bear hover:bg-bear/10 disabled:opacity-40"
          title={canSell ? `Sell ${symbol} on paper` : `No ${symbol} to sell`}
          disabled={!canSell}
          onClick={() => {
            setTicket('SELL')
          }}
        >
          Sell
        </button>
      </div>
      {held.map((p) => (
        <span key={p.product} data-testid="share-held">
          <span className="font-mono">{fmtCount(p.qty)}</span>{' '}
          {p.product === 'INTRADAY' ? 'intraday' : 'held'} at{' '}
          <span className="font-mono">{fmtPrice(p.average)}</span>{' '}
          <span
            className={`font-mono ${pnlColour(p.net)}`}
            title="What it would make if sold now, after charges"
          >
            {fmtMoney(p.net)}
          </span>
        </span>
      ))}
      {waiting.map((o) => (
        <span
          key={o.id}
          className="flex items-center gap-2 text-fg-muted"
          data-testid="share-waiting"
        >
          <span>
            {o.side === 'BUY' ? 'Buying' : 'Selling'} {orderText(o)}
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
      {held.length > 0 || waiting.length > 0 ? (
        <a href={`#${SHARES_HASH}`} className="text-accent hover:underline">
          All shares
        </a>
      ) : null}
      {refused.map((text) => (
        <span key={text} className="text-bear" role="alert">
          Not withdrawn: {text}
        </span>
      ))}
      {ticket ? (
        <ShareTicket
          symbol={symbol}
          side={ticket}
          ltp={ltp}
          sellable={{ DELIVERY: sellable('DELIVERY'), INTRADAY: sellable('INTRADAY') }}
          defaultQty={book.default_qty ?? 1}
          onClose={close}
        />
      ) : null}
    </div>
  )
}
