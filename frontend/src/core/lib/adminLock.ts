import { create } from 'zustand'

import type { AdminLockOut, UnlockIn } from '../api/types'
import { refreshSession } from './session'

/*
 * Admin's lock on the page (enhancement 93, spec §14.5). The server decides: it refuses
 * Admin's calls with a 401 `admin_locked` until a code from an authenticator app opens a
 * session. Here is what the page knows of it, and who waits for a code.
 */

interface Waiter {
  ok: () => void
  cancel: () => void
}

interface AdminLockState {
  /** a key exists and the lock is on */
  enabled: boolean
  /** the server refuses this browser until a code is given */
  locked: boolean
  /** when it locks if unused (epoch ms) */
  expiresAt: number | null
  /** what goes on once unlocked; the code box shows while there is any */
  waiters: readonly Waiter[]
}

export const useAdminLock = create<AdminLockState>(() => ({
  enabled: false,
  locked: false,
  expiresAt: null,
  waiters: [],
}))

/** the least time between two looks at an expiry, should the clocks disagree */
const MIN_RECHECK_MS = 5_000
const TOUCH_EVERY_MS = 60_000

let timer: ReturnType<typeof setTimeout> | null = null
let touched = 0

function apply(s: AdminLockOut) {
  useAdminLock.setState({ enabled: s.enabled, locked: !s.unlocked, expiresAt: s.expires_at })
  if (timer) clearTimeout(timer)
  timer = null
  if (s.expires_at !== null) {
    // the server is asked again then: another tab may have kept it open
    timer = setTimeout(
      () => void refreshLock(),
      Math.max(MIN_RECHECK_MS, s.expires_at - Date.now() + 250),
    )
  }
  if (s.unlocked) {
    const { waiters } = useAdminLock.getState()
    useAdminLock.setState({ waiters: [] })
    for (const w of waiters) w.ok()
  }
}

async function call(path: string, method = 'GET'): Promise<void> {
  try {
    const res = await fetch(path, { method })
    if (res.ok) apply((await res.json()) as AdminLockOut)
  } catch {
    // the server is out of reach: what is known stands, and it refuses what it must
  }
}

/** ask the server whether Admin is locked for this browser */
export function refreshLock(): Promise<void> {
  return call('/api/admin/lock')
}

/** lock Admin now */
export function lockAdmin(): Promise<void> {
  return call('/api/admin/lock', 'POST')
}

/** the owner is using Admin: keep it open (at most one call a minute) */
export function touchAdmin(): void {
  const { enabled, locked } = useAdminLock.getState()
  if (!enabled || locked || Date.now() - touched < TOUCH_EVERY_MS) return
  touched = Date.now()
  void call('/api/admin/touch', 'POST')
}

/** try a code: null when it opened Admin, else why not, fit to show */
export async function unlockAdmin(code: string): Promise<string | null> {
  try {
    const res = await fetch('/api/admin/unlock', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ code } satisfies UnlockIn),
    })
    const body = (await res.json()) as AdminLockOut | { detail?: unknown }
    if (res.ok) {
      touched = Date.now()
      apply(body as AdminLockOut)
      return null
    }
    const { detail } = body as { detail?: unknown }
    return typeof detail === 'string' ? detail : `request failed (${String(res.status)})`
  } catch {
    return 'The server did not answer. Try again.'
  }
}

/** show the code box until unlocked or cancelled; the answer withdraws this request */
export function askForCode(ok: () => void, cancel: () => void = () => undefined): () => void {
  const waiter = { ok, cancel }
  useAdminLock.setState((s) => ({ waiters: [...s.waiters, waiter] }))
  return () => {
    useAdminLock.setState((s) => ({ waiters: s.waiters.filter((w) => w !== waiter) }))
  }
}

/** the box was closed without a code */
export function cancelAsk(): void {
  const { waiters } = useAdminLock.getState()
  useAdminLock.setState({ waiters: [] })
  for (const w of waiters) w.cancel()
}

/** do it now, or after a code when Admin is locked */
export function withAdmin(then: () => void): void {
  if (useAdminLock.getState().locked) askForCode(then)
  else then()
}

/** go to Upstox's login, which is behind the lock: a plain link would show a bare refusal */
export async function openLogin(
  go: (url: string) => void = (url) => {
    window.location.assign(url)
  },
): Promise<void> {
  await refreshLock()
  withAdmin(() => {
    go('/api/auth/login')
  })
}

async function refusedByLock(res: Response): Promise<boolean> {
  if (res.status !== 401 && res.status !== 403) return false
  let detail: unknown
  try {
    detail = ((await res.clone().json()) as { detail?: unknown }).detail
  } catch {
    return false
  }
  // signed out, or new terms (E94): the page shows the sign-in or the terms in its place
  if (detail === 'sign_in' || detail === 'terms_needed') void refreshSession()
  return detail === 'admin_locked'
}

/**
 * `fetch`, except that a call refused because Admin is locked asks for a code and is then
 * sent again, so nothing typed is lost. Cancelled, it throws.
 */
export async function adminFetch(path: string, init?: RequestInit): Promise<Response> {
  const res = await fetch(path, init)
  if (!(await refusedByLock(res))) return res
  useAdminLock.setState({ enabled: true, locked: true, expiresAt: null })
  await new Promise<void>((resolve, reject) => {
    askForCode(resolve, () => {
      reject(new Error('Admin is locked'))
    })
  })
  return fetch(path, init)
}
