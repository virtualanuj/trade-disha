import {
  PerformanceIcon,
  PortfolioIcon,
  ReportIcon,
  TradesIcon,
} from '../../core/components/Icons/Icons'
import { later } from '../../core/lib/later'
import { helloPart, line, on, type FrontendModule } from '../../core/lib/modules'
import { SignalActions } from './components/SignalActions/SignalActions'
import {
  LiveShareActions,
  LiveTicket,
  TradeOverlay,
  TradesBadge,
  TradesPanel,
  TradesPeek,
} from './components/TradeLive/TradeLive'
import { heldIn } from './lib/shares'
import { ANALYTICS_HASH, BANK_HASH, SHARES_HASH, VIEW_TITLES } from './lib/views'
import { useTradeStore } from './store'
import type { BankFrame, PaperTradeFrame, ShareBookFrame, TradeHello } from './types'

/** the Trade page is a file of its own, fetched once the dashboard is up (spec §12.4) */
const TradePage = later(() => import('./components/TradePage/TradePage').then((m) => m.TradePage))

/** the Equity menu's panes, each a file of its own */
const SharePortfolioDrawer = later(() =>
  import('./components/SharePortfolio/SharePortfolioDrawer').then((m) => m.SharePortfolioDrawer),
)

const SharePerformanceDrawer = later(() =>
  import('./components/SharePerformance/SharePerformanceDrawer').then(
    (m) => m.SharePerformanceDrawer,
  ),
)

const ShareTaxDrawer = later(() =>
  import('./components/ShareTax/ShareTaxDrawer').then((m) => m.ShareTaxDrawer),
)

/** the menu the shares' panes are under, the shares module's own among them */
const EQUITY = 'Equity'

/**
 * The trade module (the backend's `tradedisha.trade`): paper trades the shares held and the
 * paper bank, for whichever markets the app has. No market itself: it adds its page, its panel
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
    share_book: on((f: ShareBookFrame) => {
      useTradeStore.getState().applyShareBook(f.payload)
    }),
    bank: on((f: BankFrame) => {
      useTradeStore.getState().applyBank(f.payload)
    }),
  },
  lines: {
    paper_trade: line((f: PaperTradeFrame) => `${String(f.payload.trades.length)} trades`),
    share_book: line((f: ShareBookFrame) => {
      const { orders } = f.payload
      return `${String(heldIn(f.payload).length)} held, ${String(orders.length)} orders today`
    }),
  },
  trading: {
    pages: [
      {
        id: 'trades',
        // the same page, on the shares, the analytics or the bank's statement
        also: [SHARES_HASH, ANALYTICS_HASH, BANK_HASH],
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
    ShareActions: LiveShareActions,
  },
  // the share book's panes: only beside the shares themselves
  menus: [
    {
      menu: EQUITY,
      id: 'portfolio',
      label: 'Portfolio',
      Icon: PortfolioIcon,
      Drawer: SharePortfolioDrawer,
      needs: 'shares',
    },
    {
      menu: EQUITY,
      id: 'performance',
      label: 'Performance',
      Icon: PerformanceIcon,
      Drawer: SharePerformanceDrawer,
      needs: 'shares',
    },
    {
      menu: EQUITY,
      id: 'tax',
      label: 'Tax report',
      Icon: ReportIcon,
      Drawer: ShareTaxDrawer,
      needs: 'shares',
    },
  ],
}
