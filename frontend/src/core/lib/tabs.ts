export interface Tab {
  id: string
  label: string
}

/** One exchange's tabs on the dashboard: those of every market on it (NSE, MCX). */
export interface TabGroup {
  exchange: Exchange
  tabs: Tab[]
}

/**
 * Each market's tab ids under its exchange, in the app's order (NSE: the indices, then one tab
 * for all the shares; MCX: one tab per contract loaded). Markets on one exchange share a group,
 * at the first one's place. A group with no tabs is left out.
 */
export function tabGroups(
  markets: readonly {
    exchange: Exchange
    tabs: readonly string[]
    /** a tab's name where it is not its id (`MarketContribution.tabLabels`) */
    labels?: Readonly<Record<string, string>> | undefined
  }[],
): TabGroup[] {
  const groups = new Map<Exchange, Tab[]>()
  for (const m of markets) {
    if (m.tabs.length === 0) continue
    const tabs = m.tabs.map((id) => ({ id, label: m.labels?.[id] ?? id }))
    groups.set(m.exchange, [...(groups.get(m.exchange) ?? []), ...tabs])
  }
  return [...groups].map(([exchange, tabs]) => ({ exchange, tabs }))
}

/** Every tab's id, in order: what the rates strip may open. */
export function tabIds(groups: TabGroup[]): string[] {
  return groups.flatMap((g) => g.tabs.map((t) => t.id))
}

/** One tab's name on the bar; null when no market offers it. */
export function tabLabel(groups: TabGroup[], id: string): string | null {
  return groups.flatMap((g) => g.tabs).find((t) => t.id === id)?.label ?? null
}

/** an exchange's name as its market module gives it ('NSE', 'MCX') */
export type Exchange = string

/** Exchanges whose tabs the trader has hidden, remembered in this browser. */
export const HIDDEN_EXCHANGES_KEY = 'tradedisha.hiddenExchanges'

/** `usePref`'s parser: the stored names (an exchange this app lacks is kept, and ignored);
 * anything else: none */
export function asHiddenExchanges(v: unknown): Exchange[] {
  if (!Array.isArray(v)) return []
  return v.filter((e): e is string => typeof e === 'string')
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
