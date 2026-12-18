import { useEffect, useMemo, useState } from 'react'
import type { ComponentProps, ReactNode } from 'react'

import { fetchChart } from '../../api/client'
import type { ChartInterval, NewsOut, SignalBriefOut, SignalOut } from '../../api/types'
import { INTERVAL_MS, INTERVAL_TEXT } from '../../lib/chartIntervals'
import { withForming } from '../../lib/chartSeries'
import { isLong } from '../../lib/direction'
import { factorSwitches } from '../../lib/factors'
import { useMarketNow } from '../../lib/marketClock'
import { openTradeCount } from '../../lib/marketViews'
import type { FrameProps, MarketContribution } from '../../lib/modules'
import { newsSummary } from '../../lib/news'
import { biasSummary, historySummary, signalSummary, tradesSummary } from '../../lib/panelSummary'
import { constant, useReader } from '../../lib/reader'
import { neutralBand } from '../../lib/signalBias'
import { defaultPaperLots } from '../../lib/ticket'
import { useNow } from '../../lib/useNow'
import { chartKey, useMarketStore } from '../../state/store'
import type { Theme } from '../../theme/useTheme'
import { Bank } from '../Bank/Bank'
import { BiasMeter } from '../BiasMeter/BiasMeter'
import { ChartSide } from '../ChartSide/ChartSide'
import { EvidenceTable } from '../EvidenceTable/EvidenceTable'
import { Headlines } from '../Headlines/Headlines'
import { OpenTrades, OpenTradesPeek } from '../OpenTrades/OpenTrades'
import { PanelFrame } from '../PanelFrame/PanelFrame'
import { PriceChart } from '../PriceChart/PriceChart'
import { RatesStrip } from '../RatesStrip/RatesStrip'
import { SignalCard } from '../SignalCard/SignalCard'
import { SignalHistory } from '../SignalHistory/SignalHistory'
import { TopBar } from '../TopBar/TopBar'
import { TradeLog } from '../TradeLog/TradeLog'

/*
 * The page's live pieces, each reading the store itself.
 *
 * A frame replaces one slice of the store (a tick the prices, a chain frame one chain).
 * Read in `App`, every frame re-rendered the whole page; read here, it re-renders only the
 * piece that shows that slice. Each one renders exactly what `App` rendered in its place.
 */

/** what `App` gives a panel (`lib/modules.ts`) */
export type { FrameProps }

/** the open trades, a new list only when the trades slice changes, so memos on it hold */
function useOpenTrades() {
  const trades = useMarketStore((s) => s.trades)
  return useMemo(() => trades.filter((t) => t.status === 'open'), [trades])
}

/** The Trades tab's hover card: mounted only while it is open, so trades cost nothing else. */
function LiveTradesPeek() {
  const trades = useMarketStore((s) => s.trades)
  return <OpenTradesPeek trades={trades} />
}

const TRADES_PEEK = <LiveTradesPeek />

const NO_TICK = constant<number | null>(null)

/**
 * The top bar's clock, feed age and open-trade count move here, not in `App`. The feed age
 * and the market pill are the focus's market's (an MCX tab's are MCX's).
 */
export function LiveTopBar({
  market,
  ...props
}: Omit<ComponentProps<typeof TopBar>, 'now' | 'lastTickTs' | 'openTradeCount' | 'pill'> & {
  /** the market whose tab is open; none before a hello */
  market: MarketContribution | undefined
}) {
  const now = useMarketNow(500)
  const lastTickTs = useReader(market?.lastTickTs ?? NO_TICK)
  const count = useMarketStore((s) => openTradeCount(s.trades))
  return (
    <TopBar
      {...props}
      now={now}
      lastTickTs={lastTickTs}
      openTradeCount={count}
      tradesPeek={TRADES_PEEK}
      pill={market?.pill(props.health)}
    />
  )
}

const NONE_HIDDEN: readonly string[] = []

/**
 * The rates strip (E26): each market's entries in the app's order, each part reading its
 * own prices so their frames re-render only it.
 */
export function LiveRatesStrip({
  markets,
  tabs,
  hidden = NONE_HIDDEN,
  onOpen,
}: {
  markets: readonly { name: string; market: MarketContribution }[]
  tabs: readonly string[]
  /** exchanges whose tabs are hidden: their rates leave the strip too (enhancement 42) */
  hidden?: readonly string[]
  onOpen: (tab: string) => void
}) {
  const now = useMarketNow(5_000) // a spot price turns stale with time, not only with frames
  return (
    <RatesStrip>
      {markets.map(({ name, market }) =>
        market.RatesPart ? (
          <market.RatesPart key={name} tabs={tabs} hidden={hidden} onOpen={onOpen} now={now} />
        ) : null,
      )}
    </RatesStrip>
  )
}

/**
 * The focus's signal card, its border green or red with a live signal, dashed without.
 * `blocked` (the focus's prices not live) disables Paper trade; the clock is for the countdown.
 */
export function SignalPanel({
  frame,
  focus,
  blocked,
  onPaperTrade,
}: {
  frame: FrameProps
  focus: string
  blocked: string | undefined
  onPaperTrade: (s: SignalOut, lots: number | undefined) => Promise<unknown>
}) {
  const now = useMarketNow(500)
  const signal = useMarketStore((s) => s.signals[focus])
  const defaultLots = useMarketStore((s) => defaultPaperLots(s.parameters))
  const gate = useMarketStore((s) => s.gates[focus])
  const open = useOpenTrades()
  const openOnIndex = useMemo(() => open.filter((t) => t.index === focus), [open, focus])
  return (
    <PanelFrame
      {...frame}
      title="Signal"
      summary={signalSummary(signal, now)}
      border={
        signal
          ? isLong(signal.direction)
            ? 'border-bull/60'
            : 'border-bear/60'
          : 'border-dashed border-border'
      }
    >
      <SignalCard
        signal={signal}
        gate={gate}
        now={now}
        openTrades={openOnIndex}
        blocked={blocked}
        defaultLots={defaultLots}
        onPaperTrade={onPaperTrade}
      />
    </PanelFrame>
  )
}

/** The view and the evidence that produced it, in one full-width panel (E9). */
export function BiasPanel({
  frame,
  focus,
  market,
}: {
  frame: FrameProps
  focus: string
  /** the focus's market: where its neutral band and factor switches sit, and what it shows
   * under the evidence (NSE's order flow) */
  market: MarketContribution | undefined
}) {
  const bias = useMarketStore((s) => s.bias[focus])
  const params = useMarketStore((s) => s.parameters?.params)
  const scope = market?.factorScopes.find((x) => x.scope === focus)
  const switches = useMemo(() => factorSwitches(params, scope), [params, scope])
  const Extra = market?.BiasExtra
  return (
    <PanelFrame {...frame} title="Market view" summary={biasSummary(bias)}>
      <div className="flex flex-col gap-3">
        <BiasMeter bias={bias} band={neutralBand(params, market?.biasBand)} />
        <div className="border-t border-border pt-3">
          <EvidenceTable bias={bias} switches={switches} />
          {Extra ? <Extra focus={focus} /> : null}
        </div>
      </div>
    </PanelFrame>
  )
}

/**
 * The paper bank (every open trade) over the focus's own open trades; `canClose` is false
 * while the focus's prices are not live (NSE feed, or MCX on a bullion tab; spec §14).
 */
export function TradesPanel({
  frame,
  focus,
  canClose,
}: {
  frame: FrameProps
  focus: string
  canClose: boolean
}) {
  const now = useMarketNow(500)
  const bank = useMarketStore((s) => s.bank)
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

/** The day's signals for the focus, from the store's signal history. */
export function HistoryPanel({ frame, focus }: { frame: FrameProps; focus: string }) {
  const signals = useMarketStore((s) => s.signalHistory)
  return (
    <PanelFrame {...frame} title="Signals today" summary={historySummary(signals, focus)}>
      <SignalHistory signals={signals} index={focus} />
    </PanelFrame>
  )
}

/**
 * The Headlines panel, which can be closed. Its clock is the wall clock (`useNow`):
 * headline ages are real time, even in a replay.
 */
export function NewsPanel({
  frame,
  news,
  seenTs,
}: {
  frame: FrameProps
  news: NewsOut | null
  seenTs: number | null
}) {
  const now = useNow(500)
  return (
    <PanelFrame
      {...frame}
      title="Headlines"
      summary={newsSummary(news, seenTs, now)}
      fill
      bodyClassName=""
    >
      <Headlines news={news} seenTs={seenTs} now={now} />
    </PanelFrame>
  )
}

/** The paper bank with the open trades' live P&L, for the Bank page. */
export function LiveBank() {
  const bank = useMarketStore((s) => s.bank)
  const open = useOpenTrades()
  return <Bank bank={bank} openTrades={open} />
}

/** The Trades page, with the socket's trades and the clock for open trades' time held. */
export function LiveTradeLog(props: Omit<ComponentProps<typeof TradeLog>, 'latest' | 'now'>) {
  const now = useMarketNow(500)
  const trades = useMarketStore((s) => s.trades)
  return <TradeLog {...props} latest={trades} now={now} />
}

/** a chart's bars still open (E59), from the `chart_forming` frames */
function useForming(name: string, interval: ChartInterval) {
  return useMarketStore((s) => s.forming[chartKey(name, interval)])
}

/**
 * The 1-minute chart with the minute in progress as its last bar (E59): it moves with each
 * `chart_forming` frame (every 5 s) and the minute's close replaces it. Read here, so those
 * frames re-render the chart alone. The bias per minute (E63) is read here too, for the hover.
 */
export function LiveMinuteChart({
  name,
  candles,
  netVolume,
  ...rest
}: ComponentProps<typeof PriceChart> & { name: string }) {
  const forming = useForming(name, '1m')
  // the bias at each minute close: by the cursor (E63) and in the bias bar (E75)
  const bias = useMarketStore((s) => s.biasPoints[name])
  const shown = useMemo(() => withForming(candles, forming?.price), [candles, forming])
  const vol = useMemo(
    () => (netVolume ? withForming(netVolume, forming?.vol) : undefined),
    [netVolume, forming],
  )
  // no `netVolume` at all, not `undefined`, means no volume pane (exactOptionalPropertyTypes)
  return (
    <PriceChart
      candles={shown}
      {...(vol ? { netVolume: vol } : {})}
      {...(bias ? { bias } : {})}
      {...rest}
    />
  )
}

interface IntervalChartProps {
  /** the index or metal in focus, or a metal's spot symbol (E67) */
  name: string
  /** 1 m only for a spot chart: an index's or metal's is `LiveMinuteChart` */
  interval: ChartInterval
  signals: SignalBriefOut[]
  theme: Theme
  height: number
  /** the chart's controls, in its side column (E52) */
  side?: ReactNode
  /** shade the London and US sessions (E57) */
  sessions?: boolean
  /** draw the net-volume pane; false for a spot chart, which has no volume (E67) */
  volume?: boolean
  /** whose bias the chart shows: on hover at 1 m (E63) and in the bias bar (E75); a spot
   * chart's metal (E67) */
  biasOf?: string
  /** run the bias bar along the top (E75) */
  biasBar?: boolean
  load?: typeof fetchChart
}

/**
 * The chart at 10 s, 30 s or 5 m (E27), or a spot chart at any interval (E67): loaded once
 * when it comes on screen (and again after a reconnect clears it), then kept by the
 * socket's `chart_bar` frames.
 */
export function LiveIntervalChart({
  name,
  interval,
  signals,
  theme,
  height,
  side,
  sessions = false,
  volume = true,
  biasOf,
  biasBar = false,
  load = fetchChart,
}: IntervalChartProps) {
  const key = chartKey(name, interval)
  const series = useMarketStore((s) => s.chartBars[key])
  // the bias per minute: the hover at 1 m (E63) and the bias bar at any interval (E75)
  const bias = useMarketStore((s) => (biasOf !== undefined ? s.biasPoints[biasOf] : undefined))
  // before the early return below: hooks run on every render, loaded or not
  const forming = useForming(name, interval)
  const candles = useMemo(
    () => (series ? withForming(series.candles, forming?.price) : []),
    [series, forming],
  )
  const vol = useMemo(
    () => (series ? withForming(series.vol, forming?.vol) : []),
    [series, forming],
  )
  const loadChart = useMarketStore((s) => s.loadChart)
  const beginChart = useMarketStore((s) => s.beginChart)
  const endChart = useMarketStore((s) => s.endChart)
  /** a hello (a reconnect) clears the charts, and is a reason to try a failed one again */
  const helloSeq = useMarketStore((s) => s.helloSeq)
  const loaded = series !== undefined
  /** why this chart could not be loaded; kept per chart and per hello, so a retry starts clean */
  const [failed, setFailed] = useState<{ key: string; seq: number; text: string } | null>(null)
  const error = failed?.key === key && failed.seq === helloSeq ? failed.text : null

  useEffect(() => {
    if (loaded) return
    const ctl = new AbortController()
    const chart = chartKey(name, interval)
    // bars that close while this is fetched are held, then merged in (store `chartLoading`)
    const token = beginChart(chart)
    load(name, interval, ctl.signal)
      .then((c) => {
        loadChart(c, token)
      })
      .catch((e: unknown) => {
        if (ctl.signal.aborted) return
        setFailed({ key: chart, seq: helloSeq, text: e instanceof Error ? e.message : 'failed' })
      })
    return () => {
      ctl.abort()
      endChart(chart, token) // nothing once it has loaded; else its held bars go
    }
  }, [name, interval, loaded, load, loadChart, beginChart, endChart, helloSeq])

  if (!series) {
    return (
      <div className="flex w-full" style={{ height }}>
        <ChartSide side={side} />
        <div
          className="flex flex-1 items-center justify-center text-fg-muted"
          data-testid="interval-chart-loading"
          role={error ? 'alert' : undefined}
        >
          {error ? `Could not load the ${INTERVAL_TEXT[interval]} chart: ${error}` : 'Loading…'}
        </div>
      </div>
    )
  }
  return (
    <PriceChart
      candles={candles}
      overlays={series.overlays}
      signals={signals}
      {...(volume ? { netVolume: vol } : {})}
      {...(bias ? { bias } : {})}
      dataKey={key}
      theme={theme}
      height={height}
      barMs={INTERVAL_MS[interval]}
      barText={INTERVAL_TEXT[interval]}
      side={side}
      sessions={sessions}
      biasBar={biasBar}
    />
  )
}
