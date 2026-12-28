import { lazy } from 'react'

import { KeyIcon } from '../../core/components/Icons/Icons'
import type { FrontendConnector } from '../../core/lib/modules'
import { LiveUpstoxAccount } from './components/UpstoxAccount/UpstoxAccount'

// loaded when its drawer is first opened
const UpstoxDrawer = lazy(() =>
  import('./components/UpstoxDrawer/UpstoxDrawer').then((m) => ({ default: m.UpstoxDrawer })),
)

/**
 * Upstox: the daily login's control in the top bar, and its drawer in Admin, where the
 * login is chosen, with a chip beside Admin while the Analytics Token is chosen and
 * not good. The banner's text is core's, from the server's code.
 */
export const UPSTOX: FrontendConnector = {
  name: 'upstox',
  Account: LiveUpstoxAccount,
  tools: [
    {
      id: 'upstox',
      label: 'Upstox',
      Icon: KeyIcon,
      Drawer: UpstoxDrawer,
      chip: (health) => {
        if (health?.login !== 'token') return null
        if (health.auth === 'expired') {
          return {
            text: 'Upstox token expired',
            title:
              'Upstox no longer takes the Analytics Token: the live feed is off. Open to paste a new one.',
          }
        }
        if (health.auth === 'missing') {
          return {
            text: 'Upstox token',
            title: 'No Analytics Token: the live feed is off. Open to paste one.',
          }
        }
        return null
      },
    },
  ],
}
