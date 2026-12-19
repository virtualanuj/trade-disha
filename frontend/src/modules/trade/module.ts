import { BankIcon, TradesIcon } from '../../core/components/Icons/Icons'
import { helloPart, line, on, type FrontendModule } from '../../core/lib/modules'
import { SignalActions } from './components/SignalActions/SignalActions'
import {
  LiveBankPage,
  LiveTicket,
  LiveTradeLog,
  TradeOverlay,
  TradesBadge,
  TradesPanel,
  TradesPeek,
} from './components/TradeLive/TradeLive'
import { useTradeStore } from './store'
import type { BankFrame, PaperTradeFrame, TradeHello } from './types'

/**
 * The trade module (E80; the backend's `tradedisha.trade`): paper trades and the paper
 * bank, for whichever markets the app has. No market itself: it adds its pages, its panel
 * and its part of the signal card through `trading`, and an app that does not list it has
 * signals and no trades.
 */
export const TRADE: FrontendModule = {
  name: 'trade',
  hello: (payload) => {
    useTradeStore.getState().applyHello(helloPart<TradeHello>(payload))
  },
  frames: {
    paper_trade: on((f: PaperTradeFrame) => {
      useTradeStore.getState().applyTrades(f.payload.trades)
    }),
    bank: on((f: BankFrame) => {
      useTradeStore.getState().applyBank(f.payload)
    }),
  },
  lines: {
    paper_trade: line((f: PaperTradeFrame) => `${String(f.payload.trades.length)} trades`),
  },
  trading: {
    pages: [
      // '#journal' is the page's old name: links and bookmarks still open it
      { id: 'bank', was: ['journal'], label: 'Bank', Icon: BankIcon, Page: LiveBankPage },
      {
        id: 'trades',
        label: 'Trades',
        Icon: TradesIcon,
        Page: LiveTradeLog,
        Badge: TradesBadge,
        peek: { label: 'Open trades', Card: TradesPeek },
      },
    ],
    Panel: TradesPanel,
    Overlay: TradeOverlay,
    SignalActions,
    Ticket: LiveTicket,
  },
}
