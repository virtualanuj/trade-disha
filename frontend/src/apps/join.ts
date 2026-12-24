import type { AppDefinition } from '../core/lib/modules'

/** each one once, where it first comes */
const once = <T extends { name: string }>(all: readonly T[]): T[] => [
  ...new Map(all.map((x) => [x.name, x])).values(),
]

/**
 * Apps run together (`TRADEDISHA_APP=nse,bullion`) as one page, in the order given
 * (`chosenApps`) and joined as the backend joins them (`core:apps.py:find_app`): each app's own
 * market (its first), then the markets they read (macro), then the features (the trades). The
 * build writes the module that calls this (`vite.config.ts`).
 */
export function joinApps(apps: readonly AppDefinition[]): AppDefinition {
  const own = apps.flatMap((a) => a.modules.slice(0, 1))
  const rest = apps.flatMap((a) => a.modules.slice(1))
  return {
    name: apps.map((a) => a.name).join(','),
    modules: once([
      ...own,
      ...rest.filter((m) => m.trading === undefined),
      ...rest.filter((m) => m.trading !== undefined),
    ]),
    connectors: once(apps.flatMap((a) => a.connectors)),
  }
}
