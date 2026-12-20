import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'

import type { BiasPoint } from '../../../../core/api/types'
import type { PaperTradeOut, TradePathOut } from '../../types'
import { APP } from '../../../../apps/full'
import { resetStores } from '../../../../apps/test/modules'
import type { WireFrame } from '../../../../core/api/types'
import { moduleFor } from '../../../../core/lib/modules'
import { useMarketStore } from '../../../../core/state/store'
import { useTradeStore } from '../../store'
import { WithModules } from '../../../../apps/test/WithModules'
import { BREAK_SLOTS } from '../../lib/tradePath'
import { closedTrade, trade } from '../../test/fixtures'

/** what the stub chart was given, by series title, plus its crosshair listener */
const drawn = vi.hoisted(() => ({
  series: new Map<string, { data: unknown[]; options: Record<string, unknown> }>(),
  markers: [] as { text?: string; time: number }[],
  priceLines: [] as {
    title?: string
    price: number
    lineVisible?: boolean
    axisLabelVisible?: boolean
  }[],
  chartOptions: null as Record<string, unknown> | null,
  leftWidth: 0, // the left scale's width in px
  move: null as ((p: unknown) => void) | null,
}))

const IST_S = 5.5 * 3600
const T0 = 1_700_000_000_000 // the fixtures' moment, needed before they load

// jsdom has no canvas: a stub with the calls TradeChart makes
vi.mock('lightweight-charts', () => ({
  LineSeries: 'line',
  ColorType: { Solid: 'solid' },
  CrosshairMode: { Normal: 0 },
  LineStyle: { Dashed: 2 },
  LineType: { WithSteps: 1 },
  createSeriesMarkers: () => ({
    setMarkers: (m: { text?: string; time: number }[]) => {
      drawn.markers = m
    },
  }),
  createChart: (_el: unknown, options: Record<string, unknown>) => {
    drawn.chartOptions = options
    return {
      addSeries: (_kind: string, options: Record<string, unknown>) => {
        const entry = { data: [] as unknown[], options }
        drawn.series.set(String(options.title), entry)
        return {
          setData: (d: unknown[]) => {
            entry.data = d
          },
          // a price p is drawn at y = 400 - p
          priceToCoordinate: (p: number) => 400 - p,
          applyOptions: (o: Record<string, unknown>) => {
            Object.assign(entry.options, o)
          },
          createPriceLine: (l: { title?: string; price: number }) => {
            const line = { ...l }
            drawn.priceLines.push(line)
            return {
              applyOptions: (o: { price?: number }) => {
                Object.assign(line, o)
              },
            }
          },
        }
      },
      // a moment is drawn at x = its seconds after T0 (the axis is shifted to IST)
      timeScale: () => ({
        fitContent: vi.fn(),
        timeToCoordinate: (t: number) => t - IST_S - T0 / 1000,
        subscribeVisibleLogicalRangeChange: vi.fn(),
        unsubscribeVisibleLogicalRangeChange: vi.fn(),
        subscribeSizeChange: vi.fn(),
        unsubscribeSizeChange: vi.fn(),
      }),
      priceScale: () => ({ width: () => drawn.leftWidth }),
      applyOptions: (o: { leftPriceScale?: Record<string, unknown> }) => {
        const was = drawn.chartOptions ?? {}
        drawn.chartOptions = {
          ...was,
          leftPriceScale: { ...(was.leftPriceScale as object), ...o.leftPriceScale },
        }
      },
      subscribeCrosshairMove: (f: (p: unknown) => void) => {
        drawn.move = f
      },
      unsubscribeCrosshairMove: vi.fn(),
      remove: vi.fn(),
    }
  },
}))

const { TradeChart } = await import('./TradeChart')
const CLEAR = 'rgba(0, 0, 0, 0)'

const S = 1_000
const chartTime = (ms: number) => Math.floor(ms / 1000) + IST_S
const values = (title: string) =>
  (drawn.series.get(title)?.data ?? []).map((d) => (d as { value?: number }).value)
const colours = (title: string) =>
  (drawn.series.get(title)?.data ?? []).map((d) => (d as { color?: string }).color)

/** a series' values or colours at its points, the empty room across a gap left out */
const shown = (title: string, of: (title: string) => unknown[]) =>
  of(title).filter((_, i) => values(title)[i] !== undefined)

// the theme's colours, which jsdom has no stylesheet for
const THEME = {
  '--underlying': 'gold',
  '--underlying-with': 'lightgreen',
  '--underlying-against': 'pink',
}
beforeAll(() => {
  for (const [k, v] of Object.entries(THEME)) document.documentElement.style.setProperty(k, v)
})
afterAll(() => {
  for (const k of Object.keys(THEME)) document.documentElement.style.removeProperty(k)
})

const closed = closedTrade('c1', 380, {
  entry_ts: T0,
  exit_ts: T0 + 60 * S,
  exit_price: 140,
  exit_reason: 'TARGET',
  qty: 10,
  cost: 20,
  entry_price: 100,
})

function pathOf(t: PaperTradeOut, over: Partial<TradePathOut> = {}): TradePathOut {
  return {
    trade: t,
    hints: [],
    start_ms: t.entry_ts - 120 * S,
    end_ms: (t.exit_ts ?? t.entry_ts) + 120 * S,
    step_ms: S,
    points: [
      { t: T0, p: 100 },
      { t: T0 + 30 * S, p: 120 },
      { t: T0 + 60 * S, p: 140 },
    ],
    underlying: {
      name: 'NIFTY spot',
      key: 'NSE_INDEX|Nifty 50',
      points: [
        { t: T0, p: 25_000 },
        { t: T0 + 30 * S, p: 25_040 },
      ],
    },
    bias: [],
    ...over,
  }
}

async function show(path: TradePathOut, onClose = vi.fn()) {
  const load = vi.fn().mockResolvedValue(path)
  render(<TradeChart tradeId={path.trade.id} theme="dark" onClose={onClose} load={load} />, {
    wrapper: WithModules,
  })
  await screen.findByTestId('trade-chart-readout')
  // the readout is there with the first render; the chart is fed in an effect after it, which
  // a busy run can leave pending: flush it before the test looks
  await act(async () => {
    await Promise.resolve()
  })
  return { load, onClose }
}

beforeEach(() => {
  drawn.series.clear()
  drawn.markers = []
  drawn.priceLines = []
  drawn.chartOptions = null
  drawn.leftWidth = 0
  resetStores()
  useMarketStore.setState({ quotes: [], biasPoints: {} })
  localStorage.clear()
})

describe('TradeChart (E74)', () => {
  it('opens in a drawer named for the trade, with its entry, exit and net', async () => {
    const { load } = await show(pathOf(closed))
    expect(load).toHaveBeenCalledWith('c1', expect.any(AbortSignal))
    const drawer = screen.getByRole('dialog', { name: 'Chart' })
    expect(drawer).toHaveTextContent('NIFTY 25000 CE · NIFTY 25000 CE 17 NOV 26')
    expect(drawer).toHaveTextContent('100.00 at')
    expect(drawer).toHaveTextContent('140.00 at')
    expect(drawer).toHaveTextContent('Target')
    expect(drawer).toHaveTextContent('+₹380')
    expect(drawer).toHaveTextContent('1s')
  })

  it('opens wide, the chart filling the height the facts and notes leave', async () => {
    await show(pathOf(closed))
    expect(screen.getByTestId('chart-panel').className).toContain('76vw') // 10% wider
    expect(screen.getByTestId('trade-chart-box').className).toMatch(/flex-1/)
    expect(screen.getByTestId('trade-chart-box').className).toMatch(/min-h-\[300px\]/)
    expect(drawn.series.get('price')?.options.lineWidth).toBe(3) // bolder than the others
    expect(drawn.series.get('NIFTY spot')?.options.lineWidth).toBe(2)
  })

  it('draws the price, the underlying on the left, and the entry and exit only', async () => {
    await show(pathOf(closed))
    expect(values('price')).toEqual([100, 120, 140])
    expect(values('NIFTY spot')).toEqual([25_000, 25_040])
    expect(drawn.series.get('NIFTY spot')?.options).toMatchObject({
      priceScaleId: 'left',
      lineWidth: 2, // bolder than a guide line, so it reads beside the price
      lastValueVisible: true,
    })
    expect(drawn.chartOptions?.leftPriceScale).toMatchObject({ visible: true })
    expect([...drawn.series.keys()]).toEqual(['price', 'NIFTY spot']) // no target or stop line
    expect(drawn.priceLines).toEqual([
      expect.objectContaining({ title: 'target', price: closed.target_price, lineVisible: false }),
      expect.objectContaining({ title: 'stop', price: closed.stop_price, lineVisible: false }),
      expect.objectContaining({ title: 'exit', price: 140, axisLabelVisible: true }),
      expect.objectContaining({ title: 'entry', price: 100 }),
    ])
    expect(drawn.markers.map((m) => m.text)).toEqual(['entry 100.00', 'exit 140.00 Target'])
    expect(drawn.markers[1]?.time).toBe(chartTime(T0 + 60 * S))
    expect(screen.getByTestId('trade-chart-notes')).toHaveTextContent(
      "NIFTY spot on the left scale: green while it has moved the trade's way",
    )
  })

  it('colours the underlying by its last minute: green the trade’s way, red against', async () => {
    const under = {
      name: 'NIFTY spot',
      key: 'NSE_INDEX|Nifty 50',
      points: [
        { t: T0, p: 25_000 },
        { t: T0 + 30 * S, p: 25_040 }, // up on the minute
        { t: T0 + 100 * S, p: 25_020 }, // down on the minute before it
      ],
    }
    await show(pathOf(closed, { underlying: under }))
    // a call: rising is towards the target; gold before it has moved
    // the point before a gap is clear: the chart colours each stretch by the point it leaves
    expect(shown('NIFTY spot', colours)).toEqual(['gold', CLEAR, 'pink'])
    expect(shown('NIFTY spot', values)).toEqual([25_000, 25_040, 25_020])
  })

  it('colours a put’s underlying the other way round', async () => {
    const put = { ...closed, direction: 'BUY_PE' as const }
    await show(pathOf(put))
    expect(colours('NIFTY spot')).toEqual(['gold', 'pink'])
  })

  it('draws a line through a trade carried for days, broken only where prices are missing', async () => {
    const HOUR = 3_600 * S
    const step = 120 * S // two minutes a point, as the server sends for a day or more
    const carried = { ...closed, product: 'CARRY' as const, exit_ts: T0 + 48 * HOUR }
    await show(
      pathOf(carried, {
        step_ms: step,
        points: [
          { t: T0, p: 100 },
          { t: T0 + step + 30 * S, p: 110 }, // neighbours: each step's last tick
          { t: T0 + 2 * step, p: 120 },
          { t: T0 + 26 * HOUR, p: 130 }, // the night
        ],
        underlying: {
          name: 'NIFTY spot',
          key: 'NSE_INDEX|Nifty 50',
          points: [
            { t: T0, p: 25_000 },
            { t: T0 + step + 30 * S, p: 25_010 },
          ],
        },
      }),
    )
    expect(shown('price', values)).toEqual([100, 110, 120, 130])
    expect(values('price')).toHaveLength(4 + BREAK_SLOTS)
    expect(shown('price', colours)).toEqual([undefined, undefined, CLEAR, undefined])
    expect(values('NIFTY spot')).toEqual([25_000, 25_010])
    expect(screen.getByTestId('trade-chart-notes')).toHaveTextContent('1 gap of over 4m')
    // its times say which day
    const drawer = screen.getByRole('dialog', { name: 'Chart' })
    expect(drawer).toHaveTextContent('100.00 at 15/11 03:43:20')
    expect(drawer).toHaveTextContent('140.00 at 17/11 03:43:20')
    act(() => {
      drawn.move?.({ time: chartTime(T0 + 26 * HOUR) })
    })
    expect(screen.getByTestId('trade-chart-readout')).toHaveTextContent('16/11 05:43:20 · 130.00')
  })

  it('marks each change of hint, never the same hint twice in a row', async () => {
    const hint = (sec: number, kind: 'HOLD' | 'BOOK_PROFIT' | 'CUT_LOSS', reason = 'r') => ({
      ts: T0 + sec * S,
      hint: kind,
      reason,
      price: 110,
    })
    await show(
      pathOf(closed, {
        hints: [
          hint(1, 'HOLD', 'Bias backs it'),
          hint(10, 'HOLD', 'Stop 90'), // a new reason, the same hint
          hint(31, 'BOOK_PROFIT'),
          hint(40, 'BOOK_PROFIT'),
        ],
      }),
    )
    // pinned above the lines, not drawn as markers on them
    expect(drawn.markers.map((m) => m.text)).toEqual(['entry 100.00', 'exit 140.00 Target'])
    const pins = await screen.findAllByTestId('hint-pin')
    expect(pins.map((p) => p.textContent)).toEqual(['Hold', 'Book profit'])
    // each arrow on the price point at or before its moment: Hold on 100 at 0 s, Book profit
    // on 120 at 30 s
    expect(pins.map((p) => [p.dataset.x, p.dataset.y])).toEqual([
      ['0', '300'],
      ['30', '280'],
    ])
    expect(pins.map((p) => p.dataset.row)).toEqual(['0', '1']) // 30 px apart: stacked
  })

  it('draws a pin’s stem from its pill down to an arrowhead on the point', async () => {
    await show(pathOf(closed, { hints: [{ ts: T0, hint: 'CUT_LOSS', reason: 'r', price: 100 }] }))
    const [pin] = await screen.findAllByTestId('hint-pin')
    if (!pin) throw new Error('no pin')
    expect(pin.style.left).toBe('0px')
    // the first row of the band above the lines, under the bias bar (4 + 14 + 6)
    expect(pin.style.top).toBe('24px')
    const [pill, stem, arrow] = [...pin.children] as HTMLElement[]
    expect(pill?.className).toMatch(/border-bear/)
    // y 300: the pill ends at 24 + 18, the 6 px arrowhead's tip on the point
    expect(stem?.style.height).toBe(`${String(300 - 24 - 18 - 6)}px`)
    expect(arrow?.style.top).toBe(`${String(18 + 300 - 24 - 18 - 6)}px`)
    expect(drawn.chartOptions?.rightPriceScale).toMatchObject({ scaleMargins: { top: 0.25 } })
  })

  it('adds an open trade’s new hint as it changes, once', async () => {
    const open: PaperTradeOut = { ...trade, id: 'o3', entry_ts: T0, hint: 'HOLD', hint_ts: T0 }
    useTradeStore.setState({ trades: [open] })
    await show(
      pathOf(open, {
        end_ms: T0 + 60 * S,
        hints: [{ ts: T0, hint: 'HOLD', reason: 'Bias backs it', price: 100 }],
      }),
    )
    const texts = async () => (await screen.findAllByTestId('hint-pin')).map((p) => p.textContent)
    expect(await texts()).toEqual(['Hold'])
    act(() => {
      useTradeStore.setState({
        trades: [{ ...open, hint: 'CUT_LOSS', hint_reason: 'Bias reversed', hint_ts: T0 + 50 * S }],
      })
    })
    await waitFor(async () => {
      expect(await texts()).toEqual(['Hold', 'Cut loss'])
    })
    act(() => {
      useTradeStore.setState({
        trades: [{ ...open, hint: 'CUT_LOSS', hint_reason: 'Stop 85', hint_ts: T0 + 55 * S }],
      })
    })
    await waitFor(async () => {
      expect(await texts()).toEqual(['Hold', 'Cut loss']) // the same hint: not again
    })
    // still where it first showed: the point at or before 50 s, at 30 s
    const pins = await screen.findAllByTestId('hint-pin')
    expect(pins[1]?.dataset.x).toBe('30')
  })

  it('shows or hides the underlying from its box, and remembers the choice', async () => {
    await show(pathOf(closed))
    const box = screen.getByRole('checkbox', { name: 'Underlying (NIFTY spot)' })
    expect(box).toBeChecked()
    expect(drawn.chartOptions?.leftPriceScale).toMatchObject({ visible: true })
    fireEvent.click(box)
    expect(drawn.series.get('NIFTY spot')?.options.visible).toBe(false)
    expect(drawn.chartOptions?.leftPriceScale).toMatchObject({ visible: false })
    expect(screen.getByTestId('trade-chart-notes')).not.toHaveTextContent('NIFTY spot')
    act(() => {
      drawn.move?.({ time: chartTime(T0 + 45 * S) })
    })
    expect(screen.getByTestId('trade-chart-readout')).not.toHaveTextContent('NIFTY spot')
    expect(localStorage.getItem('tradedisha.tradeChartUnderlying')).toBe('false')
    fireEvent.click(box)
    expect(drawn.series.get('NIFTY spot')?.options.visible).toBe(true)
    expect(drawn.chartOptions?.leftPriceScale).toMatchObject({ visible: true })
  })

  it('shows or hides the hint pins from its box, remembered for the next chart', async () => {
    const withHint = pathOf(closed, {
      hints: [{ ts: T0, hint: 'HOLD', reason: 'r', price: 100 }],
    })
    const { unmount } = render(
      <TradeChart
        tradeId="c1"
        theme="dark"
        onClose={vi.fn()}
        load={vi.fn().mockResolvedValue(withHint)}
      />,
      { wrapper: WithModules },
    )
    expect(await screen.findAllByTestId('hint-pin')).toHaveLength(1)
    fireEvent.click(screen.getByRole('checkbox', { name: 'Hints' }))
    expect(screen.queryAllByTestId('hint-pin')).toHaveLength(0)
    expect(screen.getByTestId('trade-chart-notes')).not.toHaveTextContent('pinned')
    unmount()
    await show(withHint) // the next chart opens with hints off
    expect(screen.getByRole('checkbox', { name: 'Hints' })).not.toBeChecked()
    expect(screen.queryAllByTestId('hint-pin')).toHaveLength(0)
  })

  it('places the pins after the left scale while it shows', async () => {
    drawn.leftWidth = 50
    await show(
      pathOf(closed, { hints: [{ ts: T0 + 30 * S, hint: 'HOLD', reason: 'r', price: 1 }] }),
    )
    await waitFor(() => {
      expect(screen.getByTestId('hint-pin').dataset.x).toBe('80') // 30 s, after 50 px of scale
    })
    fireEvent.click(screen.getByRole('checkbox', { name: 'Underlying (NIFTY spot)' }))
    await waitFor(() => {
      expect(screen.getByTestId('hint-pin').dataset.x).toBe('30')
    })
  })

  it('has no underlying to show for a market without one', async () => {
    await show(pathOf(closed, { underlying: null }))
    expect(screen.getByRole('checkbox', { name: 'Underlying' })).toBeDisabled()
  })

  it('labels the exit on the right scale only once the trade has closed', async () => {
    const open: PaperTradeOut = { ...trade, id: 'o2', entry_ts: T0 }
    useTradeStore.setState({ trades: [open] })
    await show(pathOf(open, { end_ms: T0 + 30 * S }))
    const exit = () => drawn.priceLines.find((l) => l.title === 'exit')
    expect(exit()?.axisLabelVisible).toBe(false)
    act(() => {
      useTradeStore.setState({
        trades: [{ ...open, status: 'closed', exit_price: 125, exit_ts: T0 + 40 * S }],
      })
    })
    expect(exit()).toMatchObject({ price: 125, axisLabelVisible: true })
  })

  it('shows the price, the underlying and the net P&L where the mouse is', async () => {
    await show(pathOf(closed))
    act(() => {
      drawn.move?.({ time: chartTime(T0 + 45 * S) })
    })
    const readout = screen.getByTestId('trade-chart-readout')
    expect(readout).toHaveTextContent('120.00') // the point at or before
    expect(readout).toHaveTextContent('NIFTY spot 25,040.00')
    expect(readout).toHaveTextContent('net +₹180 if closed here') // (120 - 100) x 10 - 20
    act(() => {
      drawn.move?.({ time: undefined })
    })
    expect(readout).toHaveTextContent('Hover the chart')
  })

  it('breaks the line over a gap in the ticks and says so', async () => {
    await show(
      pathOf(closed, {
        points: [
          { t: T0, p: 100 },
          { t: T0 + 3 * 60 * S, p: 110 },
        ],
      }),
    )
    // the first tick stands alone before the gap: a dash, then nothing across it
    expect(shown('price', values)).toEqual([100, 100, 110])
    expect(shown('price', colours)).toEqual([undefined, CLEAR, undefined])
    expect(screen.getByTestId('trade-chart-notes')).toHaveTextContent('1 gap of over 1m')
  })

  it('says when no ticks are recorded, and when there is no underlying', async () => {
    await show(pathOf(closed, { points: [], underlying: null }))
    expect(screen.getByTestId('trade-chart-empty')).toHaveTextContent('No ticks are recorded')
    expect(screen.queryByTestId('trade-chart')).toBeNull()
    expect(screen.getByTestId('trade-chart-notes')).toHaveTextContent(
      'No underlying is known for this market',
    )
  })

  it('says when the underlying has nothing recorded, and leaves the left scale off without one', async () => {
    await show(pathOf(closed, { underlying: { name: 'XAUUSD', key: 'CT|XAUUSD', points: [] } }))
    expect(screen.getByTestId('trade-chart-notes')).toHaveTextContent(
      'No XAUUSD is recorded for this time',
    )
    drawn.series.clear()
  })

  it('grows an open trade from the live frames, with its underlying', async () => {
    const open: PaperTradeOut = { ...trade, id: 'o1', entry_ts: T0, ltp: 120, ltp_ts: T0 + 30 * S }
    useTradeStore.setState({ trades: [open] })
    await show(pathOf(open, { end_ms: T0 + 30 * S }))
    expect(values('price')).toEqual([100, 120, 140])
    act(() => {
      useTradeStore.setState({
        trades: [{ ...open, ltp: 150, ltp_ts: T0 + 90 * S, target_price: 160, stop_price: 95 }],
      })
      // the index spot is NSE's own price (`watchUnderlying`), from a tick as the socket hands it
      const tick = {
        type: 'tick',
        ts: 0,
        t_src: null,
        t_in: null,
        t_out: 0,
        t_mkt: 0,
        payload: {
          index: 'NIFTY',
          spot_ltp: 25_100,
          spot_ts: T0 + 90 * S,
          fut_ltp: null,
          fut_ts: null,
        },
      } satisfies WireFrame
      moduleFor(APP.modules, 'NIFTY')?.frames.tick?.(tick, 0)
    })
    expect(values('price')).toEqual([100, 120, 140, 150])
    expect(values('NIFTY spot')).toEqual([25_000, 25_040, 25_100])
    const pill = (title: string) => drawn.priceLines.find((l) => l.title === title)?.price
    expect([pill('target'), pill('stop')]).toEqual([160, 95]) // the pills follow a change
    expect(screen.getByRole('dialog', { name: 'Chart' })).toHaveTextContent('live')
  })

  it('reads a metal’s world spot from the rates strip’s quote', async () => {
    const gold: PaperTradeOut = {
      ...trade,
      id: 'g1',
      index: 'GOLD',
      direction: 'BUY_FUT',
      trading_symbol: 'GOLD FUT 04 DEC 26',
      entry_ts: T0,
    }
    useTradeStore.setState({ trades: [gold] })
    await show(
      pathOf(gold, {
        end_ms: T0 + 60 * S,
        underlying: { name: 'XAUUSD', key: 'CT|XAUUSD', points: [{ t: T0, p: 4_300 }] },
      }),
    )
    act(() => {
      useMarketStore.setState({
        quotes: [
          {
            name: 'XAUUSD',
            ltp: 4_310,
            prev_close: null,
            change: null,
            change_pct: null,
            updated_ts: T0 + 50 * S,
            day_high: null,
            day_low: null,
            ago_5m: null,
          },
        ],
      })
    })
    expect(values('XAUUSD')).toEqual([4_300, 4_310])
  })

  it('says why it could not load, and tries again', async () => {
    const load = vi
      .fn()
      .mockRejectedValueOnce(new Error('unknown trade'))
      .mockResolvedValueOnce(pathOf(closed))
    render(<TradeChart tradeId="c1" theme="dark" onClose={vi.fn()} load={load} />, {
      wrapper: WithModules,
    })
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Could not load the chart: unknown trade',
    )
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByTestId('trade-chart-readout')).toBeInTheDocument()
    expect(load).toHaveBeenCalledTimes(2)
  })

  it('closes from its Close button', async () => {
    const { onClose } = await show(pathOf(closed))
    fireEvent.click(screen.getByRole('button', { name: 'Close chart' }))
    expect(onClose).toHaveBeenCalled()
  })
})

describe('the bias bar (E74)', () => {
  const at = (t: number, bias: number, label: BiasPoint['label']): BiasPoint => ({
    t,
    bias,
    label,
    strength: Math.round(Math.abs(bias) * 100),
  })
  // the minute closing at T0 and the one closing at 30 s (in a test, minutes need not align)
  const minutes = [at(T0 - 60 * S, 0.62, 'Bullish'), at(T0 - 30 * S, -0.1, 'Neutral')]
  const segs = () => screen.queryAllByTestId('bias-seg')

  it('runs along the top, each minute coloured by its label, deeper the stronger', async () => {
    await show(pathOf(closed, { bias: minutes }))
    await waitFor(() => {
      expect(segs()).toHaveLength(2)
    })
    const [bull, neutral] = segs()
    // from its close to the next, snapped to the price points: 0-30 s, then 30-60 s
    expect([bull?.dataset.x0, bull?.dataset.x1, neutral?.dataset.x0, neutral?.dataset.x1]).toEqual([
      '0',
      '30',
      '30',
      '60',
    ])
    expect(bull?.className).toMatch(/bg-bull/)
    expect(neutral?.className).toMatch(/bg-neutral/)
    expect(Number(bull?.style.opacity)).toBeGreaterThan(Number(neutral?.style.opacity))
    expect(bull).toHaveAttribute('aria-label', 'Bias +0.62 Bullish · 62')
    expect(screen.getByTestId('trade-chart-notes')).toHaveTextContent('bias at each minute close')
  })

  it('tells the exact bias on hover', async () => {
    await show(pathOf(closed, { bias: [at(T0 - 60 * S, -0.48, 'Bearish')] }))
    const [seg] = await screen.findAllByTestId('bias-seg')
    if (!seg) throw new Error('no bar')
    expect(seg.className).toMatch(/bg-bear/)
    fireEvent.mouseEnter(seg)
    expect(screen.getByTestId('bias-bar-tip')).toHaveTextContent('Bias −0.48 Bearish · 48')
    expect(screen.getByTestId('bias-bar-tip').className).toMatch(/text-bear/)
    fireEvent.mouseLeave(seg)
    expect(screen.queryByTestId('bias-bar-tip')).toBeNull()
  })

  it('shows or hides from its box, and the pins move up without it', async () => {
    await show(
      pathOf(closed, { bias: minutes, hints: [{ ts: T0, hint: 'HOLD', reason: 'r', price: 1 }] }),
    )
    await screen.findAllByTestId('bias-seg')
    fireEvent.click(screen.getByRole('checkbox', { name: 'Bias' }))
    expect(segs()).toHaveLength(0)
    expect(screen.getByTestId('hint-pin').style.top).toBe('6px')
    expect(localStorage.getItem('tradedisha.tradeChartBias')).toBe('false')
  })

  it('stamps the bias when it has moved 0.10 from the last number stamped', async () => {
    const every10s = Array.from({ length: 19 }, (_, i) => ({ t: T0 + i * 10 * S, p: 100 + i }))
    await show(
      pathOf(closed, {
        points: every10s,
        end_ms: T0 + 180 * S,
        // closing at 0, 40, 80 and 120 s
        bias: [
          at(T0 - 60 * S, 0.4, 'Bullish'),
          at(T0 - 20 * S, 0.45, 'Bullish'),
          at(T0 + 20 * S, 0.5, 'Bullish'),
          at(T0 + 60 * S, 0.2, 'Neutral'),
        ],
      }),
    )
    await waitFor(() => {
      expect(screen.getAllByTestId('bias-stamp')).toHaveLength(3)
    })
    const stamps = screen.getAllByTestId('bias-stamp')
    expect(stamps.map((x) => [x.dataset.x, x.textContent])).toEqual([
      ['0', '+0.40'],
      ['80', '+0.50'], // 0.45 was too near 0.40
      ['120', '+0.20'],
    ])
    // drawn over the bar at full strength, never in the way of its hover
    expect(stamps[0]?.className).toMatch(/pointer-events-none/)
    expect(screen.getByTestId('trade-chart-notes')).toHaveTextContent('moved 0.10')
  })

  it('leaves out a stamp with no room beside the last one', async () => {
    // closing at 0 and 30 s: 30 px apart
    await show(
      pathOf(closed, {
        bias: [at(T0 - 60 * S, 0.2, 'Neutral'), at(T0 - 30 * S, 0.6, 'Bullish')],
      }),
    )
    await waitFor(() => {
      expect(segs()).toHaveLength(2)
    })
    expect(screen.getAllByTestId('bias-stamp').map((x) => x.textContent)).toEqual(['+0.20'])
  })

  it('says when no bias is recorded', async () => {
    await show(pathOf(closed))
    expect(screen.getByTestId('trade-chart-notes')).toHaveTextContent(
      'No bias is recorded for NIFTY at this time.',
    )
  })

  it('grows with the minutes that close while an open trade is shown', async () => {
    const open: PaperTradeOut = { ...trade, id: 'o4', entry_ts: T0 }
    useTradeStore.setState({ trades: [open] })
    await show(pathOf(open, { end_ms: T0 + 60 * S, bias: minutes.slice(0, 1) }))
    await waitFor(() => {
      expect(segs()).toHaveLength(1)
    })
    act(() => {
      useMarketStore.setState({ biasPoints: { NIFTY: [at(T0 - 30 * S, -0.7, 'Bearish')] } })
    })
    await waitFor(() => {
      expect(segs().map((x) => x.dataset.label)).toEqual(['Bullish', 'Bearish'])
    })
  })
})
