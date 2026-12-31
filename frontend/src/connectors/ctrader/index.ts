import { lazy } from 'react'

import { KeyIcon } from '../../core/components/Icons/Icons'
import type { FrontendConnector } from '../../core/lib/modules'

// loaded when its drawer is first opened
const CtraderDrawer = lazy(() =>
  import('./components/CtraderDrawer/CtraderDrawer').then((m) => ({ default: m.CtraderDrawer })),
)

/** cTrader: its drawer in Admin, and a chip beside Admin while its token has lapsed or is refused. */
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
        if (state === 'refused') {
          return {
            text: 'cTrader refused',
            title: 'cTrader refuses the login: spot gold and silver are off. Open to see why.',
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
