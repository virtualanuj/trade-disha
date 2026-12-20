import type { AuthState } from '../../core/api/types'

/* Upstox's REST types (the backend's `upstox:api/admin.py`), the Admin drawer's. */

/** the login each morning in the browser, or Upstox's year-long read-only token */
export type UpstoxMethod = 'daily' | 'analytics'

/** Admin -> Upstox (E85): the login in force and the saved Analytics Token, masked */
export interface UpstoxLoginOut {
  method: UpstoxMethod
  /** the login's in force; `not_required` on a synthetic or replay feed */
  state: AuthState
  /** the app runs on the live feed, so the choice is in use */
  live: boolean
  token: string | null
  saved_at: number | null
  /** a year after the save: Upstox does not say when a token was made */
  expires_at: number | null
  /** Upstox refused the saved token */
  refused: boolean
}

/** a save: a field left out keeps what is there */
export interface UpstoxLoginIn {
  method?: UpstoxMethod
  token?: string
}

/** a test: without a token, the saved one */
export interface UpstoxTestIn {
  token?: string
}

export interface UpstoxCheckOut {
  ok: boolean
  detail: string
}

/** whether Upstox takes the token, for prices and for the live stream apart */
export interface UpstoxTestOut {
  prices: UpstoxCheckOut
  stream: UpstoxCheckOut
}
