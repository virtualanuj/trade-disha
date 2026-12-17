import { frameLog } from '../lib/frameLog'
import { makeIndex, makeMetal } from '../test/fixtures'
import { useMarketStore } from '../state/store'
import { MarketSocket, PING_MS, SILENT_MS } from './ws'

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
    useMarketStore.setState({ ws: 'connecting' })
    socket = new MarketSocket()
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
    const s = useMarketStore.getState()
    expect(s.instruments.map((i) => i.index)).toEqual(['NIFTY'])
    expect(s.bullion).toEqual({ metals: [], ratio: null })
    expect(s.bullionChains).toEqual({})
  })

  it('reads the index keys of an app without NSE as empty', () => {
    socket.start()
    latest().open()
    const bullion = { metals: [makeMetal()], ratio: null }
    latest().frame('hello', { ...coreHello, bullion, bullion_candles: [], bullion_chains: [] })
    const s = useMarketStore.getState()
    expect(s.instruments).toEqual([])
    expect(s.chains).toEqual({})
    expect(s.bullion?.metals.map((m) => m.metal)).toEqual(['GOLD'])
  })

  it('leaves a stopped socket no say over the next one', () => {
    socket.start()
    const old = latest()
    socket.stop()
    const next = new MarketSocket()
    next.start()
    latest().open()
    old.closeEvent() // the stopped socket's close arrives after the new one opened
    expect(useMarketStore.getState().ws).toBe('open')
    next.stop()
  })
})
