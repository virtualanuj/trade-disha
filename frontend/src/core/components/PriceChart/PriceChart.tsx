import {
  CandlestickSeries,
  ColorType,
  CrosshairMode,
  HistogramSeries,
  LineSeries,
  LineStyle,
  createChart,
  createSeriesMarkers,
  type CandlestickData,
  type HistogramData,
  type IChartApi,
  type IPriceLine,
  type ISeriesApi,
  type ISeriesMarkersPluginApi,
  type LineData,
  type MouseEventParams,
  type SeriesMarker,
  type Time,
} from 'lightweight-charts'
import { type ReactNode, useEffect, useMemo, useRef, useState } from 'react'

import type { BiasPoint, CandleOut, OverlayOut, SignalBriefOut } from '../../api/types'
import { type BiasRun, biasRuns, biasStamps } from '../../lib/biasBar'
import { extendsSeries } from '../../lib/chartSeries'
import { fromTime, toTime } from '../../lib/chartTime'
import { instrumentLabel, isLong } from '../../lib/direction'
import { biasHoverText, fmtCount, labelColour } from '../../lib/format'
import { netVolumeAt, netVolumeBars, type NetVolumeBar } from '../../lib/netVolume'
import { BiasBar, type Bar } from '../BiasBar/BiasBar'
import { ChartSide } from '../ChartSide/ChartSide'
import { SESSION_COLOUR_VAR, sessionTimesText } from '../../lib/sessions'
import { SessionBands, sessionColours } from './sessionBands'
import type { Theme } from '../../theme/useTheme'

interface Drawn {
  candles: number
  overlays: number
  candleT: number | null
  overlayT: number | null
  key: string
}
const NOTHING_DRAWN: Drawn = { candles: 0, overlays: 0, candleT: null, overlayT: null, key: '' }

/** the net volume drawn now: how many bars, the last one's time and whose data */
interface VolumeDrawn {
  bars: number
  lastT: number | null
  key: string
}
const NO_VOLUME_DRAWN: VolumeDrawn = { bars: 0, lastT: null, key: '' }

const DAY_MS = 86_400_000

/** a chart without the bias bar: one list, so that new bars are no reason to place the bar */
const NO_RUNS: BiasRun[] = []

/** a theme colour from the page's CSS variables, read when the chart is built */
function cssVar(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim()
}

/** a candle at its open time, on the chart's IST-shifted axis */
function toCandle(c: CandleOut): CandlestickData {
  return { time: toTime(c.t), open: c.o, high: c.h, low: c.l, close: c.c }
}

/** one overlay as a line; a minute with no value is left out, not drawn as zero */
function line(points: OverlayOut[], pick: (o: OverlayOut) => number | null): LineData[] {
  const out: LineData[] = []
  for (const o of points) {
    const v = pick(o)
    if (v != null) out.push({ time: toTime(o.t), value: v })
  }
  return out
}

/** what the legend calls each line; null: the chart has no such line, so it is not named */
export interface LineNames {
  fast: string | null
  slow: string | null
  vwap: string | null
  supertrend: string | null
}

const LINE_NAMES: LineNames = {
  fast: 'EMA fast',
  slow: 'EMA slow',
  vwap: 'VWAP',
  supertrend: 'Supertrend',
}

/** a price marked across the chart by a dashed line, named on the price scale */
export interface ChartLevel {
  price: number
  title: string
}

const NO_LEVELS: readonly ChartLevel[] = []

interface Props {
  candles: CandleOut[]
  overlays: OverlayOut[]
  signals?: SignalBriefOut[]
  /** identifies the series; changing it resets the chart data */
  dataKey: string
  theme: Theme
  /** pixels; the chart follows its container when this changes */
  height?: number
  /** candles whose buy/sell split is drawn as net volume in a pane below;
   * the near-month future's. Omitted: no volume pane. */
  netVolume?: CandleOut[]
  /** the bar size, epoch ms: markers sit on the bar holding their minute; below a
   * minute the axis shows seconds */
  barMs?: number
  /** the empty text's bar, in words: "1-minute" */
  barText?: string
  /** name the lines in the side column; false for a chart with none */
  legend?: boolean
  /** the lines' names in the legend, where they are not the index chart's */
  lineNames?: LineNames
  /** prices marked across the chart (a share's day before); one list while they do not change */
  levels?: readonly ChartLevel[]
  /** controls shown at the top of the side column, above the legend */
  side?: ReactNode
  /** shade the London and US sessions behind the bars; the bullion chart's */
  sessions?: boolean
  /** the bias at each minute close: by the cursor over that minute's bar on the 1-minute
   * chart, and the bias bar at any interval. Omitted: neither. */
  bias?: BiasPoint[]
  /** run the bias bar along the top: each bar's minute coloured by its bias */
  biasBar?: boolean
}

/** the crosshair: the bar's time (epoch ms), the cursor in the chart (px), and whether the
 * hover card goes left of it (near the right edge) */
interface Hover {
  t: number
  x: number
  y: number
  flip: boolean
}

/** how far the hover card sits from the cursor, and the room it needs on the right */
const HOVER_GAP = 12
const HOVER_ROOM = 220

const STATUS_SHAPE: Record<SignalBriefOut['status'], string> = {
  active: '',
  traded: ' (traded)',
  lapsed: ' (lapsed)',
  reversed: ' (reversed)',
}

/** a signal's arrow on the bar holding its minute: up below a long, down above a short */
function toMarker(s: SignalBriefOut, barMs: number): SeriesMarker<Time> {
  const call = isLong(s.direction)
  return {
    time: toTime(Math.floor(s.minute_ts / barMs) * barMs),
    position: call ? 'belowBar' : 'aboveBar',
    shape: call ? 'arrowUp' : 'arrowDown',
    color: call ? cssVar('--bull') : cssVar('--bear'),
    text: `${instrumentLabel(s)}${STATUS_SHAPE[s.status]}`,
  }
}

interface Series {
  candles: ISeriesApi<'Candlestick'>
  emaFast: ISeriesApi<'Line'>
  emaSlow: ISeriesApi<'Line'>
  vwap: ISeriesApi<'Line'>
  supertrend: ISeriesApi<'Line'>
  markers: ISeriesMarkersPluginApi<Time>
  sessions: SessionBands
  netVolume: ISeriesApi<'Histogram'> | null
}

/** Volume with its sign, compact: +12.3K, −4,500. */
function fmtNet(v: number): string {
  return v > 0 ? `+${fmtCount(v)}` : v < 0 ? `−${fmtCount(-v)}` : '0'
}

/**
 * Candles with EMA, VWAP and Supertrend overlays, signal arrows, optional session bands and
 * an optional net-volume pane, drawn with lightweight-charts. The side column is the legend.
 */
export function PriceChart({
  candles,
  overlays,
  signals = [],
  dataKey,
  theme,
  height = 256,
  netVolume,
  barMs = 60_000,
  barText = '1-minute',
  legend = true,
  lineNames = LINE_NAMES,
  levels = NO_LEVELS,
  side,
  sessions = false,
  bias,
  biasBar = false,
}: Props) {
  const host = useRef<HTMLDivElement>(null)
  const chart = useRef<IChartApi | null>(null)
  const series = useRef<Series | null>(null)
  /** what the series hold now: their lengths, their last bars' times and whose data */
  const lastCount = useRef<Drawn>(NOTHING_DRAWN)
  /** the level lines drawn on the candles now */
  const levelLines = useRef<IPriceLine[]>([])
  const volumeDrawn = useRef<VolumeDrawn>(NO_VOLUME_DRAWN)
  /** the net volume's two colours, read when the chart is built */
  const volumeColours = useRef({ up: '', down: '' })
  const withVolume = netVolume !== undefined
  const bars = useMemo(() => netVolumeBars(netVolume ?? []), [netVolume])
  /** the crosshair over a bar; null = off the chart (the legend shows the latest) */
  const [hover, setHover] = useState<Hover | null>(null)
  const shown = netVolumeAt(bars, hover?.t ?? null)
  const biasByMinute = useMemo(() => new Map(bias?.map((p) => [p.t, p])), [bias])
  // the bias is per minute: by the cursor on the 1-minute chart only
  const hoverBias = hover && barMs === 60_000 ? biasByMinute.get(hover.t) : undefined

  // the bias bar: runs of bars showing one minute's bias, placed over the canvas on the
  // next frame after new bars, a scroll, a zoom or a resize
  const showBar = biasBar && bias !== undefined
  const runs = useMemo(
    () =>
      showBar
        ? biasRuns(
            candles.map((c) => c.t),
            barMs,
            bias,
          )
        : NO_RUNS,
    [showBar, candles, barMs, bias],
  )
  const runsNow = useRef(runs)
  const [barStretches, setBarStretches] = useState<{ bars: Bar[]; right: number }>({
    bars: [],
    right: 0,
  })
  const frame = useRef(0)
  const placeBar = useRef(() => {
    cancelAnimationFrame(frame.current)
    frame.current = requestAnimationFrame(() => {
      const c = chart.current
      if (!c) return
      const ts = c.timeScale()
      const half = ts.options().barSpacing / 2
      const stamped = biasStamps(runsNow.current.map((r) => r.point.bias))
      setBarStretches({
        right: c.priceScale('right').width(),
        bars: runsNow.current.flatMap((r, i) => {
          const a = ts.timeToCoordinate(toTime(r.first))
          const b = ts.timeToCoordinate(toTime(r.last))
          return a === null || b === null
            ? []
            : [
                {
                  key: String(r.first),
                  x0: a - half,
                  x1: b + half,
                  point: r.point,
                  stamp: stamped[i] ?? false,
                },
              ]
        }),
      })
    })
  })

  // create / destroy; the colours are read once here, so a theme change builds it anew
  useEffect(() => {
    if (!host.current) return
    const el = host.current
    const c = createChart(el, {
      autoSize: true,
      layout: {
        background: { type: ColorType.Solid, color: 'transparent' },
        textColor: cssVar('--fg-muted'),
      },
      grid: { vertLines: { color: cssVar('--border') }, horzLines: { color: cssVar('--border') } },
      rightPriceScale: { borderColor: cssVar('--border') },
      timeScale: {
        borderColor: cssVar('--border'),
        timeVisible: barMs < DAY_MS, // days have no time of day
        secondsVisible: barMs < 60_000,
      },
      crosshair: { mode: CrosshairMode.Normal },
    })
    const bull = cssVar('--bull')
    const bear = cssVar('--bear')
    const s: Series = {
      candles: c.addSeries(CandlestickSeries, {
        upColor: bull,
        downColor: bear,
        borderUpColor: bull,
        borderDownColor: bear,
        wickUpColor: bull,
        wickDownColor: bear,
      }),
      emaFast: c.addSeries(LineSeries, {
        color: '#f5b942',
        lineWidth: 1,
        priceLineVisible: false,
        lastValueVisible: false,
      }),
      emaSlow: c.addSeries(LineSeries, {
        color: '#5b9cff',
        lineWidth: 1,
        priceLineVisible: false,
        lastValueVisible: false,
      }),
      vwap: c.addSeries(LineSeries, {
        color: '#a78bfa',
        lineWidth: 1,
        lineStyle: LineStyle.Dashed,
        priceLineVisible: false,
        lastValueVisible: false,
      }),
      supertrend: c.addSeries(LineSeries, {
        color: cssVar('--neutral'),
        lineWidth: 2,
        priceLineVisible: false,
        lastValueVisible: false,
      }),
      markers: undefined as unknown as ISeriesMarkersPluginApi<Time>,
      sessions: new SessionBands(sessionColours(cssVar)),
      netVolume: withVolume
        ? c.addSeries(
            HistogramSeries,
            { priceFormat: { type: 'volume' }, priceLineVisible: false, lastValueVisible: false },
            1,
          )
        : null,
    }
    if (withVolume) {
      // price above, net volume below (an eighth), in a fixed proportion as it is resized
      c.panes()[0]?.setStretchFactor(7)
      c.panes()[1]?.setStretchFactor(1)
    }
    s.markers = createSeriesMarkers(s.candles, [])
    s.candles.attachPrimitive(s.sessions)
    const onMove = (p: MouseEventParams) => {
      if (p.time === undefined || p.point === undefined) {
        setHover(null)
        return
      }
      const { x, y } = p.point
      const width = el.clientWidth
      setHover({ t: fromTime(p.time), x, y, flip: width > 0 && x > width - HOVER_ROOM })
    }
    c.subscribeCrosshairMove(onMove)
    const replace = placeBar.current
    c.timeScale().subscribeVisibleLogicalRangeChange(replace)
    c.timeScale().subscribeSizeChange(replace)
    chart.current = c
    series.current = s
    lastCount.current = NOTHING_DRAWN
    volumeDrawn.current = NO_VOLUME_DRAWN
    levelLines.current = [] // the last chart's went with it
    volumeColours.current = { up: bull, down: bear }
    return () => {
      cancelAnimationFrame(frame.current)
      c.timeScale().unsubscribeVisibleLogicalRangeChange(replace)
      c.timeScale().unsubscribeSizeChange(replace)
      c.unsubscribeCrosshairMove(onMove)
      c.remove()
      chart.current = null
      series.current = null
    }
  }, [theme, withVolume, barMs])

  // data: the full set on (re)mount or when the series was replaced (shorter, or not the
  // drawn one with its last bar replaced or one added); otherwise only the last bar.
  // `theme`, `withVolume` and `barMs` here and below are what the chart is built anew for:
  // a rebuilt chart starts empty and must be filled again
  useEffect(() => {
    const s = series.current
    if (!s) return
    const prev = lastCount.current
    const reset = prev.key !== dataKey
    if (reset || candles.length < prev.candles || !extendsSeries(candles, prev.candleT)) {
      s.candles.setData(candles.map(toCandle))
    } else {
      // one added: the bar before it was drawn while forming, so it gets its close
      const before = candles[candles.length - 2]
      if (before?.t === prev.candleT) s.candles.update(toCandle(before), true)
      const last = candles[candles.length - 1]
      if (last) s.candles.update(toCandle(last))
    }
    if (overlays.length === 0 && prev.overlays === 0) {
      // no lines drawn and none to draw (a share's chart): nothing to give the four series
    } else if (
      reset ||
      overlays.length < prev.overlays ||
      !extendsSeries(overlays, prev.overlayT)
    ) {
      s.emaFast.setData(line(overlays, (o) => o.ema_fast))
      s.emaSlow.setData(line(overlays, (o) => o.ema_slow))
      s.vwap.setData(line(overlays, (o) => o.vwap))
      s.supertrend.setData(line(overlays, (o) => o.supertrend))
    } else {
      const o = overlays[overlays.length - 1]
      if (o) {
        const t = toTime(o.t)
        if (o.ema_fast != null) s.emaFast.update({ time: t, value: o.ema_fast })
        if (o.ema_slow != null) s.emaSlow.update({ time: t, value: o.ema_slow })
        if (o.vwap != null) s.vwap.update({ time: t, value: o.vwap })
        if (o.supertrend != null) s.supertrend.update({ time: t, value: o.supertrend })
      }
    }
    if ((reset || prev.candles === 0) && candles.length) chart.current?.timeScale().fitContent()
    lastCount.current = {
      candles: candles.length,
      overlays: overlays.length,
      candleT: candles[candles.length - 1]?.t ?? null,
      overlayT: overlays[overlays.length - 1]?.t ?? null,
      key: dataKey,
    }
  }, [candles, overlays, dataKey, theme, withVolume, barMs])

  // the levels: those drawn go, and the ones given are drawn
  useEffect(() => {
    const s = series.current
    if (!s) return
    for (const drawn of levelLines.current) s.candles.removePriceLine(drawn)
    const colour = cssVar('--fg-muted')
    levelLines.current = levels.map((l) =>
      s.candles.createPriceLine({
        price: l.price,
        color: colour,
        lineWidth: 1,
        lineStyle: LineStyle.Dashed,
        axisLabelVisible: true,
        title: l.title,
      }),
    )
  }, [levels, theme, withVolume, barMs])

  useEffect(() => {
    const s = series.current
    if (!s) return
    const sorted = [...signals].sort((a, b) => a.minute_ts - b.minute_ts)
    s.markers.setMarkers(sorted.map((x) => toMarker(x, barMs)))
  }, [signals, theme, withVolume, barMs])

  // after the data effect above, so the bars it places are drawn
  useEffect(() => {
    runsNow.current = runs
    placeBar.current()
  }, [runs, theme, withVolume, barMs])

  // the session bands follow the bars drawn; off, they draw nothing
  const barTimes = useMemo(() => (sessions ? candles.map((c) => c.t) : []), [candles, sessions])
  useEffect(() => {
    series.current?.sessions.update(barTimes, barMs, sessions)
  }, [barTimes, barMs, sessions, theme, withVolume])
  const lastT = candles[candles.length - 1]?.t

  // net volume, as the candles above: the whole set when the series was replaced, otherwise
  // only the last bar (an open share's moves many times a second) and the one it followed
  useEffect(() => {
    const s = series.current?.netVolume
    if (!s) return
    const { up, down } = volumeColours.current
    const point = (b: NetVolumeBar): HistogramData => ({
      time: toTime(b.time),
      value: b.value,
      color: b.value >= 0 ? up : down,
    })
    const prev = volumeDrawn.current
    const n = bars.length
    const last = bars[n - 1]
    const before = bars[n - 2]
    const replaced = n === prev.bars && last?.time === prev.lastT
    const added = n === prev.bars + 1 && before?.time === prev.lastT
    if (prev.key !== dataKey || prev.lastT === null || !(replaced || added)) {
      s.setData(bars.map(point))
    } else {
      if (added) s.update(point(before), true)
      if (last) s.update(point(last))
    }
    volumeDrawn.current = { bars: n, lastT: last?.time ?? null, key: dataKey }
  }, [bars, dataKey, theme, withVolume, barMs])

  return (
    <div className="flex w-full shrink-0" style={{ height }}>
      <ChartSide side={side}>
        {legend ? (
          <>
            {lineNames.fast ? <span style={{ color: '#f5b942' }}>{lineNames.fast}</span> : null}
            {lineNames.slow ? <span style={{ color: '#5b9cff' }}>{lineNames.slow}</span> : null}
            {lineNames.vwap ? <span style={{ color: '#a78bfa' }}>{lineNames.vwap}</span> : null}
            {lineNames.supertrend ? <span>{lineNames.supertrend}</span> : null}
          </>
        ) : null}
        {sessions && lastT !== undefined ? (
          <span data-testid="session-legend" className="mt-1 flex flex-col" title="IST">
            {sessionTimesText(lastT).map((x) => (
              <span key={x.id} style={{ color: `var(${SESSION_COLOUR_VAR[x.id]})` }}>
                {x.text}
              </span>
            ))}
          </span>
        ) : null}
        {withVolume ? (
          <span data-testid="net-volume-legend" className="mt-1 flex flex-col">
            {shown ? (
              <>
                <span>
                  Net vol{' '}
                  <span className={shown.value >= 0 ? 'text-bull' : 'text-bear'}>
                    {fmtNet(shown.value)}
                  </span>
                </span>
                <span>buy {fmtCount(shown.buy)}</span>
                <span>sell {fmtCount(shown.sell)}</span>
              </>
            ) : (
              'Net volume appears from live or replayed ticks'
            )}
          </span>
        ) : null}
      </ChartSide>
      <div className="relative h-full min-w-0 flex-1">
        <div ref={host} className="h-full w-full" data-testid="price-chart" />
        {showBar ? <BiasBar bars={barStretches.bars} clipRight={barStretches.right} /> : null}
        {hover && hoverBias ? (
          <div
            data-testid="bias-tooltip"
            className={`pointer-events-none absolute z-10 whitespace-nowrap rounded border border-border bg-bg-elev px-2 py-1 text-[13px] font-medium shadow-md ${labelColour(hoverBias.label)}`}
            style={{
              left: hover.x + HOVER_GAP,
              top: hover.y + HOVER_GAP,
              ...(hover.flip
                ? { transform: `translateX(calc(-100% - ${String(2 * HOVER_GAP)}px))` }
                : {}),
            }}
          >
            {biasHoverText(hoverBias)}
          </div>
        ) : null}
        {candles.length === 0 ? (
          <div className="absolute inset-0 flex items-center justify-center text-fg-muted">
            {barText === '1-minute'
              ? 'Waiting for the first closed minute…'
              : `Waiting for the first closed ${barText} bar…`}
          </div>
        ) : null}
      </div>
    </div>
  )
}
