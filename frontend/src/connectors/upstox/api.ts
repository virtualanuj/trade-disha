import { postJson } from '../../core/api/client'

/** End the Upstox login; the server revokes the token and the feed waits for a new login. */
export async function logout(): Promise<void> {
  await postJson<{ auth: string }>('/api/auth/logout')
}
