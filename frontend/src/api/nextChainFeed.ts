import type { ChainOut, NextChainFrame } from './nseTypes'

const MIN_BACKOFF = 500
const MAX_BACKOFF = 10_000

export type NextChainState = 'connecting' | 'open' | 'closed'

export interface NextChainHandlers {
  onChain: (chain: ChainOut) => void
  /** the server cannot show it: final (a replay, an unknown index), or for now (a session
   * still starting), when the socket tries again */
  onUnavailable: (reason: string) => void
  onState: (s: NextChainState) => void
}

export type SocketFactory = (url: string) => WebSocket

/** `/ws/next-chain/{index}` on the page's own host (Vite proxies `/ws` under `make dev`) */
function nextChainUrl(index: string): string {
  const proto = location.protocol === 'https:' ? 'wss' : 'ws'
  return `${proto}://${location.host}/ws/next-chain/${encodeURIComponent(index)}`
}

/**
 * The next expiry's option chain on a socket of its own (E68), apart from the main one.
 * Open only while the Option chain panel shows the next expiry: the server keeps its
 * strikes on the feed while some page has it open. Reconnects with backoff until stopped,
 * or until the server says it cannot show it.
 */
export class NextChainSocket {
  private socket: WebSocket | null = null
  private backoff = MIN_BACKOFF
  private stopped = true
  private timer: ReturnType<typeof setTimeout> | null = null

  constructor(
    private readonly index: string,
    private readonly handlers: NextChainHandlers,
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
    const ws = this.factory(nextChainUrl(this.index))
    this.socket = ws
    ws.onopen = () => {
      this.handlers.onState('open')
    }
    ws.onmessage = (ev: MessageEvent<string>) => {
      const frame = JSON.parse(ev.data) as NextChainFrame
      if (frame.type === 'chain') {
        this.backoff = MIN_BACKOFF // reset on a chain, not on open: a refusal also opens
        this.handlers.onChain(frame.payload)
      } else {
        // the server closes next; come back only if it said the session is still starting
        if (!frame.retry) this.stopped = true
        this.handlers.onUnavailable(frame.reason)
      }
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
