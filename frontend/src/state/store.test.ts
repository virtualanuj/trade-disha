import type {
  BankOut,
  BiasOut,
  BullionChainOut,
  BullionMetalOut,
  CandleOut,
  FlowOut,
  HealthResponse,
  NewsOut,
  OverlayOut,
  ParametersOut,
  ResolvedIndexOut,
  SignalBriefOut,
  SignalOut,
} from '../api/types'
import { chartKey, useMarketStore } from './store'

const sig = (over: Partial<SignalOut>): SignalOut =>
  ({
    id: 's1',
    index: 'NIFTY',
    ts_fired: 1000,
    status: 'active',
    shadow: false,
    ...over,
  }) as SignalOut

describe('market store', () => {
  beforeEach(() => {
    useMarketStore.setState({ signals: {}, signalHistory: [], flow: {} })
  })

  it('never makes a shadow signal the active one, but keeps it in the history', () => {
    const { applySignal } = useMarketStore.getState()
    applySignal(sig({ id: 'live' }), [])
    applySignal(sig({ id: 'shadow', shadow: true, ts_fired: 2000 }), [])

    const s = useMarketStore.getState()
    expect(s.signals.NIFTY?.id).toBe('live')
    expect(s.signalHistory.map((x) => x.id)).toEqual(['shadow', 'live'])
  })

  it('a shadow signal ending does not clear the live one', () => {
    const { applySignal } = useMarketStore.getState()
    applySignal(sig({ id: 'live' }), [])
    applySignal(sig({ id: 'shadow', shadow: true, status: 'lapsed' }), [])

    expect(useMarketStore.getState().signals.NIFTY?.id).toBe('live')
  })

  it('refreshes the live levels of the waiting signal, and only that one', () => {
    const { applySignal, applySignalLive } = useMarketStore.getState()
    applySignal(sig({ id: 'a', live: null }), [])
    applySignalLive([
      sig({ id: 'a', live: { ltp: 160, target: 208, stop: 136 } }),
      sig({ id: 'gone', index: 'FINNIFTY', live: { ltp: 1, target: 2, stop: 0.5 } }),
    ])
    const s = useMarketStore.getState()
    expect(s.signals.NIFTY?.live).toEqual({ ltp: 160, target: 208, stop: 136 })
    expect(s.signals.FINNIFTY).toBeUndefined() // never brings back a signal that has ended
    expect(s.signalHistory[0]?.live).toBeNull() // history keeps what it had
  })

  it('takes today’s list from a hello without evidence; the card’s signal keeps its own', () => {
    const evidence = { group_scores: { trend: 0.6 } }
    const full = sig({ id: 'a', breakdown: evidence })
    const brief = Object.fromEntries(
      Object.entries(full).filter(([k]) => k !== 'breakdown'),
    ) as SignalBriefOut
    useMarketStore
      .getState()
      .applyHello(
        {} as HealthResponse,
        [{ index: 'NIFTY' } as ResolvedIndexOut],
        [],
        [],
        [],
        [],
        {} as ParametersOut,
        [full],
        [brief, { ...brief, id: 'ended', status: 'lapsed', ts_fired: 500 }],
        [],
        [],
        [],
        [],
      )
    const s = useMarketStore.getState()
    expect(s.signals.NIFTY?.breakdown).toEqual(evidence) // what the signal card reads
    expect(s.signalHistory.map((x) => x.id)).toEqual(['a', 'ended'])
    expect(s.signalHistory.every((x) => !('breakdown' in x))).toBe(true)
  })

  it('keeps a new signal’s evidence on the card only, not in the history', () => {
    const evidence = { group_scores: { trend: 0.6 } }
    useMarketStore.getState().applySignal(sig({ id: 'a', breakdown: evidence }), [])
    const s = useMarketStore.getState()
    expect(s.signals.NIFTY?.breakdown).toEqual(evidence)
    expect(s.signalHistory.map((x) => 'breakdown' in x)).toEqual([false])
  })

  it('keeps the latest order-flow reading per index', () => {
    const flow = { index: 'NIFTY', score: 0.2 } as FlowOut
    useMarketStore.getState().applyFlow(flow)
    useMarketStore.getState().applyFlow({ ...flow, index: 'FINNIFTY' })
    useMarketStore.getState().applyFlow({ ...flow, score: 0.5 })

    const s = useMarketStore.getState()
    expect(s.flow.NIFTY?.score).toBe(0.5)
    expect(s.flow.FINNIFTY?.score).toBe(0.2)
  })
})

describe('futures candles for net volume', () => {
  it('keeps the futures candles from frames, apart from the spot ones', () => {
    useMarketStore.setState({ candles: {}, futCandles: {} })
    const { applyCandle } = useMarketStore.getState()
    const k = (t: number) => ({ t, o: 1, h: 1, l: 1, c: 1, v: 5, synthetic: false, bv: 3, sv: 2 })
    applyCandle('NIFTY', 'spot', k(1))
    applyCandle('NIFTY', 'fut', k(1))
    applyCandle('NIFTY', 'fut', k(2))
    const s = useMarketStore.getState()
    expect(s.candles.NIFTY?.map((x) => x.t)).toEqual([1])
    expect(s.futCandles.NIFTY?.map((x) => x.t)).toEqual([1, 2])
  })
})

describe('bias per minute, for the chart hover (E63)', () => {
  const bias = (index: string, t: number, value: number) =>
    ({ index, minute_ts: t, bias: value, label: 'Neutral', strength: 5 }) as BiasOut
  const overlay = (t: number) => ({ t }) as OverlayOut

  it('takes today’s points from hello and the bullion candles, then adds each bias frame', () => {
    const s = useMarketStore.getState()
    s.applyHello(
      {} as HealthResponse,
      [{ index: 'NIFTY' } as ResolvedIndexOut],
      [],
      [],
      [
        {
          index: 'NIFTY',
          spot_key: 'k',
          candles: [],
          overlays: [],
          fut_candles: [],
          bias: [{ t: 1, bias: 0.4, label: 'Bullish', strength: 40 }],
        },
      ],
      [],
      {} as ParametersOut,
      [],
      [],
      [],
      [],
      [],
      [],
    )
    s.applyBullion({ metals: [], ratio: null, etfs: [] }, [
      {
        metal: 'GOLD',
        candles: [],
        overlays: [],
        bias: [{ t: 7, bias: -0.3, label: 'Bearish', strength: 30 }],
      },
    ])
    s.applyBias(bias('NIFTY', 2, 0.1), overlay(2))
    s.applyBias(bias('NIFTY', 2, 0.15), overlay(2)) // the same minute again: replaced
    s.applyBias(bias('GOLD', 8, 0.2), overlay(8))
    const after = useMarketStore.getState().biasPoints
    expect(after.NIFTY).toEqual([
      { t: 1, bias: 0.4, label: 'Bullish', strength: 40 },
      { t: 2, bias: 0.15, label: 'Neutral', strength: 5 },
    ])
    expect(after.GOLD?.map((p) => p.t)).toEqual([7, 8])
  })

  it('keeps the metals’ points when a bullion snapshot comes without candles', () => {
    const s = useMarketStore.getState()
    s.applyBullion({ metals: [], ratio: null, etfs: [] })
    expect(useMarketStore.getState().biasPoints.GOLD?.map((p) => p.t)).toEqual([7, 8])
  })
})

describe('bullion in the store', () => {
  const metal = { metal: 'GOLD' } as BullionMetalOut

  beforeEach(() => {
    useMarketStore.setState({
      selectedIndex: 'NIFTY',
      instruments: [{ index: 'NIFTY' } as ResolvedIndexOut],
      bullion: null,
      bullionCandles: {},
      bullionOverlays: {},
    })
  })

  it('keeps a metal tab selected across a hello', () => {
    const s = useMarketStore.getState()
    s.selectIndex('GOLD')
    s.applyHello(
      {} as HealthResponse,
      [{ index: 'NIFTY' } as ResolvedIndexOut],
      [],
      [],
      [],
      [],
      {} as ParametersOut,
      [],
      [],
      [],
      [],
      [],
      [],
    )
    s.applyBullion({ metals: [metal], ratio: null, etfs: [] }, [
      { metal: 'GOLD', candles: [{ t: 1 } as CandleOut], overlays: [], bias: [] },
    ])
    const after = useMarketStore.getState()
    expect(after.selectedIndex).toBe('GOLD')
    expect(after.bullionCandles.GOLD).toHaveLength(1)
  })

  it('leaves a metal tab when that metal is not loaded (E32)', () => {
    const s = useMarketStore.getState()
    s.selectIndex('SILVER')
    s.applyBullion({ metals: [metal], ratio: null, etfs: [] })
    expect(useMarketStore.getState().selectedIndex).toBe('NIFTY')
  })

  it('adds closed candles, replacing one for the same minute', () => {
    const s = useMarketStore.getState()
    const c = (t: number, close: number) => ({ t, c: close }) as CandleOut
    const o = (t: number) => ({ t, vwap: 1 }) as OverlayOut
    s.applyBullionCandle('GOLD', c(1, 10), o(1))
    s.applyBullionCandle('GOLD', c(1, 11), o(1))
    s.applyBullionCandle('GOLD', c(2, 12), o(2))
    expect(useMarketStore.getState().bullionCandles.GOLD?.map((x) => x.c)).toEqual([11, 12])
  })

  it('keeps the latest headlines as sent', () => {
    const news: NewsOut = {
      status: 'ok',
      error: null,
      fetched_at: 5,
      stock_indices: {},
      items: [{ heading: 'H', summary: null, link: null, published_ts: 1, symbols: ['SBIN'] }],
    }
    useMarketStore.getState().applyNews(news)
    expect(useMarketStore.getState().news).toBe(news)
  })

  it('keeps the latest paper bank from a bank frame', () => {
    const bank = { opening_balance: 100, available: 100, blocked: 0 } as BankOut
    useMarketStore.getState().applyBank(bank)
    expect(useMarketStore.getState().bank).toBe(bank)
    const after = { ...bank, available: 40, blocked: 60 }
    useMarketStore.getState().applyBank(after)
    expect(useMarketStore.getState().bank?.available).toBe(40)
  })
})

describe('the chart at other intervals (E27)', () => {
  const bar = (t: number, c = 1) => ({
    t,
    o: c,
    h: c,
    l: c,
    c,
    v: 0,
    synthetic: false,
    bv: null,
    sv: null,
  })
  const line = (t: number) => ({
    t,
    ema_fast: 1,
    ema_slow: null,
    vwap: null,
    supertrend: null,
    supertrend_dir: 0,
  })
  const loaded = () => {
    useMarketStore.getState().loadChart({
      name: 'NIFTY',
      interval: '10s',
      candles: [bar(0), bar(10_000)],
      overlays: [line(0), line(10_000)],
      vol_candles: [bar(0)],
    })
  }
  const series = () => useMarketStore.getState().chartBars[chartKey('NIFTY', '10s')]

  it('ignores a bar for a chart not loaded', () => {
    useMarketStore.setState({ chartBars: {} })
    useMarketStore.getState().applyChartBar({
      name: 'NIFTY',
      interval: '10s',
      role: 'price',
      candle: bar(20_000),
      overlay: line(20_000),
    })
    expect(series()).toBeUndefined()
  })

  const priceBar = (t: number) => ({
    name: 'NIFTY',
    interval: '10s' as const,
    role: 'price' as const,
    candle: bar(t),
    overlay: line(t),
  })
  const fetched = {
    name: 'NIFTY',
    interval: '10s' as const,
    candles: [bar(0), bar(10_000)],
    overlays: [line(0), line(10_000)],
    vol_candles: [],
  }

  it('keeps a bar that closes while the chart is being fetched', () => {
    useMarketStore.setState({ chartBars: {} })
    const s = useMarketStore.getState()
    const token = s.beginChart(chartKey('NIFTY', '10s'))
    s.applyChartBar(priceBar(20_000)) // arrives before the fetched bars do
    s.loadChart(fetched, token)
    expect(series()?.candles.map((c) => c.t)).toEqual([0, 10_000, 20_000])
    expect(series()?.overlays.map((o) => o.t)).toEqual([0, 10_000, 20_000])
  })

  it('drops a fetch a reconnect has overtaken, and counts each hello', () => {
    useMarketStore.setState({ chartBars: {} })
    const s = useMarketStore.getState()
    const token = s.beginChart(chartKey('NIFTY', '10s'))
    const seq = useMarketStore.getState().helloSeq
    s.applyHello(
      {} as HealthResponse,
      [],
      [],
      [],
      [],
      [],
      {} as ParametersOut,
      [],
      [],
      [],
      [],
      [],
      [],
    )
    expect(useMarketStore.getState().helloSeq).toBe(seq + 1)
    s.loadChart(fetched, token) // its bars are from before the reconnect
    expect(series()).toBeUndefined()
  })

  it('stops holding bars for a fetch given up', () => {
    useMarketStore.setState({ chartBars: {} })
    const s = useMarketStore.getState()
    const key = chartKey('NIFTY', '10s')
    s.endChart(key, s.beginChart(key))
    s.applyChartBar(priceBar(20_000))
    expect(useMarketStore.getState().chartLoading[key]).toBeUndefined()
  })

  it('appends price bars with their line, and volume bars apart', () => {
    loaded()
    const s = useMarketStore.getState()
    s.applyChartBar({
      name: 'NIFTY',
      interval: '10s',
      role: 'price',
      candle: bar(20_000),
      overlay: line(20_000),
    })
    s.applyChartBar({
      name: 'NIFTY',
      interval: '10s',
      role: 'vol',
      candle: bar(10_000),
      overlay: null,
    })
    expect(series()?.candles.map((c) => c.t)).toEqual([0, 10_000, 20_000])
    expect(series()?.overlays.map((o) => o.t)).toEqual([0, 10_000, 20_000])
    expect(series()?.vol.map((c) => c.t)).toEqual([0, 10_000])
  })

  it('replaces a repeat of the last bar and drops an older one', () => {
    loaded()
    const s = useMarketStore.getState()
    s.applyChartBar({
      name: 'NIFTY',
      interval: '10s',
      role: 'price',
      candle: bar(10_000, 5),
      overlay: null,
    })
    s.applyChartBar({
      name: 'NIFTY',
      interval: '10s',
      role: 'price',
      candle: bar(0, 9),
      overlay: null,
    })
    expect(series()?.candles.map((c) => [c.t, c.c])).toEqual([
      [0, 1],
      [10_000, 5],
    ])
  })

  it('keeps each interval and chart apart', () => {
    loaded()
    useMarketStore.getState().applyChartBar({
      name: 'NIFTY',
      interval: '30s',
      role: 'price',
      candle: bar(30_000),
      overlay: null,
    })
    expect(useMarketStore.getState().chartBars[chartKey('NIFTY', '30s')]).toBeUndefined()
    expect(series()?.candles).toHaveLength(2)
  })
})

describe('MCX options in the store (E53)', () => {
  it('keeps each metal’s chain from the hello and from a frame', () => {
    const silver = { metal: 'SILVER', rows: [] } as unknown as BullionChainOut
    const s = useMarketStore.getState()
    s.applyBullionChains([silver])
    expect(useMarketStore.getState().bullionChains).toEqual({ SILVER: silver })
    s.applyBullionChains([])
    expect(useMarketStore.getState().bullionChains).toEqual({})
  })
})

describe('forming bars (E59)', () => {
  const candle = (t: number, c: number): CandleOut => ({
    t,
    o: c,
    h: c,
    l: c,
    c,
    v: 0,
    synthetic: false,
    bv: null,
    sv: null,
  })
  const forming = () => useMarketStore.getState().forming

  it('keeps each chart’s open bars by chart and role, the newest frame replacing the last', () => {
    const s = useMarketStore.getState()
    s.applyForming([
      { name: 'NIFTY', interval: '1m', role: 'price', candle: candle(60_000, 100) },
      { name: 'NIFTY', interval: '1m', role: 'vol', candle: candle(60_000, 101) },
      { name: 'GOLD', interval: '5m', role: 'price', candle: candle(0, 135_000) },
    ])
    expect(forming()[chartKey('NIFTY', '1m')]?.price?.c).toBe(100)
    expect(forming()[chartKey('NIFTY', '1m')]?.vol?.c).toBe(101)
    expect(forming()[chartKey('GOLD', '5m')]?.price?.c).toBe(135_000)
    s.applyForming([{ name: 'NIFTY', interval: '1m', role: 'price', candle: candle(60_000, 99) }])
    expect(forming()[chartKey('NIFTY', '1m')]).toEqual({ price: candle(60_000, 99) })
    expect(forming()[chartKey('GOLD', '5m')]).toBeUndefined()
  })

  it('a reconnect forgets them', () => {
    const s = useMarketStore.getState()
    s.applyForming([{ name: 'NIFTY', interval: '1m', role: 'price', candle: candle(0, 1) }])
    s.applyHello(
      {} as HealthResponse,
      [],
      [],
      [],
      [],
      [],
      {} as ParametersOut,
      [],
      [],
      [],
      [],
      [],
      [],
    )
    expect(forming()).toEqual({})
  })
})
