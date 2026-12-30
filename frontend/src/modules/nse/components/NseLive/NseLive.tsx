import { lazy, startTransition, Suspense, useCallback, useMemo, useState } from 'react'

import type { SocketFactory } from '../../nextChainFeed'
import { useMarketNow } from '../../../../core/lib/marketClock'
import type {
  ChainPanelProps,
  ChartPanelProps,
  FocusProps,
  RatesPartProps,
} from '../../../../core/lib/modules'
import { nseRates } from '../../rates'
import { chainSummary, tilesSummary } from '../../summary'
import { indexTickers } from '../../tickers'
import { chartSummary } from '../../../../core/lib/panelSummary'
import { visibleRates } from '../../../../core/lib/rates'
import { chainTicket } from '../../ticket'
import { useNextChain } from '../../useNextChain'
import { usePastChain, usePastExpiries } from '../../usePastChain'
import { useTicket } from '../../../../core/lib/useTicket'
import { useNseStore } from '../../store'
import { useMarketStore } from '../../../../core/state/store'
import { ExpirySelect } from '../ExpirySelect/ExpirySelect'
import { pastDate, type ExpiryChoice } from '../ExpirySelect/expiryChoice'
import { FlowLine } from '../FlowLine/FlowLine'
import { IndexTiles } from '../IndexTiles/IndexTiles'
import { OptionChain } from '../OptionChain/OptionChain'
import { ChartIcon } from '../../../../core/components/Icons/Icons'
import { PanelFrame } from '../../../../core/components/PanelFrame/PanelFrame'
import { RateItems } from '../../../../core/components/RatesStrip/RatesStrip'
import { TabTickers } from '../../../../core/components/TabTickers/TabTickers'
import { LiveIntervalChart, LiveMinuteChart } from '../../../../core/components/Live/Live'

// the week's chart is loaded when a week is first opened
const OptionWeek = lazy(() =>
  import('../OptionWeek/OptionWeek').then((m) => ({ default: m.OptionWeek })),
)

/*
 * The NSE module's live pieces (`modules/nse/module.ts`): what an index tab shows, each
 * reading NSE's store itself so a frame re-renders only the piece that shows it.
 */

const EMPTY: never[] = []

/** An index tab's Index panel: its tile, and price and change as the minimised summary. */
export function IndexTilesPanel({ frame, focus }: FocusProps) {
  const instruments = useNseStore((s) => s.instruments)
  const prices = useNseStore((s) => s.prices)
  const stats = useNseStore((s) => s.stats)
  const shown = useMemo(() => instruments.filter((i) => i.index === focus), [instruments, focus])
  return (
    <PanelFrame {...frame} title="Index" summary={tilesSummary(prices[focus], stats[focus])}>
      <IndexTiles instruments={shown} prices={prices} stats={stats} />
    </PanelFrame>
  )
}

/**
 * An index's price chart: its spot candles, with the near-month future's volume under them
 * (net volume), at 1 minute or another interval.
 */
export function NseChartPanel(props: ChartPanelProps) {
  const { frame, focus, theme, height, interval, biasBar, markers, intervals, biasToggle } = props
  const candles = useNseStore((s) => s.candles[focus]) ?? EMPTY
  const futCandles = useNseStore((s) => s.futCandles[focus]) ?? EMPTY
  const overlays = useMarketStore((s) => s.overlays[focus]) ?? EMPTY
  const side = (
    <>
      {intervals}
      {biasToggle}
    </>
  )
  return (
    <PanelFrame
      {...frame}
      title="Price chart"
      summary={chartSummary(candles)}
      keepMounted
      bodyClassName=""
    >
      {interval === '1m' ? (
        <LiveMinuteChart
          name={focus}
          candles={candles}
          overlays={overlays}
          signals={markers}
          netVolume={futCandles}
          dataKey={focus}
          theme={theme}
          height={height}
          side={side}
          sessions={false}
          biasBar={biasBar}
        />
      ) : (
        <LiveIntervalChart
          name={focus}
          interval={interval}
          signals={markers}
          theme={theme}
          height={height}
          side={side}
          biasOf={focus}
          biasBar={biasBar}
        />
      )}
    </PanelFrame>
  )
}

/** about one reading a second: only this line re-renders for it */
export function LiveFlowLine({ focus }: { focus: string }) {
  const flow = useNseStore((s) => s.flow[focus])
  return <FlowLine flow={flow} />
}

/**
 * An index's option chain; an LTP click opens a ticket for a trade by hand, in an
 * app with trades. The
 * expiry dropdown shows the next expiry instead, from a socket of its own open only
 * while it is shown, or how a past one closed, both with no trade buttons. It opens on the
 * current expiry every time. The chart button beside it opens the shown expiry's week.
 */
export function ChainPanel({
  frame,
  focus: index,
  theme,
  socketFactory,
}: ChainPanelProps & {
  /** the next expiry's socket, for tests */
  socketFactory?: SocketFactory
}) {
  const chain = useNseStore((s) => s.chains[index])
  const replay = useMarketStore((s) => s.health?.feed.provider === 'replay')
  /** which expiry is shown, and for which index: another index starts on the current one */
  const [choice, setChoice] = useState<{ index: string; value: ExpiryChoice }>({
    index,
    value: 'current',
  })
  const shown = choice.index === index ? choice.value : 'current'
  const onNext = shown === 'next'
  const pastExpiry = pastDate(shown)
  const next = useNextChain(index, onNext, socketFactory)
  const pastExpiries = usePastExpiries(index, chain?.expiry)
  const past = usePastChain(index, pastExpiry)
  /** a past week's chart opens only when it is stored: the broker lists its strikes no more */
  const noChart =
    pastExpiry !== null && !pastExpiries.some((e) => e.expiry === pastExpiry && e.chart)
  /** the expiry whose week's chart is open, ISO */
  const [week, setWeek] = useState<{ index: string; expiry: string } | null>(null)
  const closeWeek = useCallback(() => {
    setWeek(null)
  }, [])
  const { trading, ticket, openTicket, close } = useTicket()
  const onTrade = useMemo(
    () =>
      openTicket
        ? (strike: number, side: 'ce' | 'pe') => {
            openTicket(chainTicket(index, strike, side))
          }
        : undefined,
    [index, openTicket],
  )
  // the ticket's own chain: it stays open when the tab changes, and its strike may leave
  // the window as the chain re-centres
  const ticketChain = useNseStore((s) => (ticket ? s.chains[ticket.index] : undefined))
  const row = ticket ? ticketChain?.rows.find((r) => r.strike === ticket.strike) : undefined
  const ltp = row ? (ticket?.direction === 'BUY_CE' ? row.ce.ltp : row.pe.ltp) : null
  const expiry = chain ? (
    <>
      <ExpirySelect
        current={chain.expiry}
        next={chain.next_expiry ?? null}
        past={pastExpiries.map((e) => e.expiry)}
        value={shown}
        nextBlocked={replay ? 'Live feed only' : null}
        onChange={(value) => {
          setChoice({ index, value })
        }}
      />{' '}
      <button
        type="button"
        className="inline-flex rounded border border-border p-1 align-middle text-fg-muted enabled:hover:border-accent enabled:hover:text-accent disabled:opacity-40"
        aria-label="Chart of the middle strikes"
        title={
          noChart
            ? "This expiry's week was not charted while it was on"
            : 'Chart of the ten middle strikes over the expiry week'
        }
        disabled={noChart}
        onClick={() => {
          const expiry = pastExpiry ?? (onNext ? (chain.next_expiry ?? chain.expiry) : chain.expiry)
          // as a transition: the week shows at once when its file is here, with no fallback
          startTransition(() => {
            setWeek({ index, expiry })
          })
        }}
      >
        <ChartIcon />
      </button>
    </>
  ) : null
  /** the chain in place of the current one, and what to say while there is none */
  const other =
    pastExpiry !== null
      ? { ...past, name: 'past expiry', loading: 'Loading how this expiry closed…' }
      : onNext
        ? {
            ...{ chain: next.chain, problem: next.unavailable, retry: null },
            ...{ name: 'next expiry', loading: 'Loading the next expiry…' },
          }
        : null
  return (
    <PanelFrame
      {...frame}
      title="Option chain"
      summary={
        other ? `${other.name} · ${chainSummary(other.chain ?? undefined)}` : chainSummary(chain)
      }
      fill
    >
      {!other ? (
        <OptionChain chain={chain} {...(onTrade ? { onTrade } : {})} expiry={expiry} />
      ) : other.chain ? (
        <OptionChain chain={other.chain} expiry={expiry} />
      ) : (
        <div className="flex flex-col items-start gap-2 text-xs">
          <span className="text-sm font-semibold">
            {index} {expiry}
          </span>
          <p className={other.problem ? 'text-warn' : 'text-fg-muted'} role="status">
            {other.problem ?? other.loading}
          </p>
          {other.retry ? (
            <button
              type="button"
              className="rounded border border-border px-2 py-1 hover:border-accent hover:text-accent"
              onClick={other.retry}
            >
              Try again
            </button>
          ) : null}
        </div>
      )}
      <Suspense fallback={null}>
        {week?.index === index ? (
          <OptionWeek index={index} expiry={week.expiry} theme={theme} onClose={closeWeek} />
        ) : null}
      </Suspense>
      {ticket && trading ? (
        <trading.Ticket target={ticket} ltp={ltp} ltpGone={row === undefined} onClose={close} />
      ) : null}
    </PanelFrame>
  )
}

/**
 * An index tab's tickers in the top bar: its spot and future, reading their own
 * prices so a tick re-renders them alone; the clock ticks each second for the day high and
 * low's hold.
 */
export function NseTickers({ focus }: { focus: string }) {
  const prices = useNseStore((s) => s.prices)
  const stats = useNseStore((s) => s.stats)
  const now = useMarketNow(1_000)
  const tickers = useMemo(() => indexTickers(focus, prices, stats), [focus, prices, stats])
  return <TabTickers tickers={tickers} now={now} />
}

/** NIFTY and SENSEX on the rates strip, reading their own prices. */
export function NseRates({ tabs, hidden, onOpen }: RatesPartProps) {
  const nifty = useNseStore((s) => s.prices.NIFTY)
  const niftyStats = useNseStore((s) => s.stats.NIFTY)
  const quotes = useMarketStore((s) => s.quotes)
  const rates = useMemo(
    () => visibleRates(nseRates(nifty, niftyStats, quotes, tabs), hidden),
    [nifty, niftyStats, quotes, tabs, hidden],
  )
  return <RateItems rates={rates} onOpen={onOpen} />
}
