import { Fragment, useCallback, useEffect, useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import { useShallow } from 'zustand/react/shallow'

import { logout, openPaperTrade } from './api/client'
import type { PaperTradeOut, SignalOut } from './api/types'
import { MarketSocket } from './api/ws'
import { DebugOverlay } from './components/DebugOverlay/DebugOverlay'
import { Divider } from './components/Divider/Divider'
import { DRAWER_HOST } from './components/Drawer/Drawer'
import { IndexTabs } from './components/IndexTabs/IndexTabs'
import { BankPage } from './components/BankPage/BankPage'
import {
  BiasPanel,
  BullionTilesPanel,
  BullionOptionsPanel,
  ChainPanel,
  HistoryPanel,
  IndexTilesPanel,
  LiveBank,
  LiveIntervalChart,
  LiveMinuteChart,
  LiveRatesStrip,
  LiveTabTickers,
  LiveTopBar,
  LiveTradeLog,
  NewsPanel,
  SignalPanel,
  TradesPanel,
} from './components/Live/Live'
import { PanelFrame } from './components/PanelFrame/PanelFrame'
import { ChartIntervals } from './components/ChartIntervals/ChartIntervals'
import { ChartBias } from './components/ChartBias/ChartBias'
import { ChartSessions } from './components/ChartSessions/ChartSessions'
import { ChartSource } from './components/ChartSource/ChartSource'
import { RightColumn } from './components/RightColumn/RightColumn'
import { TradeChart } from './components/TradeChart/TradeChart'
import { currentBanner } from './components/StatusBanner/banner'
import { StatusBanner } from './components/StatusBanner/StatusBanner'
import { ToolsMenu } from './components/ToolsMenu/ToolsMenu'
import { clampLayout, DEFAULT_LAYOUT, LIMITS, parseLayout } from './lib/layout'
import type { Layout } from './lib/layout'
import { tradeRevision } from './lib/marketViews'
import { PANEL_NAMES, unitOf, useOpenOnNew, usePanels } from './lib/panels'
import type { PanelId, UnitId } from './lib/panels'
import { chartSummary } from './lib/panelSummary'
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
import { asShowSessions } from './lib/sessions'
import { asChartSource } from './lib/chartSource'
import { spotSymbol } from './lib/rates'
import { usePref } from './lib/usePref'
import { hashFor, viewFromHash, type View } from './lib/view'
import { METAL_TABS, useMarketStore } from './state/store'
import { useTheme } from './theme/useTheme'

const EMPTY: never[] = []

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
const CHART_SESSIONS_KEY = 'tradedisha.chartSessions'
const CHART_SOURCE_KEY = 'tradedisha.chartSource'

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
 */
export default function App() {
  const [view, showView] = useView()
  const [layout, setLayout] = useLayout()
  const panels = usePanels()
  const [theme, toggleTheme] = useTheme()
  /** the chart's bar size, one choice for every tab (E27) */
  const [chartInterval, setChartInterval] = usePref(CHART_INTERVAL_KEY, asInterval)
  /** the London and US session bands on a bullion chart (E57) */
  const [showSessions, setShowSessions] = usePref(CHART_SESSIONS_KEY, asShowSessions)
  /** the bias bar along the top of the price chart (E75) */
  const [showBias, setShowBias] = usePref(CHART_BIAS_KEY, asShowBias)
  /** a bullion chart's source, MCX or cTrader's spot price: one choice for every metal (E67) */
  const [chartSource, setChartSource] = usePref(CHART_SOURCE_KEY, asChartSource)
  const [debug, toggleDebug] = useDebugFlag()

  const ws = useMarketStore((s) => s.ws)
  const health = useMarketStore((s) => s.health)
  const instruments = useMarketStore((s) => s.instruments)
  const selected = useMarketStore((s) => s.selectedIndex)
  const selectIndex = useMarketStore((s) => s.selectIndex)
  /** the trade whose chart drawer is open (E74), from a row's chart icon */
  const chartTradeId = useMarketStore((s) => s.chartTradeId)
  const showTradeChart = useMarketStore((s) => s.showTradeChart)
  const closeTradeChart = useCallback(() => {
    showTradeChart(null)
  }, [showTradeChart])
  const indexCandles = useMarketStore((s) => s.candles[s.selectedIndex]) ?? EMPTY
  const indexOverlays = useMarketStore((s) => s.overlays[s.selectedIndex]) ?? EMPTY
  const indexFutCandles = useMarketStore((s) => s.futCandles[s.selectedIndex]) ?? EMPTY
  const signalHistory = useMarketStore((s) => s.signalHistory)
  const parameters = useMarketStore((s) => s.parameters)
  const parametersEffectiveFrom = useMarketStore((s) => s.parametersEffectiveFrom)
  const applyParameters = useMarketStore((s) => s.applyParameters)
  /** the selected metal's candles; none on an NSE tab, so an MCX candle does not re-render it */
  const metalCandles = useMarketStore((s) => s.bullionCandles[s.selectedIndex])
  const metalOverlays = useMarketStore((s) => s.bullionOverlays[s.selectedIndex])
  const news = useMarketStore((s) => s.news)
  /** the metals' names only: the bullion snapshot itself changes with every MCX frame */
  const metalNames = useMarketStore(
    useShallow((s) => (s.bullion?.metals ?? []).map((m) => m.metal)),
  )
  /** changes whenever a trade opens or closes, so the bank and trades pages refetch */
  const tradesRevision = useMarketStore((s) => tradeRevision(s.trades))
  /** a deposit or withdrawal adds a ledger row, so the statement refetches */
  const cashMoves = useMarketStore((s) => s.bank?.ledger.length ?? 0)
  /** the headlines list is on screen: dots stay, and the newest is recorded as seen */
  const newsVisible = view === 'dashboard' && !panels.minimised.news
  const newsSeenTs = useNewsSeen(news, newsVisible)
  /** an MCX tab: one metal's future, signals and trades (E32, spec §9a) */
  const onBullion = metalNames.includes(selected)
  const metal = onBullion ? selected : (metalNames[0] ?? 'GOLD')
  /** what the Trades page filters by: every index, and the metals even before bullion loads */
  const tradeMarkets = useMemo(
    () => [...new Set([...instruments.map((i) => i.index), ...METAL_TABS, ...metalNames])],
    [instruments, metalNames],
  )
  /** what the panels show: the selected index, or on an MCX tab its metal (spec §9a) */
  const focus = selected
  const candles = onBullion ? (metalCandles ?? EMPTY) : indexCandles
  const overlays = onBullion ? (metalOverlays ?? EMPTY) : indexOverlays
  /** the metal's spot symbol, whose chart can stand in for the MCX one (E67) */
  const spotSym = spotSymbol(metal)
  /** whether it has a price: a boolean, so a quote frame does not re-render the page */
  const spotReady = useMarketStore((s) => s.quotes.some((q) => q.name === spotSym && q.ltp != null))
  const onSpot = onBullion && chartSource === 'spot' && spotReady
  /** net volume comes from a traded future: the index's, or the metal itself */
  const netVolume = onBullion ? candles : indexFutCandles
  const groups = useMemo(
    () =>
      tabGroups(
        instruments.map((i) => i.index),
        metalNames,
      ),
    [instruments, metalNames],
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

  const feedLive = ws === 'open' && health?.feed_live === true
  const banner = useMemo(() => currentBanner(health, ws, onBullion), [health, ws, onBullion])
  /** last-known data is dimmed so it is never mistaken for live */
  const staleCls = banner?.stale ? 'opacity-60' : ''
  const paperTrade = useCallback(
    async (s: SignalOut, lots: number | undefined) => {
      applyTrades([await openPaperTrade(s.id, lots)])
    },
    [applyTrades],
  )

  /** bullion trades on MCX prices and hours, not the index feed (spec §9a) */
  const bullionLive = ws === 'open' && health?.bullion?.status === 'live'
  const tradeLive = onBullion ? bullionLive : feedLive
  const notLive = onBullion
    ? 'Bullion prices not live: no price to trade at'
    : 'Feed not live: no price to trade at'

  /** on the Trades page each open trade is judged by its own market's prices */
  const closeBlock = useCallback(
    (t: PaperTradeOut) =>
      METAL_TABS.includes(t.index)
        ? bullionLive
          ? null
          : 'Bullion prices not live: no price to close at'
        : feedLive
          ? null
          : 'Feed not live: no price to close at',
    [bullionLive, feedLive],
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
    const socket = new MarketSocket()
    socket.start()
    return () => {
      socket.stop()
    }
  }, [])

  const markers = useMemo(
    () => signalHistory.filter((s) => s.index === focus && !s.shadow),
    [signalHistory, focus],
  )

  const intervals = (
    <>
      {onBullion ? (
        <ChartSource
          value={chartSource}
          spot={spotSym}
          spotReady={spotReady}
          onChange={setChartSource}
        />
      ) : null}
      <ChartIntervals value={chartInterval} onChange={setChartInterval} />
      {onBullion ? <ChartSessions value={showSessions} onChange={setShowSessions} /> : null}
      <ChartBias value={showBias} onChange={setShowBias} />
    </>
  )
  const sessions = onBullion && showSessions

  /** the left column's units; drawn in the order the trader has put them in */
  const units: Record<UnitId, ReactNode> = {
    tiles: onBullion ? (
      <BullionTilesPanel frame={frame('tiles')} metal={metal} />
    ) : (
      <IndexTilesPanel frame={frame('tiles')} index={selected} />
    ),
    signal: (
      <SignalPanel
        frame={frame('signal')}
        focus={focus}
        blocked={tradeLive ? undefined : notLive}
        onPaperTrade={paperTrade}
      />
    ),
    // the view and the evidence that produced it, in one full-width panel (E9)
    bias: <BiasPanel frame={frame('bias')} focus={focus} flowIndex={onBullion ? null : selected} />,
    chart: (
      <>
        <PanelFrame
          {...frame('chart')}
          title="Price chart"
          summary={onSpot ? `${spotSym} · cTrader` : chartSummary(candles)}
          keepMounted
          bodyClassName=""
        >
          {onSpot ? (
            // cTrader's spot price at any interval, with the contract's bias on hover and no
            // signal arrows or volume (E67)
            <LiveIntervalChart
              name={spotSym}
              interval={chartInterval}
              signals={EMPTY}
              theme={theme}
              height={layout.chartHeight}
              side={intervals}
              sessions={sessions}
              volume={false}
              biasOf={metal}
              biasBar={showBias}
            />
          ) : chartInterval === '1m' ? (
            <LiveMinuteChart
              name={onBullion ? metal : selected}
              candles={candles}
              overlays={overlays}
              signals={markers}
              netVolume={netVolume}
              dataKey={onBullion ? `bullion-${metal}` : selected}
              theme={theme}
              height={layout.chartHeight}
              side={intervals}
              sessions={sessions}
              biasBar={showBias}
            />
          ) : (
            <LiveIntervalChart
              name={onBullion ? metal : selected}
              interval={chartInterval}
              signals={markers}
              theme={theme}
              height={layout.chartHeight}
              side={intervals}
              sessions={sessions}
              biasOf={onBullion ? metal : selected}
              biasBar={showBias}
            />
          )}
        </PanelFrame>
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
    ),
    trades: <TradesPanel frame={frame('trades')} focus={focus} canClose={tradeLive} />,
    history: <HistoryPanel frame={frame('history')} focus={focus} />,
  }

  return (
    <div className="flex h-full flex-col">
      <LiveTopBar
        health={health}
        ws={ws}
        bullionTab={onBullion}
        theme={theme}
        onToggleTheme={toggleTheme}
        view={view}
        onView={showView}
        hiddenPanels={hiddenPanels}
        onLogout={logout}
        tickers={<LiveTabTickers focus={selected} onBullion={onBullion} />}
        toolsMenu={
          <ToolsMenu
            parameters={parameters}
            effectiveFrom={parametersEffectiveFrom}
            onSaved={applyParameters}
            latency={debug}
            onToggleLatency={toggleDebug}
            ctrader={health?.ctrader}
          />
        }
      />
      <LiveRatesStrip tabs={tabs} hidden={hiddenEx} onOpen={openRate} />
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
          <LiveTradeLog markets={tradeMarkets} revision={tradesRevision} closeBlock={closeBlock} />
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
                onBullion ? (
                  <BullionOptionsPanel frame={frame('chain')} market={selected} />
                ) : (
                  <ChainPanel frame={frame('chain')} index={selected} />
                )
              }
              chainName={onBullion ? 'MCX options' : 'option chain'}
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
  )
}
