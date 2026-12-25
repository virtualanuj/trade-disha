import { create } from 'zustand'

import type { SessionOut } from '../api/types'

/*
 * Who uses the page (spec §10.6). Where the sign-in is on the server refuses everything until a
 * user signs in; here is what the page knows of it. Where it is off nothing below shows.
 */

interface SessionState {
  /** the server was asked, whatever came of it */
  asked: boolean
  /** it did not answer: asked again when the socket next closes */
  failed: boolean
  /** people sign in here */
  signIn: boolean
  /** whose browser this is, if anyone's */
  name: string | null
}

export const useSession = create<SessionState>(() => ({
  asked: false,
  failed: false,
  signIn: false,
  name: null,
}))

export async function refreshSession(): Promise<void> {
  try {
    const res = await fetch('/api/session')
    if (!res.ok) throw new Error(String(res.status))
    const s = (await res.json()) as SessionOut
    useSession.setState({ asked: true, failed: false, signIn: s.sign_in, name: s.name })
  } catch {
    // out of reach: what is known stands, and the server refuses what it must
    useSession.setState({ asked: true, failed: true })
  }
}

/** a call was refused or the socket closed: the day's sign-in may be over */
export function recheckSession(): void {
  const { signIn, failed } = useSession.getState()
  if (signIn || failed) void refreshSession()
}

/** starts the page again, so that nothing of the last user stays in it; tests replace it */
export const page = {
  restart() {
    window.location.reload()
  },
}

/** Signs this browser in until midnight IST; the server's reason when it does not. */
export async function signIn(name: string, code: string): Promise<string | null> {
  try {
    const res = await fetch('/api/session', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ name, code }),
    })
    if (res.ok) return null
    const { detail } = (await res.json()) as { detail?: unknown }
    return typeof detail === 'string' ? detail : 'Give a name and a 6-digit code.'
  } catch {
    return 'The server did not answer. Try again.'
  }
}

/** Ends this browser's sign-in, and starts the page again; false when the server did not. */
export async function signOut(): Promise<boolean> {
  try {
    const res = await fetch('/api/session', { method: 'DELETE' })
    if (!res.ok) return false
  } catch {
    return false
  }
  page.restart()
  return true
}
