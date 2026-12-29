import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import type { Mock } from 'vitest'

import type { BiasPoint, CandleOut, OverlayOut } from '../../api/types'
import { makeCandle, makeSignal } from '../../test/fixtures'

/** the chart's crosshair listener, caught from the stub below, to move the mouse by hand */
const crosshair = vi.hoisted(() => ({ move: null as ((p: unknown) => void) | null }))

/** a series the stub made, with what it was given */
interface Drawn {
  kind: string
  setData: Mock<(data: unknown[]) => void>
  update: Mock<(bar: unknown) => void>
  /** the level lines on it now */
  levels: { price: number; title: string }[]
}

/** every chart built, newest last: its series in the order they were added, and its markers */
const built = vi.hoisted(() => ({
  charts: [] as { series: Drawn[] }[],
  markers: [] as Mock<(markers: unknown[]) => void>[],
}))

// jsdom has no canvas: a stub with the calls PriceChart makes, which keeps what it was given
vi.mock('lightweight-charts', () => {
  const series = (kind: string) => {
    const made = {
      kind,
      setData: vi.fn<(data: unknown[]) => void>(),
      update: vi.fn<(bar: unknown) => void>(),
      attachPrimitive: vi.fn(),
      createPriceLine: (l: { price: number; title: string }) => {
        const line = { price: l.price, title: l.title }
        made.levels.push(line)
        return line
      },
      removePriceLine: (line: { price: number; title: string }) => {
        made.levels.splice(made.levels.indexOf(line), 1)
      },
      levels: [] as { price: number; title: string }[],
    }
    built.charts[built.charts.length - 1]?.series.push(made)
    return made
  }
  return {
    CandlestickSeries: 'candles',
    HistogramSeries: 'histogram',
    LineSeries: 'line',
    ColorType: { Solid: 'solid' },
    CrosshairMode: { Normal: 0 },
    LineStyle: { Dashed: 2 },
    createSeriesMarkers: () => {
      const setMarkers = vi.fn<(markers: unknown[]) => void>()
      built.markers.push(setMarkers)
      return { setMarkers }
    },
    createChart: () => {
      built.charts.push({ series: [] })
      return {
        addSeries: series,
        panes: () => [],
        // a bar is drawn at x = its minutes since 0 × 10 px (the axis is shifted to IST), 10 px
        // apart
        timeScale: () => ({
          fitContent: vi.fn(),
          timeToCoordinate: (t: number) => ((t - 5.5 * 3600) / 60) * 10,
          options: () => ({ barSpacing: 10 }),
          subscribeVisibleLogicalRangeChange: vi.fn(),
          unsubscribeVisibleLogicalRangeChange: vi.fn(),
          subscribeSizeChange: vi.fn(),
          unsubscribeSizeChange: vi.fn(),
        }),
        priceScale: () => ({ width: () => 60 }),
        subscribeCrosshairMove: (f: (p: unknown) => void) => {
          crosshair.move = f
        },
        unsubscribeCrosshairMove: vi.fn(),
        remove: vi.fn(),
      }
    },
  }
})

const { PriceChart } = await import('./PriceChart')

const IST_S = 5.5 * 3600
const M = 60_000
const candle = (t: number) => makeCandle({ t })
const point: BiasPoint = { t: 10 * M, bias: 0.42, label: 'Bullish', strength: 42 }

/** the crosshair over the bar starting at `ms` (the chart's axis is shifted to IST) */
function hover(ms: number | undefined) {
  act(() => {
    crosshair.move?.(
      ms === undefined ? { time: undefined } : { time: ms / 1000 + IST_S, point: { x: 40, y: 30 } },
    )
  })
}

describe('PriceChart: the bias on hover', () => {
  it('shows the hovered minute’s bias by the cursor, and nothing for a minute without one', () => {
    render(
      <PriceChart
        candles={[candle(10 * M), candle(11 * M)]}
        overlays={[]}
        dataKey="NIFTY"
        theme="dark"
        bias={[point]}
      />,
    )
    expect(screen.queryByTestId('bias-tooltip')).toBeNull()

    hover(10 * M)
    const tip = screen.getByTestId('bias-tooltip')
    expect(tip).toHaveTextContent('Bias +0.42 Bullish · 42')
    expect(tip).toHaveStyle({ left: '52px', top: '42px' })

    hover(11 * M)
    expect(screen.queryByTestId('bias-tooltip')).toBeNull()

    hover(10 * M)
    hover(undefined) // the mouse leaves the chart
    expect(screen.queryByTestId('bias-tooltip')).toBeNull()
  })

  it('shows none on a chart given no bias (the other intervals)', () => {
    render(<PriceChart candles={[candle(10 * M)]} overlays={[]} dataKey="NIFTY" theme="dark" />)
    hover(10 * M)
    expect(screen.queryByTestId('bias-tooltip')).toBeNull()
  })
})

describe('PriceChart: the bias bar', () => {
  const S = 1_000
  const at = (t: number, bias: number, label: BiasPoint['label']): BiasPoint => ({
    t,
    bias,
    label,
    strength: Math.round(Math.abs(bias) * 100),
  })
  const segs = () => screen.queryAllByTestId('bias-seg')
  const bias = [
    at(10 * M, 0.42, 'Bullish'),
    at(11 * M, -0.05, 'Neutral'),
    at(15 * M, -0.6, 'Bearish'),
  ]

  it('runs along the top, each minute over its bar, coloured by its bias', async () => {
    const minutes = [10, 11, 12, 13, 14, 15].map((m) => candle(m * M))
    render(
      <PriceChart
        candles={minutes}
        overlays={[]}
        dataKey="NIFTY"
        theme="dark"
        bias={bias}
        biasBar
      />,
    )
    await waitFor(() => {
      expect(segs()).toHaveLength(3)
    })
    // a bar centred on its minute's x, as wide as the spacing; none for 12 to 14
    expect(segs().map((x) => [x.dataset.x0, x.dataset.x1, x.dataset.label])).toEqual([
      ['95', '105', 'Bullish'],
      ['105', '115', 'Neutral'],
      ['145', '155', 'Bearish'],
    ])
    expect(segs()[0]?.className).toMatch(/bg-bull/)
    // stamped where it moved 0.10, with room: 0.42 at 95, not −0.05 10 px on, −0.60 at 145
    expect(screen.getAllByTestId('bias-stamp').map((x) => x.textContent)).toEqual([
      '+0.42',
      '−0.60',
    ])
    // kept off the right price scale
    expect(screen.getByTestId('bias-bar-plot')).toHaveStyle({ right: '60px' })
    const bear = segs()[2]
    if (!bear) throw new Error('no bearish stretch')
    fireEvent.mouseEnter(bear)
    expect(screen.getByTestId('bias-bar-tip')).toHaveTextContent('Bias −0.60 Bearish · 60')
  })

  it('spans the bars inside a minute on a 10-second chart, with no bias by the cursor', async () => {
    const tens = Array.from({ length: 12 }, (_, i) => candle(10 * M + i * 10 * S))
    render(
      <PriceChart
        candles={tens}
        overlays={[]}
        dataKey="NIFTY-10s"
        theme="dark"
        bias={bias}
        biasBar
        barMs={10 * S}
      />,
    )
    await waitFor(() => {
      expect(segs()).toHaveLength(2)
    })
    // 10:00 to 10:50 then 11:00 to 11:50, at 10 px a minute here
    const xs = segs().map((x) => [Number(x.dataset.x0), Number(x.dataset.x1)])
    expect(xs[0]?.[0]).toBe(95)
    expect(xs[0]?.[1]).toBeCloseTo(100 + (50 / 60) * 10 + 5)
    expect(xs[1]?.[0]).toBe(105)
    expect(xs[1]?.[1]).toBeCloseTo(110 + (50 / 60) * 10 + 5)
    hover(10 * M)
    expect(screen.queryByTestId('bias-tooltip')).toBeNull() // the hover is the 1-minute chart's
  })

  it('gives a 5-minute bar the newest minute in it', async () => {
    render(
      <PriceChart
        candles={[candle(10 * M), candle(15 * M)]}
        overlays={[]}
        dataKey="NIFTY-5m"
        theme="dark"
        bias={bias}
        biasBar
        barMs={5 * M}
      />,
    )
    await waitFor(() => {
      expect(segs().map((x) => x.dataset.label)).toEqual(['Neutral', 'Bearish'])
    })
  })

  it('is not drawn when turned off', async () => {
    render(
      <PriceChart
        candles={[candle(10 * M)]}
        overlays={[]}
        dataKey="NIFTY"
        theme="dark"
        bias={bias}
      />,
    )
    await act(async () => {
      await new Promise((r) => requestAnimationFrame(r))
    })
    expect(screen.queryByTestId('bias-bar')).toBeNull()
  })
})

describe('PriceChart: what it gives the chart', () => {
  beforeEach(() => {
    built.charts.length = 0
    built.markers.length = 0
  })

  /** the chart on screen (the last built): its candles, its four lines, its volume bars */
  const now = () => {
    const made = built.charts[built.charts.length - 1]?.series ?? []
    const of = (kind: string) => made.filter((x) => x.kind === kind)
    return { candles: of('candles')[0], lines: of('line'), volume: of('histogram')[0] }
  }
  /** how often a series was given all its data, and one bar, since the last `forget` */
  const calls = (x: ReturnType<typeof now>['candles']) => ({
    whole: x?.setData.mock.calls.length ?? 0,
    bar: x?.update.mock.calls.length ?? 0,
  })
  const forget = () => {
    for (const x of built.charts.flatMap((c) => c.series)) {
      x.setData.mockClear()
      x.update.mockClear()
    }
  }
  const line = (t: number): OverlayOut => ({
    t,
    ema_fast: 1,
    ema_slow: 2,
    vwap: 3,
    supertrend: 4,
    supertrend_dir: 1,
  })
  const chart = (candles: CandleOut[], overlays: OverlayOut[], key = 'NIFTY') => (
    <PriceChart candles={candles} overlays={overlays} dataKey={key} theme="dark" />
  )
  const two = [candle(10 * M), candle(11 * M)]

  it.each([
    [
      'one bar more: the bar before gets its close, the new one is added',
      [...two, candle(12 * M)],
      0,
      2,
    ],
    ['its last bar moved: that bar alone', [candle(10 * M), makeCandle({ t: 11 * M, c: 5 })], 0, 1],
    ['fewer bars: all of them', [candle(11 * M)], 1, 0],
    ['bars it never drew, as many as before: all of them', [candle(13 * M), candle(14 * M)], 1, 0],
  ])('draws %s', (_, next, whole, bar) => {
    const { rerender } = render(
      chart(
        two,
        two.map((c) => line(c.t)),
      ),
    )
    expect(calls(now().candles)).toEqual({ whole: 1, bar: 0 })
    expect(now().lines.map(calls)).toEqual(Array(4).fill({ whole: 1, bar: 0 }))
    forget()
    rerender(
      chart(
        next,
        next.map((c) => line(c.t)),
      ),
    )
    expect(calls(now().candles)).toEqual({ whole, bar })
    // each line follows the same rule; it has no forming bar to close, so one point at most
    expect(now().lines.map(calls)).toEqual(Array(4).fill({ whole, bar: Math.min(bar, 1) }))
  })

  it('draws another market’s bars whole, whatever their times', () => {
    const { rerender } = render(chart(two, []))
    forget()
    rerender(chart([...two, candle(12 * M)], [], 'GOLD'))
    expect(calls(now().candles)).toEqual({ whole: 1, bar: 0 })
  })

  it('marks the levels it is given across the candles, and takes them off again', () => {
    const levels = [
      { price: 105, title: 'Prev high' },
      { price: 95, title: 'Prev low' },
    ]
    const props = {
      candles: [candle(10 * M)],
      overlays: [],
      dataKey: 'share',
      theme: 'dark' as const,
    }
    const { rerender } = render(<PriceChart {...props} levels={levels} />)
    const candles = built.charts[built.charts.length - 1]?.series[0]
    expect(candles?.levels).toEqual(levels)
    rerender(<PriceChart {...props} levels={[{ price: 101, title: 'Prev close' }]} />)
    expect(candles?.levels).toEqual([{ price: 101, title: 'Prev close' }])
    rerender(<PriceChart {...props} />)
    expect(candles?.levels).toEqual([])
  })

  it('names its lines as it is told, and not the ones it has none of', () => {
    render(
      <PriceChart
        candles={[candle(10 * M)]}
        overlays={[]}
        dataKey="share"
        theme="dark"
        lineNames={{ fast: 'Short avg', slow: 'Long avg', vwap: null, supertrend: null }}
      />,
    )
    expect(screen.getByText('Short avg')).toBeInTheDocument()
    expect(screen.queryByText('VWAP')).toBeNull()
    expect(screen.queryByText('Supertrend')).toBeNull()
  })

  it('leaves the lines alone on a chart that has none', () => {
    const { rerender } = render(chart(two, []))
    forget()
    rerender(chart([...two, candle(12 * M)], []))
    expect(calls(now().candles)).toEqual({ whole: 0, bar: 2 })
    expect(now().lines.map(calls)).toEqual(Array(4).fill({ whole: 0, bar: 0 }))
  })

  it('clears the lines when a chart that had them gets a series without', () => {
    const { rerender } = render(
      chart(
        two,
        two.map((c) => line(c.t)),
      ),
    )
    forget()
    rerender(chart(two, [], 'RELIANCE'))
    expect(now().lines.map((x) => x.setData.mock.lastCall?.[0])).toEqual(Array(4).fill([]))
  })

  it('fills the chart it builds anew for a volume pane, bars and arrows', () => {
    const signals = [makeSignal({ minute_ts: 10 * M })]
    const draw = (netVolume?: CandleOut[]) => (
      <PriceChart
        candles={two}
        overlays={[]}
        signals={signals}
        dataKey="NIFTY"
        theme="dark"
        {...(netVolume ? { netVolume } : {})}
      />
    )
    const { rerender } = render(draw())
    expect(now().volume).toBeUndefined()
    rerender(draw([makeCandle({ t: 10 * M, v: 5, bv: 4, sv: 1 })]))
    expect(built.charts).toHaveLength(2)
    expect(now().volume?.setData).toHaveBeenCalledTimes(1)
    expect(now().candles?.setData.mock.lastCall?.[0]).toHaveLength(2)
    expect(built.markers[1]?.mock.lastCall?.[0]).toHaveLength(1)
  })

  it('gives the volume pane only its last bar as that bar moves, and all when the data is another’s', () => {
    const vol = (t: number, bv: number) => makeCandle({ t: t * M, v: 10, bv, sv: 1 })
    const draw = (netVolume: CandleOut[], dataKey = 'INFY') => (
      <PriceChart
        candles={two}
        overlays={[]}
        signals={[]}
        dataKey={dataKey}
        theme="dark"
        netVolume={netVolume}
      />
    )
    const { rerender } = render(draw([vol(10, 2), vol(11, 3)]))
    expect(calls(now().volume)).toEqual({ whole: 1, bar: 0 })
    forget()
    rerender(draw([vol(10, 2), vol(11, 5)])) // the open minute moved
    expect(calls(now().volume)).toEqual({ whole: 0, bar: 1 })
    forget()
    rerender(draw([vol(10, 2), vol(11, 6), vol(12, 1)])) // one added: the one before gets its last
    expect(calls(now().volume)).toEqual({ whole: 0, bar: 2 })
    forget()
    rerender(draw([vol(10, 2), vol(11, 6), vol(12, 1)], 'TCS')) // another share's
    expect(calls(now().volume)).toEqual({ whole: 1, bar: 0 })
    forget()
    rerender(draw([vol(12, 1)], 'TCS')) // shorter: replaced
    expect(calls(now().volume)).toEqual({ whole: 1, bar: 0 })
  })

  it('places no bias bar, bar after bar, on a chart without one', () => {
    const frames = vi.spyOn(window, 'requestAnimationFrame')
    const { rerender } = render(chart(two, []))
    frames.mockClear()
    rerender(chart([...two, candle(12 * M)], []))
    rerender(chart([...two, candle(12 * M), candle(13 * M)], []))
    expect(frames).not.toHaveBeenCalled()
    frames.mockRestore()
  })
})
