import { frameLog } from '../lib/frameLog'
import type { FrontendModule } from '../lib/modules'
import { useSession } from '../lib/session'
import { APP } from '../../apps/full'
import { useMarketStore } from '../state/store'
import { resetStores } from '../../apps/test/modules'
import { stubFetch } from '../test/fetch'
import { makeDisclaimer, makeHealth, makeHello } from '../test/fixtures'
import { FakeSocket, latest } from '../test/socket'
import { forgetBuild, frameRoutes, MarketSocket, PING_MS, SILENT_MS } from './ws'

describe('MarketSocket', () => {
  let socket: MarketSocket

  beforeEach(() => {
    vi.useFakeTimers()
    FakeSocket.made = []
    vi.stubGlobal('WebSocket', FakeSocket)
    resetStores()
    useMarketStore.setState({ ws: 'connecting' })
    socket = new MarketSocket(APP.modules)
  })

  afterEach(() => {
    socket.stop()
    vi.unstubAllGlobals()
    vi.useRealTimers()
  })

  it('records every frame for the Live Feeds drawer', () => {
    socket.start()
    latest().open()
    latest().frame('pong')
    const [last] = frameLog.list()
    expect(last?.type).toBe('pong')
    expect(last?.bytes).toBeGreaterThan(20) // the frame's length as it came
  })

  it('applies the frames that come between two paints together, each as it came', () => {
    socket.start()
    latest().open()
    const first = makeDisclaimer({ accepted: false })
    const second = makeDisclaimer({ accepted: true })
    const seen: unknown[] = []
    const stop = useMarketStore.subscribe((s, was) => {
      if (s.disclaimer !== was.disclaimer) seen.push(s.disclaimer)
    })
    const t_mkt = Date.now()
    latest().arrive({ type: 'disclaimer', t_mkt, payload: first })
    latest().arrive({ type: 'disclaimer', t_mkt, payload: second })
    expect(seen).toEqual([]) // waiting for the paint
    expect(frameLog.list()[0]?.type).toBe('disclaimer') // the drawer's log has them already
    vi.advanceTimersToNextFrame()
    expect(seen).toEqual([first, second])
    stop()
  })

  it('applies nothing that was waiting once it is stopped', () => {
    socket.start()
    latest().open()
    latest().arrive({ type: 'disclaimer', t_mkt: Date.now(), payload: makeDisclaimer() })
    const before = useMarketStore.getState().disclaimer
    socket.stop()
    vi.advanceTimersToNextFrame()
    expect(useMarketStore.getState().disclaimer).toBe(before)
  })

  it('reloads the page when another build of the app answers', () => {
    const reload = vi.fn()
    vi.stubGlobal('location', { host: location.host, protocol: location.protocol, reload })
    forgetBuild()
    socket.start()
    latest().open()
    const hello = (build: string) => makeHello({ health: makeHealth({ build }) })
    latest().frame('hello', hello('a1'))
    latest().frame('hello', hello('a1')) // the same app again, after a lost connection
    latest().frame('hello', hello('')) // one run from source says nothing
    expect(reload).not.toHaveBeenCalled()
    latest().frame('hello', hello('b2'))
    expect(reload).toHaveBeenCalledOnce()
    vi.unstubAllGlobals()
  })

  it('takes a new day’s disclaimer from its frame', () => {
    socket.start()
    latest().open()
    const due = makeDisclaimer({ accepted: false })
    latest().frame('disclaimer', due)
    expect(useMarketStore.getState().disclaimer).toEqual(due)
  })

  it('asks whose page it is when it closes, where people sign in', () => {
    const asked = stubFetch({ sign_in: true, name: null })
    socket.start()
    latest().open()
    latest().closeEvent()
    expect(asked).toEqual([])
    useSession.setState({ signIn: true, name: 'anuj' })
    vi.advanceTimersByTime(1_000)
    latest().closeEvent()
    expect(asked).toEqual([{ method: 'GET', path: '/api/session' }])
    useSession.setState({ signIn: false, name: null })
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

  it('leaves a stopped socket no say over the next one', () => {
    socket.start()
    const old = latest()
    socket.stop()
    const next = new MarketSocket(APP.modules)
    next.start()
    latest().open()
    old.closeEvent() // the stopped socket's close arrives after the new one opened
    expect(useMarketStore.getState().ws).toBe('open')
    next.stop()
  })
})

describe('frameRoutes', () => {
  it('gives each frame type of the full app one owner', () => {
    const routes = frameRoutes(APP.modules)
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
    expect(() => frameRoutes([...APP.modules, twin])).toThrow(/tick/)
  })
})
