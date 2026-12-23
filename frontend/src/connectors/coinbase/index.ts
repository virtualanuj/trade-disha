import type { FrontendConnector } from '../../core/lib/modules'

/** Coinbase (enhancement 98): the world's gold and silver futures. Its prices are public, so it
 * has no login and nothing in Admin; bullion's module shows what it brings. */
export const COINBASE: FrontendConnector = { name: 'coinbase', tools: [] }
