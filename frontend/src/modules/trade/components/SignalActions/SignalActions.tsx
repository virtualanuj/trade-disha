import { useMemo, useState } from 'react'

import type { SignalOut } from '../../../../core/api/types'
import { instrumentLabel } from '../../../../core/lib/direction'
import { fmtDuration, fmtMoney, fmtPrice, pnlColour } from '../../../../core/lib/format'
import { moduleFor, useModules, type SignalActionsProps } from '../../../../core/lib/modules'
import { useMarketStore } from '../../../../core/state/store'
import { openPaperTrade } from '../../api'
import { parseLots, rememberLots, rememberedLots } from '../../lib/ticket'
import { useInFlight } from '../../lib/useInFlight'
import { useTradeStore } from '../../store'
import type { PaperTradeOut, Product } from '../../types'
import { CarryBadge, ProductChoice } from '../Product/Product'
import { TradeHint } from '../TradeHint/TradeHint'

/**
 * The signal card's lower part (E80): the paper trades already open on its market, then the
 * Paper trade button with its Lots. It stays mounted with no signal, showing nothing, so a
 * request sent on one tab still holds its button when the trader comes back to it.
 */
export function SignalActions({
  signal,
  now,
  blocked,
  open = openPaperTrade,
}: SignalActionsProps & { open?: typeof openPaperTrade }) {
  const { busy, errors, run } = useInFlight()
  const modules = useModules()
  const params = useMarketStore((s) => s.parameters?.params)
  const trades = useTradeStore((s) => s.trades)
  const applyTrades = useTradeStore((s) => s.applyTrades)
  const index = signal?.index
  const openHere = useMemo(
    () => trades.filter((t) => t.status === 'open' && t.index === index),
    [trades, index],
  )
  if (!signal) return null
  return (
    <>
      {openHere.length > 0 ? <AlreadyOpen trades={openHere} signal={signal} now={now} /> : null}
      <PaperTradeRow
        key={signal.id} // each signal its own box: the card is reused across tabs
        signal={signal}
        defaultLots={
          signal.trade?.lots ?? moduleFor(modules, signal.index)?.market?.defaultLots?.(params)
        }
        blocked={blocked}
        busy={busy.has(signal.id)}
        error={errors[signal.id]}
        onOpen={(lots, product, done) => {
          run(
            signal.id,
            async () => {
              applyTrades([await open(signal.id, lots, product)])
              done()
            },
            'could not open',
          )
        }}
      />
    </>
  )
}

/** the open trades the signal would add to, whether or not they agree with it */
function AlreadyOpen({
  trades,
  signal,
  now,
}: {
  trades: PaperTradeOut[]
  signal: SignalOut
  now: number
}) {
  return (
    <div
      className="mt-3 rounded border border-warn/60 bg-warn/10 p-2"
      data-testid="signal-open-trades"
    >
      <div className="font-medium text-warn">
        {trades.length} paper trade{trades.length === 1 ? '' : 's'} already open on {signal.index}
      </div>
      <ul className="mt-1 font-mono">
        {trades.map((t) => (
          <li key={t.id}>
            {instrumentLabel(t)} @ {fmtPrice(t.entry_price)} →{' '}
            <span className={pnlColour(t.live_net)}>{fmtMoney(t.live_net)}</span>{' '}
            <span className="text-fg-muted">({fmtDuration(now - t.entry_ts)})</span>
            {t.direction !== signal.direction ? (
              <span className="ml-2 font-sans text-warn">opposite side</span>
            ) : null}
            <CarryBadge trade={t} />
            <TradeHint trade={t} withReason />
          </li>
        ))}
      </ul>
    </div>
  )
}

/**
 * The Paper trade button and its Lots box (E73): it starts at the lots the market last opened
 * with, else the default, and sends lots only once typed (left alone, the server's default
 * applies at the fill). Lots are remembered for the market once a trade opens with them.
 */
function PaperTradeRow({
  signal,
  defaultLots,
  blocked,
  busy,
  error,
  onOpen,
}: {
  signal: SignalOut
  defaultLots: number | undefined
  blocked: string | undefined
  busy: boolean
  error: string | undefined
  /** `done` runs once the trade has opened */
  onOpen: (lots: number | undefined, product: Product, done: () => void) => void
}) {
  const market = signal.trade?.contract ?? signal.index
  const [lotsText, setLotsText] = useState<string | null>(() => {
    const last = rememberedLots(market)
    return last === undefined ? null : String(last)
  })
  const [product, setProduct] = useState<Product>('INTRADAY')
  const typed = lotsText === null ? undefined : parseLots(lotsText)
  const lots = typed ?? (lotsText === null ? defaultLots : undefined)
  const badLots = typed === null
  return (
    <div className="mt-3 flex flex-wrap items-center gap-3">
      <button
        type="button"
        className="rounded border border-accent px-3 py-1 font-medium text-accent hover:bg-accent/10 disabled:opacity-50"
        disabled={busy || blocked !== undefined || badLots}
        title={blocked ?? 'Open a paper trade at the current price. No real order is placed.'}
        onClick={() => {
          if (badLots) return
          onOpen(typed, product, () => {
            if (typed !== undefined) rememberLots(market, typed)
          })
        }}
      >
        {busy ? 'Opening…' : 'Paper trade'}
      </button>
      <label
        className="flex items-center gap-1"
        title="Lots for this trade, 1 to 100; the default is set in Config"
        data-testid="signal-lots"
      >
        <span className="text-fg-muted">Lots</span>
        <input
          type="number"
          inputMode="numeric"
          step="1"
          min="1"
          max="100"
          aria-label="Lots"
          placeholder="default"
          value={lotsText ?? (defaultLots === undefined ? '' : String(defaultLots))}
          onChange={(e) => {
            setLotsText(e.target.value)
          }}
          className="w-14 rounded border border-border bg-bg px-1 py-0.5 text-right font-mono text-fg"
        />
        {badLots ? (
          <span className="text-bear">lots must be a whole number from 1 to 100</span>
        ) : lots !== undefined ? (
          <span className="font-mono text-fg-muted">qty {signal.lot_size * lots}</span>
        ) : null}
      </label>
      <ProductChoice value={product} onChange={setProduct} />
      {signal.trade ? (
        <span
          className="font-mono text-fg-muted"
          data-testid="signal-trade"
          title={`${signal.trade.trading_symbol}: the contract set in Config, Bullion`}
        >
          trades {signal.trade.contract} ×{lots ?? signal.trade.lots}
        </span>
      ) : null}
      {blocked ? <span className="text-fg-muted">{blocked}</span> : null}
      {error !== undefined ? (
        <span className="text-bear" role="alert">
          Not opened: {error}
        </span>
      ) : null}
    </div>
  )
}
