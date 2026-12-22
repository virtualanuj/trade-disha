import {
  CandlestickSeries,
  ColorType,
  CrosshairMode,
  HistogramSeries,
  LineSeries,
  createChart,
  type IChartApi,
  type ISeriesApi,
  type MouseEventParams,
  type SeriesType,
} from 'lightweight-charts'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'

import { Drawer } from '../../../../core/components/Drawer/Drawer'
import { fromTime, toTime } from '../../../../core/lib/chartTime'
import { fmtDate, fmtIstTime, fmtPrice, fmtSigned } from '../../../../core/lib/format'
import type { Theme } from '../../../../core/theme/useTheme'
import { fetchOptionChart, refreshOptionChart } from '../../api'
import { readingAt, strikeColours } from '../../optionWeek'
import type { OptionChartOut, OptionLineOut, OptionSide } from '../../types'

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
 * each, or one strike's candles. The server stores what it fetches, so opening the chart reads
 * that; it fetches only the first time an expiry is opened and on Refresh. Display only.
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
        if (!stored.fetched && stored.refresh_block === null) void fetchNow(ctl.signal)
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
  theme,
}: {
  chart: OptionChartOut | null
  fetching: boolean
  failed: boolean
  strike: number | null
  onStrike: (strike: number | null) => void
  theme: Theme
}) {
  const [hoverMs, setHoverMs] = useState<number | null>(null)
  const [lit, setLit] = useState<number | null>(null)
  const lines = chart?.lines
  const colours = useMemo(() => strikeColours(lines?.length ?? 0, theme), [lines, theme])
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
  const behind = lines.filter((x) => x.behind).map((x) => x.strike)
  /** re-centred away, or none chosen: all of them */
  const alone = lines.find((x) => x.strike === strike) ?? null
  const empty = lines.every((x) => x.t.length === 0)
  return (
    <>
      <div className="grid grid-cols-5 gap-1 xl:grid-cols-10" data-testid="option-week-strikes">
        {lines.map((x, i) => {
          const { price, change } = readingAt(x, hoverMs)
          const on = alone?.strike === x.strike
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
              <span
                className={`block font-mono ${change === null || change === 0 ? 'text-fg-muted' : change > 0 ? 'text-bull' : 'text-bear'}`}
              >
                {fmtSigned(change)}%
              </span>
            </button>
          )
        })}
      </div>
      <p className="text-fg-muted" data-testid="option-week-readout">
        {hoverMs === null
          ? 'Newest prices, and the change since the start of the chart. Hover the chart for another time; click a strike for its candles.'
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
          fitKey={`${chart.expiry} ${chart.side}`}
          theme={theme}
          onHover={setHoverMs}
        />
      )}
      {behind.length > 0 ? (
        <p className="text-warn" role="status">
          Not brought up to date the last time: {behind.join(', ')}. Press Refresh to try again.
        </p>
      ) : null}
    </>
  )
}

function cssVar(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim()
}

const PRICE = { type: 'price', precision: 2, minMove: 0.05 } as const

/** The lightweight-charts canvas: built once per theme; its series follow what is shown. */
function Canvas({
  lines,
  colours,
  alone,
  lit,
  fitKey,
  theme,
  onHover,
}: {
  lines: OptionLineOut[]
  colours: string[]
  /** the strike shown by itself, as candles */
  alone: OptionLineOut | null
  /** the strike whose line stands out */
  lit: number | null
  /** what is charted: only a change of it moves the view */
  fitKey: string
  theme: Theme
  onHover: (ms: number | null) => void
}) {
  const host = useRef<HTMLDivElement>(null)
  const chart = useRef<IChartApi | null>(null)
  const byStrike = useRef(new Map<number, ISeriesApi<'Line'>>())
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
      rightPriceScale: { borderColor: border },
      timeScale: {
        borderColor: border,
        timeVisible: true,
        secondsVisible: false,
        minBarSpacing: 0.05,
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
    const strikes = byStrike.current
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
      volume.setData(alone.t.map((t, i) => ({ time: toTime(t), value: alone.v[i] ?? 0 })))
      const candles = c.addSeries(CandlestickSeries, {
        upColor: up,
        borderUpColor: up,
        wickUpColor: up,
        downColor: down,
        borderDownColor: down,
        wickDownColor: down,
        title: String(alone.strike),
        priceFormat: PRICE,
      })
      candles.setData(
        alone.t.map((t, i) => ({
          time: toTime(t),
          open: alone.o[i] ?? 0,
          high: alone.h[i] ?? 0,
          low: alone.l[i] ?? 0,
          close: alone.c[i] ?? 0,
        })),
      )
      drawn.push(volume, candles)
    } else {
      lines.forEach((x, n) => {
        const s = c.addSeries(LineSeries, {
          color: colours[n] ?? '',
          lineWidth: 2,
          title: String(x.strike),
          priceLineVisible: false,
          priceFormat: PRICE,
        })
        s.setData(x.t.map((t, i) => ({ time: toTime(t), value: x.c[i] ?? 0 })))
        strikes.set(x.strike, s)
        drawn.push(s)
      })
    }
    // a strike alone stands clear of its volume
    const bottom = alone ? 0.22 : 0.05
    drawn
      .at(-1)
      ?.priceScale()
      .applyOptions({ scaleMargins: { top: 0.05, bottom } })
    if (fitted.current !== fitKey) {
      c.timeScale().fitContent()
      fitted.current = fitKey
    }
    return () => {
      strikes.clear()
      // on a change of theme the chart, and its series with it, has gone already
      if (chart.current === c) for (const s of drawn) c.removeSeries(s)
    }
  }, [lines, colours, alone, fitKey, theme])

  useEffect(() => {
    for (const [strike, s] of byStrike.current)
      s.applyOptions({ lineWidth: strike === lit ? 4 : 2 })
  }, [lit])

  return <div ref={host} className="min-h-[300px] flex-1" data-testid="option-week-canvas" />
}
