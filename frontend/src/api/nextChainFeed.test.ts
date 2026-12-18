import { NextChainSocket } from './nextChainFeed'
import type { ChainOut } from './nseTypes'

/** A socket opened and fed by hand. */
class FakeWs {
  onopen: (() => void) | null = null
  onmessage: ((ev: { data: string }) => void) | null = null
  onclose: (() => void) | null = null
  onerror: (() => void) | null = null
  closed = false
  constructor(readonly url: string) {}
  close() {
    this.closed = true
    this.onclose?.()
  }
  frame(body: object) {
    this.onmessage?.({ data: JSON.stringify(body) })
  }
}

const chain = { index: 'NIFTY', expiry: '2026-12-22', rows: [] } as unknown as ChainOut

function setup() {
  const made: FakeWs[] = []
  const handlers = { onChain: vi.fn(), onUnavailable: vi.fn(), onState: vi.fn() }
  const s = new NextChainSocket('NIFTY', handlers, (url) => {
    const ws = new FakeWs(url)
    made.push(ws)
    return ws as unknown as WebSocket
  })
  return { s, made, handlers }
}

describe('NextChainSocket (E68)', () => {
  beforeEach(() => {
    vi.useFakeTimers()
  })
  afterEach(() => {
    vi.useRealTimers()
  })

  it('opens the index’s socket and passes its chains on', () => {
    const { s, made, handlers } = setup()
    s.start()
    expect(made.map((w) => w.url.replace(/^wss?:\/\/[^/]+/, ''))).toEqual(['/ws/next-chain/NIFTY'])
    made[0]?.onopen?.()
    made[0]?.frame({ type: 'chain', payload: chain, t_out: 1 })
    expect(handlers.onChain).toHaveBeenCalledWith(chain)
    expect(handlers.onState.mock.calls.map((c) => c[0] as string)).toEqual(['connecting', 'open'])
  })

  it('reconnects after a drop, but not after it was told why it cannot', () => {
    const { s, made, handlers } = setup()
    s.start()
    made[0]?.close() // a drop, or a new day's session (1012)
    vi.advanceTimersByTime(1_000)
    expect(made).toHaveLength(2)
    made[1]?.frame({ type: 'unavailable', reason: 'Live feed only', retry: false })
    made[1]?.close()
    vi.advanceTimersByTime(60_000)
    expect(made).toHaveLength(2)
    expect(handlers.onUnavailable).toHaveBeenCalledWith('Live feed only')
  })

  it('keeps trying while the session is still starting (a new day, before the login)', () => {
    const { s, made, handlers } = setup()
    s.start()
    made[0]?.frame({ type: 'unavailable', reason: 'Feed not started', retry: true })
    made[0]?.close() // 1013
    vi.advanceTimersByTime(1_000)
    expect(made).toHaveLength(2)
    expect(handlers.onUnavailable).toHaveBeenCalledWith('Feed not started')
    made[1]?.frame({ type: 'chain', payload: chain, t_out: 1 })
    expect(handlers.onChain).toHaveBeenCalledWith(chain)
  })

  it('closes for good on stop, with no reconnect', () => {
    const { s, made } = setup()
    s.start()
    s.stop()
    expect(made[0]?.closed).toBe(true)
    vi.advanceTimersByTime(60_000)
    expect(made).toHaveLength(1)
  })
})
