import { CTRADER, UPSTOX } from './connectors'
import { BULLION } from './bullion/module'
import { MACRO } from './macro/module'
import type { FrontendConnector, FrontendModule } from './modules'
import { NSE } from './nse/module'

/*
 * The full app's modules and connectors (E77.9), in the order of the backend's app
 * declaration (`backend/apps/full`): the first market is the app's clock and status. Each
 * app's list becomes `src/apps/<app>.ts`, chosen at build time, in E77.9b.
 */

export const MODULES: readonly FrontendModule[] = [NSE, BULLION, MACRO]

export const CONNECTORS: readonly FrontendConnector[] = [UPSTOX, CTRADER]
