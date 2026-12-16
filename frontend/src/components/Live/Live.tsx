import { useCallback, useEffect, useMemo, useState } from 'react'
import type { ComponentProps, ReactNode } from 'react'

import type {
  BullionOut,
  ChartInterval,
  NewsOut,
  PaperTradeOut,
  SignalBriefOut,
  SignalOut,
  TicketTarget,
} from '../../api/types'
import { isLong } from '../../lib/direction'
import { factorSwitches } from '../../lib/factors'
import { neutralBand } from '../../lib/signalBias'
import { newestBullionTs, newestIndexTickTs, openTradeCount } from '../../lib/marketViews'
import { newsSummary } from '../../lib/news'
import {
  biasSummary,
  bullionSummary,
  chainSummary,
  historySummary,
  signalSummary,
  tilesSummary,
  tradesSummary,
} from '../../lib/panelSummary'
import { useMarketNow } from '../../lib/marketClock'
import { chainTicket, defaultPaperLots } from '../../lib/ticket'
import { useNow } from '../../lib/useNow'
import { useNextChain } from '../../lib/useNextChain'
import type { SocketFactory } from '../../api/nextChainFeed'
import { fetchChart } from '../../api/client'
import { INTERVAL_MS, INTERVAL_TEXT } from '../../lib/chartIntervals'
import { withForming } from '../../lib/chartSeries'
import { chartKey, useMarketStore } from '../../state/store'
import type { Theme } from '../../theme/useTheme'
import { ChartSide } from '../ChartSide/ChartSide'
import { PriceChart } from '../PriceChart/PriceChart'
import { Bank } from '../Bank/Bank'
import { BiasMeter } from '../BiasMeter/BiasMeter'
import { spotRead, stripRates, visibleRates } from '../../lib/rates'
import type { Exchange } from '../../lib/tabs'
import { tabTickers } from '../../lib/tickers'
import { BullionCards } from '../BullionView/BullionView'
import { RatesStrip } from '../RatesStrip/RatesStrip'
import { EvidenceTable } from '../EvidenceTable/EvidenceTable'
import { ExpirySelect, type ExpiryChoice } from '../ExpirySelect/ExpirySelect'
import { FlowLine } from '../FlowLine/FlowLine'
import { Headlines } from '../Headlines/Headlines'
import { IndexTiles } from '../IndexTiles/IndexTiles'
import { OpenTrades, OpenTradesPeek } from '../OpenTrades/OpenTrades'
import { BullionOptions } from '../BullionOptions/BullionOptions'
import { OptionChain } from '../OptionChain/OptionChain'
import { PanelFrame } from '../PanelFrame/PanelFrame'
import { SignalCard } from '../SignalCard/SignalCard'
import { SignalHistory } from '../SignalHistory/SignalHistory'
import { TabTickers } from '../TabTickers/TabTickers'
import { TopBar } from '../TopBar/TopBar'
import { TradeLog } from '../TradeLog/TradeLog'
import { TradeTicket } from '../TradeTicket/TradeTicket'

/*
 * The page's live pieces, each reading the store itself.
 *
 * A frame replaces one slice of the store (a tick the prices, a chain frame one chain).
 * Read in `App`, every frame re-rendered the whole page; read here, it re-renders only the
 * piece that shows that slice. Each one renders exactly what `App` rendered in its place.
 */

/** what `App` gives a panel: its minimise control and, in the left column, move buttons */
export type FrameProps = Pick<
  ComponentProps<typeof PanelFrame>,
  'id' | 'minimised' | 'onToggle' | 'move'
>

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

/**
 * The top bar's clock, feed age and open-trade count move here, not in `App`. On a bullion
 * tab the feed age is the newest MCX tick's, else the newest index tick's.
 */
export function LiveTopBar(
  props: Omit<ComponentProps<typeof TopBar>, 'now' | 'lastTickTs' | 'openTradeCount'>,
) {
  const now = useMarketNow(500)
  const bullionTab = props.bullionTab ?? false
  const lastTickTs = useMarketStore((s) =>
    bullionTab ? newestBullionTs(s.bullion) : newestIndexTickTs(s.prices),
  )
  const count = useMarketStore((s) => openTradeCount(s.trades))
  return (
    <TopBar
      {...props}
      now={now}
      lastTickTs={lastTickTs}
      openTradeCount={count}
      tradesPeek={TRADES_PEEK}
    />
  )
}

/**
 * The open tab's tickers in the top bar (E70), reading their own prices so a tick
 * re-renders them alone. Every frame of the four slices is a new snapshot; the clock
 * ticks each second for the day high and low's hold and the spot price's age.
 */
export function LiveTabTickers({ focus, onBullion }: { focus: string; onBullion: boolean }) {
  const prices = useMarketStore((s) => s.prices)
  const stats = useMarketStore((s) => s.stats)
  const bullion = useMarketStore((s) => s.bullion)
  const quotes = useMarketStore((s) => s.quotes)
  const now = useMarketNow(1_000)
  const tickers = useMemo(
    () => tabTickers(focus, onBullion, prices, stats, bullion, quotes, now),
    [focus, onBullion, prices, stats, bullion, quotes, now],
  )
  return <TabTickers tickers={tickers} now={now} />
}

const NONE_HIDDEN: readonly Exchange[] = []

/** The rates strip (E26), reading its own prices so their frames re-render only it. */
export function LiveRatesStrip({
  tabs,
  hidden = NONE_HIDDEN,
  onOpen,
}: {
  tabs: readonly string[]
  /** exchanges whose tabs are hidden: their rates leave the strip too (enhancement 42) */
  hidden?: readonly Exchange[]
  onOpen: (tab: string) => void
}) {
  const nifty = useMarketStore((s) => s.prices.NIFTY)
  const niftyStats = useMarketStore((s) => s.stats.NIFTY)
  const quotes = useMarketStore((s) => s.quotes)
  const bullion = useMarketStore((s) => s.bullion)
  const now = useMarketNow(5_000) // a US price turns stale with time, not only with frames
  const rates = useMemo(
    () => visibleRates(stripRates(nifty, niftyStats, quotes, bullion, tabs, now), hidden),
    [nifty, niftyStats, quotes, bullion, tabs, now, hidden],
  )
  return <RatesStrip rates={rates} onOpen={onOpen} />
}

/** An index tab's Index panel: its tile, and price and change as the minimised summary. */
export function IndexTilesPanel({ frame, index }: { frame: FrameProps; index: string }) {
  const instruments = useMarketStore((s) => s.instruments)
  const prices = useMarketStore((s) => s.prices)
  const stats = useMarketStore((s) => s.stats)
  const shown = useMemo(() => instruments.filter((i) => i.index === index), [instruments, index])
  return (
    <PanelFrame {...frame} title="Index" summary={tilesSummary(prices[index], stats[index])}>
      <IndexTiles instruments={shown} prices={prices} stats={stats} />
    </PanelFrame>
  )
}

/** The ticket for a trade opened by hand (E23), and the trade it opens put in the store. */
function useTicket() {
  const [ticket, setTicket] = useState<TicketTarget | null>(null)
  const applyTrades = useMarketStore((s) => s.applyTrades)
  const close = useCallback(() => {
    setTicket(null)
  }, [])
  const opened = useCallback(
    (t: PaperTradeOut) => {
      applyTrades([t])
    },
    [applyTrades],
  )
  return { ticket, setTicket, close, opened }
}

/** The live price of the contract a bullion ticket is for: each contract is its own market. */
function ticketLtp(bullion: BullionOut | null, t: TicketTarget): number | null {
  return bullion?.metals.find((x) => x.metal === t.index)?.ltp ?? null
}

/** An MCX tab's tiles (E32): its contract's future (GOLD, GOLDM, SILVER or SILVERM, E29). */
export function BullionTilesPanel({ frame, metal }: { frame: FrameProps; metal: string }) {
  const bullion = useMarketStore((s) => s.bullion)
  const quotes = useMarketStore((s) => s.quotes)
  const now = useMarketNow(5_000)
  const spot = spotRead(quotes, metal, now)
  const { ticket, setTicket, close, opened } = useTicket()
  const ltp = ticket ? ticketLtp(bullion, ticket) : null
  return (
    <PanelFrame {...frame} title={metal} summary={bullionSummary(bullion, metal)}>
      <BullionCards bullion={bullion} metal={metal} onTrade={setTicket} spot={spot} />
      {ticket ? <TradeTicket target={ticket} ltp={ltp} onClose={close} onOpened={opened} /> : null}
    </PanelFrame>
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
  flowIndex,
}: {
  frame: FrameProps
  focus: string
  /** the index whose order flow is shown under the evidence; null on BULLION */
  flowIndex: string | null
}) {
  const bias = useMarketStore((s) => s.bias[focus])
  const params = useMarketStore((s) => s.parameters?.params)
  const switches = useMemo(() => factorSwitches(params, focus), [params, focus])
  return (
    <PanelFrame {...frame} title="Market view" summary={biasSummary(bias)}>
      <div className="flex flex-col gap-3">
        <BiasMeter bias={bias} band={neutralBand(params, focus)} />
        <div className="border-t border-border pt-3">
          <EvidenceTable bias={bias} switches={switches} />
          {flowIndex === null ? null : <LiveFlowLine index={flowIndex} />}
        </div>
      </div>
    </PanelFrame>
  )
}

/** about one reading a second: only this line re-renders for it */
function LiveFlowLine({ index }: { index: string }) {
  const flow = useMarketStore((s) => s.flow[index])
  return <FlowLine flow={flow} />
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

/** An MCX tab's options (E53): GOLDM and SILVERM show their metal's chain. */
export function BullionOptionsPanel({ frame, market }: { frame: FrameProps; market: string }) {
  const metal = market.startsWith('SILVER') ? 'SILVER' : 'GOLD'
  const chain = useMarketStore((s) => s.bullionChains[metal])
  const summary = chain?.pcr != null ? `${metal} PCR ${chain.pcr.toFixed(2)}` : metal
  return (
    <PanelFrame {...frame} title="MCX options" summary={summary} fill>
      <BullionOptions chain={chain} metal={metal} />
    </PanelFrame>
  )
}

/**
 * An index's option chain; an LTP click opens a ticket for a trade by hand (E23). The
 * expiry dropdown (E68) shows the next expiry instead, from a socket of its own open only
 * while it is shown, with no trade buttons. It opens on the current expiry every time.
 */
export function ChainPanel({
  frame,
  index,
  socketFactory,
}: {
  frame: FrameProps
  index: string
  /** the next expiry's socket, for tests */
  socketFactory?: SocketFactory
}) {
  const chain = useMarketStore((s) => s.chains[index])
  const replay = useMarketStore((s) => s.health?.feed.provider === 'replay')
  /** which expiry is shown, and for which index: another index starts on the current one */
  const [choice, setChoice] = useState<{ index: string; value: ExpiryChoice }>({
    index,
    value: 'current',
  })
  const onNext = choice.index === index && choice.value === 'next'
  const next = useNextChain(index, onNext, socketFactory)
  const { ticket, setTicket, close, opened } = useTicket()
  const onTrade = useCallback(
    (strike: number, side: 'ce' | 'pe') => {
      setTicket(chainTicket(index, strike, side))
    },
    [index, setTicket],
  )
  // the ticket's own chain: it stays open when the tab changes, and its strike may leave
  // the window as the chain re-centres
  const ticketChain = useMarketStore((s) => (ticket ? s.chains[ticket.index] : undefined))
  const row = ticket ? ticketChain?.rows.find((r) => r.strike === ticket.strike) : undefined
  const ltp = row ? (ticket?.direction === 'BUY_CE' ? row.ce.ltp : row.pe.ltp) : null
  const expiry = chain ? (
    <ExpirySelect
      current={chain.expiry}
      next={chain.next_expiry ?? null}
      value={onNext ? 'next' : 'current'}
      nextBlocked={replay ? 'Live feed only' : null}
      onChange={(value) => {
        setChoice({ index, value })
      }}
    />
  ) : null
  return (
    <PanelFrame
      {...frame}
      title="Option chain"
      summary={
        onNext ? `next expiry · ${chainSummary(next.chain ?? undefined)}` : chainSummary(chain)
      }
      fill
    >
      {!onNext ? (
        <OptionChain chain={chain} onTrade={onTrade} expiry={expiry} />
      ) : next.chain ? (
        <OptionChain chain={next.chain} expiry={expiry} />
      ) : (
        <div className="flex flex-col gap-2 text-xs">
          <span className="text-sm font-semibold">
            {index} {expiry}
          </span>
          <p className={next.unavailable ? 'text-warn' : 'text-fg-muted'} role="status">
            {next.unavailable ?? 'Loading the next expiry…'}
          </p>
        </div>
      )}
      {ticket ? (
        <TradeTicket
          target={ticket}
          ltp={ltp}
          ltpGone={row === undefined}
          onClose={close}
          onOpened={opened}
        />
      ) : null}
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
