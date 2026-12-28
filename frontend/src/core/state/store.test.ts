import type { SignalBriefOut, SignalOut } from '../api/types'
import { applyHello } from '../api/ws'
import { APP } from '../../apps/full'
import {
  makeCandle,
  makeHeadline,
  makeHello,
  makeNews,
  makeOverlay,
  makeQuote,
  makeSignal,
  makeLiveLevels,
} from '../test/fixtures'
import { resetStores } from '../../apps/test/modules'
import { chartKey, useMarketStore } from './store'

/** a hello as the socket applies it: core's part, each module's, then the open tab */
const hello = (over: Parameters<typeof makeHello>[0] = {}) => {
  applyHello(makeHello(over), APP.modules)
}

const sig = (over: Partial<SignalOut>) => makeSignal({ ts_fired: 1000, ...over })

describe('market store', () => {
  beforeEach(() => {
    resetStores()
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
      sig({ id: 'a', live: makeLiveLevels() }),
      sig({
        id: 'gone',
        index: 'FINNIFTY',
        live: makeLiveLevels({ ltp: 1, target: 2, stop: 0.5 }),
      }),
    ])
    const s = useMarketStore.getState()
    expect(s.signals.NIFTY?.live).toEqual(makeLiveLevels())
    expect(s.signals.FINNIFTY).toBeUndefined() // never brings back a signal that has ended
    expect(s.signalHistory[0]?.live).toBeNull() // history keeps what it had
  })

  it('takes today’s list from a hello without evidence; the card’s signal keeps its own', () => {
    const evidence = { group_scores: { trend: 0.6 } }
    const full = sig({ id: 'a', breakdown: evidence })
    const brief = Object.fromEntries(
      Object.entries(full).filter(([k]) => k !== 'breakdown'),
    ) as SignalBriefOut
    hello({
      signals_active: [full],
      signals_today: [brief, { ...brief, id: 'ended', status: 'lapsed', ts_fired: 500 }],
    })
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
})

describe('headlines in the store', () => {
  it('keeps the latest headlines as sent', () => {
    const news = makeNews([makeHeadline()])
    useMarketStore.getState().applyNews(news)
    expect(useMarketStore.getState().news).toBe(news)
  })
})

describe('the chart at other intervals', () => {
  const bar = (t: number, c = 1) => makeCandle({ t, o: c, h: c, l: c, c })
  const line = (t: number) => makeOverlay({ t, ema_fast: 1 })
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
    hello()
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

describe('forming bars', () => {
  const candle = (t: number, c: number) => makeCandle({ t, o: c, h: c, l: c, c })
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
    hello()
    expect(forming()).toEqual({})
  })
})

describe('a write that changes nothing', () => {
  beforeEach(() => {
    resetStores()
  })

  it('wakes no reader: the same tabs, a tab still offered, a live level for no active signal', () => {
    const s = useMarketStore.getState()
    s.setTabs('bullion', ['GOLD', 'SILVER'])
    s.selectIndex('GOLD')
    const woken = vi.fn()
    const stop = useMarketStore.subscribe(woken)
    s.setTabs('bullion', ['GOLD', 'SILVER'])
    s.settleTab()
    s.applySignalLive([sig({ id: 'gone', index: 'NIFTY' })])
    stop()
    expect(woken).not.toHaveBeenCalled()
  })

  it('keeps the quotes that did not move, and wakes no reader when none did', () => {
    const s = useMarketStore.getState()
    const quotes = (ltp: number) => [makeQuote({ name: 'A', ltp }), makeQuote({ name: 'B' })]
    s.applyQuotes(quotes(1))
    const before = useMarketStore.getState().quotes
    const woken = vi.fn()
    const stop = useMarketStore.subscribe(woken)
    s.applyQuotes(quotes(1))
    expect(woken).not.toHaveBeenCalled()
    s.applyQuotes(quotes(2))
    stop()
    const after = useMarketStore.getState().quotes
    expect(after[0]?.ltp).toBe(2)
    expect(after[1]).toBe(before[1])
  })

  it('wakes them when the tabs do change', () => {
    const s = useMarketStore.getState()
    s.setTabs('bullion', ['GOLD'])
    const woken = vi.fn()
    const stop = useMarketStore.subscribe(woken)
    s.setTabs('bullion', ['GOLD', 'SILVER'])
    stop()
    expect(woken).toHaveBeenCalled()
  })
})
