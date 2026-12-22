import type { AdminLockOut } from '../api/types'
import { RawFeedSocket } from '../api/rawFeed'
import { FakeSocket } from '../test/socket'
import { stubFetch } from '../test/fetch'
import { cancelAsk, openLogin, refreshLock, touchAdmin, useAdminLock } from './adminLock'

const FRESH = useAdminLock.getState()
const LOCKED: AdminLockOut = { enabled: true, unlocked: false, expires_at: null }

describe('adminLock', () => {
  beforeEach(() => {
    vi.useFakeTimers({ now: 1_800_000_000_000 })
    useAdminLock.setState(FRESH, true)
  })
  afterEach(() => {
    vi.useRealTimers()
  })

  it('asks the server again when the session should have ended', async () => {
    const asked = stubFetch({ enabled: true, unlocked: true, expires_at: Date.now() + 60_000 })
    await refreshLock()
    await vi.advanceTimersByTimeAsync(59_000)
    expect(asked).toHaveLength(1)
    await vi.advanceTimersByTimeAsync(2_000)
    expect(asked).toHaveLength(2)
  })

  it('tells the server Admin is in use at most once a minute', async () => {
    const asked = stubFetch({ enabled: true, unlocked: true, expires_at: Date.now() + 900_000 })
    await refreshLock()
    touchAdmin()
    touchAdmin()
    await vi.advanceTimersByTimeAsync(61_000)
    touchAdmin()
    expect(asked.filter((a) => a.path === '/api/admin/touch')).toHaveLength(2)
  })

  it('goes to Upstox’s login only once unlocked', async () => {
    const go = vi.fn()
    stubFetch(LOCKED)
    await openLogin(go)
    expect(go).not.toHaveBeenCalled()
    cancelAsk()
    stubFetch({ enabled: false, unlocked: true, expires_at: null })
    await openLogin(go)
    expect(go).toHaveBeenCalledWith('/api/auth/login')
  })

  it('the raw feed waits for the code instead of trying again', async () => {
    stubFetch(LOCKED)
    FakeSocket.made = []
    const feed = new RawFeedSocket(
      { onHello: vi.fn(), onTicks: vi.fn(), onState: vi.fn() },
      (url) => new FakeSocket(url) as unknown as WebSocket,
    )
    feed.start()
    FakeSocket.made[0]?.onclose?.()
    await vi.advanceTimersByTimeAsync(60_000)
    expect(FakeSocket.made).toHaveLength(1)
    useAdminLock.setState({ locked: false })
    expect(FakeSocket.made).toHaveLength(2)
    feed.stop()
  })
})
