import { FrameBatch } from '../lib/frameBatch'

const MIN_BACKOFF = 500
const MAX_BACKOFF = 10_000

export type OwnSocketState = 'connecting' | 'open' | 'closed'

/** the server cannot show it: for good, or (`retry`) for now, a session still starting */
interface UnavailableFrame {
  type: 'unavailable'
  reason: string
  retry: boolean
}

export interface OwnSocketHandlers<F> {
  /** a frame of the socket's own, and when it came (wall clock) */
  onFrame: (frame: F, recvAt: number) => void
  onUnavailable: (reason: string) => void
  onState: (s: OwnSocketState) => void
}

export type SocketFactory = (url: string) => WebSocket

/** `path` on the page's own host (Vite proxies `/ws` under `make dev`) */
function socketUrl(path: string): string {
  const proto = location.protocol === 'https:' ? 'wss' : 'ws'
  return `${proto}://${location.host}${path}`
}

/**
 * One thing's live data on a socket of its own, apart from the main one: the next expiry's
 * chain, an open share. Open only while a panel shows it, as the server works for it only
 * then. Reconnects with backoff until stopped, or until the server says it cannot show it.
 */
export class OwnSocket<F extends { type: string }> {
  private socket: WebSocket | null = null
  private backoff = MIN_BACKOFF
  private stopped = true
  private timer: ReturnType<typeof setTimeout> | null = null
  /** frames received and not yet handed over: all of them at the next paint (spec §12.4) */
  private readonly batch = new FrameBatch<{ frame: F; recvAt: number }>((f) => {
    this.handlers.onFrame(f.frame, f.recvAt)
  })

  constructor(
    private readonly path: string,
    private readonly handlers: OwnSocketHandlers<F>,
    private readonly factory: SocketFactory = (url) => new WebSocket(url),
  ) {}

  start() {
    this.stopped = false
    this.connect()
  }

  /** closes for good: the handlers come off first, so no 'closed' state and no reconnect */
  stop() {
    this.stopped = true
    if (this.timer) clearTimeout(this.timer)
    this.timer = null
    this.batch.drop()
    const ws = this.socket
    this.socket = null
    if (ws) {
      ws.onopen = null
      ws.onmessage = null
      ws.onclose = null
      ws.onerror = null
      ws.close()
    }
  }

  private connect() {
    this.handlers.onState('connecting')
    const ws = this.factory(socketUrl(this.path))
    this.socket = ws
    ws.onopen = () => {
      this.handlers.onState('open')
    }
    ws.onmessage = (ev: MessageEvent<string>) => {
      const recvAt = Date.now()
      const frame = JSON.parse(ev.data) as F | UnavailableFrame
      if (!isUnavailable(frame)) {
        this.backoff = MIN_BACKOFF // reset on data, not on open: a refusal also opens
        this.batch.add({ frame, recvAt })
        return
      }
      this.batch.flush() // what came before it is seen before it
      // the server closes next; come back only if it said the session is still starting
      if (!frame.retry) this.stopped = true
      this.handlers.onUnavailable(frame.reason)
    }
    ws.onclose = () => {
      this.socket = null
      this.handlers.onState('closed')
      if (this.stopped) return
      this.timer = setTimeout(() => {
        this.connect()
      }, this.backoff)
      this.backoff = Math.min(MAX_BACKOFF, this.backoff * 2)
    }
    ws.onerror = () => {
      ws.close()
    }
  }
}

function isUnavailable(frame: { type: string }): frame is UnavailableFrame {
  return frame.type === 'unavailable'
}
