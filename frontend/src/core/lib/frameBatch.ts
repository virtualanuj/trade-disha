import { clientLatency } from './latency'

/** how long frames wait for a paint that does not come (a window covered by another) */
export const LATE_MS = 100

interface Waiting {
  flush: () => void
}

/** the batches with frames waiting */
const waiting = new Set<Waiting>()

/**
 * A socket's frames, applied together once per paint (spec §13.4): the stores change many
 * times in one task and the page is drawn once, where a frame applied as it came was a
 * drawing of its own, up to sixty a second in market hours. Every frame is applied, in the
 * order it came; none is dropped or merged.
 *
 * A hidden tab paints nothing and its timers are slowed, so there a frame is applied as it
 * comes: a signal's sound and notice must not wait for the tab's return.
 */
export class FrameBatch<T> implements Waiting {
  private items: T[] = []
  private raf: number | null = null
  private timer: ReturnType<typeof setTimeout> | null = null

  constructor(private readonly apply: (item: T) => void) {}

  /** one frame, applied at the next paint, or `LATE_MS` on when none comes */
  add(item: T) {
    this.items.push(item)
    if (document.hidden) {
      this.flush()
      return
    }
    if (this.raf !== null) return
    waiting.add(this)
    this.raf = requestAnimationFrame(() => {
      this.flush()
      // after React has drawn what the frames changed (its own microtask came first)
      queueMicrotask(() => {
        clientLatency.painted()
      })
    })
    this.timer = setTimeout(() => {
      this.flush()
    }, LATE_MS)
  }

  /** applies what waits, now; one frame's failure does not lose those behind it */
  flush() {
    const items = this.unschedule()
    let failed: Error | null = null
    for (const item of items) {
      try {
        this.apply(item)
      } catch (e) {
        failed ??= e instanceof Error ? e : new Error(String(e))
      }
    }
    if (failed) throw failed
  }

  /** forgets what waits (the socket is stopped for good) */
  drop() {
    this.unschedule()
  }

  /** nothing scheduled and nothing waiting; what was waiting is returned */
  private unschedule(): T[] {
    if (this.raf !== null) cancelAnimationFrame(this.raf)
    if (this.timer !== null) clearTimeout(this.timer)
    this.raf = null
    this.timer = null
    waiting.delete(this)
    const items = this.items
    this.items = []
    return items
  }
}

/** Applies every socket's waiting frames now (tests: a frame fed by hand is seen at once). */
export function applyWaiting() {
  for (const b of [...waiting]) b.flush()
}
