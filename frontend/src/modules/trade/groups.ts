import { useMemo } from 'react'

import { moduleFor, useModules } from '../../core/lib/modules'
import type { TradeGroup } from './lib/tradeStats'

/** Each loaded market's group of signal trades, for the trade summary (`summaryScopes`). */
export function useTradeGroups(): TradeGroup[] {
  const modules = useModules()
  return useMemo(
    () =>
      modules.flatMap((m) =>
        m.market?.tradeGroup
          ? [{ ...m.market.tradeGroup, owns: (name: string) => moduleFor(modules, name) === m }]
          : [],
      ),
    [modules],
  )
}
