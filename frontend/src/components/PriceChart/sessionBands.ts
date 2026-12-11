import type {
  IChartApiBase,
  IPrimitivePaneRenderer,
  IPrimitivePaneView,
  ISeriesPrimitive,
  Logical,
  SeriesAttachedParameter,
} from 'lightweight-charts'

import { type Band, SESSION_COLOUR_VAR, type SessionId, sessionBands } from '../../lib/sessions'

type Target = Parameters<IPrimitivePaneRenderer['draw']>[0]

const DAY_MS = 86_400_000
const FILL_ALPHA = 0.09
const INK_ALPHA = 0.75

/**
 * Where a moment sits on the chart's bar index: the bar holding it plus the share of that
 * bar gone by. A moment in a gap between bars (MCX closed overnight) sits at the end of the
 * bar before the gap; before the first or after the last bar it carries on at the bar size,
 * so a session still open runs on past the last bar.
 */
export function logicalAt(times: readonly number[], barMs: number, ms: number): number {
  const n = times.length
  const first = times[0]
  const last = times[n - 1]
  if (first === undefined || last === undefined) return 0
  if (ms <= first) return (ms - first) / barMs
  if (ms >= last) return n - 1 + (ms - last) / barMs
  let lo = 0
  let hi = n - 1
  while (lo < hi) {
    // the last bar at or before `ms`
    const mid = (lo + hi + 1) >> 1
    if ((times[mid] ?? 0) <= ms) lo = mid
    else hi = mid - 1
  }
  return lo + Math.min(1, (ms - (times[lo] ?? ms)) / barMs)
}

interface Drawn {
  id: SessionId
  x0: number
  x1: number
  marks: { label: string; x: number }[]
}

class Renderer implements IPrimitivePaneRenderer {
  constructor(
    private readonly drawn: readonly Drawn[],
    private readonly colours: Record<SessionId, string>,
  ) {}

  /**
   * Each band clipped to the pane, its label only when its start is on screen; the auction
   * lines start below the label row (y 14) so they never strike through a name.
   */
  draw(target: Target): void {
    target.useMediaCoordinateSpace(({ context: ctx, mediaSize }) => {
      ctx.save()
      ctx.font = '10px ui-sans-serif, system-ui, sans-serif'
      ctx.textBaseline = 'top'
      for (const d of this.drawn) {
        const x0 = Math.max(0, d.x0)
        const x1 = Math.min(mediaSize.width, d.x1)
        if (x1 <= x0) continue
        const colour = this.colours[d.id]
        ctx.fillStyle = colour
        ctx.globalAlpha = FILL_ALPHA
        ctx.fillRect(x0, 0, x1 - x0, mediaSize.height)
        ctx.globalAlpha = INK_ALPHA
        if (d.x0 >= 0) ctx.fillText(d.id, d.x0 + 3, 3)
        ctx.strokeStyle = colour
        ctx.setLineDash([3, 3])
        ctx.lineWidth = 1
        for (const m of d.marks) {
          if (m.x < 0 || m.x > mediaSize.width) continue
          const x = Math.round(m.x) + 0.5
          ctx.beginPath()
          ctx.moveTo(x, 14)
          ctx.lineTo(x, mediaSize.height)
          ctx.stroke()
          ctx.fillText(m.label, x + 3, 15)
        }
      }
      ctx.restore()
    })
  }
}

class View implements IPrimitivePaneView {
  constructor(private readonly layer: SessionBands) {}

  /** drawn under the series, so the bands sit behind the candles */
  zOrder(): 'bottom' {
    return 'bottom'
  }

  /** the layer's renderer, worked out from the time scale as it stands */
  renderer(): IPrimitivePaneRenderer | null {
    return this.layer.renderer()
  }
}

/**
 * The London and US sessions as faint background bands on the price pane, each labelled at
 * its start, with the LBMA auctions as dashed lines (E57). Always attached to the candle
 * series; it draws nothing until given bars with `show` on.
 */
export class SessionBands implements ISeriesPrimitive {
  private chart: IChartApiBase | null = null
  private requestUpdate: (() => void) | null = null
  private times: readonly number[] = []
  private barMs = 60_000
  private bands: Band[] = []
  private bandsFor = ''
  private readonly views: readonly IPrimitivePaneView[] = [new View(this)]

  constructor(private readonly colours: Record<SessionId, string>) {}

  /** keeps the chart (for its time scale) and the hook that asks for a repaint */
  attached(param: SeriesAttachedParameter): void {
    this.chart = param.chart
    this.requestUpdate = param.requestUpdate
  }

  /** the chart is gone: later `update` calls repaint nothing */
  detached(): void {
    this.chart = null
    this.requestUpdate = null
  }

  /** The bars' start times (epoch ms, in order) and their size; `show` false draws nothing. */
  update(times: readonly number[], barMs: number, show: boolean): void {
    this.times = show ? times : []
    this.barMs = barMs
    const first = this.times[0]
    const last = this.times[this.times.length - 1]
    // the bands depend only on the days drawn, so they are worked out again only when those change
    const key =
      first === undefined || last === undefined
        ? ''
        : `${String(Math.floor(first / DAY_MS))}-${String(Math.floor(last / DAY_MS))}`
    if (key !== this.bandsFor) {
      this.bandsFor = key
      this.bands =
        first === undefined || last === undefined ? [] : sessionBands(first, last + DAY_MS)
    }
    this.requestUpdate?.()
  }

  /** the single view, kept so every call returns the same array */
  paneViews(): readonly IPrimitivePaneView[] {
    return this.views
  }

  /** the bands in pixels for this paint; null (nothing drawn) with no chart or no bands */
  renderer(): IPrimitivePaneRenderer | null {
    const scale = this.chart?.timeScale()
    if (!scale || this.bands.length === 0) return null
    const x = (ms: number): number => {
      const at = logicalAt(this.times, this.barMs, ms) - 0.5 // a bar's centre is its logical
      return scale.logicalToCoordinate(at as Logical) ?? 0
    }
    const drawn = this.bands.map((b) => ({
      id: b.id,
      x0: x(b.startMs),
      x1: x(b.endMs),
      marks: b.marks.map((m) => ({ label: m.label, x: x(m.ms) })),
    }))
    return new Renderer(drawn, this.colours)
  }
}

/** The bands' colours from the theme's CSS variables. */
export function sessionColours(read: (name: string) => string): Record<SessionId, string> {
  return { LDN: read(SESSION_COLOUR_VAR.LDN), US: read(SESSION_COLOUR_VAR.US) }
}
