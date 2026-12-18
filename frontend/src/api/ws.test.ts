import { frameLog } from '../lib/frameLog'
import type { FrontendModule } from '../lib/modules'
import { MODULES } from '../lib/registry'
import { useBullionStore } from '../state/bullionStore'
import { useNseStore } from '../state/nseStore'
import { useMarketStore } from '../state/store'
import { makeIndex, makeMetal } from '../test/fixtures'
import { resetStores } from '../test/modules'
import { frameRoutes, MarketSocket, PING_MS, SILENT_MS } from './ws'

/** A WebSocket the test opens, feeds and closes by hand. */
class FakeSocket {
  static made: FakeSocket[] = []
  onopen: (() => void) | null = null
  onmessage: ((ev: { data: string }) => void) | null = null
  onclose: (() => void) | null = null
  onerror: (() => void) | null = null
  sent: string[] = []
  closed = false

  constructor(readonly url: string) {
    FakeSocket.made.push(this)
  }

  send(data: string) {
    this.sent.push(data)
  }

  close() {
    this.closed = true // a dead connection may never report its close: the test decides
  }

  open() {
    this.onopen?.()
  }

  frame(type: string, payload: unknown = null) {
    this.onmessage?.({ data: JSON.stringify({ type, t_mkt: Date.now(), payload }) })
  }

  /** the browser's close event, whenever it comes */
  closeEvent() {
    this.onclose?.()
  }
}

const latest = (): FakeSocket => {
  const s = FakeSocket.made[FakeSocket.made.length - 1]
  if (!s) throw new Error('no socket made')
  return s
}

describe('MarketSocket', () => {
  let socket: MarketSocket

  beforeEach(() => {
    vi.useFakeTimers()
    FakeSocket.made = []
    vi.stubGlobal('WebSocket', FakeSocket)
    resetStores()
    useMarketStore.setState({ ws: 'connecting' })
    socket = new MarketSocket(MODULES)
  })

  afterEach(() => {
    socket.stop()
    vi.unstubAllGlobals()
    vi.useRealTimers()
  })

  it('records every frame for the Data drawer (E56)', () => {
    socket.start()
    latest().open()
    latest().frame('pong')
    const [last] = frameLog.list()
    expect(last?.type).toBe('pong')
    expect(last?.bytes).toBeGreaterThan(20) // the frame's length as it came
  })

  it('asks a quiet socket for a frame, and an answer keeps it', () => {
    socket.start()
    latest().open()
    vi.advanceTimersByTime(PING_MS)
    expect(latest().sent).toEqual(['{"type":"ping"}'])
    for (let i = 0; i < 10; i++) {
      latest().frame('pong') // the server answers every ping
      vi.advanceTimersByTime(PING_MS)
    }
    expect(FakeSocket.made).toHaveLength(1)
    expect(latest().closed).toBe(false)
    expect(useMarketStore.getState().ws).toBe('open')
  })

  it('drops a socket that stays open but sends nothing, and connects again', () => {
    socket.start()
    const dead = latest()
    dead.open()
    vi.advanceTimersByTime(PING_MS + SILENT_MS)
    expect(dead.closed).toBe(true)
    expect(useMarketStore.getState().ws).toBe('closed') // the banner shows at once
    vi.advanceTimersByTime(1_000) // the first back-off
    expect(FakeSocket.made).toHaveLength(2)
    dead.closeEvent() // its close event, much later, changes nothing
    expect(FakeSocket.made).toHaveLength(2)
  })

  it('does not take its own late timer for silence (a hidden tab slows timers)', () => {
    socket.start()
    latest().open()
    vi.advanceTimersByTime(PING_MS)
    latest().frame('pong') // answered at once
    // the next timer runs long after (throttled): a new ping, not a drop
    vi.setSystemTime(Date.now() + 60_000)
    vi.advanceTimersByTime(PING_MS)
    expect(latest().closed).toBe(false)
    expect(latest().sent).toHaveLength(2)
  })

  // what every app's hello carries; each market adds its own keys (E77.5a)
  const coreHello = {
    health: {},
    bias: [],
    parameters: {},
    signals_active: [],
    signals_today: [],
    gates: [],
    paper_trades: [],
    bank: {},
    quotes: [],
    news: { headlines: [] },
  }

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

  it('leaves a stopped socket no say over the next one', () => {
    socket.start()
    const old = latest()
    socket.stop()
    const next = new MarketSocket(MODULES)
    next.start()
    latest().open()
    old.closeEvent() // the stopped socket's close arrives after the new one opened
    expect(useMarketStore.getState().ws).toBe('open')
    next.stop()
  })

  it('hands a module’s frame to that module and tags it in the frame log', () => {
    socket.start()
    latest().open()
    latest().frame('flow', { index: 'NIFTY', score: 0.3 })
    expect(useNseStore.getState().flow.NIFTY?.score).toBe(0.3)
    expect(frameLog.list()[0]?.owner).toBe('nse')
  })
})

describe('frameRoutes', () => {
  it('gives each frame type of the full app one owner', () => {
    const routes = frameRoutes(MODULES)
    expect(routes.get('tick')?.owner).toBe('nse')
    expect(routes.get('bullion_chain')?.owner).toBe('bullion')
    expect(routes.has('hello')).toBe(false) // core's
  })

  it('refuses two modules that claim one frame type', () => {
    const twin: FrontendModule = {
      name: 'twin',
      hello: () => undefined,
      frames: { tick: () => undefined },
    }
    expect(() => frameRoutes([...MODULES, twin])).toThrow(/tick/)
  })
})
