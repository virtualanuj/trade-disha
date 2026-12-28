import { FrameBatch } from '../lib/frameBatch'
import { frameLog, utf8Bytes } from '../lib/frameLog'
import { clientLatency } from '../lib/latency'
import { syncMarketClock } from '../lib/marketClock'
import type { FrameHandler, FrameLine, FrameModule } from '../lib/modules'
import { recheckSession } from '../lib/session'
import { useMarketStore } from '../state/store'
import type { Frame, HelloPayload, WireFrame } from './types'

const MIN_BACKOFF = 500
const MAX_BACKOFF = 10_000
/** how often a quiet socket is asked for a frame; the server answers every ping */
export const PING_MS = 5_000
/** how long a ping may go unanswered before the socket is taken for dead */
export const SILENT_MS = 15_000

/** a module's frame type: who reads it, and its line for the Live Feeds drawer */
interface Route {
  owner: string
  handle: FrameHandler
  line: FrameLine | undefined
}

/** each module frame type's route; a type two modules claim is a mistake */
export function frameRoutes(modules: readonly FrameModule[]): Map<string, Route> {
  const routes = new Map<string, Route>()
  for (const m of modules) {
    for (const [type, handle] of Object.entries(m.frames)) {
      const held = routes.get(type)
      if (held) throw new Error(`frame '${type}' is both ${held.owner}'s and ${m.name}'s`)
      routes.set(type, { owner: m.name, handle, line: m.lines?.[type] })
    }
  }
  return routes
}

/** A socket's handlers off: nothing it reports any more reaches the store. */
function detach(ws: WebSocket) {
  ws.onopen = null
  ws.onmessage = null
  ws.onclose = null
  ws.onerror = null
}

/** `/ws` on the page's own host (Vite proxies it under `make dev`) */
function wsUrl(): string {
  const proto = location.protocol === 'https:' ? 'wss' : 'ws'
  return `${proto}://${location.host}/ws`
}

let pageBuild: string | null = null

/** Forget the build this page came from (tests). */
export function forgetBuild() {
  pageBuild = null
}

/**
 * Whether the app that answers is another build than the one that served this page (spec
 * §2.5). The first hello says which that was; run from source there is none to compare.
 */
function servedByAnother(build: string): boolean {
  if (!build) return false
  pageBuild ??= build
  return build !== pageBuild
}

/**
 * A hello into the stores: core's part, then each module's (a market the app does not run
 * sends none of its keys, and its module reads them as empty), then the open tab gives way
 * if no market offers it any more. Hello replaces all live state.
 */
export function applyHello(p: HelloPayload, modules: readonly FrameModule[]) {
  if (servedByAnother(p.health.build)) {
    location.reload() // a release replaced the app: this page's code is the old one's
    return
  }
  const s = useMarketStore.getState()
  s.applyHello(p)
  for (const m of modules) m.hello(p)
  s.settleTab()
}

/**
 * Keeps one WebSocket open, with exponential reconnect, feeding the stores: core's frames
 * go to core's store, a market's to its module, and `hello` to both.
 *
 * A socket can stay open and go silent (a stalled backend, a dead network path): the page
 * would show frozen prices as live. So a quiet socket is pinged, and one that leaves a
 * ping unanswered for `SILENT_MS` is dropped and treated as closed at once (a dead
 * connection may never report its close), and the usual reconnect follows.
 */
export class MarketSocket {
  private socket: WebSocket | null = null
  private backoff = MIN_BACKOFF
  private stopped = false
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null
  private pingTimer: ReturnType<typeof setInterval> | null = null
  private lastRecv = 0
  /** when the unanswered ping was sent; null when none is awaited */
  private pingSentAt: number | null = null
  private readonly routes: Map<string, Route>
  /** frames received and not yet applied: all of them go in at the next paint (spec §13.4) */
  private readonly batch = new FrameBatch<{ wire: WireFrame; recvAt: number }>((f) => {
    this.handle(f.wire, f.recvAt)
  })

  /** `modules`: the app's (`src/apps/<app>.ts`); each frame type a module declares is its own */
  constructor(private readonly modules: readonly FrameModule[] = []) {
    this.routes = frameRoutes(modules)
  }

  /** connects, and starts the latency summary; reconnects until `stop` */
  start() {
    this.stopped = false
    this.connect()
    clientLatency.start()
  }

  /** closes for good: no reconnect, and the old socket's late close is ignored */
  stop() {
    this.stopped = true
    if (this.reconnectTimer) clearTimeout(this.reconnectTimer)
    this.stopWatchdog()
    if (this.socket) {
      // its close event comes later, maybe after the next socket opened: it must not count
      detach(this.socket)
      this.socket.close()
    }
    this.socket = null
    this.batch.drop()
    clientLatency.stop()
  }

  /** a new socket; each message is logged for the Live Feeds drawer as it comes, and applied
   * with the others of its paint */
  private connect() {
    const store = useMarketStore.getState()
    store.setWs('connecting')
    const ws = new WebSocket(wsUrl())
    this.socket = ws

    ws.onopen = () => {
      this.backoff = MIN_BACKOFF
      useMarketStore.getState().setWs('open')
      this.startWatchdog(ws)
    }
    ws.onmessage = (ev: MessageEvent<string>) => {
      this.lastRecv = Date.now()
      const frame = JSON.parse(ev.data) as WireFrame
      const route = this.routes.get(frame.type)
      // the Live Feeds drawer's log, each frame with its owner
      frameLog.record(frame, utf8Bytes(ev.data), this.lastRecv, route?.owner, route?.line)
      this.batch.add({ wire: frame, recvAt: this.lastRecv })
    }
    ws.onclose = () => {
      this.closed()
    }
    ws.onerror = () => {
      ws.close()
    }
  }

  /** the socket is gone, closed or dropped by the watchdog: 'closed' state, then a reconnect.
   * The server closes it when the sign-in ends, so that is asked too */
  private closed() {
    this.stopWatchdog()
    recheckSession()
    useMarketStore.getState().setWs('closed')
    this.scheduleReconnect()
  }

  /** checks `ws` every `PING_MS`; the open counts as the last receipt */
  private startWatchdog(ws: WebSocket) {
    this.stopWatchdog()
    this.lastRecv = Date.now()
    this.pingTimer = setInterval(() => {
      this.watch(ws)
    }, PING_MS)
  }

  /** no more checks, and no ping awaited */
  private stopWatchdog() {
    if (this.pingTimer) clearInterval(this.pingTimer)
    this.pingTimer = null
    this.pingSentAt = null
  }

  /**
   * Ping, unless a ping is still unanswered; drop the socket once one has been for
   * `SILENT_MS`. Judged from the ping, not the last frame: a timer slowed in a hidden tab
   * must not take its own delay for the server's silence.
   */
  private watch(ws: WebSocket) {
    const now = Date.now()
    const sent = this.pingSentAt
    if (sent !== null && this.lastRecv < sent) {
      if (now - sent < SILENT_MS) return
      detach(ws)
      ws.close()
      this.socket = null
      this.closed()
      return
    }
    ws.send('{"type":"ping"}')
    this.pingSentAt = now
  }

  /** reconnects after the backoff, which doubles up to `MAX_BACKOFF` and resets on an open */
  private scheduleReconnect() {
    if (this.stopped) return
    this.reconnectTimer = setTimeout(() => {
      this.connect()
    }, this.backoff)
    this.backoff = Math.min(MAX_BACKOFF, this.backoff * 2)
  }

  /**
   * One frame into the stores. Every frame re-bases the market clock on its `t_mkt` first;
   * price frames (a module's `tick` and `bullion`, and `quotes` set off by a tick) are timed
   * for latency. `recvAt`: when it came, which is earlier than now by its wait for the paint.
   */
  private handle(wire: WireFrame, recvAt: number) {
    syncMarketClock(wire.t_mkt, recvAt)
    const route = this.routes.get(wire.type)
    if (route) {
      route.handle(wire, recvAt)
      return
    }
    const frame = wire as Frame
    const s = useMarketStore.getState()
    switch (frame.type) {
      case 'hello':
        applyHello(frame.payload, this.modules)
        break
      case 'quotes':
        if (frame.lat) clientLatency.recordFrame(frame.t_out, recvAt, frame.lat) // set off by a tick
        s.applyQuotes(frame.payload)
        break
      case 'news':
        s.applyNews(frame.payload)
        break
      case 'chart_bar':
        s.applyChartBar(frame.payload)
        break
      case 'chart_forming':
        s.applyForming(frame.payload.bars)
        break
      case 'health':
        s.applyHealth(frame.payload)
        break
      case 'bias':
        s.applyBias(frame.payload.bias, frame.payload.overlay, frame.payload.gates)
        break
      case 'signal':
        s.applySignal(frame.payload.signal, frame.payload.gates)
        break
      case 'signal_live':
        s.applySignalLive(frame.payload.signals)
        break
      case 'parameters':
        s.applyParameters(frame.payload, frame.payload.effective_from_minute_ts)
        break
      case 'disclaimer':
        s.applyDisclaimer(frame.payload)
        break
      case 'pong':
        break
    }
  }
}
