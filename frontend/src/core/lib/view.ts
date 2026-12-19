import type { PageEntry } from './modules'

/** The page shown: the dashboard, or a module's own page by its id (`PageEntry`). Kept in
 * the URL hash so reload and the back button work. */
export type View = string

export const DASHBOARD = 'dashboard'

/**
 * "#bank" → bank, if the app has that page ("#journal", its old name, too); anything else,
 * a page of another app's among them, is the dashboard.
 */
export function viewFromHash(hash: string, pages: readonly PageEntry[]): View {
  const name = hash.replace(/^#/, '')
  return pages.find((p) => p.id === name || p.was?.includes(name))?.id ?? DASHBOARD
}

/** The hash for a page; the dashboard has none. */
export function hashFor(view: View): string {
  return view === DASHBOARD ? '' : view
}
