import { UPSTOX } from '../connectors/upstox'
import { CTRADER } from '../connectors/ctrader'
import { COINBASE } from '../connectors/coinbase'
import type { AppDefinition } from '../core/lib/modules'
import { NSE } from '../modules/nse/module'
import { SHARES } from '../modules/shares/module'
import { BULLION } from '../modules/bullion/module'
import { MACRO } from '../modules/macro/module'
import { TRADE } from '../modules/trade/module'

/**
 * The full app's page: the markets, then the features (the trades), and the
 * connectors, as the backend's declaration (`backend/apps/full`) lists them and in its order.
 * The first market is the app's clock and status. `@app/modules` points here when the page is
 * built with `TRADEDISHA_APP=full`; only what this file imports is bundled.
 */
export const APP: AppDefinition = {
  name: 'full',
  modules: [NSE, SHARES, BULLION, MACRO, TRADE],
  connectors: [UPSTOX, CTRADER, COINBASE],
}
