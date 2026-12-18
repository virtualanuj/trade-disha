import { UPSTOX } from '../connectors/upstox'
import { CTRADER } from '../connectors/ctrader'
import type { AppDefinition } from '../core/lib/modules'
import { NSE } from '../modules/nse/module'
import { BULLION } from '../modules/bullion/module'
import { MACRO } from '../modules/macro/module'

/**
 * The full app's markets and connectors (E77.9b), as the backend's declaration (`backend/apps/full`) lists them and in its
 * order: the first market is the app's clock and status. `@app/modules` points here when
 * the page is built with `TRADEDISHA_APP=full`; only what this file imports is bundled.
 */
export const APP: AppDefinition = {
  name: 'full',
  modules: [NSE, BULLION, MACRO],
  connectors: [UPSTOX, CTRADER],
}
