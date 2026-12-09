import { clientLatency } from '../lib/latency'
import { syncMarketClock } from '../lib/marketClock'
import { useMarketStore } from '../state/store'
import type { Frame } from './types'

const MIN_BACKOFF = 500
const MAX_BACKOFF = 10_000

function wsUrl(): string {
  const proto = location.protocol === 'https:' ? 'wss' : 'ws'
  return `${proto}://${location.host}/ws`
}

/** Keeps one WebSocket open, with exponential reconnect, feeding the market store. */
export class MarketSocket {
  private socket: WebSocket | null = null
  private backoff = MIN_BACKOFF
  private stopped = false
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null

  start() {
    this.stopped = false
    this.connect()
    clientLatency.start()
  }

  stop() {
    this.stopped = true
    if (this.reconnectTimer) clearTimeout(this.reconnectTimer)
    this.socket?.close()
    this.socket = null
    clientLatency.stop()
  }

  private connect() {
    const store = useMarketStore.getState()
    store.setWs('connecting')
    const ws = new WebSocket(wsUrl())
    this.socket = ws

    ws.onopen = () => {
      this.backoff = MIN_BACKOFF
      useMarketStore.getState().setWs('open')
    }
    ws.onmessage = (ev: MessageEvent<string>) => {
      this.handle(JSON.parse(ev.data) as Frame)
    }
    ws.onclose = () => {
      useMarketStore.getState().setWs('closed')
      this.scheduleReconnect()
    }
    ws.onerror = () => {
      ws.close()
    }
  }

  private scheduleReconnect() {
    if (this.stopped) return
    this.reconnectTimer = setTimeout(() => {
      this.connect()
    }, this.backoff)
    this.backoff = Math.min(MAX_BACKOFF, this.backoff * 2)
  }

  private handle(frame: Frame) {
    const recvAt = Date.now()
    syncMarketClock(frame.t_mkt, recvAt)
    const s = useMarketStore.getState()
    switch (frame.type) {
      case 'hello':
        s.applyHello(
          frame.payload.health,
          frame.payload.instruments,
          frame.payload.prices,
          frame.payload.chains,
          frame.payload.candles,
          frame.payload.bias,
          frame.payload.parameters,
          frame.payload.signals_active,
          frame.payload.signals_today,
          frame.payload.gates,
          frame.payload.paper_trades,
          frame.payload.stats,
          frame.payload.flow,
        )
        s.applyBullion(frame.payload.bullion, frame.payload.bullion_candles)
        s.applyNews(frame.payload.news)
        s.applyBank(frame.payload.bank)
        s.applyQuotes(frame.payload.quotes)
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
      case 'bullion_candle':
        s.applyBullionCandle(frame.payload.metal, frame.payload.candle, frame.payload.overlay)
        break
      case 'tick':
        clientLatency.recordFrame(frame.t_out, recvAt)
        s.applyTick(frame.payload, recvAt)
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
