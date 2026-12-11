import { ETF_TAB } from '../state/store'

export interface Tab {
  id: string
  label: string
}

/** One exchange's tabs on the dashboard (E32). */
export interface TabGroup {
  exchange: 'NSE' | 'MCX'
  tabs: Tab[]
}

/**
 * NSE: the indices, then BULLION (the gold and silver ETFs) while there are ETFs. MCX: one
 * tab per metal loaded. A group with no tabs is left out.
 */
export function tabGroups(indices: string[], hasEtfs: boolean, metals: string[]): TabGroup[] {
  const nse: Tab[] = indices.map((i) => ({ id: i, label: i }))
  if (hasEtfs) nse.push({ id: ETF_TAB, label: 'BULLION' })
  const mcx: Tab[] = metals.map((m) => ({ id: m, label: m }))
  const groups: TabGroup[] = [
    { exchange: 'NSE', tabs: nse },
    { exchange: 'MCX', tabs: mcx },
  ]
  return groups.filter((g) => g.tabs.length > 0)
}

/** Every tab's id, in order: what the rates strip may open. */
export function tabIds(groups: TabGroup[]): string[] {
  return groups.flatMap((g) => g.tabs.map((t) => t.id))
}

export type Exchange = TabGroup['exchange']
const EXCHANGES: readonly Exchange[] = ['NSE', 'MCX']

/** Exchanges whose tabs the trader has hidden, remembered in this browser. */
export const HIDDEN_EXCHANGES_KEY = 'tradedisha.hiddenExchanges'

/** `usePref`'s parser: the known exchanges in the stored list, in tab order; anything else: none */
export function asHiddenExchanges(v: unknown): Exchange[] {
  if (!Array.isArray(v)) return []
  return EXCHANGES.filter((e) => v.includes(e))
}

/** A group as the tab bar draws it: collapsed to its label when hidden. */
export interface ShownGroup extends TabGroup {
  collapsed: boolean
}

/**
 * Each group, collapsed if hidden, but never all of them: a hidden group stays open when no
 * other group is open, so there is always a tab to show.
 */
export function shownGroups(groups: TabGroup[], hidden: readonly Exchange[]): ShownGroup[] {
  const open = groups.filter((g) => !hidden.includes(g.exchange))
  return groups.map((g) => ({
    ...g,
    collapsed: hidden.includes(g.exchange) && open.length > 0,
  }))
}

/** The first open tab, when `selected` is in a collapsed group; else null (it stays). */
export function fallbackTab(shown: ShownGroup[], selected: string): string | null {
  const own = shown.find((g) => g.tabs.some((t) => t.id === selected))
  if (!own?.collapsed) return null
  return shown.find((g) => !g.collapsed)?.tabs[0]?.id ?? null
}
