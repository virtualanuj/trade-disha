import { Fragment, useCallback, useEffect, useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import { useShallow } from 'zustand/react/shallow'

import { openPaperTrade } from './api/client'
import type { PaperTradeOut, SignalOut } from './api/types'
import { MarketSocket } from './api/ws'
import { DebugOverlay } from './components/DebugOverlay/DebugOverlay'
import { Divider } from './components/Divider/Divider'
import { DRAWER_HOST } from './components/Drawer/Drawer'
import { IndexTabs } from './components/IndexTabs/IndexTabs'
import { BankPage } from './components/BankPage/BankPage'
import {
  BiasPanel,
  HistoryPanel,
  LiveBank,
  LiveRatesStrip,
  LiveTopBar,
  LiveTradeLog,
  NewsPanel,
  SignalPanel,
  TradesPanel,
} from './components/Live/Live'
import { ChartIntervals } from './components/ChartIntervals/ChartIntervals'
import { ChartBias } from './components/ChartBias/ChartBias'
import { RightColumn } from './components/RightColumn/RightColumn'
import { TradeChart } from './components/TradeChart/TradeChart'
import { currentBanner } from './components/StatusBanner/banner'
import { StatusBanner } from './components/StatusBanner/StatusBanner'
import { ToolsMenu } from './components/ToolsMenu/ToolsMenu'
import { clampLayout, DEFAULT_LAYOUT, LIMITS, parseLayout } from './lib/layout'
import type { Layout } from './lib/layout'
import { tradeRevision } from './lib/marketViews'
import { loadedModules, moduleFor, ModulesContext } from './lib/modules'
import type { AppDefinition } from './lib/modules'
import { PANEL_NAMES, unitOf, useOpenOnNew, usePanels } from './lib/panels'
import type { PanelId, UnitId } from './lib/panels'
import {
  asHiddenExchanges,
  fallbackTab,
  HIDDEN_EXCHANGES_KEY,
  shownGroups,
  tabGroups,
  tabIds,
} from './lib/tabs'
import type { Exchange } from './lib/tabs'
import { useNewsSeen } from './lib/useNewsSeen'
import { asInterval } from './lib/chartIntervals'
import { CHART_BIAS_KEY, asShowBias } from './lib/biasBar'
import { usePref } from './lib/usePref'
import { hashFor, viewFromHash, type View } from './lib/view'
import { useMarketStore } from './state/store'
import { useTheme } from './theme/useTheme'

/** the latency overlay: on when the URL has `?debug`, toggled from the Tools menu; not kept */
function useDebugFlag(): [boolean, () => void] {
  const [debug, setDebug] = useState(() => new URLSearchParams(location.search).has('debug'))
  return [
    debug,
    () => {
      setDebug((d) => !d)
    },
  ]
}

const LAYOUT_KEY = 'tradedisha.layout'
const CHART_INTERVAL_KEY = 'tradedisha.chartInterval'
/** the connectors' Tools entries (cTrader's drawer) */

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

/** The page shown, kept in the URL hash so reload and the back button work. */
function useView(): [View, (view: View) => void] {
  const [view, setView] = useState<View>(() => viewFromHash(location.hash))
  useEffect(() => {
    const sync = () => {
      setView(viewFromHash(location.hash))
    }
    window.addEventListener('hashchange', sync)
    return () => {
      window.removeEventListener('hashchange', sync)
    }
  }, [])
  /** stable: the rates strip's memoised entries take a callback built on it */
  const show = useCallback((next: View) => {
    location.hash = hashFor(next)
  }, [])
  return [view, show]
}

/**
 * The page. It holds the layout, the panels' state and the slow-moving data; the panels
 * that show fast-moving data (prices, chains, bullion, flow, the clock) read it themselves
 * (`components/Live/`), so a frame re-renders the piece that shows it, not the whole page.
 *
 * It imports no market (E77.9): the app's modules (its `AppDefinition`, from `src/apps/`) give the tabs, and the
 * open tab's market gives its panels; only the markets the backend runs are shown.
 */
export default function App({ app }: { app: AppDefinition }) {
  const { modules: all, connectors } = app
  const tools = useMemo(() => connectors.flatMap((c) => c.tools), [connectors])
  /** the Logs drawer's package filter: core, the app's markets, its connectors (E77.9c) */
  const packages = useMemo(
    () => ['core', ...all.map((m) => m.name), ...connectors.map((c) => c.name)],
    [all, connectors],
  )
  const [view, showView] = useView()
  const [layout, setLayout] = useLayout()
  const panels = usePanels()
  const [theme, toggleTheme] = useTheme()
  /** the chart's bar size, one choice for every tab (E27) */
  const [chartInterval, setChartInterval] = usePref(CHART_INTERVAL_KEY, asInterval)
  /** the bias bar along the top of the price chart (E75) */
  const [showBias, setShowBias] = usePref(CHART_BIAS_KEY, asShowBias)
  const [debug, toggleDebug] = useDebugFlag()

  const ws = useMarketStore((s) => s.ws)
  const health = useMarketStore((s) => s.health)
  /** the modules the backend runs, in the app's order (all of them before it says) */
  const running = useMarketStore(useShallow((s) => s.health?.modules ?? []))
  const modules = useMemo(() => loadedModules(all, running), [all, running])
  const markets = useMemo(
    () => modules.flatMap((m) => (m.market ? [{ name: m.name, market: m.market }] : [])),
    [modules],
  )
  /** each market's tabs: the contracts and indices with data */
  const tabsBy = useMarketStore((s) => s.tabs)
  const selected = useMarketStore((s) => s.selectedIndex)
  const selectIndex = useMarketStore((s) => s.selectIndex)
  /** the trade whose chart drawer is open (E74), from a row's chart icon */
  const chartTradeId = useMarketStore((s) => s.chartTradeId)
  const showTradeChart = useMarketStore((s) => s.showTradeChart)
  const closeTradeChart = useCallback(() => {
    showTradeChart(null)
  }, [showTradeChart])
  const signalHistory = useMarketStore((s) => s.signalHistory)
  const parameters = useMarketStore((s) => s.parameters)
  const parametersEffectiveFrom = useMarketStore((s) => s.parametersEffectiveFrom)
  const applyParameters = useMarketStore((s) => s.applyParameters)
  const news = useMarketStore((s) => s.news)
  /** changes whenever a trade opens or closes, so the bank and trades pages refetch */
  const tradesRevision = useMarketStore((s) => tradeRevision(s.trades))
  /** a deposit or withdrawal adds a ledger row, so the statement refetches */
  const cashMoves = useMarketStore((s) => s.bank?.ledger.length ?? 0)
  /** the headlines list is on screen: dots stay, and the newest is recorded as seen */
  const newsVisible = view === 'dashboard' && !panels.minimised.news
  const newsSeenTs = useNewsSeen(news, newsVisible)
  /** the open tab's market: its panels, prices and hours (an MCX tab's are MCX's, spec §23.2) */
  const focusModule = moduleFor(modules, selected)
  const market = focusModule?.market
  /** what the Trades page filters by: every tab, and a market's own even before it loads */
  const tradeMarkets = useMemo(
    () => [
      ...new Set(markets.flatMap(({ name, market: m }) => [...(tabsBy[name] ?? []), ...m.markets])),
    ],
    [markets, tabsBy],
  )
  /** what the panels show: the open tab's index or metal (spec §27.2) */
  const focus = selected
  const groups = useMemo(
    () =>
      tabGroups(
        markets.map(({ name, market: m }) => ({ exchange: m.exchange, tabs: tabsBy[name] ?? [] })),
      ),
    [markets, tabsBy],
  )
  const tabs = useMemo(() => tabIds(groups), [groups])
  /** exchanges whose tabs are hidden in the tab bar (enhancement 42): display only, remembered */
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
  const applyTrades = useMarketStore((s) => s.applyTrades)
  /** a click on the rates strip: that tab on the dashboard */
  const openRate = useCallback(
    (tab: string) => {
      selectIndex(tab)
      if (view !== 'dashboard') showView('dashboard')
    },
    [selectIndex, view, showView],
  )

  const banner = useMemo(
    () => currentBanner(health, ws, market?.banner, app.name),
    [health, ws, market, app.name],
  )
  /** last-known data is dimmed so it is never mistaken for live */
  const staleCls = banner?.stale ? 'opacity-60' : ''
  const paperTrade = useCallback(
    async (s: SignalOut, lots: number | undefined) => {
      applyTrades([await openPaperTrade(s.id, lots)])
    },
    [applyTrades],
  )

  /** a market trades on its own prices and hours: MCX's for bullion (spec §23.2) */
  const tradeLive = ws === 'open' && health !== null && market?.live(health) === true
  const notLive = market?.notLive.open ?? 'No market on this tab: no price to trade at'

  /** on the Trades page each open trade is judged by its own market's prices */
  const closeBlock = useCallback(
    (t: PaperTradeOut) => {
      const own = moduleFor(modules, t.index)?.market
      if (!own) return 'Not a market of this app: no price to close at'
      return ws === 'open' && health !== null && own.live(health) ? null : own.notLive.close
    },
    [modules, ws, health],
  )
  const { open: openPanel } = panels
  /** the panels minimised, by name, for the Dashboard tab's note (E71) */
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
  // a new signal or a newly opened trade brings its minimised panel back, once
  const openSignalPanel = useCallback(() => {
    openPanel('signal')
  }, [openPanel])
  const openTradesPanel = useCallback(() => {
    openPanel('trades')
  }, [openPanel])
  /** ids only: the signal and the trades themselves change every second while live */
  const activeSignalId = useMarketStore((s) => {
    const sig = s.signals[focus]
    return sig?.status === 'active' ? sig.id : null
  })
  const openTradeIds = useMarketStore(
    useShallow((s) =>
      s.trades.filter((t) => t.status === 'open' && t.index === focus).map((t) => t.id),
    ),
  )
  const signalIds = useMemo(() => (activeSignalId ? [activeSignalId] : []), [activeSignalId])
  useOpenOnNew(signalIds, openSignalPanel)
  useOpenOnNew(openTradeIds, openTradesPanel)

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
        onPaperTrade={paperTrade}
      />
    ),
    // the view and the evidence that produced it, in one full-width panel (E9)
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
    trades: <TradesPanel frame={frame('trades')} focus={focus} canClose={tradeLive} />,
    history: <HistoryPanel frame={frame('history')} focus={focus} />,
  }

  return (
    <ModulesContext value={all}>
      <div className="flex h-full flex-col">
        <LiveTopBar
          market={market}
          health={health}
          ws={ws}
          theme={theme}
          onToggleTheme={toggleTheme}
          view={view}
          onView={showView}
          hiddenPanels={hiddenPanels}
          account={connectors.map((c) =>
            c.Account ? <c.Account key={c.name} health={health} /> : null,
          )}
          tickers={market ? <market.Tickers key={focusModule.name} focus={selected} /> : null}
          toolsMenu={
            <ToolsMenu
              parameters={parameters}
              effectiveFrom={parametersEffectiveFrom}
              onSaved={applyParameters}
              latency={debug}
              onToggleLatency={toggleDebug}
              tools={tools}
              health={health}
              packages={packages}
            />
          }
        />
        <LiveRatesStrip markets={markets} tabs={tabs} hidden={hiddenEx} onOpen={openRate} />
        <StatusBanner banner={banner} />
        <main id={DRAWER_HOST} className="relative flex min-h-0 flex-1">
          {chartTradeId ? (
            <TradeChart
              key={chartTradeId}
              tradeId={chartTradeId}
              theme={theme}
              onClose={closeTradeChart}
            />
          ) : null}
          {view === 'bank' ? (
            <BankPage
              markets={tradeMarkets}
              revision={tradesRevision}
              cashMoves={cashMoves}
              bank={<LiveBank />}
            />
          ) : view === 'trades' ? (
            <LiveTradeLog
              markets={tradeMarkets}
              revision={tradesRevision}
              closeBlock={closeBlock}
            />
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
                {panels.order.map((unit) => (
                  <Fragment key={unit}>{units[unit]}</Fragment>
                ))}
              </section>
              <RightColumn
                chain={
                  market ? (
                    <market.ChainPanel
                      key={focusModule.name}
                      frame={frame('chain')}
                      focus={focus}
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
        {debug ? <DebugOverlay /> : null}
      </div>
    </ModulesContext>
  )
}
