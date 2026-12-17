import { frameLog, utf8Bytes } from '../lib/frameLog'
import { clientLatency } from '../lib/latency'
import { syncMarketClock } from '../lib/marketClock'
import { useMarketStore } from '../state/store'
import type { BullionOut, Frame } from './types'

const MIN_BACKOFF = 500
const MAX_BACKOFF = 10_000
/** how often a quiet socket is asked for a frame; the server answers every ping */
export const PING_MS = 5_000
/** how long a ping may go unanswered before the socket is taken for dead */
export const SILENT_MS = 15_000

/** the bullion snapshot of an app without bullion (its hello has none) */
const NO_BULLION: BullionOut = { metals: [], ratio: null }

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

/**
 * Keeps one WebSocket open, with exponential reconnect, feeding the market store.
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
    clientLatency.stop()
  }

  /** a new socket; each message is logged for the Data drawer (E56), then applied */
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
      const frame = JSON.parse(ev.data) as Frame
      frameLog.record(frame, utf8Bytes(ev.data), this.lastRecv) // the Data drawer's log (E56)
      this.handle(frame)
    }
    ws.onclose = () => {
      this.closed()
    }
    ws.onerror = () => {
      ws.close()
    }
  }

  /** the socket is gone, closed or dropped by the watchdog: 'closed' state, then a reconnect */
  private closed() {
    this.stopWatchdog()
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
   * One frame into the store. Every frame re-bases the market clock on its `t_mkt` first;
   * price frames (`tick`, and `bullion` / `quotes` set off by a tick) are timed for latency.
   */
  private handle(frame: Frame) {
    const recvAt = Date.now()
    syncMarketClock(frame.t_mkt, recvAt)
    const s = useMarketStore.getState()
    switch (frame.type) {
      case 'hello': {
        // a market the app does not run sends none of its keys: read as empty
        const p = frame.payload
        s.applyHello(
          p.health,
          p.instruments ?? [],
          p.prices ?? [],
          p.chains ?? [],
          p.candles ?? [],
          p.bias,
          p.parameters,
          p.signals_active,
          p.signals_today,
          p.gates,
          p.paper_trades,
          p.stats ?? [],
          p.flow ?? [],
        )
        s.applyBullion(p.bullion ?? NO_BULLION, p.bullion_candles ?? [])
        s.applyNews(p.news)
        s.applyBank(p.bank)
        s.applyQuotes(p.quotes)
        s.applyBullionChains(p.bullion_chains ?? [])
        break
      }
      case 'bullion_chain':
        s.applyBullionChains(frame.payload)
        break
      case 'quotes':
        if (frame.lat) clientLatency.recordFrame(frame.t_out, recvAt, frame.lat) // US (enh. 43)
        s.applyQuotes(frame.payload)
        break
      case 'bank':
        s.applyBank(frame.payload)
        break
      case 'news':
        s.applyNews(frame.payload)
        break
      case 'bullion':
        if (frame.lat) clientLatency.recordFrame(frame.t_out, recvAt, frame.lat) // MCX (enh. 43)
        s.applyBullion(frame.payload)
        break
      case 'chart_bar':
        s.applyChartBar(frame.payload)
        break
      case 'chart_forming':
        s.applyForming(frame.payload.bars)
        break
      case 'bullion_candle':
        s.applyBullionCandle(frame.payload.metal, frame.payload.candle, frame.payload.overlay)
        break
      case 'tick':
        clientLatency.recordFrame(frame.t_out, recvAt)
        s.applyTick(frame.payload)
        break
      case 'health':
        s.applyHealth(frame.payload)
        break
      case 'chain':
        s.applyChain(frame.payload)
        break
      case 'candle':
        s.applyCandle(frame.payload.index, frame.payload.role, frame.payload.candle)
        break
      case 'bias':
        s.applyBias(frame.payload.bias, frame.payload.overlay, frame.payload.gates)
        break
      case 'signal':
        s.applySignal(frame.payload.signal, frame.payload.gates)
        break
      case 'stats':
        s.applyStats(frame.payload)
        break
      case 'paper_trade':
        s.applyTrades(frame.payload.trades)
        break
      case 'signal_live':
        s.applySignalLive(frame.payload.signals)
        break
      case 'parameters':
        s.applyParameters(frame.payload, frame.payload.effective_from_minute_ts)
        break
      case 'flow':
        s.applyFlow(frame.payload)
        break
      case 'pong':
        break
    }
  }
}
