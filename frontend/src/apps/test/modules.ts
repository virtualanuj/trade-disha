import { moduleFor } from '../../core/lib/modules'
import { APP } from '../full'
import type { TradeGroup } from '../../modules/trade/lib/tradeStats'
import { useBullionStore } from '../../modules/bullion/store'
import { useNseStore } from '../../modules/nse/store'
import { useSharesStore } from '../../modules/shares/store'
import { useTradeStore } from '../../modules/trade/store'
import { useMarketStore } from '../../core/state/store'

/*
 * Test support for the module seam: every store back to how it starts, and the full
 * app's trade groups.
 */

const INITIAL = {
  core: useMarketStore.getState(),
  nse: useNseStore.getState(),
  bullion: useBullionStore.getState(),
  shares: useSharesStore.getState(),
  trade: useTradeStore.getState(),
}

/** every store (core's and each module's) as a fresh page has it */
export function resetStores() {
  useMarketStore.setState(INITIAL.core, true)
  useNseStore.setState(INITIAL.nse, true)
  useBullionStore.setState(INITIAL.bullion, true)
  useSharesStore.setState(INITIAL.shares, true)
  useTradeStore.setState(INITIAL.trade, true)
}

/** the full app's trade groups: index options, then bullion */
export const TRADE_GROUPS: TradeGroup[] = APP.modules.flatMap((m) =>
  m.market?.tradeGroup
    ? [{ ...m.market.tradeGroup, owns: (name: string) => moduleFor(APP.modules, name) === m }]
    : [],
)
