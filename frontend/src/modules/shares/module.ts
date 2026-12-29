import { ListIcon } from '../../core/components/Icons/Icons'
import { later } from '../../core/lib/later'
import { helloPart, line, on, type FrontendModule } from '../../core/lib/modules'
import { reader } from '../../core/lib/reader'
import { useMarketStore } from '../../core/state/store'
import {
  SharesChartPanel,
  SharesListPanel,
  SharesTickers,
  SharesTilesPanel,
} from './components/SharesLive/SharesLive'
import { sharesBanner, sharesPill, sharesStatus } from './status'
import { SHARES_TAB, useSharesStore } from './store'
import type { ShareListFrame, SharesFrame, SharesHello, SharesOut } from './types'

const NO_SHARES: SharesOut = {
  shares: [],
  reason: null,
  lists: [],
  session_start: null,
  session_end: null,
}

const WatchlistsDrawer = later(() =>
  import('./components/WatchlistsDrawer/WatchlistsDrawer').then((m) => m.WatchlistsDrawer),
)

/** a share on the list is put on show; the tab is the one for all of them */
function show(symbol: string): string | null {
  const { shares, open } = useSharesStore.getState()
  if (!shares.some((s) => s.symbol === symbol)) return null
  open(symbol)
  return SHARES_TAB
}

/** the list into the store, and the tab while there is one */
function applyList(p: SharesOut, settle: boolean) {
  useSharesStore.getState().applyList(p)
  useMarketStore.getState().setTabs('shares', p.shares.length > 0 ? [SHARES_TAB] : [], settle)
}

/**
 * The shares module (the backend's `tradedisha.shares`): one tab for every share, Equity
 * beside NSE's indices, with the list and its search on the right and one share open on the
 * left. Shares have no signals and no bias, so the tab has none of those panels.
 */
export const SHARES: FrontendModule = {
  name: 'shares',
  hello: (payload) => {
    applyList(helloPart<SharesHello>(payload).shares ?? NO_SHARES, false)
  },
  frames: {
    shares: on((f: SharesFrame) => {
      useSharesStore.getState().applyPrices(f.payload)
    }),
    share_list: on((f: ShareListFrame) => {
      applyList(f.payload, true)
    }),
  },
  lines: {
    shares: line((f: SharesFrame) => `${String(f.payload.length)} shares moved`),
    share_list: line((f: ShareListFrame) => `${String(f.payload.shares.length)} shares listed`),
  },
  market: {
    exchange: 'NSE',
    tabLabels: { [SHARES_TAB]: 'Equity' },
    absent: ['signal', 'bias', 'trades', 'history'],
    claims: (name) => name === SHARES_TAB,
    markets: [],
    show,
    factorScopes: [],
    live: (health) => sharesStatus(health)?.status === 'live',
    notLive: {
      open: 'Share prices not live: no price to trade at',
      close: 'Share prices not live: no price to close at',
    },
    pill: sharesPill,
    banner: sharesBanner,
    lastTickTs: reader(useSharesStore, (s) => s.lastTs),
    TilesPanel: SharesTilesPanel,
    ChartPanel: SharesChartPanel,
    ChainPanel: SharesListPanel,
    chainName: 'shares',
    Tickers: SharesTickers,
  },
  menus: [
    {
      menu: 'Equity',
      id: 'watchlists',
      label: 'Watchlists',
      Icon: ListIcon,
      Drawer: WatchlistsDrawer,
    },
  ],
}
