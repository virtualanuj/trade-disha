import {
  CandlestickSeries,
  ColorType,
  CrosshairMode,
  HistogramSeries,
  LineSeries,
  createChart,
  createSeriesMarkers,
  type IChartApi,
  type ISeriesApi,
  type ISeriesMarkersPluginApi,
  type LineData,
  type MouseEventParams,
  type SeriesMarker,
  type SeriesType,
  type Time,
  type WhitespaceData,
} from 'lightweight-charts'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'

import { Drawer } from '../../../../core/components/Drawer/Drawer'
import { fromTime, toTime } from '../../../../core/lib/chartTime'
import { usePref } from '../../../../core/lib/usePref'
import { fmtDate, fmtIstTime, fmtPrice, fmtSigned } from '../../../../core/lib/format'
import type { Theme } from '../../../../core/theme/useTheme'
import { fetchOptionChart, refreshOptionChart } from '../../api'
import {
  SHOW_INDEX_KEY,
  asShowIndex,
  dayOf,
  daysOf,
  gapMinutes,
  levelsOf,
  onDay,
  readingAt,
  strikeColours,
  type ChartDay,
} from '../../optionWeek'
import type { LineOut, OptionChartOut, OptionLineOut, OptionSide } from '../../types'
import { DayBands } from './dayBands'

interface Props {
  index: string
  /** the expiry to open on, ISO */
  expiry: string
  theme: Theme
  onClose: () => void
  read?: typeof fetchOptionChart
  refresh?: typeof refreshOptionChart
}

const textOf = (e: unknown) => (e instanceof Error ? e.message : String(e))

/** "22/12/2026 10:42" */
const when = (ms: number) => `${fmtDate(ms)} ${fmtIstTime(ms).slice(0, 5)}`

/**
 * The ten middle strikes of an expiry over its week (E89), calls or puts, in a drawer: a line
 * each, or one strike's candles, over the week or one day of it (E90). The server stores what it
 * fetches, so opening the chart reads that; it fetches only the first time an expiry is opened
 * and on Refresh. The index can be drawn with them, on a scale of its own (E91). Display only.
 */
export function OptionWeek({
  index,
  expiry: opensOn,
  theme,
  onClose,
  read = fetchOptionChart,
  refresh = refreshOptionChart,
}: Props) {
  const [expiry, setExpiry] = useState(opensOn)
  const [side, setSide] = useState<OptionSide>('CE')
  const [chart, setChart] = useState<OptionChartOut | null>(null)
  const [fetching, setFetching] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [strike, setStrike] = useState<number | null>(null)
  /** the day shown by itself (`dayOf`); null: the whole week */
  const [day, setDay] = useState<number | null>(null)
  /** the choice being shown: an answer for an earlier one is dropped */
  const current = useRef<AbortSignal | null>(null)

  /** fetch from the broker, through the server, and show the answer */
  const fetchNow = useCallback(
    async (signal: AbortSignal) => {
      setFetching(true)
      try {
        const fresh = await refresh(index, expiry, side)
        if (!signal.aborted) setChart(fresh)
      } catch (e) {
        if (!signal.aborted) setError(textOf(e))
      } finally {
        if (!signal.aborted) setFetching(false)
      }
    },
    [index, expiry, side, refresh],
  )

  useEffect(() => {
    const ctl = new AbortController()
    current.current = ctl.signal
    read(index, expiry, side, ctl.signal).then(
      (stored) => {
        if (ctl.signal.aborted) return
        setChart(stored)
        // nothing stored yet, or stored before the index was charted with it
        const lacking = !stored.fetched || stored.index_line === null
        if (lacking && stored.refresh_block === null) void fetchNow(ctl.signal)
      },
      (e: unknown) => {
        if (!ctl.signal.aborted) setError(textOf(e))
      },
    )
    return () => {
      ctl.abort()
    }
  }, [index, expiry, side, read, fetchNow])

  /** a new expiry or side starts clean */
  const choose = (change: () => void) => {
    setFetching(false)
    setError(null)
    change()
  }
  const onRefresh = () => {
    if (!current.current) return
    setError(null)
    void fetchNow(current.current)
  }

  const shown = chart?.expiry === expiry && chart.side === side ? chart : null
  const block = shown?.refresh_block ?? null
  return (
    <Drawer
      name="Strikes"
      subtitle={`${index} · the ten middle strikes over the expiry week`}
      onClose={onClose}
      width="wide"
    >
      <div className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto p-4 text-xs">
        <div className="flex flex-wrap items-center gap-3">
          <label className="flex items-center gap-1 text-fg-muted">
            Expiry
            <select
              className="rounded border border-border bg-bg-elev px-1 py-0.5 text-fg"
              value={expiry}
              onChange={(e) => {
                const next = e.target.value
                choose(() => {
                  setExpiry(next)
                  setStrike(null)
                  setDay(null)
                })
              }}
            >
              {(chart?.expiries ?? [expiry]).map((e) => (
                <option key={e} value={e}>
                  {fmtDate(e)}
                </option>
              ))}
            </select>
          </label>
          <div className="flex overflow-hidden rounded border border-border" role="group">
            {(['CE', 'PE'] as const).map((s) => (
              <button
                key={s}
                type="button"
                aria-pressed={side === s}
                className={`px-2 py-0.5 ${side === s ? 'bg-bg-row text-fg' : 'text-fg-muted hover:text-fg'}`}
                onClick={() => {
                  choose(() => {
                    setSide(s)
                  })
                }}
              >
                {s === 'CE' ? 'Calls' : 'Puts'}
              </button>
            ))}
          </div>
          <span className="ml-auto text-fg-muted" data-testid="option-week-data-to">
            {shown?.data_to != null ? `Data to ${when(shown.data_to)}` : ''}
          </span>
          <button
            type="button"
            className="rounded border border-border px-2 py-0.5 text-fg hover:border-accent hover:text-accent disabled:opacity-40 disabled:hover:border-border disabled:hover:text-fg"
            disabled={fetching || shown === null || block !== null}
            title={
              block ?? 'Fetch the candles since the last time, for the ten strikes nearest now'
            }
            onClick={onRefresh}
          >
            {fetching ? 'Fetching…' : 'Refresh'}
          </button>
        </div>
        {error !== null ? (
          <p className="text-bear" role="alert">
            {error}
          </p>
        ) : null}
        <Body
          chart={shown}
          fetching={fetching}
          failed={error !== null}
          strike={strike}
          onStrike={setStrike}
          day={day}
          onDay={setDay}
          theme={theme}
        />
      </div>
    </Drawer>
  )
}

/** the chart with its strikes, or why there is none */
function Body({
  chart,
  fetching,
  failed,
  strike,
  onStrike,
  day,
  onDay: onDayChange,
  theme,
}: {
  chart: OptionChartOut | null
  fetching: boolean
  failed: boolean
  strike: number | null
  onStrike: (strike: number | null) => void
  day: number | null
  onDay: (day: number | null) => void
  theme: Theme
}) {
  const [hoverMs, setHoverMs] = useState<number | null>(null)
  const [lit, setLit] = useState<number | null>(null)
  const [showIndex, setShowIndex] = usePref(SHOW_INDEX_KEY, asShowIndex)
  const all = chart?.lines
  const allIndex = chart?.index_line ?? null
  const days = useMemo(
    () => daysOf([...(all ?? []), ...(allIndex ? [allIndex] : [])]),
    [all, allIndex],
  )
  /** the day chosen, while the chart still has it */
  const only = days.find((d) => d.day === day) ?? null
  const oneDay = only?.day ?? null
  const lines = useMemo(
    () => (oneDay === null ? all : all?.map((x) => onDay(x, oneDay))),
    [all, oneDay],
  )
  const indexLine = useMemo(
    () => (oneDay === null || !allIndex ? allIndex : onDay(allIndex, oneDay)),
    [allIndex, oneDay],
  )
  const shownDays = useMemo(
    () => (oneDay === null ? days : days.filter((d) => d.day === oneDay)),
    [days, oneDay],
  )
  const colours = useMemo(
    () =>
      strikeColours(
        (all ?? []).map((x) => x.strike),
        theme,
      ),
    [all, theme],
  )
  if (!chart || !lines || !chart.fetched) {
    const text = fetching
      ? 'Fetching the week’s candles for the first time. This can take ten seconds or so…'
      : chart
        ? (chart.refresh_block ?? 'Nothing is stored for this expiry yet: press Refresh.')
        : 'Loading…'
    return failed && !chart ? null : (
      <p className="text-fg-muted" role="status">
        {text}
      </p>
    )
  }
  const behind = [
    ...lines.filter((x) => x.behind).map((x) => String(x.strike)),
    ...(indexLine?.behind ? [chart.index] : []),
  ]
  /** re-centred away, or none chosen: all of them */
  const alone = lines.find((x) => x.strike === strike) ?? null
  const empty = lines.every((x) => x.t.length === 0)
  return (
    <>
      <div className="flex flex-wrap items-center gap-1" role="group" aria-label="Days">
        <DayButton
          label="Week"
          title="The whole week"
          on={only === null}
          onClick={() => {
            onDayChange(null)
          }}
        />
        {days.map((d) => (
          <DayButton
            key={d.day}
            label={d.label}
            title={`${d.label} alone, filling the chart`}
            on={only?.day === d.day}
            onClick={() => {
              onDayChange(d.day)
            }}
          />
        ))}
        <IndexSwitch
          name={chart.index}
          line={indexLine}
          hoverMs={hoverMs}
          oneDay={only !== null}
          on={showIndex}
          onChange={setShowIndex}
        />
      </div>
      <div className="grid grid-cols-5 gap-1 xl:grid-cols-10" data-testid="option-week-strikes">
        {lines.map((x, i) => {
          const { price, change } = readingAt(x, hoverMs)
          const on = alone?.strike === x.strike
          const levels = only ? levelsOf(x)[0] : undefined
          return (
            <button
              key={x.strike}
              type="button"
              aria-pressed={on}
              title={on ? 'Back to all the strikes' : `The candles of ${String(x.strike)} alone`}
              className={`rounded border px-1.5 py-1 text-left ${on ? 'border-accent bg-bg-row' : 'border-border hover:border-accent'}`}
              onClick={() => {
                onStrike(on ? null : x.strike)
              }}
              onMouseEnter={() => {
                setLit(x.strike)
              }}
              onMouseLeave={() => {
                setLit(null)
              }}
            >
              <span className="flex items-center gap-1 font-semibold">
                <span
                  className="h-2 w-2 shrink-0 rounded-full"
                  style={{ background: colours[i] }}
                  aria-hidden="true"
                />
                {x.strike}
              </span>
              <span className="block font-mono">{fmtPrice(price)}</span>
              <span className={`block font-mono ${toneOf(change)}`}>{fmtSigned(change)}%</span>
              {levels ? (
                <span className="mt-0.5 block border-t border-border/60 pt-0.5 font-mono text-[11px] text-fg-muted">
                  <span className="block">O {fmtPrice(levels.open.price)}</span>
                  <span className="block">H {fmtPrice(levels.high.price)}</span>
                  <span className="block">L {fmtPrice(levels.low.price)}</span>
                  <span className="block">
                    {levels.over ? `C ${fmtPrice(levels.close.price)}` : 'C —'}
                  </span>
                </span>
              ) : null}
            </button>
          )
        })}
      </div>
      <p className="text-fg-muted" data-testid="option-week-readout">
        {hoverMs === null
          ? `${only ? `${only.label}: the last prices, and the change since its open` : 'Newest prices, and the change since the start of the week'}. Hover the chart for another time; click a strike for its candles${only || days.length < 2 ? '' : ', or a day on the chart to open it'}.`
          : `At ${when(hoverMs)}`}
      </p>
      {empty ? (
        <p className="text-fg-muted" role="status">
          No candles yet.
        </p>
      ) : (
        <Canvas
          lines={lines}
          colours={colours}
          alone={alone}
          lit={lit}
          indexName={chart.index}
          indexLine={showIndex ? indexLine : null}
          days={shownDays}
          fitKey={`${chart.expiry} ${chart.side} ${String(oneDay)}`}
          theme={theme}
          onHover={setHoverMs}
          onDay={onDayChange}
        />
      )}
      <p className="text-fg-muted" data-testid="option-week-key">
        On each day: ● open, ▼ high, ▲ low, ■ close.
        {alone ? '' : ' Point at a strike above to pick out its line and read its days.'}
        {showIndex && indexLine ? ` ${chart.index} is the line on top, on the left scale.` : ''}
      </p>
      {behind.length > 0 ? (
        <p className="text-warn" role="status">
          Not brought up to date the last time: {behind.join(', ')}. Press Refresh to try again.
        </p>
      ) : null}
    </>
  )
}

/** shows or hides the index's line, with its price now or at the hovered minute */
function IndexSwitch({
  name,
  line,
  hoverMs,
  oneDay,
  on,
  onChange,
}: {
  name: string
  line: LineOut | null
  hoverMs: number | null
  /** one day is charted: its open, high, low and close are read too */
  oneDay: boolean
  on: boolean
  onChange: (on: boolean) => void
}) {
  const reading = line && on ? readingAt(line, hoverMs) : null
  const levels = line && on && oneDay ? levelsOf(line)[0] : undefined
  return (
    <div className="ml-auto flex flex-wrap items-center gap-x-2" data-testid="option-week-index">
      <label
        className={`flex items-center gap-1 ${line ? 'cursor-pointer text-fg-muted hover:text-fg' : 'text-fg-muted/60'}`}
        title={
          line
            ? `Show ${name} over the strikes, on the left scale`
            : `${name} is not stored for this expiry yet: press Refresh`
        }
      >
        <input
          type="checkbox"
          className="accent-accent"
          checked={on && line !== null}
          disabled={line === null}
          onChange={(e) => {
            onChange(e.target.checked)
          }}
        />
        {name} line
      </label>
      {reading ? (
        <span className="font-mono">
          {fmtPrice(reading.price)}{' '}
          <span className={toneOf(reading.change)}>{fmtSigned(reading.change)}%</span>
        </span>
      ) : null}
      {levels ? (
        <span className="font-mono text-[11px] text-fg-muted">
          O {fmtPrice(levels.open.price)} H {fmtPrice(levels.high.price)} L{' '}
          {fmtPrice(levels.low.price)} C {levels.over ? fmtPrice(levels.close.price) : '—'}
        </span>
      ) : null}
    </div>
  )
}

const toneOf = (change: number | null) =>
  change === null || change === 0 ? 'text-fg-muted' : change > 0 ? 'text-bull' : 'text-bear'

function DayButton({
  label,
  title,
  on,
  onClick,
}: {
  label: string
  title: string
  on: boolean
  onClick: () => void
}) {
  return (
    <button
      type="button"
      aria-pressed={on}
      title={title}
      className={`rounded border px-2 py-0.5 ${on ? 'border-accent bg-bg-row text-fg' : 'border-border text-fg-muted hover:border-accent hover:text-fg'}`}
      onClick={onClick}
    >
      {label}
    </button>
  )
}

function cssVar(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim()
}

/** prices written beside their own lines only: a scale runs on past them, to leave room */
function scaleOf(low: number, high: number) {
  return {
    type: 'custom',
    minMove: 0.05,
    formatter: (price: number) => (price < low || price > high ? '' : price.toFixed(2)),
  } as const
}
/** where the index's line runs, as shares of the chart's height from the top: under the days'
 * names, over the strikes */
const INDEX_STRIP = { from: 0.14, to: 0.33 }

/** the index's prices: a little past its lowest and highest */
function indexScale(line: LineOut) {
  const low = Math.min(...line.c)
  const high = Math.max(...line.c)
  const room = (high - low) * 0.1
  return scaleOf(low - room, high + room)
}

/** the strikes' prices: from nothing to a little past the highest */
const strikeScale = (lines: readonly LineOut[]) =>
  scaleOf(0, 1.1 * lines.reduce((top, x) => x.h.reduce((m, h) => Math.max(m, h), top), 0))

/** the chart colours a stretch of line by the point it leaves: clear from a day's last one, so
 * nothing joins its close to the next day's open */
const CLEAR = 'rgba(0, 0, 0, 0)'

interface Slot {
  t: number
  i: number | null
}

/** a line's candles by place, with the empty minutes between the days */
function slotsOf(line: LineOut, gaps: number[]): Slot[] {
  const slots: Slot[] = line.t.map((t, i) => ({ t, i }))
  return [...slots, ...gaps.map((t) => ({ t, i: null }))].sort((a, b) => a.t - b.t)
}

function lineData(line: LineOut, gaps: number[]): (LineData | WhitespaceData)[] {
  return slotsOf(line, gaps).map(({ t, i }) => {
    if (i === null) return { time: toTime(t) }
    const point = { time: toTime(t), value: line.c[i] ?? 0 }
    const next = line.t[i + 1]
    return next !== undefined && dayOf(next) !== dayOf(t) ? { ...point, color: CLEAR } : point
  })
}

/** each day's open, high, low and close on a strike, larger when it stands out */
function dayMarks(line: OptionLineOut, colour: string, large: boolean): SeriesMarker<Time>[] {
  const size = large ? 1 : 0.7
  const out = levelsOf(line).flatMap((d) => {
    const mark = (
      at: { t: number; price: number },
      shape: SeriesMarker<Time>['shape'],
      position: 'atPriceTop' | 'atPriceBottom' | 'atPriceMiddle',
    ) => ({
      ms: at.t,
      m: {
        time: toTime(at.t),
        position,
        shape,
        color: colour,
        price: at.price,
        size,
      },
    })
    return [
      mark(d.open, 'circle', 'atPriceMiddle'),
      mark(d.high, 'arrowDown', 'atPriceTop'),
      mark(d.low, 'arrowUp', 'atPriceBottom'),
      ...(d.over ? [mark(d.close, 'square', 'atPriceMiddle')] : []),
    ]
  })
  return out.sort((a, b) => a.ms - b.ms).map((x) => x.m)
}

/** a strike as drawn: its series and the marks of its days */
interface DrawnStrike {
  line: OptionLineOut
  colour: string
  series: ISeriesApi<'Line'> | null
  marks: ISeriesMarkersPluginApi<Time>
}

/** The lightweight-charts canvas: built once per theme; its series follow what is shown. */
function Canvas({
  lines,
  colours,
  alone,
  lit,
  indexName,
  indexLine,
  days,
  fitKey,
  theme,
  onHover,
  onDay: onDayPicked,
}: {
  lines: OptionLineOut[]
  colours: string[]
  /** the strike shown by itself, as candles */
  alone: OptionLineOut | null
  /** the strike whose line stands out */
  lit: number | null
  indexName: string
  /** the index, drawn over the strikes on the left scale; null: not shown */
  indexLine: LineOut | null
  /** the days charted */
  days: ChartDay[]
  /** what is charted: only a change of it moves the view */
  fitKey: string
  theme: Theme
  onHover: (ms: number | null) => void
  /** a day of the week was clicked */
  onDay: (day: number) => void
}) {
  const week = days.length > 1
  const host = useRef<HTMLDivElement>(null)
  const chart = useRef<IChartApi | null>(null)
  const strikes = useRef<DrawnStrike[]>([])
  const bands = useRef<DayBands | null>(null)
  const fitted = useRef('')

  useEffect(() => {
    const el = host.current
    if (!el) return
    const border = cssVar('--border')
    const c = createChart(el, {
      autoSize: true,
      layout: {
        background: { type: ColorType.Solid, color: 'transparent' },
        textColor: cssVar('--fg-muted'),
      },
      grid: { vertLines: { color: border }, horzLines: { color: border } },
      rightPriceScale: { borderColor: border, entireTextOnly: true },
      leftPriceScale: { borderColor: border, entireTextOnly: true, visible: false },
      timeScale: {
        borderColor: border,
        timeVisible: true,
        secondsVisible: false,
        minBarSpacing: 0.05,
        lockVisibleTimeRangeOnResize: true, // the left scale comes and goes with the index
        rightOffsetPixels: 56, // the strikes named at the lines' ends stand clear of them
      },
      crosshair: { mode: CrosshairMode.Normal },
    })
    const move = (p: MouseEventParams) => {
      onHover(p.time === undefined ? null : fromTime(p.time))
    }
    c.subscribeCrosshairMove(move)
    chart.current = c
    fitted.current = ''
    return () => {
      c.unsubscribeCrosshairMove(move)
      c.remove()
      chart.current = null
    }
  }, [theme, onHover])

  useEffect(() => {
    const c = chart.current
    if (!c) return
    const drawn: ISeriesApi<SeriesType>[] = []
    const gaps = gapMinutes(days)
    const prices = strikeScale(alone ? [alone] : lines)
    if (alone) {
      const up = cssVar('--bull')
      const down = cssVar('--bear')
      const volume = c.addSeries(HistogramSeries, {
        priceScaleId: 'volume',
        priceFormat: { type: 'volume' },
        color: cssVar('--neutral'),
        priceLineVisible: false,
        lastValueVisible: false,
      })
      volume.priceScale().applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } })
      const slots = slotsOf(alone, gaps)
      volume.setData(
        slots.map(({ t, i }) =>
          i === null ? { time: toTime(t) } : { time: toTime(t), value: alone.v[i] ?? 0 },
        ),
      )
      const candles = c.addSeries(CandlestickSeries, {
        upColor: up,
        borderUpColor: up,
        wickUpColor: up,
        downColor: down,
        borderDownColor: down,
        wickDownColor: down,
        title: String(alone.strike),
        priceFormat: prices,
      })
      candles.setData(
        slots.map(({ t, i }) =>
          i === null
            ? { time: toTime(t) }
            : {
                time: toTime(t),
                open: alone.o[i] ?? 0,
                high: alone.h[i] ?? 0,
                low: alone.l[i] ?? 0,
                close: alone.c[i] ?? 0,
              },
        ),
      )
      drawn.push(volume, candles)
      strikes.current = [
        {
          line: alone,
          colour: cssVar('--fg'),
          series: null,
          marks: createSeriesMarkers(candles, [], { zOrder: 'top' }),
        },
      ]
    } else {
      strikes.current = lines.map((x, n) => {
        const colour = colours[n] ?? ''
        const s = c.addSeries(LineSeries, {
          color: colour,
          lineWidth: 2,
          title: String(x.strike),
          priceLineVisible: false,
          priceFormat: prices,
        })
        s.setData(lineData(x, gaps))
        drawn.push(s)
        return { line: x, colour, series: s, marks: createSeriesMarkers(s, []) }
      })
    }
    // the index, when shown, has a strip of its own over the strikes
    const margins = { top: indexLine ? INDEX_STRIP.to + 0.04 : 0.14, bottom: alone ? 0.24 : 0.2 }
    const top = drawn.at(-1)
    // room above for the days' names and prices, and below for the lines' own, or a strike's volume
    top?.priceScale().applyOptions({ scaleMargins: margins })
    bands.current = new DayBands(days, {
      fill: cssVar('--day-band'),
      edge: cssVar('--fg-muted'),
      label: cssVar('--fg'),
    })
    top?.attachPrimitive(bands.current)
    c.applyOptions({ leftPriceScale: { visible: indexLine !== null } })
    if (indexLine) {
      const s = c.addSeries(LineSeries, {
        color: cssVar('--fg'),
        lineWidth: 2,
        priceScaleId: 'left',
        title: indexName,
        priceLineVisible: false,
        priceFormat: indexScale(indexLine),
      })
      s.setData(lineData(indexLine, gaps))
      s.priceScale().applyOptions({
        scaleMargins: { top: INDEX_STRIP.from, bottom: 1 - INDEX_STRIP.to },
      })
      drawn.push(s)
    }
    if (fitted.current !== fitKey) {
      c.timeScale().fitContent()
      fitted.current = fitKey
    }
    return () => {
      strikes.current = []
      // on a change of theme the chart, and its series with it, has gone already
      if (chart.current === c) for (const s of drawn) c.removeSeries(s)
    }
  }, [lines, colours, alone, indexName, indexLine, days, fitKey, theme])

  useEffect(() => {
    // after the series are drawn afresh, or another strike is pointed at
    for (const { line, colour, series, marks } of strikes.current) {
      const on = line.strike === lit
      series?.applyOptions({ lineWidth: on ? 4 : 2 })
      marks.setMarkers(dayMarks(line, colour, series === null || on))
    }
    const named = alone ?? lines.find((x) => x.strike === lit)
    bands.current?.showPrices(named ? levelsOf(named) : [])
  }, [lit, lines, colours, alone, indexName, indexLine, days, theme])

  useEffect(() => {
    const c = chart.current
    if (!c || !week) return
    const click = (p: MouseEventParams) => {
      const day = p.point ? bands.current?.dayAt(p.point.x) : null
      if (day != null) onDayPicked(day)
    }
    c.subscribeClick(click)
    return () => {
      c.unsubscribeClick(click)
    }
  }, [week, onDayPicked, theme])

  return (
    <div
      ref={host}
      className="min-h-[300px] flex-1"
      title={week ? 'Click a day to open it alone' : undefined}
      data-testid="option-week-canvas"
    />
  )
}
