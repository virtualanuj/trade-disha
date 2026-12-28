/* A fake WebSocket for the sockets' tests: core's, the apps' and a module's own. */

import { applyWaiting } from '../lib/frameBatch'

/** A WebSocket the test opens, feeds and closes by hand. */
export class FakeSocket {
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
    this.message({ type, t_mkt: Date.now(), payload })
  }

  /** a message that is no `{type, payload}` frame, as the server sends it */
  message(body: object) {
    this.arrive(body)
    applyWaiting() // the page applies frames at its next paint: here that is now
  }

  /** a message as the browser hands it over: the page applies it at its next paint */
  arrive(body: object) {
    this.onmessage?.({ data: JSON.stringify(body) })
  }

  /** the browser's close event, whenever it comes */
  closeEvent() {
    this.onclose?.()
  }
}

export const latest = (): FakeSocket => {
  const s = FakeSocket.made[FakeSocket.made.length - 1]
  if (!s) throw new Error('no socket made')
  return s
}

/**
 * `core/api/ws` with a `MarketSocket` that does nothing: a test of the page feeds the stores
 * by hand, a hello through the socket's own code. Put in place with
 *
 *   vi.mock('../core/api/ws', async (actual) =>
 *     (await import('../core/test/socket')).withoutSocket(await actual()),
 *   )
 *
 * `stop`: the test's own, to see the socket stopped.
 */
export const withoutSocket = (ws: typeof import('../api/ws'), stop = vi.fn()) => ({
  ...ws,
  MarketSocket: class {
    start = vi.fn()
    stop = stop
  },
})

/** For code that takes a socket factory: the factory, and the sockets it made, in order. */
export function socketFactory() {
  const made: FakeSocket[] = []
  const factory = (url: string): WebSocket => {
    const s = new FakeSocket(url)
    made.push(s)
    return s as unknown as WebSocket
  }
  return { made, factory }
}
