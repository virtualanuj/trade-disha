import { useCallback } from 'react'

import { useMarketStore } from '../state/store'
import { useModules } from './modules'
import { DASHBOARD, hashFor } from './view'

/**
 * Opens something a market shows on a tab of its own (a share, by its symbol): the first
 * market that has it puts it on show, its tab is selected and the dashboard comes back from
 * any other page. False: no market running has it.
 */
export function useShowInMarket(): (name: string) => boolean {
  const modules = useModules()
  return useCallback(
    (name: string) => {
      for (const m of modules) {
        const tab = m.market?.show?.(name)
        if (tab == null) continue
        useMarketStore.getState().selectIndex(tab)
        if (location.hash.replace(/^#/, '') !== hashFor(DASHBOARD))
          location.hash = hashFor(DASHBOARD)
        return true
      }
      return false
    },
    [modules],
  )
}
