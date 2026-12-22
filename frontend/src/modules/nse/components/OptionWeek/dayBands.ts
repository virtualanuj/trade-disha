import type {
  IChartApiBase,
  IPrimitivePaneRenderer,
  IPrimitivePaneView,
  ISeriesPrimitive,
  SeriesAttachedParameter,
} from 'lightweight-charts'

import { toTime } from '../../../../core/lib/chartTime'
import { fmtPrice } from '../../../../core/lib/format'
import type { ChartDay, DayLevels } from '../../optionWeek'

type Target = Parameters<IPrimitivePaneRenderer['draw']>[0]

export interface BandColours {
  /** every other day's background */
  fill: string
  /** the line where a day starts */
  edge: string
  label: string
}

interface Drawn {
  x0: number
  x1: number
  label: string
  /** the picked strike's prices on it, a row each; none: no strike is picked */
  prices: readonly string[]
  shaded: boolean
}

const LABEL_Y = 4
const ROW = 13
const LABEL_FONT = '600 11px ui-sans-serif, system-ui, sans-serif'
const PRICE_FONT = '11px ui-sans-serif, system-ui, sans-serif'

/** a day's prices as written under its date */
export function priceRows(d: DayLevels): string[] {
  const close = d.over ? fmtPrice(d.close.price) : '—'
  return [
    `O ${fmtPrice(d.open.price)}  C ${close}`,
    `H ${fmtPrice(d.high.price)}  L ${fmtPrice(d.low.price)}`,
  ]
}

/** the bands lie behind the grid and the prices, the words above the grid */
type Layer = 'bands' | 'words'

class Renderer implements IPrimitivePaneRenderer {
  constructor(
    private readonly layer: Layer,
    private readonly drawn: readonly Drawn[],
    private readonly colours: BandColours,
  ) {}

  draw(target: Target): void {
    target.useMediaCoordinateSpace(({ context: ctx, mediaSize }) => {
      ctx.save()
      ctx.textBaseline = 'top'
      ctx.textAlign = 'center'
      this.drawn.forEach((d, i) => {
        const x0 = Math.max(0, d.x0)
        const x1 = Math.min(mediaSize.width, d.x1)
        if (x1 <= x0) return
        if (this.layer === 'words') {
          this.write(ctx, d, x0, x1)
          return
        }
        if (d.shaded) {
          ctx.fillStyle = this.colours.fill
          ctx.fillRect(x0, 0, x1 - x0, mediaSize.height)
        }
        if (i > 0 && d.x0 >= 0) {
          ctx.strokeStyle = this.colours.edge
          ctx.lineWidth = 1.5
          ctx.beginPath()
          ctx.moveTo(d.x0, 0)
          ctx.lineTo(d.x0, mediaSize.height)
          ctx.stroke()
        }
      })
      ctx.restore()
    })
  }

  /** a day's date, and its prices, in the middle of what shows of it: each where it is wide
   * enough, the prices all or none */
  private write(ctx: CanvasRenderingContext2D, d: Drawn, x0: number, x1: number): void {
    ctx.fillStyle = this.colours.label
    const write = (rows: readonly string[], y: number) => {
      if (rows.some((text) => ctx.measureText(text).width + 4 > x1 - x0)) return
      rows.forEach((text, n) => {
        ctx.fillText(text, (x0 + x1) / 2, y + n * ROW)
      })
    }
    ctx.font = LABEL_FONT
    write([d.label], LABEL_Y)
    ctx.font = PRICE_FONT
    write(d.prices, LABEL_Y + ROW)
  }
}

class View implements IPrimitivePaneView {
  constructor(
    private readonly owner: DayBands,
    private readonly layer: Layer,
  ) {}

  zOrder(): 'bottom' | 'normal' {
    return this.layer === 'bands' ? 'bottom' : 'normal'
  }

  renderer(): IPrimitivePaneRenderer | null {
    return this.owner.renderer(this.layer)
  }
}

/** The chart's days (E90): every other one shaded, a line where each starts, its date on top
 * and, under it, the picked strike's open, close, high and low.
 * Drawn on the time scale as it stands. */
export class DayBands implements ISeriesPrimitive {
  private chart: IChartApiBase | null = null
  private redraw: (() => void) | null = null
  private prices = new Map<number, string[]>()
  private readonly views: readonly IPrimitivePaneView[] = [
    new View(this, 'bands'),
    new View(this, 'words'),
  ]

  constructor(
    private readonly days: readonly ChartDay[],
    private readonly colours: BandColours,
  ) {}

  attached(param: SeriesAttachedParameter): void {
    this.chart = param.chart
    this.redraw = param.requestUpdate
  }

  detached(): void {
    this.chart = null
    this.redraw = null
  }

  /** write a strike's days under their dates; none clears them */
  showPrices(levels: readonly DayLevels[]): void {
    this.prices = new Map(levels.map((d) => [d.day, priceRows(d)]))
    this.redraw?.()
  }

  paneViews(): readonly IPrimitivePaneView[] {
    return this.views
  }

  /** the day drawn at `x`, in pixels from the pane's left; null before the chart is drawn */
  dayAt(x: number): number | null {
    const edges = this.edges()
    return edges ? (this.days[edges.filter((e) => e <= x).length]?.day ?? null) : null
  }

  /** where each day but the first starts */
  private edges(): number[] | null {
    const scale = this.chart?.timeScale()
    if (!scale) return null
    const x = (ms: number) => scale.timeToCoordinate(toTime(ms)) ?? 0
    // two days meet halfway between the last candle of one and the first of the next
    return this.days.slice(1).map((d, i) => (x(this.days[i]?.last ?? d.first) + x(d.first)) / 2)
  }

  renderer(layer: Layer): IPrimitivePaneRenderer | null {
    const edges = this.edges()
    if (!edges) return null
    const drawn = this.days.map((d, i) => ({
      x0: edges[i - 1] ?? -Infinity,
      x1: edges[i] ?? Infinity,
      label: d.label,
      prices: this.prices.get(d.day) ?? [],
      shaded: i % 2 === 1,
    }))
    return new Renderer(layer, drawn, this.colours)
  }
}
