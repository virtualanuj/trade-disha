import type { ReactNode } from 'react'

import { ModulesContext, type FrontendModule } from '../lib/modules'

/** a trading module with nothing but a ticket that names its contract: for a market's tests,
 * which may not import the real one (`modules/trade`) */
const TRADING: FrontendModule = {
  name: 'trade',
  hello: () => undefined,
  frames: {},
  trading: {
    pages: [],
    Panel: () => null,
    Overlay: () => null,
    SignalActions: () => null,
    Ticket: ({ target, ltp, onClose }) => (
      <div data-testid="ticket">
        {target.index} {target.direction} {target.strike} at {ltp}
        <button type="button" onClick={onClose}>
          Cancel
        </button>
      </div>
    ),
    ShareActions: ({ symbol, ltp, compact }) => (
      <div data-testid="share-actions">
        {symbol} at {ltp}
        {compact ? ' in a row' : ''}
      </div>
    ),
  },
}

const APP_WITH_TRADES = [TRADING]

/** a market's component in an app that has trades; without this wrapper, one that has none */
export function WithTrading({ children }: { children: ReactNode }) {
  return <ModulesContext value={APP_WITH_TRADES}>{children}</ModulesContext>
}
