import type { FrontendConnector } from '../../core/lib/modules'
import { LiveUpstoxAccount } from './components/UpstoxAccount/UpstoxAccount'

/** Upstox: the login control in the top bar. Its banner text is the server's. */
export const UPSTOX: FrontendConnector = {
  name: 'upstox',
  Account: LiveUpstoxAccount,
  tools: [],
}
