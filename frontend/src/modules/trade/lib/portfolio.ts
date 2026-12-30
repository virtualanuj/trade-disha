import type { PositionOut, ShareBookOut } from '../types'
import { totals, type Totals } from './shares'

/* The Portfolio pane's figures (spec §30.6): the shares kept from day to day, as they stand. */

export type PortfolioSort = 'symbol' | 'worth' | 'day' | 'net' | 'pct' | 'weight'

export interface PortfolioRow {
  held: PositionOut
  /** today's move as a percentage of what it was worth before it; null without a price */
  dayPct: number | null
  /** what selling it all now would make, as a percentage of its cost */
  pct: number | null
  /** its part of the portfolio's worth, 0 to 100; null while any share has no price */
  weight: number | null
}

export interface Portfolio {
  rows: PortfolioRow[]
  all: Totals & { dayPct: number | null; pct: number | null }
}

const pctOf = (part: number | null, whole: number | null): number | null =>
  part === null || whole === null || whole <= 0 ? null : (part / whole) * 100

/** yesterday's worth: today's less today's move */
const before = (value: number | null, day: number | null): number | null =>
  value === null || day === null ? null : value - day

const FIGURE: Record<Exclude<PortfolioSort, 'symbol'>, (r: PortfolioRow) => number | null> = {
  worth: (r) => r.held.value,
  day: (r) => r.dayPct,
  net: (r) => r.held.net,
  pct: (r) => r.pct,
  weight: (r) => r.weight,
}

/** the shares kept from day to day: paid for in full, and those bought with borrowed money */
export function keptIn(book: ShareBookOut): PositionOut[] {
  return [...book.holdings, ...book.funded]
}

/**
 * The portfolio's rows in the order asked for, and what they come to. A figure sorts largest
 * first and the symbols A to Z, the other way round when `flipped`; a share without the figure
 * goes last either way, and the symbol settles a tie.
 */
export function portfolioOf(
  held: readonly PositionOut[],
  by: PortfolioSort = 'worth',
  flipped = false,
): Portfolio {
  const sums = totals([...held])
  const rows = held.map((p) => ({
    held: p,
    dayPct: pctOf(p.day_gross, before(p.value, p.day_gross)),
    pct: pctOf(p.net, p.cost),
    weight: pctOf(p.value, sums.value),
  }))
  const bySymbol = (a: PortfolioRow, b: PortfolioRow) =>
    a.held.symbol.localeCompare(b.held.symbol) || a.held.product.localeCompare(b.held.product)
  if (by === 'symbol') rows.sort((a, b) => (flipped ? bySymbol(b, a) : bySymbol(a, b)))
  else {
    const of = FIGURE[by]
    rows.sort((a, b) => {
      const [x, y] = [of(a), of(b)]
      if (x === null || y === null) return x === y ? bySymbol(a, b) : x === null ? 1 : -1
      return (flipped ? x - y : y - x) || bySymbol(a, b)
    })
  }
  return {
    rows,
    all: {
      ...sums,
      dayPct: pctOf(sums.day, before(sums.value, sums.day)),
      pct: pctOf(sums.net, sums.cost),
    },
  }
}
