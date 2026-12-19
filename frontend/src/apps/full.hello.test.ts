import { applyHello, MarketSocket } from '../core/api/ws'
import { frameLog } from '../core/lib/frameLog'
import { useMarketStore } from '../core/state/store'
import { makeBias, makeCandle, makeHello, makeOverlay } from '../core/test/fixtures'
import { resetStores } from './test/modules'
import { FakeSocket, latest } from '../core/test/socket'
import { BULLION } from '../modules/bullion/module'
import { useBullionStore } from '../modules/bullion/store'
import { makeMetal } from '../modules/bullion/test/fixtures'
import type { BullionFrame, BullionMetalOut } from '../modules/bullion/types'
import { useNseStore } from '../modules/nse/store'
import { makeFlow, makeIndex } from '../modules/nse/test/fixtures'
import { makeBank } from '../modules/trade/test/fixtures'
import { APP } from './full'

/*
 * The full app's hello and frames across its markets (E77.9b): each module's part of the
 * hello, the open tab between them, and the frames each module owns.
 */

/** a hello as the socket applies it: core's part, each module's, then the open tab */
const hello = (over: Parameters<typeof makeHello>[0] = {}) => {
  applyHello(makeHello(over), APP.modules)
}

describe('the socket in the full app', () => {
  let socket: MarketSocket

  beforeEach(() => {
    vi.useFakeTimers()
    FakeSocket.made = []
    vi.stubGlobal('WebSocket', FakeSocket)
    resetStores()
    socket = new MarketSocket(APP.modules)
  })

  afterEach(() => {
    socket.stop()
    vi.unstubAllGlobals()
    vi.useRealTimers()
  })

  // what every app's hello carries; each market adds its own keys (E77.5a)
  const coreHello = makeHello({ paper_trades: [], bank: makeBank() })

  it('reads the bullion keys of an app without bullion as empty', () => {
    socket.start()
    latest().open()
    const nse = { instruments: [makeIndex()], prices: [], chains: [], candles: [], stats: [] }
    latest().frame('hello', { ...coreHello, ...nse, flow: [] })
    expect(useNseStore.getState().instruments.map((i) => i.index)).toEqual(['NIFTY'])
    expect(useBullionStore.getState().bullion).toEqual({ metals: [], ratio: null })
    expect(useBullionStore.getState().bullionChains).toEqual({})
    expect(useMarketStore.getState().selectedIndex).toBe('NIFTY')
  })

  it('reads the index keys of an app without NSE as empty', () => {
    socket.start()
    latest().open()
    const bullion = { metals: [makeMetal()], ratio: null }
    latest().frame('hello', { ...coreHello, bullion, bullion_candles: [], bullion_chains: [] })
    expect(useNseStore.getState().instruments).toEqual([])
    expect(useNseStore.getState().chains).toEqual({})
    expect(useBullionStore.getState().bullion?.metals.map((m) => m.metal)).toEqual(['GOLD'])
    // the bullion app opens on its first tab, not on NIFTY (E77.9)
    expect(useMarketStore.getState().selectedIndex).toBe('GOLD')
  })

  it('hands a module’s frame to that module and tags it in the frame log', () => {
    socket.start()
    latest().open()
    latest().frame('flow', makeFlow({ score: 0.3 }))
    expect(useNseStore.getState().flow.NIFTY?.score).toBe(0.3)
    expect(frameLog.list()[0]?.owner).toBe('nse')
  })
})

describe('bias per minute, for the chart hover (E63)', () => {
  beforeEach(() => {
    resetStores()
  })

  const bias = (index: string, t: number, value: number) =>
    makeBias({ index, minute_ts: t, bias: value, label: 'Neutral', strength: 5 })
  const overlay = (t: number) => makeOverlay({ t })

  it('takes today’s points from hello and the bullion candles, then adds each bias frame', () => {
    hello({
      instruments: [makeIndex()],
      candles: [
        {
          index: 'NIFTY',
          spot_key: 'k',
          candles: [],
          overlays: [],
          fut_candles: [],
          bias: [{ t: 1, bias: 0.4, label: 'Bullish', strength: 40 }],
        },
      ],
      bullion_candles: [
        {
          metal: 'GOLD',
          candles: [],
          overlays: [],
          bias: [{ t: 7, bias: -0.3, label: 'Bearish', strength: 30 }],
        },
      ],
    })
    const s = useMarketStore.getState()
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
    const { applyBias } = useMarketStore.getState()
    applyBias(bias('GOLD', 7, -0.3), overlay(7))
    applyBias(bias('GOLD', 8, 0.2), overlay(8))
    useBullionStore.getState().applyBullion({ metals: [], ratio: null })
    expect(useMarketStore.getState().biasPoints.GOLD?.map((p) => p.t)).toEqual([7, 8])
  })
})

describe('the open tab (E77.9: each module gives its tabs)', () => {
  const metal = makeMetal()
  const base = { ts: 0, t_src: null, t_in: null, t_out: 0, t_mkt: 0 }
  const bullionFrame = (metals: BullionMetalOut[]): BullionFrame => ({
    ...base,
    type: 'bullion',
    payload: { metals, ratio: null },
  })

  beforeEach(() => {
    resetStores()
  })

  it('opens on the first market’s first tab, NSE’s in the full app', () => {
    hello({ instruments: [makeIndex()], bullion: { metals: [metal], ratio: null } })
    expect(useMarketStore.getState().tabs).toEqual({ nse: ['NIFTY'], bullion: ['GOLD'] })
    expect(useMarketStore.getState().selectedIndex).toBe('NIFTY')
  })

  it('opens on an MCX tab in an app without NSE', () => {
    hello({ bullion: { metals: [metal], ratio: null } })
    expect(useMarketStore.getState().selectedIndex).toBe('GOLD')
  })

  it('keeps a metal tab selected across a hello', () => {
    hello({ instruments: [makeIndex()] })
    useMarketStore.getState().selectIndex('GOLD')
    hello({
      instruments: [makeIndex()],
      bullion: { metals: [metal], ratio: null },
      bullion_candles: [{ metal: 'GOLD', candles: [makeCandle({ t: 1 })], overlays: [], bias: [] }],
    })
    expect(useMarketStore.getState().selectedIndex).toBe('GOLD')
    expect(useBullionStore.getState().bullionCandles.GOLD).toHaveLength(1)
  })

  it('leaves a metal tab when that metal is not loaded (E32)', () => {
    hello({ instruments: [makeIndex()], bullion: { metals: [metal], ratio: null } })
    useMarketStore.getState().selectIndex('SILVER')
    BULLION.frames.bullion?.(bullionFrame([metal]), 0)
    expect(useMarketStore.getState().selectedIndex).toBe('NIFTY')
  })

  it('keeps the tab while no market offers any (before the first hello)', () => {
    useMarketStore.getState().selectIndex('GOLD')
    useMarketStore.getState().settleTab()
    expect(useMarketStore.getState().selectedIndex).toBe('GOLD')
  })
})
