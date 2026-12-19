import { UPSTOX } from '../connectors/upstox'
import type { AppDefinition } from '../core/lib/modules'
import { NSE } from '../modules/nse/module'
import { MACRO } from '../modules/macro/module'
import { TRADE } from '../modules/trade/module'

/**
 * The NSE-only app's page (E77.9b): the markets, then the features (the trades, E80), and the
 * connectors, as the backend's declaration (`backend/apps/nse`) lists them and in its order.
 * The first market is the app's clock and status. `@app/modules` points here when the page is
 * built with `TRADEDISHA_APP=nse`; only what this file imports is bundled.
 */
export const APP: AppDefinition = {
  name: 'nse',
  modules: [NSE, MACRO, TRADE],
  connectors: [UPSTOX],
}
