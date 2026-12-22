import { create } from 'zustand'

import type {
  AcceptIn,
  ConfirmIn,
  LinkIn,
  LinkOut,
  PairIn,
  PairOut,
  SessionOut,
  SessionUserOut,
  SignInIn,
  TermsOut,
} from '../api/types'

/*
 * Who uses the page (enhancement 94, spec §14.6). On a server with accounts the server refuses
 * everything until a person signs in with their phone number and a code; here is what the page
 * knows of it. Without accounts (the Mac) whoever opens the page is the owner.
 */

interface SessionState {
  /** the server was asked, whatever it said */
  asked: boolean
  /** it did not answer: asked again when the socket next closes */
  failed: boolean
  accounts: boolean
  user: SessionUserOut | null
  termsNeeded: boolean
}

export const useSession = create<SessionState>(() => ({
  asked: false,
  failed: false,
  accounts: false,
  user: null,
  termsNeeded: false,
}))

/** the page is the owner's: Admin and the broker logins are theirs alone */
export const isOwner = (s: Pick<SessionState, 'accounts' | 'user'>): boolean =>
  !s.accounts || s.user?.role === 'admin'

/** paper trades and a bank: everyone but a viewer */
export const canTrade = (s: Pick<SessionState, 'accounts' | 'user'>): boolean =>
  !s.accounts || (s.user !== null && s.user.role !== 'viewer')

export async function refreshSession(): Promise<void> {
  try {
    const res = await fetch('/api/session')
    if (!res.ok) throw new Error(String(res.status))
    const s = (await res.json()) as SessionOut
    useSession.setState({
      asked: true,
      failed: false,
      accounts: s.accounts,
      user: s.user,
      termsNeeded: s.terms_needed,
    })
  } catch {
    // out of reach: what is known stands, and the server refuses what it must
    useSession.setState({ asked: true, failed: true })
  }
}

/** the socket closed: ask again whose page this is, where people sign in */
export function recheckSession(): void {
  const { accounts, failed } = useSession.getState()
  if (accounts || failed) void refreshSession()
}

/** starts the page again, so nothing of the last user stays in it; tests replace it */
export const page = {
  restart() {
    window.history.replaceState(null, '', window.location.pathname)
    window.location.reload()
  },
}

/** the server's answer, or its reason fit to show */
export type Answer<T> = { ok: T; error?: undefined } | { ok?: undefined; error: string }

async function send<T>(path: string, body?: unknown, method = 'POST'): Promise<Answer<T>> {
  try {
    const res = await fetch(path, {
      method,
      ...(body === undefined
        ? {}
        : { headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) }),
    })
    const text = await res.text()
    const data = (text ? JSON.parse(text) : null) as unknown
    if (res.ok) return { ok: data as T }
    const detail = (data as { detail?: unknown } | null)?.detail
    return {
      error: typeof detail === 'string' ? detail : `request failed (${String(res.status)})`,
    }
  } catch {
    return { error: 'The server did not answer. Try again.' }
  }
}

export function signIn(phone: string, code: string): Promise<Answer<null>> {
  return send('/api/session', { phone, code } satisfies SignInIn)
}

export async function signOut(): Promise<void> {
  await send('/api/session', undefined, 'DELETE')
  page.restart()
}

export function fetchTerms(): Promise<Answer<TermsOut>> {
  return send('/api/terms', undefined, 'GET')
}

export function acceptTerms(version: string): Promise<Answer<null>> {
  return send('/api/session/terms', { version } satisfies AcceptIn)
}

/** whose invitation a link is */
export function openLink(token: string): Promise<Answer<LinkOut>> {
  return send('/api/register/open', { token } satisfies LinkIn)
}

/** the key to pair a phone with, once `version` of the terms is accepted */
export function pairPhone(token: string, version: string | null): Promise<Answer<PairOut>> {
  return send('/api/register/accept', { token, version } satisfies PairIn)
}

/** a code from the phone: registered, and signed in */
export function confirmPhone(token: string, code: string): Promise<Answer<null>> {
  return send('/api/register/confirm', { token, code } satisfies ConfirmIn)
}

/** an invitation's address. Its secret is after the '#', which a browser never sends, so it
 * is in no server's log */
export function joinLink(token: string): string {
  return `${window.location.origin}/#join=${token}`
}

/** the invitation in the URL's hash, if it is one */
export function joinToken(hash: string): string | null {
  return /^join=([\w-]+)$/.exec(hash)?.[1] ?? null
}
