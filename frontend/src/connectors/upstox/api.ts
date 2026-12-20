import { getJson, postJson } from '../../core/api/client'
import type { UpstoxLoginIn, UpstoxLoginOut, UpstoxTestIn, UpstoxTestOut } from './types'

/** End the Upstox login; the server revokes the token and the feed waits for a new login. */
export async function logout(): Promise<void> {
  await postJson<{ auth: string }>('/api/auth/logout')
}

/** Admin -> Upstox (E85): the login in force, and the saved Analytics Token masked */
export function fetchUpstox(signal?: AbortSignal): Promise<UpstoxLoginOut> {
  return getJson<UpstoxLoginOut>('/api/upstox', signal)
}

/** choose the login, save a token, or both; the feed moves to it with no restart */
export function saveUpstox(body: UpstoxLoginIn): Promise<UpstoxLoginOut> {
  return postJson<UpstoxLoginOut>('/api/upstox/login', body, 'PUT')
}

/** try a token with Upstox, for prices and for the live stream; nothing is saved */
export function testUpstox(body: UpstoxTestIn): Promise<UpstoxTestOut> {
  return postJson<UpstoxTestOut>('/api/upstox/test', body)
}

/** drop the Analytics Token from this app; it stays good at Upstox */
export function forgetUpstoxToken(): Promise<UpstoxLoginOut> {
  return postJson<UpstoxLoginOut>('/api/upstox/token', undefined, 'DELETE')
}
