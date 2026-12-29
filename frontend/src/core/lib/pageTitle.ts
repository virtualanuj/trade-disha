import { useEffect } from 'react'

import type { PageEntry } from './modules'

const APP_TITLE = 'TradeDisha'

/** What the browser's tab names, besides the app. */
export interface Shown {
  /** the drawer open over the page, by its name in its menu; it wins */
  drawer: string | null
  /** the menu that drawer is under, where it is a module's (spec §11.5); absent: Admin */
  menu?: string | null
  /** the module's page shown, and the hash it was opened on; none on the dashboard */
  page: PageEntry | undefined
  hash: string
  /** the dashboard's open tab, by its name on the bar; null while no market has one */
  tab: string | null
}

/** "TradeDisha · NIFTY", "TradeDisha · Trade · Analytics", "TradeDisha · Admin · Config". */
export function pageTitle({ drawer, menu, page, hash, tab }: Shown): string {
  const view =
    drawer !== null ? [menu ?? 'Admin', drawer] : page ? [page.label, page.titles?.[hash]] : [tab]
  return [APP_TITLE, ...view].filter(Boolean).join(' · ')
}

/** Names the browser's tab after what is on screen. */
export function usePageTitle(shown: Shown): void {
  const title = pageTitle(shown)
  useEffect(() => {
    document.title = title
  }, [title])
}
