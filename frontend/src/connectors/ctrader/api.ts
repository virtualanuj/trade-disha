import { getJson } from '../../core/api/client'
import { adminFetch } from '../../core/lib/adminLock'
import type { CtraderCredentialsIn, CtraderStatusOut } from './types'

/** Admin -> cTrader (E65): the credentials in force, masked, and the stream's state */
export function fetchCtrader(signal?: AbortSignal): Promise<CtraderStatusOut> {
  return getJson<CtraderStatusOut>('/api/ctrader', signal)
}

/** the server's reason for a refused cTrader change, or the path and status */
async function ctraderSend(
  path: string,
  method: string,
  body?: unknown,
): Promise<CtraderStatusOut> {
  const res = await adminFetch(path, {
    method,
    ...(body === undefined
      ? {}
      : { headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) }),
  })
  if (!res.ok) {
    let detail = `${path} ${String(res.status)}`
    try {
      const d = ((await res.json()) as { detail?: unknown }).detail
      if (typeof d === 'string') detail = d
    } catch {
      // no JSON body: keep the status
    }
    throw new Error(detail)
  }
  return (await res.json()) as CtraderStatusOut
}

/** save cTrader's credentials (blank fields keep theirs) and reconnect on them */
export function saveCtrader(body: CtraderCredentialsIn): Promise<CtraderStatusOut> {
  return ctraderSend('/api/ctrader/credentials', 'PUT', body)
}

/** swap the refresh token for a new access token now, and reconnect */
export function refreshCtrader(): Promise<CtraderStatusOut> {
  return ctraderSend('/api/ctrader/refresh', 'POST')
}

/** drop both cTrader tokens and stop the stream; the client id and secret stay */
export function forgetCtrader(): Promise<CtraderStatusOut> {
  return ctraderSend('/api/ctrader/credentials', 'DELETE')
}
