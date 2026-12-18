import { CtraderDrawer } from '../components/CtraderDrawer/CtraderDrawer'
import { KeyIcon } from '../components/Icons/Icons'
import { LiveUpstoxAccount } from '../components/UpstoxAccount/UpstoxAccount'
import type { FrontendConnector } from './modules'

/*
 * The connectors' parts of the page (E77.9): each lives with its connector in 9b
 * (`connectors/upstox`, `connectors/ctrader`).
 */

/** Upstox: the login control in the top bar. Its banner text is the server's. */
export const UPSTOX: FrontendConnector = {
  name: 'upstox',
  Account: LiveUpstoxAccount,
  tools: [],
}

/** cTrader (E65): its drawer in Tools, and a chip beside Tools while its token has lapsed. */
export const CTRADER: FrontendConnector = {
  name: 'ctrader',
  tools: [
    {
      id: 'ctrader',
      label: 'cTrader',
      Icon: KeyIcon,
      Drawer: CtraderDrawer,
      chip: (health) => {
        const state = health?.ctrader
        if (state === 'expired') {
          return {
            text: 'cTrader expired',
            title:
              'The cTrader token has expired: spot gold and silver are off. Open to paste a new one.',
          }
        }
        if (state === 'missing') {
          return {
            text: 'cTrader token',
            title: 'No cTrader token: spot gold and silver are off. Open to paste one.',
          }
        }
        return null
      },
    },
  ],
}
