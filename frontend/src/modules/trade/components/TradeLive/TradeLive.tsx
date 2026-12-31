import { memo, Suspense, useCallback, useMemo } from 'react'

import { PanelFrame } from '../../../../core/components/PanelFrame/PanelFrame'
import { fmtMoney, pnlColour } from '../../../../core/lib/format'
import { later } from '../../../../core/lib/later'
import { useMarketNow } from '../../../../core/lib/marketClock'
import type {
  OverlayProps,
  ShareActionsProps,
  TicketProps,
  TradesPanelProps,
} from '../../../../core/lib/modules'
import { useOpenOnNew } from '../../../../core/lib/panels'
import { useShallow } from 'zustand/react/shallow'
import { liveNet } from '../../lib/shares'
import { openTradeCount } from '../../lib/counts'
import { tradesSummary } from '../../lib/summary'
import { useTradeStore } from '../../store'
import type { PaperTradeOut } from '../../types'
import { Bank } from '../Bank/Bank'
import { OpenTrades, OpenTradesPeek } from '../OpenTrades/OpenTrades'
import { ShareActions } from '../ShareActions/ShareActions'
import { useOpenTrades, useSharesHeld } from './hooks'

/** a trade's chart and the ticket are opened now and then: each is a file of its own, fetched
 * once the page is up (spec §12.4) */
const TradeChart = later(() => import('../TradeChart/TradeChart').then((m) => m.TradeChart))
const TradeTicket = later(() => import('../TradeTicket/TradeTicket').then((m) => m.TradeTicket))

/*
 * The trade module's live pieces, each reading the trades and the bank itself: their
 * frames come every second while a trade is open, and re-render only the piece that shows
 * them, never the page. Those of the Trade page are with it (`TradePage/TradePageLive.tsx`).
 */

/**
 * The paper bank (every open trade) over the focus's own open trades; `closeBlock` says why
 * none can be closed while the focus's prices are not live (NSE feed, or MCX on a bullion tab; spec §4).
 */
export function TradesPanel({ frame, focus, closeBlock }: TradesPanelProps) {
  const now = useMarketNow(500)
  const bank = useTradeStore((s) => s.bank)
  const open = useOpenTrades()
  const shares = useSharesHeld()
  const openOnIndex = useMemo(() => open.filter((t) => t.index === focus), [open, focus])
  return (
    <PanelFrame
      {...frame}
      title="Open paper trades"
      summary={tradesSummary(openOnIndex)}
      border={openOnIndex.length > 0 ? 'border-accent/50' : 'border-border'}
    >
      <div className="flex flex-col gap-2">
        <Bank bank={bank} openTrades={open} shares={shares} />
        <OpenTrades trades={openOnIndex} now={now} closeBlock={closeBlock} />
      </div>
    </PanelFrame>
  )
}

/**
 * On every page: the trade chart drawer a row's chart icon opens, and a newly opened
 * trade bringing its minimised panel back, once. It is never unmounted, so going to the
 * Trade page and back does not make the same trades new again.
 */
export function TradeOverlay({ theme, focus, onNewTrade }: OverlayProps) {
  const chartTradeId = useTradeStore((s) => s.chartTradeId)
  const show = useTradeStore((s) => s.showTradeChart)
  const close = useCallback(() => {
    show(null)
  }, [show])
  /** ids only: the trades themselves change every second while live */
  const openIds = useTradeStore(
    useShallow((s) =>
      s.trades.filter((t) => t.status === 'open' && t.index === focus).map((t) => t.id),
    ),
  )
  useOpenOnNew(openIds, onNewTrade)
  return chartTradeId ? (
    <Suspense fallback={null}>
      <TradeChart key={chartTradeId} tradeId={chartTradeId} theme={theme} onClose={close} />
    </Suspense>
  ) : null
}

/** Under the open share, or in a row of a list of them, in an app that trades shares. */
export function LiveShareActions({ symbol, ltp, compact = false }: ShareActionsProps) {
  const book = useTradeStore((s) => s.shareBook)
  if (book?.reason !== null) return null
  return <ShareActions key={symbol} symbol={symbol} ltp={ltp} book={book} compact={compact} />
}

/** The open-trade count on the Trade button; nothing with none open. */
export function TradesBadge() {
  const n = useTradeStore((s) => openTradeCount(s.trades))
  if (n === 0) return null
  return (
    <span
      className="min-w-4 rounded-full bg-accent px-1 text-center text-[10px] leading-4 font-semibold text-bg"
      title={`${String(n)} open paper trade${n === 1 ? '' : 's'}`}
      aria-label={`${String(n)} open`}
    >
      {n}
    </span>
  )
}

/** The Trade button's hover card: mounted only while it is open, and its own reader
 * of the trades, so the top bar's clock does not re-render it. */
export const TradesPeek = memo(function TradesPeek() {
  const trades = useTradeStore((s) => s.trades)
  const shares = useSharesHeld()
  const net = liveNet(shares)
  return (
    <>
      <OpenTradesPeek trades={trades} />
      {shares.length > 0 ? (
        <div className="mt-2 font-semibold" data-testid="shares-peek">
          Shares held ({shares.length}){' '}
          <span className={`font-mono ${pnlColour(net)}`}>{fmtMoney(net)}</span>
        </div>
      ) : null}
    </>
  )
})

/** The ticket a market's price opens; the trade the server opens goes in the store. */
export function LiveTicket(props: TicketProps) {
  const applyTrades = useTradeStore((s) => s.applyTrades)
  const opened = useCallback(
    (t: PaperTradeOut) => {
      applyTrades([t])
    },
    [applyTrades],
  )
  return (
    <Suspense fallback={null}>
      <TradeTicket {...props} onOpened={opened} />
    </Suspense>
  )
}
