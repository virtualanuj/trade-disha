import { memo, useCallback, useMemo } from 'react'

import { PanelFrame } from '../../../../core/components/PanelFrame/PanelFrame'
import { isoDay } from '../../../../core/lib/format'
import { useMarketNow } from '../../../../core/lib/marketClock'
import type {
  OverlayProps,
  PageProps,
  TicketProps,
  TradesPanelProps,
} from '../../../../core/lib/modules'
import { useOpenOnNew } from '../../../../core/lib/panels'
import { useShallow } from 'zustand/react/shallow'
import { openTradeCount, tradeRevision } from '../../lib/counts'
import { tradesSummary } from '../../lib/summary'
import { useTradeStore } from '../../store'
import type { PaperTradeOut } from '../../types'
import { Bank } from '../Bank/Bank'
import { BankStatement } from '../BankStatement/BankStatement'
import { OpenTrades, OpenTradesPeek } from '../OpenTrades/OpenTrades'
import { TradeAnalytics } from '../TradeAnalytics/TradeAnalytics'
import { TradeChart } from '../TradeChart/TradeChart'
import { TradeDay } from '../TradeDay/TradeDay'
import { TradeLog } from '../TradeLog/TradeLog'
import { TradeTicket } from '../TradeTicket/TradeTicket'

/*
 * The trade module's live pieces (E80), each reading the trades and the bank itself: their
 * frames come every second while a trade is open, and re-render only the piece that shows
 * them, never the page.
 */

/** the open trades, a new list only when the trades slice changes, so memos on it hold */
function useOpenTrades() {
  const trades = useTradeStore((s) => s.trades)
  return useMemo(() => trades.filter((t) => t.status === 'open'), [trades])
}

/**
 * The paper bank (every open trade) over the focus's own open trades; `canClose` is false
 * while the focus's prices are not live (NSE feed, or MCX on a bullion tab; spec §4).
 */
export function TradesPanel({ frame, focus, canClose }: TradesPanelProps) {
  const now = useMarketNow(500)
  const bank = useTradeStore((s) => s.bank)
  const open = useOpenTrades()
  const openOnIndex = useMemo(() => open.filter((t) => t.index === focus), [open, focus])
  return (
    <PanelFrame
      {...frame}
      title="Open paper trades"
      summary={tradesSummary(openOnIndex)}
      border={openOnIndex.length > 0 ? 'border-accent/50' : 'border-border'}
    >
      <div className="flex flex-col gap-2">
        <Bank bank={bank} openTrades={open} />
        <OpenTrades trades={openOnIndex} now={now} canClose={canClose} />
      </div>
    </PanelFrame>
  )
}

/**
 * On every page: the trade chart drawer a row's chart icon opens (E74), and a newly opened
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
    <TradeChart key={chartTradeId} tradeId={chartTradeId} theme={theme} onClose={close} />
  ) : null
}

/** The paper bank with the open trades' live P&L, on top of the Trade page. */
export function LiveBank() {
  const bank = useTradeStore((s) => s.bank)
  const open = useOpenTrades()
  return <Bank bank={bank} openTrades={open} />
}

/** Changes when cash moves: a deposit or withdrawal adds a ledger row, a new day brings in what
 * was arriving, and an evening's settlement moves cash, margin or both. */
function useCashMoves(): string {
  return useTradeStore((s) =>
    s.bank ? [s.bank.ledger.length, s.bank.arriving, s.bank.balance, s.bank.blocked].join(':') : '',
  )
}

/** The bank's statement; it refetches when a trade opens or closes, or cash moves. */
export function LiveBankStatement({ markets }: PageProps) {
  const revision = useTradeStore((s) => tradeRevision(s.trades))
  const cashMoves = useCashMoves()
  return <BankStatement markets={markets} revision={revision} cashMoves={cashMoves} />
}

/** The trade log, with the socket's trades and the clock for open trades' time held. */
export function LiveTradeLog({ markets, closeBlock }: PageProps) {
  const now = useMarketNow(500)
  const trades = useTradeStore((s) => s.trades)
  /** each open trade is judged by its own market's prices */
  const blocked = useCallback((t: PaperTradeOut) => closeBlock(t.index), [closeBlock])
  return (
    <TradeLog
      markets={markets}
      revision={tradeRevision(trades)}
      latest={trades}
      now={now}
      closeBlock={blocked}
    />
  )
}

/** Today's trades and cash; it refetches as the statement does, and when the market's day turns. */
function LiveTradeDay() {
  const trades = useTradeStore((s) => s.trades)
  const cashMoves = useCashMoves()
  const marketDay = isoDay(useMarketNow(1_000))
  return (
    <TradeDay
      marketDay={marketDay}
      revision={`${String(tradeRevision(trades))}/${cashMoves}`}
      latest={trades}
    />
  )
}

/** The trades' analytics under today's, an open trade's result so far among the figures. */
export function LiveTradeAnalytics({ markets }: PageProps) {
  const trades = useTradeStore((s) => s.trades)
  return (
    <TradeAnalytics
      markets={markets}
      revision={tradeRevision(trades)}
      latest={trades}
      today={<LiveTradeDay />}
    />
  )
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

/** The Trade button's hover card (E27): mounted only while it is open, and its own reader
 * of the trades, so the top bar's clock does not re-render it. */
export const TradesPeek = memo(function TradesPeek() {
  const trades = useTradeStore((s) => s.trades)
  return <OpenTradesPeek trades={trades} />
})

/** The ticket a market's price opens (E23); the trade the server opens goes in the store. */
export function LiveTicket(props: TicketProps) {
  const applyTrades = useTradeStore((s) => s.applyTrades)
  const opened = useCallback(
    (t: PaperTradeOut) => {
      applyTrades([t])
    },
    [applyTrades],
  )
  return <TradeTicket {...props} onOpened={opened} />
}
