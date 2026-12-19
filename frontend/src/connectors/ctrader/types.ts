import type { CtraderState } from '../../core/api/types'

/*
 * cTrader's REST types (the backend's `ctrader:api`), the Admin drawer's. The health's
 * `ctrader` state is core's: core's health schema carries it.
 */

/** one cTrader spot symbol in the drawer: its last price and when; null before the first */
export interface CtraderSymbolOut {
  name: string
  symbol: string
  ltp: number | null
  updated_ts: number | null
}

/** Admin -> cTrader (E65): the credentials, each secret masked, and how the stream is doing */
export interface CtraderStatusOut {
  state: CtraderState
  host: 'demo' | 'live'
  client_id: string | null
  client_secret: string | null
  access_token: string | null
  refresh_token: string | null
  expires_at: number | null
  saved_at: number | null
  source: 'saved' | 'refreshed' | 'forgotten' | null
  streaming: boolean
  connected: boolean
  rejected: boolean
  error: string | null
  reconnects: number
  account_id: number | null
  broker: string | null
  scope: string | null
  missing: string[]
  symbols: CtraderSymbolOut[]
}

/** a save: a blank or missing field keeps what is in force */
export interface CtraderCredentialsIn {
  client_id?: string
  client_secret?: string
  access_token?: string
  refresh_token?: string
}
