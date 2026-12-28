import { useCallback } from 'react'

import { isoDay } from '../../../../core/lib/format'
import { useMarketNow } from '../../../../core/lib/marketClock'
import type { PageProps } from '../../../../core/lib/modules'
import { tradeRevision } from '../../lib/counts'
import { useTradeStore } from '../../store'
import type { PaperTradeOut } from '../../types'
import { Bank } from '../Bank/Bank'
import { BankStatement } from '../BankStatement/BankStatement'
import { ShareAnalytics } from '../ShareAnalytics/ShareAnalytics'
import { ShareBook } from '../ShareBook/ShareBook'
import { TradeAnalytics } from '../TradeAnalytics/TradeAnalytics'
import { TradeDay } from '../TradeDay/TradeDay'
import { useOpenTrades, useSharesHeld, useSoldRevision } from '../TradeLive/hooks'
import { TradeLog } from '../TradeLog/TradeLog'

/*
 * The Trade page's live pieces, each reading the trades and the bank itself, as the
 * dashboard's do (`TradeLive/TradeLive.tsx`). They are in the page's file, which is fetched
 * apart from the dashboard (spec §13.4).
 */

/** The paper bank with the open trades' live P&L, on top of the Trade page. */
export function LiveBank() {
  const bank = useTradeStore((s) => s.bank)
  const open = useOpenTrades()
  const shares = useSharesHeld()
  return <Bank bank={bank} openTrades={open} shares={shares} />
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
  const shares = useTradeStore((s) => s.shareBook?.reason === null)
  return (
    <BankStatement markets={markets} shares={shares} revision={revision} cashMoves={cashMoves} />
  )
}

/** The Trade page's Shares view, with the prices of what is held. */
export function LiveShareBook() {
  const book = useTradeStore((s) => s.shareBook)
  const today = isoDay(useMarketNow(1_000))
  return book ? <ShareBook book={book} today={today} /> : null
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
  const sold = useSoldRevision()
  const marketDay = isoDay(useMarketNow(1_000))
  return (
    <TradeDay
      marketDay={marketDay}
      revision={[tradeRevision(trades), cashMoves, sold].join('/')}
      latest={trades}
    />
  )
}

/** The trades' analytics under today's, an open trade's result so far among the figures. */
export function LiveTradeAnalytics({ markets }: PageProps) {
  const trades = useTradeStore((s) => s.trades)
  const sold = useSoldRevision()
  return (
    <TradeAnalytics
      markets={markets}
      revision={tradeRevision(trades)}
      latest={trades}
      today={<LiveTradeDay />}
      shares={<ShareAnalytics revision={sold} />}
    />
  )
}
