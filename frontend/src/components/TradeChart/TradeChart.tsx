import {
  ColorType,
  CrosshairMode,
  LineSeries,
  LineStyle,
  createChart,
  createSeriesMarkers,
  type IChartApi,
  type IPriceLine,
  type ISeriesApi,
  type ISeriesMarkersPluginApi,
  type LineData,
  type MouseEventParams,
  type SeriesMarker,
  type SeriesMarkerBar,
  type Time,
  type WhitespaceData,
} from 'lightweight-charts'
import { useEffect, useMemo, useRef, useState } from 'react'

import { fetchTradePath } from '../../api/client'
import type {
  BiasPoint,
  HintKind,
  PaperTradeOut,
  PathPointOut,
  TradePathOut,
} from '../../api/types'
import { fromTime, toTime } from '../../lib/chartTime'
import { isLong, instrumentLabel } from '../../lib/direction'
import {
  biasHoverText,
  fmtDuration,
  fmtSigned,
  fmtIstTime,
  fmtMoney,
  fmtPrice,
  labelColour,
  pnlColour,
} from '../../lib/format'
import { netAt } from '../../lib/pnl'
import { HINT_TEXT, REASON_TEXT } from '../../lib/tradeText'
import {
  GAP_MS,
  SHOW_BIAS_KEY,
  SHOW_HINTS_KEY,
  SHOW_UNDERLYING_KEY,
  asShown,
  atOrBefore,
  biasAlpha,
  biasSegments,
  biasStamps,
  gapsIn,
  hintChanges,
  mergeBias,
  stackPins,
  trendOf,
  withLiveHint,
  withGapBreaks,
  withLive,
  type BiasSegment,
  type PathSlot,
} from '../../lib/tradePath'
import { usePref } from '../../lib/usePref'
import { useMarketStore } from '../../state/store'
import type { Theme } from '../../theme/useTheme'
import { Drawer } from '../Drawer/Drawer'

interface Props {
  tradeId: string
  theme: Theme
  onClose: () => void
  load?: (tradeId: string, signal?: AbortSignal) => Promise<TradePathOut>
}

type Loaded =
  { kind: 'loading' } | { kind: 'error'; text: string } | { kind: 'ok'; path: TradePathOut }

/**
 * A chart of one paper trade (E74), in a drawer: its option's or future's recorded price
 * from two minutes before the entry to two after the exit, with the entry, the exit and each
 * change of hint, the underlying on a scale of its own and a bar of the market's bias along
 * the top. An open
 * trade's chart grows from the live trade frames. Display only. Mount it with `key` set to the
 * trade, so another trade starts from Loading.
 */
export function TradeChart({ tradeId, theme, onClose, load = fetchTradePath }: Props) {
  const [loaded, setLoaded] = useState<Loaded>({ kind: 'loading' })
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    const ctl = new AbortController()
    load(tradeId, ctl.signal).then(
      (path) => {
        if (!ctl.signal.aborted) setLoaded({ kind: 'ok', path })
      },
      (e: unknown) => {
        if (!ctl.signal.aborted)
          setLoaded({ kind: 'error', text: e instanceof Error ? e.message : String(e) })
      },
    )
    return () => {
      ctl.abort()
    }
  }, [load, tradeId, attempt])

  const t = loaded.kind === 'ok' ? loaded.path.trade : null
  return (
    <Drawer
      name="Chart"
      subtitle={t ? `${t.index} ${instrumentLabel(t)} · ${t.trading_symbol}` : undefined}
      onClose={onClose}
      width="wide"
    >
      <div className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto p-4">
        {loaded.kind === 'loading' ? <p className="text-fg-muted">Loading…</p> : null}
        {loaded.kind === 'error' ? (
          <div className="flex items-center gap-3 text-bear" role="alert">
            Could not load the chart: {loaded.text}
            <button
              type="button"
              className="rounded border border-border px-2 py-0.5 text-fg-muted hover:text-fg"
              onClick={() => {
                setLoaded({ kind: 'loading' })
                setAttempt((n) => n + 1)
              }}
            >
              Try again
            </button>
          </div>
        ) : null}
        {loaded.kind === 'ok' ? <PathView key={tradeId} path={loaded.path} theme={theme} /> : null}
      </div>
    </Drawer>
  )
}

type StoreState = ReturnType<typeof useMarketStore.getState>

/** the underlying's live price: the index spot, or the rates strip's spot quote by name */
function liveUnderlying(
  s: StoreState,
  index: string,
  name: string,
): { ltp: number | null; ts: number | null } {
  if (name === `${index} spot`) {
    const p = s.prices[index]
    return { ltp: p?.spot_ltp ?? null, ts: p?.spot_ts ?? null }
  }
  const q = s.quotes.find((x) => x.name === name)
  return { ltp: q?.ltp ?? null, ts: q?.updated_ts ?? null }
}

/** The loaded chart: the facts, the hover readout, the canvas and the notes. */
function PathView({ path, theme }: { path: TradePathOut; theme: Theme }) {
  // an open trade's frames carry its price once a second; a closed one is the server's
  const live = useMarketStore((s) => s.trades.find((x) => x.id === path.trade.id))
  const trade: PaperTradeOut = live ?? path.trade
  const open = trade.status === 'open'
  const [points, setPoints] = useState(path.points)
  const [under, setUnder] = useState(path.underlying?.points ?? [])
  const [allHints, setAllHints] = useState(path.hints)
  // the minutes that close while it is open come with the bias frames
  const liveBias = useMarketStore((s) =>
    path.trade.status === 'open' ? s.biasPoints[path.trade.index] : undefined,
  )

  // while the trade is open, each frame's price extends the path (no polling)
  const id = path.trade.id
  const index = path.trade.index
  const underName = path.underlying?.name
  useEffect(() => {
    if (path.trade.status !== 'open') return
    return useMarketStore.subscribe((s) => {
      const t = s.trades.find((x) => x.id === id)
      if (t?.status !== 'open') return
      setPoints((p) => withLive(p, t.ltp_ts, t.ltp))
      setAllHints((h) => withLiveHint(h, t))
      if (underName !== undefined) {
        const u = liveUnderlying(s, index, underName)
        setUnder((p) => withLive(p, u.ts, u.ltp))
      }
    })
  }, [path.trade.status, id, index, underName])

  // each change of hint, never the same one twice in a row
  const hints = useMemo(() => hintChanges(allHints), [allHints])
  const [hoverMs, setHoverMs] = useState<number | null>(null)
  const [showUnderPref, setShowUnder] = usePref(SHOW_UNDERLYING_KEY, asShown)
  const [showHints, setShowHints] = usePref(SHOW_HINTS_KEY, asShown)
  const [showBias, setShowBias] = usePref(SHOW_BIAS_KEY, asShown)
  const lastT = points.at(-1)?.t
  const bias = useMemo(() => {
    const all = liveBias ? mergeBias(path.bias, liveBias) : path.bias
    const end = open ? Math.max(path.end_ms, lastT ?? 0) : path.end_ms
    return biasSegments(all, path.start_ms, end)
  }, [liveBias, path.bias, path.start_ms, path.end_ms, open, lastT])
  const showUnder = showUnderPref && path.underlying !== null
  const gaps = gapsIn(points)
  const basis = {
    direction: trade.direction,
    entry: trade.entry_price,
    qty: trade.qty,
    cost: trade.cost,
  }
  const net = open ? trade.live_net : trade.net
  return (
    <>
      <dl className="grid grid-cols-2 gap-x-6 gap-y-1 font-mono text-xs sm:grid-cols-4">
        <Fact label="Entry">
          {fmtPrice(trade.entry_price)} at {fmtIstTime(trade.entry_ts)}
        </Fact>
        <Fact label={open ? 'Now' : 'Exit'}>
          {open
            ? fmtPrice(trade.ltp)
            : `${fmtPrice(trade.exit_price)} at ${trade.exit_ts == null ? '—' : fmtIstTime(trade.exit_ts)}`}
          {!open && trade.exit_reason ? ` · ${REASON_TEXT[trade.exit_reason]}` : ''}
        </Fact>
        <Fact label={open ? 'Net so far' : 'Net'}>
          <span className={pnlColour(net)}>{fmtMoney(net)}</span>
        </Fact>
        <Fact label="Each point">
          {fmtDuration(path.step_ms)}
          {open ? ' · live' : ''}
        </Fact>
      </dl>
      <div className="flex flex-wrap items-center gap-4 text-xs" data-testid="trade-chart-shows">
        <Show
          label={path.underlying ? `Underlying (${path.underlying.name})` : 'Underlying'}
          title={
            path.underlying
              ? 'Show the underlying on the left scale'
              : 'No underlying for this market'
          }
          checked={showUnder}
          disabled={path.underlying === null}
          onChange={setShowUnder}
        />
        <Show
          label="Hints"
          title="Pin each change of hint above the lines"
          checked={showHints}
          onChange={setShowHints}
        />
        <Show
          label="Bias"
          title="A bar of the market's bias at each minute close along the top"
          checked={showBias}
          onChange={setShowBias}
        />
      </div>
      <Readout
        hoverMs={hoverMs}
        points={points}
        under={under}
        underName={showUnder ? path.underlying?.name : undefined}
        basis={basis}
      />
      {points.length > 0 ? (
        <Canvas
          theme={theme}
          trade={trade}
          points={points}
          under={path.underlying ? under : null}
          underName={path.underlying?.name ?? ''}
          hints={hints}
          bias={bias}
          showUnder={showUnder}
          showHints={showHints}
          showBias={showBias}
          onHover={setHoverMs}
        />
      ) : (
        <p className="text-warn" data-testid="trade-chart-empty">
          No ticks are recorded for this trade&apos;s time: they were deleted (Data, Delete ticks)
          or never recorded.
        </p>
      )}
      <ul className="list-disc pl-4 text-xs text-fg-muted" data-testid="trade-chart-notes">
        <li>
          Price of {trade.trading_symbol} (right scale), the entry dashed. The entry,{' '}
          <span className="text-bull">target</span>, <span className="text-bear">stop</span>
          {open ? '' : ' and exit'} are labelled on the right scale
          {open ? ', the levels as they are now' : ', the levels as they ended'}.
          {showHints
            ? ' Each hint is pinned above the lines with an arrow to the price where it changed (Book profit, Cut loss, Hold), not again while it stays the same.'
            : ''}
        </li>
        {showBias ? (
          bias.length === 0 ? (
            <li>No bias is recorded for {trade.index} at this time.</li>
          ) : (
            <li>
              The bar along the top is {trade.index}&apos;s bias at each minute close, held until
              the next: <span className="text-bull">green</span> bullish,{' '}
              <span className="text-neutral">grey</span> neutral,{' '}
              <span className="text-bear">red</span> bearish, deeper the stronger it is. Its number
              is stamped at the start and wherever it has moved 0.10 from the last number stamped;
              hover it for the value.
            </li>
          )
        ) : null}
        {path.underlying !== null && !showUnder ? null : path.underlying === null ? (
          <li>No underlying is known for this market.</li>
        ) : under.length === 0 ? (
          <li>No {path.underlying.name} is recorded for this time.</li>
        ) : (
          <li>
            {path.underlying.name} on the left scale:{' '}
            <span className="text-underlying-with">green</span> while it has moved the trade&apos;s
            way over the last minute, <span className="text-underlying-against">red</span> while
            against.
          </li>
        )}
        {gaps.length > 0 ? (
          <li className="text-warn">
            {gaps.length} gap{gaps.length === 1 ? '' : 's'} of over {fmtDuration(GAP_MS)} with no
            tick (a strike out of the chain&apos;s window, or a feed gap): the line breaks there.
          </li>
        ) : null}
      </ul>
    </>
  )
}

/** a box that shows or hides one layer of the chart */
function Show({
  label,
  title,
  checked,
  disabled = false,
  onChange,
}: {
  label: string
  title: string
  checked: boolean
  disabled?: boolean
  onChange: (next: boolean) => void
}) {
  return (
    <label
      className={`flex items-center gap-1 ${disabled ? 'text-fg-muted/60' : 'cursor-pointer text-fg-muted hover:text-fg'}`}
      title={title}
    >
      <input
        type="checkbox"
        className="accent-accent"
        checked={checked}
        disabled={disabled}
        onChange={(e) => {
          onChange(e.target.checked)
        }}
      />
      {label}
    </label>
  )
}

function Fact({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <dt className="font-sans text-[10px] uppercase tracking-wide text-fg-muted">{label}</dt>
      <dd>{children}</dd>
    </div>
  )
}

/** The hovered moment's price, underlying and net P&L had the trade closed there. */
function Readout({
  hoverMs,
  points,
  under,
  underName,
  basis,
}: {
  hoverMs: number | null
  points: PathPointOut[]
  under: PathPointOut[]
  underName: string | undefined
  basis: Parameters<typeof netAt>[0]
}) {
  const at = hoverMs === null ? undefined : atOrBefore(points, hoverMs)
  const u = hoverMs === null ? undefined : atOrBefore(under, hoverMs)
  if (hoverMs === null || at === undefined) {
    return (
      <p className="text-xs text-fg-muted" data-testid="trade-chart-readout">
        Hover the chart for the price, the underlying and the net P&amp;L there.
      </p>
    )
  }
  const net = netAt(basis, at.p)
  return (
    <p className="font-mono text-xs" data-testid="trade-chart-readout">
      {fmtIstTime(hoverMs)} · {fmtPrice(at.p)}
      {underName && u ? ` · ${underName} ${fmtPrice(u.p)}` : ''} ·{' '}
      <span className={pnlColour(net)}>net {fmtMoney(net)} if closed here</span>
    </p>
  )
}

interface Series {
  price: ISeriesApi<'Line'>
  /** the target, stop and exit: a labelled pill on the right scale each, no line across;
   * the exit's shows once the trade has closed */
  target: IPriceLine
  stop: IPriceLine
  exit: IPriceLine
  under: ISeriesApi<'Line'> | null
  markers: ISeriesMarkersPluginApi<Time>
}

function cssVar(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim()
}

function lineData(
  slots: PathSlot[],
  colourAt?: ReadonlyMap<number, string>,
): (LineData | WhitespaceData)[] {
  return slots.map((s) => {
    if (s.p === undefined) return { time: toTime(s.t) }
    const color = colourAt?.get(s.t)
    return color ? { time: toTime(s.t), value: s.p, color } : { time: toTime(s.t), value: s.p }
  })
}

/** each underlying point's colour by its trend over the last minute: light green the trade's
 * way, light red against, gold before it has moved */
function trendColours(
  under: PathPointOut[],
  trade: PaperTradeOut,
  c: { with: string; against: string; flat: string },
): Map<number, string> {
  const trends = trendOf(under, isLong(trade.direction) ? 1 : -1)
  return new Map(
    under.map((pt, i) => {
      const tr = trends[i] ?? 'flat'
      return [pt.t, tr === 'with' ? c.with : tr === 'against' ? c.against : c.flat]
    }),
  )
}

/** the entry and exit markers, each on the price point at or before its moment (the hints
 * are pins over the canvas, `HintPins`) */
function markersOf(
  trade: PaperTradeOut,
  points: PathPointOut[],
  colours: { bull: string; bear: string; exit: string },
): SeriesMarker<Time>[] {
  const out: { ms: number; m: Omit<SeriesMarkerBar<Time>, 'time'> }[] = []
  const snap = (ms: number) => (atOrBefore(points, ms) ?? points[0])?.t
  const long = isLong(trade.direction)
  const entry = snap(trade.entry_ts)
  if (entry !== undefined)
    out.push({
      ms: entry,
      m: {
        position: long ? 'belowBar' : 'aboveBar',
        shape: long ? 'arrowUp' : 'arrowDown',
        color: long ? colours.bull : colours.bear,
        text: `entry ${fmtPrice(trade.entry_price)}`,
      },
    })
  if (trade.exit_ts != null) {
    const at = snap(trade.exit_ts)
    if (at !== undefined)
      out.push({
        ms: at,
        m: {
          position: long ? 'aboveBar' : 'belowBar',
          shape: 'square',
          color: colours.exit,
          text: `exit ${fmtPrice(trade.exit_price)}${trade.exit_reason ? ` ${REASON_TEXT[trade.exit_reason]}` : ''}`,
        },
      })
  }
  return out
    .sort((a, b) => a.ms - b.ms)
    .map(({ ms, m }): SeriesMarkerBar<Time> => ({ ...m, time: toTime(ms) }))
}

/** A hint pinned over the chart: its pill's row in the band above the lines, and the point on
 * the price line its arrow points at, in px within the canvas. */
interface Pin {
  key: string
  hint: HintKind
  reason: string
  row: number
  x: number
  y: number
}

const BAR_TOP = 4 // px from the canvas top to the bias bar
const BAR_H = 14 // the bias bar's height, room for a stamped number
const STAMP_GAP = 36 // px a stamp needs from the last one shown
const PIN_TOP = 6 // px from the canvas top to the first row of pills, with no bias bar
const PIN_TOP_UNDER_BAR = BAR_TOP + BAR_H + 6 // and with it
const PIN_ROW = 22 // px between rows
const PIN_H = 18 // a pill's height
const ARROW = 6 // the arrowhead's height; its tip is on the point

/** a hint's colours, whole class names so the stylesheet has them */
const PIN_TONE: Record<HintKind, { pill: string; stem: string; arrow: string }> = {
  BOOK_PROFIT: { pill: 'border-bull text-bull', stem: 'bg-bull', arrow: 'border-t-bull' },
  CUT_LOSS: { pill: 'border-bear text-bear', stem: 'bg-bear', arrow: 'border-t-bear' },
  HOLD: { pill: 'border-accent text-accent', stem: 'bg-accent', arrow: 'border-t-accent' },
}

/** Each change of hint as a pill in the band above the lines, with a stem and an arrowhead
 * down to the price where it changed. Drawn over the canvas and never in the way of the
 * mouse. */
function HintPins({ pins, pinTop }: { pins: Pin[]; pinTop: number }) {
  return (
    <div className="pointer-events-none absolute inset-0 overflow-hidden" data-testid="hint-pins">
      {pins.map((pin) => {
        const top = pinTop + pin.row * PIN_ROW
        const stem = Math.max(0, pin.y - top - PIN_H - ARROW)
        const tone = PIN_TONE[pin.hint]
        return (
          <div
            key={pin.key}
            className="absolute"
            style={{ left: pin.x, top }}
            data-testid="hint-pin"
            data-x={pin.x}
            data-y={pin.y}
            data-row={pin.row}
          >
            <div
              className={`-translate-x-1/2 whitespace-nowrap rounded border bg-bg-elev px-1.5 text-[11px] font-semibold leading-[16px] shadow ${tone.pill}`}
              style={{ height: PIN_H }}
            >
              {HINT_TEXT[pin.hint]}
            </div>
            <div
              className={`absolute left-0 w-px -translate-x-1/2 ${tone.stem}`}
              style={{ top: PIN_H, height: stem }}
            />
            <div
              className={`absolute left-0 h-0 w-0 -translate-x-1/2 border-x-4 border-t-[6px] border-x-transparent ${tone.arrow}`}
              style={{ top: PIN_H + stem }}
            />
          </div>
        )
      })}
    </div>
  )
}

/** A stretch of the bias bar placed over the canvas, in px. */
interface Bar {
  key: string
  x0: number
  x1: number
  point: BiasPoint
  /** its number is stamped on the bar: it moved enough from the last stamped (`biasStamps`) */
  stamp: boolean
}

/** the stamps there is room for: each `STAMP_GAP` px or more after the last one shown */
function roomy(bars: Bar[]): Bar[] {
  let last = -Infinity
  return bars.filter((b) => {
    if (!b.stamp || b.x0 - last < STAMP_GAP) return false
    last = b.x0
    return true
  })
}

/** a bias label's bar colour, whole class names so the stylesheet has them */
const BAR_TONE: Record<BiasPoint['label'], string> = {
  Bullish: 'bg-bull',
  Neutral: 'bg-neutral',
  Bearish: 'bg-bear',
}

/** The market's bias along the top of the chart: each minute's colour by its label, deeper
 * the larger the bias, its number stamped where it has moved 0.10; hovering a stretch shows
 * its value. */
function BiasBar({ bars }: { bars: Bar[] }) {
  const [tip, setTip] = useState<{ x: number; point: BiasPoint } | null>(null)
  return (
    <div
      className="pointer-events-none absolute inset-x-0 top-0 z-10"
      style={{ height: BAR_TOP + BAR_H }}
      data-testid="bias-bar"
    >
      {bars.map((b) => (
        <div
          key={b.key}
          className={`pointer-events-auto absolute ${BAR_TONE[b.point.label]}`}
          style={{
            left: b.x0,
            width: b.x1 - b.x0,
            top: BAR_TOP,
            height: BAR_H,
            opacity: biasAlpha(b.point.bias),
          }}
          aria-label={biasHoverText(b.point)}
          data-testid="bias-seg"
          data-x0={b.x0}
          data-x1={b.x1}
          data-label={b.point.label}
          onMouseEnter={() => {
            setTip({ x: (b.x0 + b.x1) / 2, point: b.point })
          }}
          onMouseLeave={() => {
            setTip(null)
          }}
        />
      ))}
      {roomy(bars).map((b) => (
        <span
          key={`stamp-${b.key}`}
          className="pointer-events-none absolute font-mono text-[10px] font-semibold text-fg"
          style={{
            left: b.x0 + 2,
            top: BAR_TOP,
            lineHeight: `${String(BAR_H)}px`,
            textShadow: '0 0 2px var(--bg), 0 0 2px var(--bg)',
          }}
          data-testid="bias-stamp"
          data-x={b.x0}
        >
          {fmtSigned(b.point.bias, 2)}
        </span>
      ))}
      {tip ? (
        <div
          data-testid="bias-bar-tip"
          className={`absolute -translate-x-1/2 whitespace-nowrap rounded border border-border bg-bg-elev px-2 py-0.5 text-[12px] font-medium shadow-md ${labelColour(tip.point.label)}`}
          style={{ left: tip.x, top: BAR_TOP + BAR_H + 4 }}
        >
          {fmtIstTime(tip.point.t + 60_000)} · {biasHoverText(tip.point)}
        </div>
      ) : null}
    </div>
  )
}

/** The lightweight-charts canvas: built once per theme and underlying, fed on each change. */
function Canvas({
  theme,
  trade,
  points,
  under,
  underName,
  hints,
  bias,
  showUnder,
  showHints,
  showBias,
  onHover,
}: {
  theme: Theme
  trade: PaperTradeOut
  points: PathPointOut[]
  under: PathPointOut[] | null
  underName: string
  hints: TradePathOut['hints']
  bias: BiasSegment[]
  /** the Underlying, Hints and Bias boxes: hidden layers stay built, only out of sight */
  showUnder: boolean
  showHints: boolean
  showBias: boolean
  onHover: (ms: number | null) => void
}) {
  const host = useRef<HTMLDivElement>(null)
  const chart = useRef<IChartApi | null>(null)
  const series = useRef<Series | null>(null)
  const colours = useRef({ bull: '', bear: '', exit: '', with: '', against: '', flat: '' })
  const hasUnder = under !== null
  const fitted = useRef(false)
  const [pins, setPins] = useState<Pin[]>([])
  const [bars, setBars] = useState<Bar[]>([])

  // each hint's point, set with the data and read when the pins are placed
  const anchors = useRef<{ key: string; hint: HintKind; reason: string; t: number; p: number }[]>(
    [],
  )
  // the bias stretches and the price points they are snapped to, set with the data too
  const stretches = useRef<{ bias: BiasSegment[]; points: PathPointOut[] }>({
    bias: [],
    points: [],
  })
  // whether the left scale shows: the canvas's x starts after it
  const leftShown = useRef(false)
  /** put the pins and the bias bar where their points are drawn now: after new data, a scroll, a zoom or a
   * resize, on the next frame, once the chart has laid itself out */
  const frame = useRef(0)
  const place = useRef(() => {
    cancelAnimationFrame(frame.current)
    frame.current = requestAnimationFrame(() => {
      const c = chart.current
      const s = series.current
      if (!c || !s) return
      // the time scale's x is from the left of the plot, which the left scale pushes right
      const off = leftShown.current ? c.priceScale('left').width() : 0
      const xOf = (t: number) => {
        const x = c.timeScale().timeToCoordinate(toTime(t))
        return x === null ? null : x + off
      }
      const found = anchors.current.flatMap((a) => {
        const x = xOf(a.t)
        const y = s.price.priceToCoordinate(a.p)
        return x === null || y === null ? [] : [{ ...a, x, y }]
      })
      // each stretch from and to the price points at or before its ends (the time scale has
      // a place only for those)
      const { bias: segs, points: pts } = stretches.current
      const snap = (ms: number) => (atOrBefore(pts, ms) ?? pts[0])?.t
      const stamped = biasStamps(segs.map((g) => g.point.bias))
      setBars(
        segs.flatMap((g, i) => {
          const a = snap(g.from)
          const b = snap(g.to)
          const x0 = a === undefined ? null : xOf(a)
          const x1 = b === undefined ? null : xOf(b)
          return x0 === null || x1 === null || x1 <= x0
            ? []
            : [{ key: String(g.point.t), x0, x1, point: g.point, stamp: stamped[i] ?? false }]
        }),
      )
      const rows = stackPins(found.map((a) => a.x))
      setPins(
        found.map((a, i) => ({
          key: a.key,
          hint: a.hint,
          reason: a.reason,
          row: rows[i] ?? 0,
          x: a.x,
          y: a.y,
        })),
      )
    })
  })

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
      // the top quarter kept clear of the lines, for the hint pills
      rightPriceScale: { borderColor: border, scaleMargins: { top: 0.25, bottom: 0.08 } },
      leftPriceScale: {
        visible: hasUnder,
        borderColor: border,
        scaleMargins: { top: 0.25, bottom: 0.08 },
      },
      timeScale: { borderColor: border, timeVisible: true, secondsVisible: true },
      crosshair: { mode: CrosshairMode.Normal },
    })
    colours.current = {
      bull: cssVar('--bull'),
      bear: cssVar('--bear'),
      exit: cssVar('--accent'),
      with: cssVar('--underlying-with'),
      against: cssVar('--underlying-against'),
      flat: cssVar('--underlying'),
    }
    const price = c.addSeries(LineSeries, {
      color: cssVar('--fg'),
      lineWidth: 3, // the boldest line: the trade's own price
      title: 'price',
    })
    const pill = (title: string, colour: string, at: number) =>
      price.createPriceLine({
        price: at,
        color: colour,
        lineVisible: false,
        axisLabelVisible: true,
        title,
      })
    const s: Series = {
      price,
      target: pill('target', colours.current.bull, trade.target_price),
      stop: pill('stop', colours.current.bear, trade.stop_price),
      exit: pill('exit', colours.current.exit, trade.exit_price ?? trade.entry_price),
      under: hasUnder
        ? c.addSeries(LineSeries, {
            // gold until it moves; each point then green or red by its trend (trendColours)
            color: colours.current.flat,
            lineWidth: 2,
            priceScaleId: 'left',
            title: underName,
            priceLineVisible: false,
            lastValueVisible: true, // its latest value labelled on the left scale
          })
        : null,
      markers: createSeriesMarkers(price, []),
    }
    price.createPriceLine({
      price: trade.entry_price,
      color: cssVar('--fg-muted'),
      lineWidth: 1,
      lineStyle: LineStyle.Dashed,
      axisLabelVisible: true,
      title: 'entry',
    })
    const move = (p: MouseEventParams) => {
      onHover(p.time === undefined ? null : fromTime(p.time))
    }
    c.subscribeCrosshairMove(move)
    const replace = place.current
    c.timeScale().subscribeVisibleLogicalRangeChange(replace)
    c.timeScale().subscribeSizeChange(replace)
    chart.current = c
    series.current = s
    fitted.current = false
    return () => {
      cancelAnimationFrame(frame.current)
      c.timeScale().unsubscribeVisibleLogicalRangeChange(replace)
      c.timeScale().unsubscribeSizeChange(replace)
      c.unsubscribeCrosshairMove(move)
      c.remove()
      chart.current = null
      series.current = null
    }
    // rebuilt only when the theme or the underlying's presence changes; data follows below
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [theme, hasUnder])

  useEffect(() => {
    const s = series.current
    if (!s) return
    s.price.setData(lineData(withGapBreaks(points)))
    if (s.under && under)
      s.under.setData(lineData(withGapBreaks(under), trendColours(under, trade, colours.current)))
    s.markers.setMarkers(markersOf(trade, points, colours.current))
    // an open trade's levels can change while the chart is open
    s.target.applyOptions({ price: trade.target_price })
    s.stop.applyOptions({ price: trade.stop_price })
    s.exit.applyOptions({
      price: trade.exit_price ?? trade.entry_price,
      axisLabelVisible: trade.exit_price != null, // once it has closed
    })
    if (!fitted.current) {
      chart.current?.timeScale().fitContent()
      fitted.current = true
    }
    // each hint on the price point at or before its moment
    anchors.current = hints.flatMap((h) => {
      const pt = atOrBefore(points, h.ts) ?? points[0]
      return pt ? [{ key: `${String(h.ts)}-${h.hint}`, hint: h.hint, reason: h.reason, ...pt }] : []
    })
    stretches.current = { bias, points }
    place.current()
  }, [theme, hasUnder, points, under, hints, bias, trade])

  // the underlying and its left scale shown or hidden without rebuilding the chart; the
  // canvas narrows or widens with the scale, so the pins are placed again
  useEffect(() => {
    const c = chart.current
    const s = series.current
    if (!c || !s?.under) {
      leftShown.current = false
      return
    }
    s.under.applyOptions({ visible: showUnder })
    c.applyOptions({ leftPriceScale: { visible: showUnder } })
    leftShown.current = showUnder
    place.current()
  }, [theme, hasUnder, showUnder])

  return (
    // takes the drawer's height left over by the facts and the notes, at least 300px
    <div className="relative min-h-[300px] flex-1" data-testid="trade-chart-box">
      <div ref={host} className="absolute inset-0" data-testid="trade-chart" />
      {showHints ? <HintPins pins={pins} pinTop={showBias ? PIN_TOP_UNDER_BAR : PIN_TOP} /> : null}
      {showBias ? <BiasBar bars={bars} /> : null}
    </div>
  )
}
