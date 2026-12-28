import { applyWaiting, FrameBatch, LATE_MS } from './frameBatch'
import { clientLatency } from './latency'

describe('FrameBatch', () => {
  let seen: number[]
  let batch: FrameBatch<number>

  beforeEach(() => {
    vi.useFakeTimers()
    seen = []
    batch = new FrameBatch<number>((n) => seen.push(n))
  })

  afterEach(() => {
    batch.drop()
    vi.restoreAllMocks()
    vi.useRealTimers()
  })

  it('applies the frames of one paint together, in the order they came', () => {
    const asked = vi.spyOn(window, 'requestAnimationFrame')
    batch.add(1)
    batch.add(2)
    batch.add(3)
    expect(seen).toEqual([])
    expect(asked).toHaveBeenCalledOnce()
    vi.advanceTimersToNextFrame()
    expect(seen).toEqual([1, 2, 3])
    batch.add(4) // the next paint's
    expect(seen).toEqual([1, 2, 3])
    vi.advanceTimersToNextFrame()
    expect(seen).toEqual([1, 2, 3, 4])
  })

  it('applies them without a paint once they have waited long enough', () => {
    vi.spyOn(window, 'requestAnimationFrame').mockReturnValue(7) // a covered window: no paint
    batch.add(1)
    vi.advanceTimersByTime(LATE_MS - 1)
    expect(seen).toEqual([])
    vi.advanceTimersByTime(1)
    expect(seen).toEqual([1])
  })

  it('applies a frame as it comes in a hidden tab, after those waiting', () => {
    batch.add(1)
    const hidden = vi.spyOn(document, 'hidden', 'get').mockReturnValue(true)
    batch.add(2)
    expect(seen).toEqual([1, 2])
    hidden.mockRestore()
    vi.advanceTimersByTime(LATE_MS) // nothing is applied twice
    expect(seen).toEqual([1, 2])
  })

  it('applies the frames behind one that fails', () => {
    const picky = new FrameBatch<number>((n) => {
      if (n === 2) throw new Error('bad frame')
      seen.push(n)
    })
    picky.add(1)
    picky.add(2)
    picky.add(3)
    expect(() => {
      picky.flush()
    }).toThrow('bad frame')
    expect(seen).toEqual([1, 3])
  })

  it('forgets what waits when dropped', () => {
    batch.add(1)
    batch.drop()
    vi.advanceTimersByTime(LATE_MS)
    applyWaiting()
    expect(seen).toEqual([])
  })

  it('applies every batch’s waiting frames when asked', () => {
    const other: string[] = []
    const second = new FrameBatch<string>((s) => other.push(s))
    batch.add(1)
    second.add('a')
    applyWaiting()
    expect(seen).toEqual([1])
    expect(other).toEqual(['a'])
  })

  it('times the paint from each frame’s receipt, once they are drawn', async () => {
    const timed = new FrameBatch<number>((recv) => {
      clientLatency.recordFrame(recv, recv, 'mcx')
    })
    const came = Date.now()
    timed.add(came)
    vi.advanceTimersToNextFrame()
    const drawn = Date.now()
    await Promise.resolve() // the microtask after the frames were applied
    vi.advanceTimersByTime(50) // the next paint: nothing is left for it to stamp later
    expect(drawn).toBeGreaterThan(came)
    expect(clientLatency.latest.mcx.recv_to_paint).toBe(drawn - came)
  })
})
