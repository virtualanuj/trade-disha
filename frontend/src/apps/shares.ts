import { UPSTOX } from '../connectors/upstox'
import type { AppDefinition } from '../core/lib/modules'
import { SHARES } from '../modules/shares/module'
import { TRADE } from '../modules/trade/module'

/**
 * The shares-only app's page: the market, then the features (the trades), and the
 * connectors, as the backend's declaration (`backend/apps/shares`) lists them and in its
 * order. The first market is the app's clock and status. `@app/modules` points here when the
 * page is built with `TRADEDISHA_APP=shares`; only what this file imports is bundled.
 */
export const APP: AppDefinition = {
  name: 'shares',
  modules: [SHARES, TRADE],
  connectors: [UPSTOX],
}
