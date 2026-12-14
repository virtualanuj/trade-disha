import { act, render, screen } from '@testing-library/react'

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
      timeScale: () => ({ fitContent: vi.fn() }),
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
