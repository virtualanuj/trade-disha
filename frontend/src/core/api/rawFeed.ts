import { refreshLock, useAdminLock } from '../lib/adminLock'
import type { RawFrame, RawTicksPayload } from './types'

const MIN_BACKOFF = 500
const MAX_BACKOFF = 10_000

export type RawFeedState = 'connecting' | 'open' | 'closed'

/** What the Broker ticks tab asks to see: no groups means every group. */
export interface RawFilter {
  groups: string[]
  text: string
}

export interface RawFeedHandlers {
  /** the list starts again: on connecting, and after each filter change */
  onHello: (p: RawTicksPayload & { groups: string[] }) => void
  onTicks: (p: RawTicksPayload) => void
  onState: (s: RawFeedState) => void
}

export type SocketFactory = (url: string) => WebSocket

/** `/ws/raw` on the page's own host (Vite proxies it under `make dev`) */
function rawUrl(): string {
  const proto = location.protocol === 'https:' ? 'wss' : 'ws'
  return `${proto}://${location.host}/ws/raw`
}

/**
 * The Data drawer's socket to `/ws/raw` (enhancement 56): every broker tick, apart from
 * the main socket so its load cannot slow or drop the page's live frames. Open only while
 * the Broker ticks tab is on screen; reconnects with backoff until stopped.
 */
export class RawFeedSocket {
  private socket: WebSocket | null = null
  private isOpen = false
  private backoff = MIN_BACKOFF
  private stopped = true
  private timer: ReturnType<typeof setTimeout> | null = null
  private unwatch: (() => void) | null = null
  private filter: RawFilter = { groups: [], text: '' }

  constructor(
    private readonly handlers: RawFeedHandlers,
    private readonly factory: SocketFactory = (url) => new WebSocket(url),
  ) {}

  /** connects, and keeps reconnecting with backoff until `stop` */
  start() {
    this.stopped = false
    this.connect()
  }

  /** closes for good: the handlers come off first, so no 'closed' state and no reconnect */
  stop() {
    this.stopped = true
    if (this.timer) clearTimeout(this.timer)
    this.timer = null
    this.unwatch?.()
    this.unwatch = null
    const ws = this.socket
    this.socket = null
    this.isOpen = false
    if (ws) {
      ws.onopen = null
      ws.onmessage = null
      ws.onclose = null
      ws.onerror = null
      ws.close()
    }
  }

  /** Kept for reconnects; the server answers with a fresh `raw_hello`. */
  setFilter(filter: RawFilter) {
    this.filter = filter
    this.sendFilter()
  }

  /** the filter to the server, once open; before that, the open sends it */
  private sendFilter() {
    if (!this.socket || !this.isOpen) return
    this.socket.send(JSON.stringify({ type: 'filter', ...this.filter }))
  }

  /** connects again, once Admin is unlocked if it is locked: the server refuses it till then */
  private reconnect() {
    if (!useAdminLock.getState().locked) {
      this.connect()
      return
    }
    this.unwatch = useAdminLock.subscribe((s) => {
      if (s.locked) return
      this.unwatch?.()
      this.unwatch = null
      this.connect()
    })
  }

  /** a new socket; on open it sends the filter again, as a new connection starts unfiltered */
  private connect() {
    this.handlers.onState('connecting')
    const ws = this.factory(rawUrl())
    this.socket = ws
    ws.onopen = () => {
      this.isOpen = true
      this.backoff = MIN_BACKOFF
      this.handlers.onState('open')
      if (this.filter.groups.length > 0 || this.filter.text !== '') this.sendFilter()
    }
    ws.onmessage = (ev: MessageEvent<string>) => {
      const frame = JSON.parse(ev.data) as RawFrame
      if (frame.type === 'raw_hello') this.handlers.onHello(frame.payload)
      else if (frame.type === 'raw_ticks') this.handlers.onTicks(frame.payload)
    }
    ws.onclose = () => {
      this.socket = null
      this.isOpen = false
      this.handlers.onState('closed')
      if (this.stopped) return
      void refreshLock() // it closes when Admin locks (enhancement 93)
      this.timer = setTimeout(() => {
        this.reconnect()
      }, this.backoff)
      this.backoff = Math.min(MAX_BACKOFF, this.backoff * 2)
    }
    ws.onerror = () => {
      ws.close()
    }
  }
}
