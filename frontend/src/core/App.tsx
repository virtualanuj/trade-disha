import { Fragment, Suspense, useCallback, useEffect, useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import { useShallow } from 'zustand/react/shallow'

import { MarketSocket } from './api/ws'
import { DebugOverlay } from './components/DebugOverlay/DebugOverlay'
import { Closed, Disclaimer } from './components/Disclaimer/Disclaimer'
import { LIVE_FEEDS_PAGE } from './components/LiveFeeds/liveFeedsEntry'
import { Divider } from './components/Divider/Divider'
import { DRAWER_HOST } from './components/Drawer/Drawer'
import { Footer } from './components/Footer/Footer'
import { IndexTabs } from './components/IndexTabs/IndexTabs'
import {
  BiasPanel,
  HistoryPanel,
  LiveRatesStrip,
  LiveTopBar,
  NewsPanel,
  SignalPanel,
} from './components/Live/Live'
import { ChartIntervals } from './components/ChartIntervals/ChartIntervals'
import { ChartBias } from './components/ChartBias/ChartBias'
import { RightColumn } from './components/RightColumn/RightColumn'
import { currentBanner } from './components/StatusBanner/banner'
import { StatusBanner } from './components/StatusBanner/StatusBanner'
import { AdminMenu } from './components/AdminMenu/AdminMenu'
import { ModuleMenus } from './components/ModuleMenus/ModuleMenus'
import { UserMenu } from './components/UserMenu/UserMenu'
import { clampLayout, DEFAULT_LAYOUT, LIMITS, parseLayout } from './lib/layout'
import type { Layout } from './lib/layout'
import {
  loadedModules,
  marketsOf,
  menuEntries,
  moduleFor,
  ModulesContext,
  tradingOf,
} from './lib/modules'
import type { AppDefinition, PageEntry } from './lib/modules'
import { PANEL_NAMES, unitOf, useOpenOnNew, usePanels } from './lib/panels'
import type { PanelId, UnitId } from './lib/panels'
import {
  asHiddenExchanges,
  fallbackTab,
  HIDDEN_EXCHANGES_KEY,
  shownGroups,
  tabGroups,
  tabIds,
  tabLabel,
} from './lib/tabs'
import type { Exchange } from './lib/tabs'
import { useNewsSeen } from './lib/useNewsSeen'
import { asInterval } from './lib/chartIntervals'
import { CHART_BIAS_KEY, asShowBias } from './lib/biasBar'
import { usePageTitle } from './lib/pageTitle'
import { usePref } from './lib/usePref'
import { loadLaterParts } from './lib/later'
import { DASHBOARD, hashFor, useHash, viewFromHash, type View } from './lib/view'
import { useMarketStore } from './state/store'
import { useTheme } from './theme/useTheme'

/** the latency overlay in a corner of the page: on when the URL has `?debug`; not kept */
const debugFlag = (): boolean => new URLSearchParams(location.search).has('debug')

const LAYOUT_KEY = 'tradedisha.layout'
const CHART_INTERVAL_KEY = 'tradedisha.chartInterval'
const NO_PAGES: readonly PageEntry[] = []
/** the panel an app without trades has not got; its saved place and state are kept */
const NO_TRADES: readonly PanelId[] = ['trades']
const NONE_ABSENT: readonly PanelId[] = []

/** the window's inner width in px, following resizes: what the panel sizes are clamped to */
function useWindowWidth(): number {
  const [width, setWidth] = useState(() => window.innerWidth)
  useEffect(() => {
    const sync = () => {
      setWidth(window.innerWidth)
    }
    window.addEventListener('resize', sync)
    return () => {
      window.removeEventListener('resize', sync)
    }
  }, [])
  return width
}

/** Panel sizes: remembered in this browser, and always clamped to fit the window. */
function useLayout(): [Layout, (change: Partial<Layout>) => void] {
  const [stored, store] = usePref(LAYOUT_KEY, parseLayout)
  const width = useWindowWidth()
  const layout = useMemo(() => clampLayout(stored, width), [stored, width])
  const update = useCallback(
    (change: Partial<Layout>) => {
      store(clampLayout({ ...layout, ...change }, width))
    },
    [layout, store, width],
  )
  return [layout, update]
}

/** The page shown, kept in the URL hash so reload and the back button work; the hash of a
 * page that is not among `pages` shows the dashboard. */
function useView(pages: readonly PageEntry[]): [View, (view: View) => void] {
  const hash = useHash()
  /** stable: the rates strip's memoised entries take a callback built on it */
  const show = useCallback((next: View) => {
    location.hash = hashFor(next)
  }, [])
  return [viewFromHash(hash, pages), show]
}

/** The app: its page, or word that it is closed once the day's disclaimer is not accepted. The
 * page goes whole then, its socket with it. */
export default function App({ app }: { app: AppDefinition }) {
  const [closed, setClosed] = useState(false)
  const close = useCallback(() => {
    setClosed(true)
  }, [])
  return closed ? <Closed /> : <Page app={app} onClose={close} />
}

/**
 * The page. It holds the layout, the panels' state and the slow-moving data; the panels
 * that show fast-moving data (prices, chains, bullion, flow, the clock) read it themselves
 * (`components/Live/`), so a frame re-renders the piece that shows it, not the whole page.
 *
 * It imports no market: the app's modules (its `AppDefinition`, from `src/apps/`)
 * give the tabs, and the open tab's market gives its panels; only the markets the backend
 * runs are shown. The trades and the bank are a module's too: its pages, its panel and
 * its part of the signal card are here only when the app has it.
 */
/** how long after the page shows the parts loaded later are fetched */
const LATER_PARTS_MS = 2_000

function Page({ app, onClose }: { app: AppDefinition; onClose: () => void }) {
  const { modules: all, connectors } = app
  const tools = useMemo(() => connectors.flatMap((c) => c.tools), [connectors])
  /** the Logs drawer's package filter: core, the app's markets, its connectors */
  const packages = useMemo(
    () => ['core', ...all.map((m) => m.name), ...connectors.map((c) => c.name)],
    [all, connectors],
  )
  const [layout, setLayout] = useLayout()
  const [theme, toggleTheme] = useTheme()
  /** the chart's bar size, one choice for every tab */
  const [chartInterval, setChartInterval] = usePref(CHART_INTERVAL_KEY, asInterval)
  /** the bias bar along the top of the price chart */
  const [showBias, setShowBias] = usePref(CHART_BIAS_KEY, asShowBias)
  const [debug] = useState(debugFlag)

  // the parts in files of their own (the Trade page, a trade's chart, the ticket) are fetched
  // once the page has had time to show, so each opens at once (spec §12.4)
  useEffect(() => {
    const soon = setTimeout(() => {
      void loadLaterParts()
    }, LATER_PARTS_MS)
    return () => {
      clearTimeout(soon)
    }
  }, [])

  const ws = useMarketStore((s) => s.ws)
  const health = useMarketStore((s) => s.health)
  /** the modules the backend runs, in the app's order (all of them before it says) */
  const running = useMarketStore(useShallow((s) => s.health?.modules ?? []))
  const modules = useMemo(() => loadedModules(all, running), [all, running])
  /** the trades' module, in an app that has one */
  const trading = tradingOf(modules)
  /** the modules' own menus on the top bar (Equity) */
  const menus = useMemo(() => menuEntries(modules), [modules])
  const [menuDrawer, setMenuDrawer] = useState<{ name: string; menu: string | null } | null>(null)
  const showMenuDrawer = useCallback((name: string | null, menu: string | null) => {
    setMenuDrawer(name === null ? null : { name, menu })
  }, [])
  const pages = trading?.pages ?? NO_PAGES
  /** and core's own, which the top bar has no button for: the Live Feeds drawer links to it */
  const allPages = useMemo(() => [...pages, LIVE_FEEDS_PAGE], [pages])
  const [view, showView] = useView(allPages)
  const page = allPages.find((p) => p.id === view)
  const hash = useHash()
  /** the Admin drawer open, for the browser's tab */
  const [drawer, setDrawer] = useState<string | null>(null)
  const markets = useMemo(
    () => modules.flatMap((m) => (m.market ? [{ name: m.name, market: m.market }] : [])),
    [modules],
  )
  /** each market's tabs: the contracts and indices with data */
  const tabsBy = useMarketStore((s) => s.tabs)
  const selected = useMarketStore((s) => s.selectedIndex)
  const selectIndex = useMarketStore((s) => s.selectIndex)
  const signalHistory = useMarketStore((s) => s.signalHistory)
  const parameters = useMarketStore((s) => s.parameters)
  const parametersEffectiveFrom = useMarketStore((s) => s.parametersEffectiveFrom)
  const applyParameters = useMarketStore((s) => s.applyParameters)
  const news = useMarketStore((s) => s.news)
  /** the open tab's market: its panels, prices and hours (an MCX tab's are MCX's, spec §22.2) */
  const focusModule = moduleFor(modules, selected)
  const market = focusModule?.market
  /** whose words and panels the page has: that market's or, with no tab open, the app's first's,
   * which the server's banner is about (spec §4) */
  const speaker = market ?? marketsOf(modules)[0]
  /** the panels not on the page: the trades in an app without them, and those the open
   * tab's market has not got */
  const absent = useMemo(
    () => [...(trading ? NONE_ABSENT : NO_TRADES), ...(speaker?.absent ?? NONE_ABSENT)],
    [trading, speaker],
  )
  const panels = usePanels(absent)
  /** the headlines list is on screen: dots stay, and the newest is recorded as seen */
  const newsVisible = view === DASHBOARD && !panels.minimised.news
  const newsSeenTs = useNewsSeen(news, newsVisible)
  /** what a page filters by: every tab with trades, and a market's own even before it loads */
  const pageMarkets = useMemo(
    () => [
      ...new Set(
        markets.flatMap(({ name, market: m }) =>
          m.tradeGroup ? [...(tabsBy[name] ?? []), ...m.markets] : [],
        ),
      ),
    ],
    [markets, tabsBy],
  )
  /** what the panels show: the open tab's index or metal (spec §26.2) */
  const focus = selected
  const groups = useMemo(
    () =>
      tabGroups(
        markets.map(({ name, market: m }) => ({
          exchange: m.exchange,
          tabs: tabsBy[name] ?? [],
          labels: m.tabLabels,
        })),
      ),
    [markets, tabsBy],
  )
  const tabs = useMemo(() => tabIds(groups), [groups])
  usePageTitle({
    drawer: drawer ?? menuDrawer?.name ?? null,
    menu: drawer === null ? (menuDrawer?.menu ?? null) : null,
    page,
    hash,
    tab: tabLabel(groups, selected),
  })
  /** exchanges whose tabs are hidden in the tab bar: display only, remembered */
  const [hiddenEx, setHiddenEx] = usePref(HIDDEN_EXCHANGES_KEY, asHiddenExchanges)
  const shown = useMemo(() => shownGroups(groups, hiddenEx), [groups, hiddenEx])
  const toggleExchange = useCallback(
    (ex: Exchange) => {
      setHiddenEx(hiddenEx.includes(ex) ? hiddenEx.filter((e) => e !== ex) : [...hiddenEx, ex])
    },
    [hiddenEx, setHiddenEx],
  )
  // the selected tab never sits in a hidden group: move to the first open tab
  useEffect(() => {
    const next = fallbackTab(shown, selected)
    if (next !== null) selectIndex(next)
  }, [shown, selected, selectIndex])
  /** a click on the rates strip: that tab on the dashboard */
  const openRate = useCallback(
    (tab: string) => {
      selectIndex(tab)
      if (view !== DASHBOARD) showView(DASHBOARD)
    },
    [selectIndex, view, showView],
  )

  const banner = useMemo(
    () => currentBanner(health, ws, speaker?.banner, app.name),
    [health, ws, speaker, app.name],
  )
  /** last-known data is dimmed so it is never mistaken for live */
  const staleCls = banner?.stale ? 'opacity-60' : ''

  /** a market trades on its own prices and hours: MCX's for bullion (spec §22.2) */
  const tradeLive = ws === 'open' && health !== null && market?.live(health) === true
  const notLive = market?.notLive.open ?? 'No market on this tab: no price to trade at'

  /** on a page each open trade is judged by its own market's prices */
  const closeBlock = useCallback(
    (name: string) => {
      const own = moduleFor(modules, name)?.market
      if (!own) return 'Not a market of this app: no price to close at'
      return ws === 'open' && health !== null && own.live(health) ? null : own.notLive.close
    },
    [modules, ws, health],
  )
  const { open: openPanel } = panels
  /** the panels minimised, by name, for the Dashboard tab's note */
  const hiddenPanels = useMemo(() => panels.hidden.map((id) => PANEL_NAMES[id]), [panels.hidden])
  /** the props that give a panel its minimise control and, in the left column, its move buttons */
  const frame = (id: PanelId) => {
    const step = (dir: -1 | 1) =>
      panels.canMove(id, dir)
        ? () => {
            panels.move(id, dir)
          }
        : null
    return {
      id,
      minimised: panels.minimised[id],
      onToggle: () => {
        panels.toggleMinimise(id)
      },
      move: unitOf(id) ? { up: step(-1), down: step(1) } : undefined,
    }
  }
  // a new signal brings its minimised panel back, once; a new trade does too (`Overlay`)
  const openSignalPanel = useCallback(() => {
    openPanel('signal')
  }, [openPanel])
  const openTradesPanel = useCallback(() => {
    openPanel('trades')
  }, [openPanel])
  /** its id only: the signal itself changes every second while live */
  const activeSignalId = useMarketStore((s) => {
    const sig = s.signals[focus]
    return sig?.status === 'active' ? sig.id : null
  })
  const signalIds = useMemo(() => (activeSignalId ? [activeSignalId] : []), [activeSignalId])
  useOpenOnNew(signalIds, openSignalPanel)

  useEffect(() => {
    const socket = new MarketSocket(all)
    socket.start()
    return () => {
      socket.stop()
    }
  }, [all])

  const markers = useMemo(
    () => signalHistory.filter((s) => s.index === focus && !s.shadow),
    [signalHistory, focus],
  )

  /** core's chart controls; the focus's market places its own around them */
  const intervals = <ChartIntervals value={chartInterval} onChange={setChartInterval} />
  const biasToggle = <ChartBias value={showBias} onChange={setShowBias} />

  /** the left column's units; drawn in the order the trader has put them in */
  const units: Record<UnitId, ReactNode> = {
    tiles: market ? (
      <market.TilesPanel key={focusModule.name} frame={frame('tiles')} focus={focus} />
    ) : null,
    signal: (
      <SignalPanel
        frame={frame('signal')}
        focus={focus}
        blocked={tradeLive ? undefined : notLive}
      />
    ),
    // the view and the evidence that produced it, in one full-width panel
    bias: <BiasPanel frame={frame('bias')} focus={focus} market={market} />,
    chart: market ? (
      <>
        <market.ChartPanel
          key={focusModule.name}
          frame={frame('chart')}
          focus={focus}
          theme={theme}
          height={layout.chartHeight}
          interval={chartInterval}
          biasBar={showBias}
          markers={markers}
          intervals={intervals}
          biasToggle={biasToggle}
        />
        {panels.minimised.chart ? null : (
          <Divider
            orientation="horizontal"
            label="Chart height"
            value={layout.chartHeight}
            min={LIMITS.chartMin}
            max={LIMITS.chartMax}
            onDrag={(d) => {
              setLayout({ chartHeight: layout.chartHeight + d })
            }}
            onReset={() => {
              setLayout({ chartHeight: DEFAULT_LAYOUT.chartHeight })
            }}
          />
        )}
      </>
    ) : null,
    trades: trading ? (
      <trading.Panel frame={frame('trades')} focus={focus} closeBlock={closeBlock(focus)} />
    ) : null,
    history: <HistoryPanel frame={frame('history')} focus={focus} />,
  }

  return (
    <ModulesContext value={all}>
      <Disclaimer onDecline={onClose}>
        <div className="flex h-full flex-col">
          <LiveTopBar
            market={market}
            health={health}
            ws={ws}
            theme={theme}
            onToggleTheme={toggleTheme}
            view={view}
            onView={showView}
            pages={pages}
            hiddenPanels={hiddenPanels}
            account={
              <>
                {connectors.map((c) =>
                  c.Account ? <c.Account key={c.name} health={health} /> : null,
                )}
                <UserMenu />
              </>
            }
            tickers={market ? <market.Tickers key={focusModule.name} focus={selected} /> : null}
            adminMenu={
              <>
                <ModuleMenus entries={menus} onDrawer={showMenuDrawer} />
                <AdminMenu
                  parameters={parameters}
                  effectiveFrom={parametersEffectiveFrom}
                  onSaved={applyParameters}
                  tools={tools}
                  health={health}
                  packages={packages}
                  onDrawer={setDrawer}
                />
              </>
            }
          />
          <LiveRatesStrip markets={markets} tabs={tabs} hidden={hiddenEx} onOpen={openRate} />
          <StatusBanner banner={banner} />
          <main id={DRAWER_HOST} className="relative flex min-h-0 flex-1">
            {trading ? (
              <trading.Overlay theme={theme} focus={focus} onNewTrade={openTradesPanel} />
            ) : null}
            {page ? (
              <Suspense fallback={null}>
                <page.Page markets={pageMarkets} closeBlock={closeBlock} />
              </Suspense>
            ) : (
              <>
                <section
                  className={`flex min-w-0 flex-1 flex-col gap-3 overflow-auto p-4 ${staleCls}`}
                  data-stale={banner?.stale ? 'true' : undefined}
                >
                  <IndexTabs
                    groups={shown}
                    selected={selected}
                    onSelect={selectIndex}
                    onToggle={toggleExchange}
                  />
                  {panels.order.map((unit) =>
                    absent.includes(unit) ? null : <Fragment key={unit}>{units[unit]}</Fragment>,
                  )}
                </section>
                <RightColumn
                  chain={
                    market ? (
                      <market.ChainPanel
                        key={focusModule.name}
                        frame={frame('chain')}
                        focus={focus}
                        theme={theme}
                      />
                    ) : null
                  }
                  chainName={market?.chainName ?? 'option chain'}
                  chainMinimised={panels.minimised.chain}
                  news={<NewsPanel frame={frame('news')} news={news} seenTs={newsSeenTs} />}
                  newsMinimised={panels.minimised.news}
                  onOpen={openPanel}
                  width={layout.chainWidth}
                  onWidth={(chainWidth) => {
                    setLayout({ chainWidth })
                  }}
                  newsHeight={layout.newsHeight}
                  onNewsHeight={(newsHeight) => {
                    setLayout({ newsHeight })
                  }}
                  chainClassName={staleCls}
                />
              </>
            )}
          </main>
          <Footer />
          {debug ? <DebugOverlay /> : null}
        </div>
      </Disclaimer>
    </ModulesContext>
  )
}
