import { act, fireEvent, render, screen } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import type { ChartInterval, ChartOut } from '../../api/types'
import { chartKey, useMarketStore } from '../../state/store'
import { makeCandle } from '../../test/fixtures'
import { PriceChart } from '../../test/PriceChart'

vi.mock('../PriceChart/PriceChart', () => import('../../test/PriceChart'))

const { LiveIntervalChart, LiveMinuteChart } = await import('./Live')

/** what the chart was last drawn with */
const lastDrawn = () => PriceChart.mock.lastCall?.[0]

const out = (interval: ChartInterval): ChartOut => ({
  name: 'GOLD',
  interval,
  candles: [makeCandle({ t: 0, v: 1, bv: 1, sv: 0 })],
  overlays: [],
  vol_candles: [],
})

describe('LiveIntervalChart', () => {
  beforeEach(() => {
    useMarketStore.setState({ chartBars: {} })
    PriceChart.mockClear()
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
    expect(lastDrawn()).toMatchObject({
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

  it('loads a chart that failed again on Retry', async () => {
    const load = vi
      .fn((_: string, iv: ChartInterval) => Promise.resolve(out(iv)))
      .mockRejectedValueOnce(new Error('boom'))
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
    await screen.findByRole('alert')
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }))
    expect(screen.getByTestId('interval-chart-loading')).toHaveTextContent('Loading…')
    await screen.findByTestId('price-chart')
    expect(load).toHaveBeenCalledTimes(2)
  })
})

describe('a spot chart', () => {
  const spot = (interval: ChartInterval): ChartOut => ({ ...out(interval), name: 'XAUUSD' })
  beforeEach(() => {
    useMarketStore.setState({ chartBars: {}, biasPoints: {} })
    PriceChart.mockClear()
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
    expect(lastDrawn()).toMatchObject({
      barMs: 60_000,
      dataKey: 'XAUUSD|1m',
      bias,
      sessions: true,
    })
    expect(lastDrawn()).not.toHaveProperty('netVolume')
  })

  it('gives the bias bar the bias away from 1 m too', async () => {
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
    expect(lastDrawn()).toMatchObject({ bias, biasBar: true, barMs: 300_000 })
  })
})

describe('the bar still forming', () => {
  const c = (t: number, close: number) =>
    makeCandle({ t, o: close, h: close, l: close, c: close, v: 1, bv: 1, sv: 0 })
  beforeEach(() => {
    useMarketStore.setState({ chartBars: {}, forming: {} })
    PriceChart.mockClear()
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
    expect(lastDrawn()?.candles).toEqual([c(0, 1)])
    act(() => {
      useMarketStore.getState().applyForming([
        { name: 'NIFTY', interval: '1m', role: 'price', candle: c(60_000, 2) },
        { name: 'NIFTY', interval: '1m', role: 'vol', candle: c(60_000, 6) },
        { name: 'GOLD', interval: '1m', role: 'price', candle: c(60_000, 9) },
      ])
    })
    expect(lastDrawn()?.candles).toEqual([c(0, 1), c(60_000, 2)])
    expect(lastDrawn()?.netVolume).toEqual([c(0, 5), c(60_000, 6)])
  })

  it('adds the forming bar to a chart at another interval', async () => {
    useMarketStore.getState().loadChart(out('30s'))
    useMarketStore
      .getState()
      .applyForming([{ name: 'GOLD', interval: '30s', role: 'price', candle: c(30_000, 3) }])
    render(<LiveIntervalChart name="GOLD" interval="30s" signals={[]} theme="dark" height={200} />)
    await screen.findByTestId('price-chart')
    expect(lastDrawn()?.candles).toEqual([...out('30s').candles, c(30_000, 3)])
  })
})
