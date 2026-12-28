import { postClientLatency } from '../api/client'
import type { ClientLatencyIn, MarketLatencyIn } from '../api/types'

/** frames waiting for one paint; far more than a paint ever has, so only a safety cap */
const MAX_PENDING = 1000

/** The markets whose prices are timed: NSE's `tick` frames, an open share's `share` frames
 * (on its own socket), MCX's `bullion` frames and cTrader spot's `quotes` frames, each only
 * when a tick of theirs set it off. */
export type LatMarket = 'nse' | 'shares' | 'mcx' | 'spot'
export const LAT_MARKETS: readonly LatMarket[] = ['nse', 'shares', 'mcx', 'spot']

/** A hop name from `/metrics` as its base and market: NSE's are unsuffixed, `in_to_out_mcx`
 * is MCX's `in_to_out`. The unsuffixed others read as NSE's too: `loop_lag` (shared) and
 * `bullion_eval_lag` (MCX's, which the overlay shows in the MCX section). */
export function splitHop(hop: string): { base: string; market: LatMarket } {
  for (const m of ['shares', 'mcx', 'spot'] as const) {
    if (hop.endsWith(`_${m}`)) return { base: hop.slice(0, -m.length - 1), market: m }
  }
  return { base: hop, market: 'nse' }
}

interface Latest {
  out_to_recv: number | null
  recv_to_paint: number | null
}

/** one market's sample lists, started afresh after each post */
const emptySamples = (): MarketLatencyIn => ({ out_to_recv_ms: [], recv_to_paint_ms: [] })
const emptyMarkets = (): Record<LatMarket, MarketLatencyIn> => ({
  nse: emptySamples(),
  shares: emptySamples(),
  mcx: emptySamples(),
  spot: emptySamples(),
})

/**
 * Collects browser-side latency samples per market and posts a summary once a minute.
 * out_to_recv: backend send → browser receive. recv_to_paint: receive → next animation frame.
 *
 * One animation-frame callback measures every frame received since the last paint, so a
 * burst of frames queues one callback, not one each. A hidden tab paints nothing, so no
 * paint is sampled while hidden: otherwise the callbacks pile up for as long as the tab is
 * in the background, then all run at once and each reports minutes of "paint" time.
 */
export class ClientLatency {
  private samples = emptyMarkets()
  /** receive times of frames not yet painted, with their market */
  private pending: { recv: number; market: LatMarket }[] = []
  private scheduled = false
  private timer: ReturnType<typeof setInterval> | null = null

  /** Latest per-hop samples per market for the debug overlay; null before the first. */
  latest: Record<LatMarket, Latest> = {
    nse: { out_to_recv: null, recv_to_paint: null },
    shares: { out_to_recv: null, recv_to_paint: null },
    mcx: { out_to_recv: null, recv_to_paint: null },
    spot: { out_to_recv: null, recv_to_paint: null },
  }

  private readonly onVisibility = () => {
    if (document.hidden) this.pending = [] // they would be measured on the tab's return
  }

  /** posts a summary every minute, and drops unpainted frames when the tab hides; idempotent */
  start() {
    if (this.timer) return
    this.timer = setInterval(() => {
      void this.flush()
    }, 60_000)
    document.addEventListener('visibilitychange', this.onVisibility)
  }

  /** no more posts; samples not yet posted stay */
  stop() {
    if (this.timer) clearInterval(this.timer)
    this.timer = null
    document.removeEventListener('visibilitychange', this.onVisibility)
  }

  /**
   * One price frame: `tOut` the server's send stamp, `tRecv` the page's receipt (wall ms).
   * A transit outside 0 to 60 s (the two clocks apart) is not sampled; the paint still is.
   */
  recordFrame(tOut: number, tRecv: number, market: LatMarket = 'nse') {
    const d = tRecv - tOut
    if (d >= 0 && d < 60_000) {
      this.samples[market].out_to_recv_ms.push(d)
      this.latest[market].out_to_recv = d
    }
    if (document.hidden || this.pending.length >= MAX_PENDING) return
    this.pending.push({ recv: tRecv, market })
    if (this.scheduled) return
    this.scheduled = true
    requestAnimationFrame(() => {
      this.scheduled = false
      this.painted()
    })
  }

  /**
   * The frames received so far are on their way to the screen: each one's receive → paint is
   * sampled. Called from the animation frame `recordFrame` asks for, and by a socket that
   * applies its frames in an animation frame itself (`frameBatch.ts`), once they are drawn.
   */
  painted() {
    const paintedAt = Date.now()
    for (const { recv, market: m } of this.pending) {
      const p = paintedAt - recv
      this.samples[m].recv_to_paint_ms.push(p)
      this.latest[m].recv_to_paint = p
    }
    this.pending = []
  }

  /** posts what was sampled since the last post and starts afresh; nothing to post, no request.
   * A failed post loses that minute's samples. */
  async flush() {
    const s = this.samples
    const any = LAT_MARKETS.some(
      (m) => s[m].out_to_recv_ms.length > 0 || s[m].recv_to_paint_ms.length > 0,
    )
    if (!any) return
    const body: ClientLatencyIn = { ...s.nse, shares: s.shares, mcx: s.mcx, spot: s.spot }
    this.samples = emptyMarkets()
    try {
      await postClientLatency(body)
    } catch {
      // metrics are best-effort
    }
  }
}

export const clientLatency = new ClientLatency()
