import { socketFactory } from '../../core/test/socket'
import { NextChainSocket } from './nextChainFeed'
import { makeChain } from './test/fixtures'

const chain = makeChain({ expiry: '2026-12-22', next_expiry: null })

function setup() {
  const { made, factory } = socketFactory()
  const handlers = { onChain: vi.fn(), onUnavailable: vi.fn(), onState: vi.fn() }
  return { s: new NextChainSocket('NIFTY', handlers, factory), made, handlers }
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
    made[0]?.open()
    made[0]?.frame('chain', chain)
    expect(handlers.onChain).toHaveBeenCalledWith(chain)
    expect(handlers.onState.mock.calls.map((c) => c[0] as string)).toEqual(['connecting', 'open'])
  })

  it('reconnects after a drop, but not after it was told why it cannot', () => {
    const { s, made, handlers } = setup()
    s.start()
    made[0]?.closeEvent() // a drop, or a new day's session (1012)
    vi.advanceTimersByTime(1_000)
    expect(made).toHaveLength(2)
    made[1]?.message({ type: 'unavailable', reason: 'Live feed only', retry: false })
    made[1]?.closeEvent()
    vi.advanceTimersByTime(60_000)
    expect(made).toHaveLength(2)
    expect(handlers.onUnavailable).toHaveBeenCalledWith('Live feed only')
  })

  it('keeps trying while the session is still starting (a new day, before the login)', () => {
    const { s, made, handlers } = setup()
    s.start()
    made[0]?.message({ type: 'unavailable', reason: 'Feed not started', retry: true })
    made[0]?.closeEvent() // 1013
    vi.advanceTimersByTime(1_000)
    expect(made).toHaveLength(2)
    expect(handlers.onUnavailable).toHaveBeenCalledWith('Feed not started')
    made[1]?.frame('chain', chain)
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
