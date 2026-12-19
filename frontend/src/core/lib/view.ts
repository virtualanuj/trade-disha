import { useSyncExternalStore } from 'react'

import type { PageEntry } from './modules'

/** The page shown: the dashboard, or a module's own page by its id (`PageEntry`). Kept in
 * the URL hash so reload and the back button work. */
export type View = string

export const DASHBOARD = 'dashboard'

const subscribe = (changed: () => void) => {
  window.addEventListener('hashchange', changed)
  return () => {
    window.removeEventListener('hashchange', changed)
  }
}
const read = () => location.hash.replace(/^#/, '')

/** The URL's hash without its '#', following it: which page, and which view of that page. */
export function useHash(): string {
  return useSyncExternalStore(subscribe, read)
}

/**
 * "trades" → the trades page, if the app has it, and so is any other hash the page answers to
 * (`also`: "bank"); anything else, a page of another app's among them, is the dashboard.
 */
export function viewFromHash(hash: string, pages: readonly PageEntry[]): View {
  const name = hash.replace(/^#/, '')
  return pages.find((p) => p.id === name || p.also?.includes(name))?.id ?? DASHBOARD
}

/** The hash for a page; the dashboard has none. */
export function hashFor(view: View): string {
  return view === DASHBOARD ? '' : view
}
