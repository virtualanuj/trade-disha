/* A fake WebSocket for the socket's tests (core's and the apps'). */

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
    this.onmessage?.({ data: JSON.stringify({ type, t_mkt: Date.now(), payload }) })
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
