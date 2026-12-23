import { useCallback, useEffect, useMemo, useRef } from 'react'

import { usePref } from './usePref'

/** The dashboard panels that can be minimised. */
export const PANEL_IDS = [
  'tiles',
  'bias', // "Market view": the meter with its evidence
  'signal',
  'trades',
  'chart',
  'history',
  'chain',
  'news', // "Headlines", under the option chain
] as const

export type PanelId = (typeof PANEL_IDS)[number]

/** Each panel's name, for the Dashboard tab's note of what is minimised or closed. */
export const PANEL_NAMES: Record<PanelId, string> = {
  tiles: 'Index or metal',
  bias: 'Market view',
  signal: 'Signal',
  trades: 'Open paper trades',
  chart: 'Price chart',
  history: 'Signals today',
  chain: 'Option chain',
  news: 'Headlines',
}
export type Minimised = Record<PanelId, boolean>

export const PANELS_KEY = 'tradedisha.panels'

export const NONE_MINIMISED: Minimised = {
  tiles: false,
  bias: false,
  signal: false,
  trades: false,
  chart: false,
  history: false,
  chain: false,
  news: false,
}

/**
 * What moves up and down the left column: every panel on its own (Market view holds the
 * evidence). The option chain and the headlines share the right-hand column and do not move.
 */
export const UNIT_IDS = ['tiles', 'signal', 'bias', 'chart', 'trades', 'history'] as const

export type UnitId = (typeof UNIT_IDS)[number]
export type Order = readonly UnitId[]

export const ORDER_KEY = 'tradedisha.panelOrder'
export const DEFAULT_ORDER: Order = UNIT_IDS
const NONE_ABSENT: readonly PanelId[] = []

/** The unit a panel moves with; null for a panel that does not move. */
export function unitOf(id: PanelId): UnitId | null {
  return id === 'chain' || id === 'news' ? null : id
}

/**
 * A stored order, if that is what `v` is: unknown and repeated ids are dropped and any
 * unit it does not mention is added at the end. Otherwise the default order.
 */
export function parseOrder(v: unknown): Order {
  if (!Array.isArray(v)) return DEFAULT_ORDER
  const known = new Set<unknown>(UNIT_IDS)
  const out: UnitId[] = []
  for (const id of [...(v as unknown[]), ...UNIT_IDS]) {
    if (known.has(id) && !out.includes(id as UnitId)) out.push(id as UnitId)
  }
  return out.every((id, i) => id === DEFAULT_ORDER[i]) ? DEFAULT_ORDER : out
}

/**
 * `order` with `unit` one place up (-1) or down (+1); `order` itself at either end. A unit in
 * `absent` (not on this app's page) is stepped over, so a move always shows; it keeps its
 * place for the app that has it.
 */
export function moveUnit(
  order: Order,
  unit: UnitId,
  dir: -1 | 1,
  absent: readonly PanelId[] = NONE_ABSENT,
): Order {
  const from = order.indexOf(unit)
  let to = from + dir
  for (let at = order[to]; at !== undefined && absent.includes(at); at = order[to]) to += dir
  const other = order[to]
  if (from < 0 || other === undefined) return order
  const next = [...order]
  next[from] = other
  next[to] = unit
  return next.every((id, i) => id === DEFAULT_ORDER[i]) ? DEFAULT_ORDER : next
}

/** `usePref`'s parser: the stored minimised flags, if that is what `v` is; otherwise nothing
 * minimised. */
export function parsePanels(v: unknown): Minimised {
  if (typeof v !== 'object' || v === null || Array.isArray(v)) return NONE_MINIMISED
  const stored = v as Record<string, unknown>
  const out = { ...NONE_MINIMISED }
  for (const id of PANEL_IDS) out[id] = stored[id] === true
  return out
}

export interface Panels {
  minimised: Minimised
  /** the left column's units, top to bottom */
  order: Order
  /** the panels minimised, in panel order: what the Dashboard tab's indicator counts */
  hidden: PanelId[]
  toggleMinimise: (id: PanelId) => void
  /** expand a minimised panel; does nothing to one that is already showing */
  open: (id: PanelId) => void
  /** whether a panel can go up (-1) or down (+1); never for one that does not move */
  canMove: (id: PanelId, dir: -1 | 1) => boolean
  /** move a panel one place */
  move: (id: PanelId, dir: -1 | 1) => void
}

/**
 * Which panels are minimised and what order they are in, remembered in this browser.
 * `absent` (a stable list): the panels this app's page has not got (the open trades, in one
 * without trades). Their saved state is kept, but nothing counts or moves past them.
 */
export function usePanels(absent: readonly PanelId[] = NONE_ABSENT): Panels {
  const [minimised, store] = usePref(PANELS_KEY, parsePanels)
  /** the flags as last written, so two changes in the same moment both land */
  const latest = useRef(minimised)

  const write = useCallback(
    (change: (now: Minimised) => Minimised) => {
      const next = change(latest.current)
      if (next === latest.current) return
      latest.current = next
      store(next)
    },
    [store],
  )
  const toggleMinimise = useCallback(
    (id: PanelId) => {
      write((m) => ({ ...m, [id]: !m[id] }))
    },
    [write],
  )
  const open = useCallback(
    (id: PanelId) => {
      write((m) => (m[id] ? { ...m, [id]: false } : m))
    },
    [write],
  )

  const [order, storeOrder] = usePref(ORDER_KEY, parseOrder)
  const latestOrder = useRef(order)
  const writeOrder = useCallback(
    (next: Order) => {
      if (next === latestOrder.current) return
      latestOrder.current = next
      storeOrder(next)
    },
    [storeOrder],
  )
  const move = useCallback(
    (id: PanelId, dir: -1 | 1) => {
      const unit = unitOf(id)
      if (unit) writeOrder(moveUnit(latestOrder.current, unit, dir, absent))
    },
    [writeOrder, absent],
  )
  const canMove = useCallback(
    (id: PanelId, dir: -1 | 1) => {
      const unit = unitOf(id)
      return unit !== null && moveUnit(order, unit, dir, absent) !== order
    },
    [order, absent],
  )

  const hidden = useMemo(
    () => PANEL_IDS.filter((id) => minimised[id] && !absent.includes(id)),
    [minimised, absent],
  )

  return useMemo(
    () => ({
      minimised,
      order,
      hidden,
      toggleMinimise,
      open,
      canMove,
      move,
    }),
    [minimised, order, hidden, toggleMinimise, open, canMove, move],
  )
}

/**
 * Calls `open` when `ids` contains one not seen before in this page load: a new signal or
 * a newly opened trade brings its panel back, but only once, so minimising it again
 * sticks until the next new one.
 */
export function useOpenOnNew(ids: string[], open: () => void): void {
  const seen = useRef(new Set<string>())
  const key = ids.join('|')
  useEffect(() => {
    let fresh = false
    for (const id of key ? key.split('|') : []) {
      if (!seen.current.has(id)) {
        seen.current.add(id)
        fresh = true
      }
    }
    if (fresh) open()
  }, [key, open])
}
