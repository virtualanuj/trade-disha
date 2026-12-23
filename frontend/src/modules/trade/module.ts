import { TradesIcon } from '../../core/components/Icons/Icons'
import { helloPart, line, on, type FrontendModule } from '../../core/lib/modules'
import { SignalActions } from './components/SignalActions/SignalActions'
import {
  LiveTicket,
  TradeOverlay,
  TradesBadge,
  TradesPanel,
  TradesPeek,
} from './components/TradeLive/TradeLive'
import { TradePage } from './components/TradePage/TradePage'
import { ANALYTICS_HASH, BANK_HASHES, VIEW_TITLES } from './lib/views'
import { useTradeStore } from './store'
import type { BankFrame, PaperTradeFrame, TradeHello } from './types'

/**
 * The trade module (E80; the backend's `tradedisha.trade`): paper trades and the paper
 * bank, for whichever markets the app has. No market itself: it adds its page, its panel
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
      {
        id: 'trades',
        // the same page, on the analytics (E87) or the bank's statement (E81)
        also: [ANALYTICS_HASH, ...BANK_HASHES],
        label: 'Trade',
        titles: VIEW_TITLES,
        Icon: TradesIcon,
        Page: TradePage,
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
