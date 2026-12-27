import { getJson, postJson } from '../../core/api/client'
import type { CtraderCredentialsIn, CtraderStatusOut } from './types'

/** Admin -> cTrader: the credentials in force, masked, and the stream's state */
export function fetchCtrader(signal?: AbortSignal): Promise<CtraderStatusOut> {
  return getJson<CtraderStatusOut>('/api/ctrader', signal)
}

/** save cTrader's credentials (blank fields keep theirs) and reconnect on them */
export function saveCtrader(body: CtraderCredentialsIn): Promise<CtraderStatusOut> {
  return postJson<CtraderStatusOut>('/api/ctrader/credentials', body, 'PUT')
}

/** swap the refresh token for a new access token now, and reconnect */
export function refreshCtrader(): Promise<CtraderStatusOut> {
  return postJson<CtraderStatusOut>('/api/ctrader/refresh')
}

/** drop both cTrader tokens and stop the stream; the client id and secret stay */
export function forgetCtrader(): Promise<CtraderStatusOut> {
  return postJson<CtraderStatusOut>('/api/ctrader/credentials', undefined, 'DELETE')
}
