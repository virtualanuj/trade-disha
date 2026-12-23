import { useMemo } from 'react'

import type { BullionOut } from '../../types'
import type { TicketTarget } from '../../../../core/api/types'
import { mcxShut } from '../../liveness'
import { bullionRates, spotRead, spotSymbol } from '../../rates'
import { bullionSummary } from '../../summary'
import { metalTickers } from '../../tickers'
import { asChartSource } from '../../chartSource'
import { useMarketNow } from '../../../../core/lib/marketClock'
import type { ChartPanelProps, FocusProps, RatesPartProps } from '../../../../core/lib/modules'
import { chartSummary } from '../../../../core/lib/panelSummary'
import { visibleRates } from '../../../../core/lib/rates'
import { asShowSessions } from '../../../../core/lib/sessions'
import { usePref } from '../../../../core/lib/usePref'
import { useTicket } from '../../../../core/lib/useTicket'
import { useBullionStore } from '../../store'
import { useMarketStore } from '../../../../core/state/store'
import { BullionOptions } from '../BullionOptions/BullionOptions'
import { BullionCards } from '../BullionView/BullionView'
import { ChartSessions } from '../ChartSessions/ChartSessions'
import { ChartSource } from '../ChartSource/ChartSource'
import { PanelFrame } from '../../../../core/components/PanelFrame/PanelFrame'
import { RateItems } from '../../../../core/components/RatesStrip/RatesStrip'
import { TabTickers } from '../../../../core/components/TabTickers/TabTickers'
import { LiveIntervalChart, LiveMinuteChart } from '../../../../core/components/Live/Live'

/*
 * The bullion module's live pieces (E77.9, `lib/modules/bullion.ts`): what an MCX tab
 * shows, each reading bullion's store itself so a frame re-renders only the piece that
 * shows it.
 */

const EMPTY: never[] = []
const CHART_SESSIONS_KEY = 'tradedisha.chartSessions'
const CHART_SOURCE_KEY = 'tradedisha.chartSource'

/** The live price of the contract a bullion ticket is for: each contract is its own market. */
function ticketLtp(bullion: BullionOut | null, t: TicketTarget): number | null {
  return bullion?.metals.find((x) => x.metal === t.index)?.ltp ?? null
}

/** An MCX tab's tiles (E32): its contract's future (GOLD, GOLDM, SILVER or SILVERM, E29). */
export function BullionTilesPanel({ frame, focus: metal }: FocusProps) {
  const bullion = useBullionStore((s) => s.bullion)
  const quotes = useMarketStore((s) => s.quotes)
  const now = useMarketNow(5_000)
  const spot = spotRead(quotes, metal, now)
  const { trading, ticket, openTicket, close } = useTicket()
  const ltp = ticket ? ticketLtp(bullion, ticket) : null
  return (
    <PanelFrame {...frame} title={metal} summary={bullionSummary(bullion, metal)}>
      <BullionCards
        bullion={bullion}
        metal={metal}
        {...(openTicket ? { onTrade: openTicket } : {})}
        spot={spot}
      />
      {ticket && trading ? <trading.Ticket target={ticket} ltp={ltp} onClose={close} /> : null}
    </PanelFrame>
  )
}

/**
 * An MCX contract's price chart, with its own volume as net volume, the London and US
 * session bands (E57), and cTrader's spot price as its source when chosen (E67). The
 * source and the bands are one choice for every metal, remembered in this browser.
 */
export function BullionChartPanel(props: ChartPanelProps) {
  const { frame, focus: metal, theme, height, interval, biasBar, markers } = props
  const [showSessions, setShowSessions] = usePref(CHART_SESSIONS_KEY, asShowSessions)
  const [chartSource, setChartSource] = usePref(CHART_SOURCE_KEY, asChartSource)
  const candles = useBullionStore((s) => s.bullionCandles[metal]) ?? EMPTY
  const overlays = useBullionStore((s) => s.bullionOverlays[metal]) ?? EMPTY
  /** the metal's spot symbol, whose chart can stand in for the MCX one (E67) */
  const spotSym = spotSymbol(metal)
  /** whether it has a price: a boolean, so a quote frame does not re-render the chart */
  const spotReady = useMarketStore((s) => s.quotes.some((q) => q.name === spotSym && q.ltp != null))
  const onSpot = chartSource === 'spot' && spotReady
  const side = (
    <>
      <ChartSource
        value={chartSource}
        spot={spotSym}
        spotReady={spotReady}
        onChange={setChartSource}
      />
      {props.intervals}
      <ChartSessions value={showSessions} onChange={setShowSessions} />
      {props.biasToggle}
    </>
  )
  return (
    <PanelFrame
      {...frame}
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
          interval={interval}
          signals={EMPTY}
          theme={theme}
          height={height}
          side={side}
          sessions={showSessions}
          volume={false}
          biasOf={metal}
          biasBar={biasBar}
        />
      ) : interval === '1m' ? (
        <LiveMinuteChart
          name={metal}
          candles={candles}
          overlays={overlays}
          signals={markers}
          netVolume={candles}
          dataKey={`bullion-${metal}`}
          theme={theme}
          height={height}
          side={side}
          sessions={showSessions}
          biasBar={biasBar}
        />
      ) : (
        <LiveIntervalChart
          name={metal}
          interval={interval}
          signals={markers}
          theme={theme}
          height={height}
          side={side}
          sessions={showSessions}
          biasOf={metal}
          biasBar={biasBar}
        />
      )}
    </PanelFrame>
  )
}

/** An MCX tab's options (E53): GOLDM and SILVERM show their metal's chain. */
export function BullionOptionsPanel({ frame, focus }: FocusProps) {
  const metal = focus.startsWith('SILVER') ? 'SILVER' : 'GOLD'
  const chain = useBullionStore((s) => s.bullionChains[metal])
  const summary = chain?.pcr != null ? `${metal} PCR ${chain.pcr.toFixed(2)}` : metal
  return (
    <PanelFrame {...frame} title="MCX options" summary={summary} fill>
      <BullionOptions chain={chain} metal={metal} />
    </PanelFrame>
  )
}

/**
 * An MCX tab's tickers in the top bar (E70): the contract, then its metal's spot price;
 * the clock ticks each second for the day high and low's hold and the prices' ages.
 */
export function BullionTickers({ focus }: { focus: string }) {
  const bullion = useBullionStore((s) => s.bullion)
  const quotes = useMarketStore((s) => s.quotes)
  const shut = useMarketStore((s) => mcxShut(s.health))
  const now = useMarketNow(1_000)
  const tickers = useMemo(
    () => metalTickers(focus, bullion, quotes, now, shut),
    [focus, bullion, quotes, now, shut],
  )
  return <TabTickers tickers={tickers} now={now} />
}

/** GOLD, SILVER and the spot prices on the rates strip (E26, E65), reading their own. */
export function BullionRates({ tabs, hidden, onOpen, now }: RatesPartProps) {
  const bullion = useBullionStore((s) => s.bullion)
  const quotes = useMarketStore((s) => s.quotes)
  const shut = useMarketStore((s) => mcxShut(s.health))
  const rates = useMemo(
    () => visibleRates(bullionRates(bullion, quotes, tabs, now, shut), hidden),
    [bullion, quotes, tabs, now, shut, hidden],
  )
  return <RateItems rates={rates} onOpen={onOpen} />
}
