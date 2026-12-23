import { UPSTOX } from '../connectors/upstox'
import { CTRADER } from '../connectors/ctrader'
import { COINBASE } from '../connectors/coinbase'
import type { AppDefinition } from '../core/lib/modules'
import { BULLION } from '../modules/bullion/module'
import { MACRO } from '../modules/macro/module'
import { TRADE } from '../modules/trade/module'

/**
 * The bullion-only app's page (E77.9b): the markets, then the features (the trades, E80), and the
 * connectors, as the backend's declaration (`backend/apps/bullion`) lists them and in its order.
 * The first market is the app's clock and status. `@app/modules` points here when the page is
 * built with `TRADEDISHA_APP=bullion`; only what this file imports is bundled.
 */
export const APP: AppDefinition = {
  name: 'bullion',
  modules: [BULLION, MACRO, TRADE],
  connectors: [UPSTOX, CTRADER, COINBASE],
}
