import { act, render, screen } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import type { ChartInterval, ChartOut } from '../../api/types'
import { chartKey, useMarketStore } from '../../state/store'

const chartProps = vi.hoisted(() => ({ last: null as Record<string, unknown> | null }))
vi.mock('../PriceChart/PriceChart', () => ({
  PriceChart: (p: Record<string, unknown>) => {
    chartProps.last = p
    return <div data-testid="price-chart" />
  },
}))

const { LiveIntervalChart, LiveMinuteChart } = await import('./Live')

const out = (interval: ChartInterval): ChartOut => ({
  name: 'GOLD',
  interval,
  candles: [{ t: 0, o: 1, h: 1, l: 1, c: 1, v: 1, synthetic: false, bv: 1, sv: 0 }],
  overlays: [],
  vol_candles: [],
})

describe('LiveIntervalChart', () => {
  beforeEach(() => {
    useMarketStore.setState({ chartBars: {} })
    chartProps.last = null
  })

  it('loads the chart once, then draws it with its bar size', async () => {
    const load = vi.fn((_: string, iv: ChartInterval) => Promise.resolve(out(iv)))
    render(
      <LiveIntervalChart
        name="GOLD"
        interval="30s"
        signals={[]}
        theme="dark"
        height={200}
        load={load}
      />,
    )
    expect(screen.getByTestId('interval-chart-loading')).toHaveTextContent('Loading…')
    await screen.findByTestId('price-chart')
    expect(load).toHaveBeenCalledTimes(1)
    expect(load.mock.calls[0]?.slice(0, 2)).toEqual(['GOLD', '30s'])
    expect(chartProps.last).toMatchObject({
      barMs: 30_000,
      barText: '30-second',
      dataKey: 'GOLD|30s',
    })
  })

  it('does not fetch a chart already loaded, and loads again after a reconnect clears it', async () => {
    useMarketStore.getState().loadChart(out('5m'))
    const load = vi.fn((_: string, iv: ChartInterval) => Promise.resolve(out(iv)))
    render(
      <LiveIntervalChart
        name="GOLD"
        interval="5m"
        signals={[]}
        theme="dark"
        height={200}
        load={load}
      />,
    )
    expect(screen.getByTestId('price-chart')).toBeInTheDocument()
    expect(load).not.toHaveBeenCalled()
    act(() => {
      useMarketStore.setState({ chartBars: {} })
    })
    await screen.findByTestId('price-chart')
    expect(load).toHaveBeenCalledTimes(1)
    expect(useMarketStore.getState().chartBars[chartKey('GOLD', '5m')]).toBeDefined()
  })

  it('tries a chart that failed again after a reconnect', async () => {
    const load = vi
      .fn<(name: string, iv: ChartInterval) => Promise<ChartOut>>()
      .mockRejectedValueOnce(new Error('502'))
      .mockImplementation((_, iv) => Promise.resolve(out(iv)))
    render(
      <LiveIntervalChart
        name="GOLD"
        interval="30s"
        signals={[]}
        theme="dark"
        height={200}
        load={load}
      />,
    )
    expect(await screen.findByRole('alert')).toHaveTextContent('502')
    act(() => {
      useMarketStore.setState((s) => ({ chartBars: {}, helloSeq: s.helloSeq + 1 })) // a hello
    })
    await screen.findByTestId('price-chart')
    expect(load).toHaveBeenCalledTimes(2)
  })

  it('says when the chart cannot be loaded', async () => {
    const load = vi.fn(() => Promise.reject(new Error('boom')))
    render(
      <LiveIntervalChart
        name="GOLD"
        interval="10s"
        signals={[]}
        theme="dark"
        height={200}
        load={load}
      />,
    )
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Could not load the 10-second chart: boom',
    )
  })
})

describe('a spot chart (E67)', () => {
  const spot = (interval: ChartInterval): ChartOut => ({ ...out(interval), name: 'XAUUSD' })
  beforeEach(() => {
    useMarketStore.setState({ chartBars: {}, biasPoints: {} })
    chartProps.last = null
  })

  it('loads at 1 m too, with no volume pane and the metal’s bias on hover', async () => {
    const bias = [{ t: 0, bias: 0.4, label: 'Bullish' as const, strength: 40 }]
    useMarketStore.setState({ biasPoints: { GOLDM: bias } })
    const load = vi.fn((_: string, iv: ChartInterval) => Promise.resolve(spot(iv)))
    render(
      <LiveIntervalChart
        name="XAUUSD"
        interval="1m"
        signals={[]}
        theme="dark"
        height={200}
        volume={false}
        biasOf="GOLDM"
        sessions
        load={load}
      />,
    )
    await screen.findByTestId('price-chart')
    expect(load.mock.calls[0]?.slice(0, 2)).toEqual(['XAUUSD', '1m'])
    expect(chartProps.last).toMatchObject({
      barMs: 60_000,
      dataKey: 'XAUUSD|1m',
      bias,
      sessions: true,
    })
    expect(chartProps.last).not.toHaveProperty('netVolume')
  })

  it('gives the bias bar the bias away from 1 m too (E75)', async () => {
    const bias = [{ t: 0, bias: -0.4, label: 'Bearish' as const, strength: 40 }]
    useMarketStore.setState({ biasPoints: { GOLD: bias } })
    useMarketStore.getState().loadChart(spot('5m'))
    render(
      <LiveIntervalChart
        name="XAUUSD"
        interval="5m"
        signals={[]}
        theme="dark"
        height={200}
        volume={false}
        biasOf="GOLD"
        biasBar
      />,
    )
    await screen.findByTestId('price-chart')
    expect(chartProps.last).toMatchObject({ bias, biasBar: true, barMs: 300_000 })
  })
})

describe('the bar still forming (E59)', () => {
  const c = (t: number, close: number) => ({
    t,
    o: close,
    h: close,
    l: close,
    c: close,
    v: 1,
    synthetic: false,
    bv: 1,
    sv: 0,
  })
  beforeEach(() => {
    useMarketStore.setState({ chartBars: {}, forming: {} })
    chartProps.last = null
  })

  it('draws the 1-minute chart with the minute in progress after the closed ones', () => {
    render(
      <LiveMinuteChart
        name="NIFTY"
        candles={[c(0, 1)]}
        overlays={[]}
        signals={[]}
        netVolume={[c(0, 5)]}
        dataKey="NIFTY"
        theme="dark"
      />,
    )
    expect(chartProps.last?.candles).toEqual([c(0, 1)])
    act(() => {
      useMarketStore.getState().applyForming([
        { name: 'NIFTY', interval: '1m', role: 'price', candle: c(60_000, 2) },
        { name: 'NIFTY', interval: '1m', role: 'vol', candle: c(60_000, 6) },
        { name: 'GOLD', interval: '1m', role: 'price', candle: c(60_000, 9) },
      ])
    })
    expect(chartProps.last?.candles).toEqual([c(0, 1), c(60_000, 2)])
    expect(chartProps.last?.netVolume).toEqual([c(0, 5), c(60_000, 6)])
  })

  it('adds the forming bar to a chart at another interval', async () => {
    useMarketStore.getState().loadChart(out('30s'))
    useMarketStore
      .getState()
      .applyForming([{ name: 'GOLD', interval: '30s', role: 'price', candle: c(30_000, 3) }])
    render(<LiveIntervalChart name="GOLD" interval="30s" signals={[]} theme="dark" height={200} />)
    await screen.findByTestId('price-chart')
    expect(chartProps.last?.candles).toEqual([...out('30s').candles, c(30_000, 3)])
  })
})
