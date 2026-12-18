import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'

import type { BiasPoint, CandleOut } from '../../api/types'

/** the chart's crosshair listener, caught from the stub below, to move the mouse by hand */
const crosshair = vi.hoisted(() => ({ move: null as ((p: unknown) => void) | null }))

// jsdom has no canvas: a stub with the calls PriceChart makes
vi.mock('lightweight-charts', () => {
  const series = () => ({ setData: vi.fn(), update: vi.fn(), attachPrimitive: vi.fn() })
  return {
    CandlestickSeries: 'candles',
    HistogramSeries: 'histogram',
    LineSeries: 'line',
    ColorType: { Solid: 'solid' },
    CrosshairMode: { Normal: 0 },
    LineStyle: { Dashed: 2 },
    createSeriesMarkers: () => ({ setMarkers: vi.fn() }),
    createChart: () => ({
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
    }),
  }
})

const { PriceChart } = await import('./PriceChart')

const IST_S = 5.5 * 3600
const M = 60_000
const candle = (t: number): CandleOut => ({
  t,
  o: 1,
  h: 1,
  l: 1,
  c: 1,
  v: 0,
  synthetic: false,
  bv: null,
  sv: null,
})
const point: BiasPoint = { t: 10 * M, bias: 0.42, label: 'Bullish', strength: 42 }

/** the crosshair over the bar starting at `ms` (the chart's axis is shifted to IST) */
function hover(ms: number | undefined) {
  act(() => {
    crosshair.move?.(
      ms === undefined ? { time: undefined } : { time: ms / 1000 + IST_S, point: { x: 40, y: 30 } },
    )
  })
}

describe('PriceChart: the bias on hover (E63)', () => {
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

describe('PriceChart: the bias bar (E75)', () => {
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
