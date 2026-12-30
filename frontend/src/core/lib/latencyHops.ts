import type { HopOut } from '../api/types'
import { LAT_MARKETS, splitHop } from './latency'
import type { LatMarket } from './latency'

/** The hops kept per market, in the order a price travels (spec §12.5). */
export const MARKET_HOPS = ['src_to_in', 'in_to_out', 'out_to_recv', 'recv_to_paint'] as const

/** The three hops the budget covers: from the app taking a tick in to the page painting it. */
export const BUDGETED_HOPS = ['in_to_out', 'out_to_recv', 'recv_to_paint'] as const

export const MARKET_NAME: Record<LatMarket, string> = {
  nse: 'NSE',
  shares: 'Shares',
  mcx: 'MCX',
  spot: 'Spot',
}

/** The same budget for every market (p95, ms; spec §12.2); the source hop has none. */
export const BUDGET_P95: Readonly<Record<string, number>> = {
  in_to_out: 50,
  out_to_recv: 20,
  recv_to_paint: 16,
  loop_lag: 20,
}

/** Ingest to painted, the three hops together (p95, ms; spec §12.2). */
export const TOTAL_BUDGET = 250

/** One market's hops by base name. */
export type MarketGrid = Map<string, Partial<Record<LatMarket, HopOut>>>

/** `/metrics` hops by base hop and market. */
export function byMarket(hops: readonly HopOut[]): MarketGrid {
  const out: MarketGrid = new Map()
  for (const h of hops) {
    const { base, market } = splitHop(h.hop)
    out.set(base, { ...out.get(base), [market]: h })
  }
  return out
}

/** The markets the app loads: those whose hops `/metrics` lists (each app keeps only its
 * own markets' hops). */
export function loadedMarkets(grid: MarketGrid): LatMarket[] {
  return LAT_MARKETS.filter((mk) => MARKET_HOPS.some((b) => grid.get(b)?.[mk] !== undefined))
}

/** p95 above the hop's budget; a hop with no budget or no samples never is */
export function overBudget(base: string, h: HopOut | undefined): boolean {
  const budget = BUDGET_P95[base]
  return budget !== undefined && h !== undefined && h.n > 0 && h.p95 > budget
}

/** How a market stands against the budget. */
export interface Total {
  /** the budgeted hops' p95 added up, over those with samples; null with none */
  p95: number | null
  /** the budgeted hops with no samples: the sum leaves them out */
  missing: readonly string[]
  /** `over`: the sum is past the total, or a hop past its own */
  state: 'ok' | 'over' | 'none'
}

/** One market's ingest to painted: the sum of its three budgeted hops' p95 (spec §12.2). */
export function total(grid: MarketGrid, market: LatMarket): Total {
  let sum = 0
  let any = false
  let over = false
  const missing: string[] = []
  for (const base of BUDGETED_HOPS) {
    const h = grid.get(base)?.[market]
    if (h === undefined || h.n === 0) {
      missing.push(base)
      continue
    }
    any = true
    sum += h.p95
    over ||= overBudget(base, h)
  }
  if (!any) return { p95: null, missing, state: 'none' }
  return { p95: sum, missing, state: over || sum > TOTAL_BUDGET ? 'over' : 'ok' }
}
