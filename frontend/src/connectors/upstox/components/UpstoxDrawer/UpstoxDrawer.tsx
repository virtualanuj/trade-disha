import { useCallback, useEffect, useState } from 'react'

import { fetchUpstox, forgetUpstoxToken, saveUpstox, testUpstox } from '../../api'
import type {
  UpstoxCheckOut,
  UpstoxLoginIn,
  UpstoxLoginOut,
  UpstoxMethod,
  UpstoxTestIn,
  UpstoxTestOut,
} from '../../types'
import { Drawer } from '../../../../core/components/Drawer/Drawer'
import { fmtDate } from '../../../../core/lib/format'

export interface UpstoxApi {
  status: (signal?: AbortSignal) => Promise<UpstoxLoginOut>
  save: (body: UpstoxLoginIn) => Promise<UpstoxLoginOut>
  test: (body: UpstoxTestIn) => Promise<UpstoxTestOut>
  forget: () => Promise<UpstoxLoginOut>
}

const API: UpstoxApi = {
  status: fetchUpstox,
  save: saveUpstox,
  test: testUpstox,
  forget: forgetUpstoxToken,
}

/** the status is read again this often while the drawer is open: a login, a refused token */
const POLL_MS = 2000

const METHODS: { id: UpstoxMethod; label: string; help: string }[] = [
  {
    id: 'daily',
    label: 'Daily login',
    help: 'Sign in with the Login button each day; it ends at 03:30 IST.',
  },
  {
    id: 'analytics',
    label: 'Analytics Token',
    help: 'One read-only token for a year. The app starts each day by itself.',
  },
]

const GOOD = 'border-bull/60 bg-bull/15 text-bull'
const WAITING = 'border-warn/60 bg-warn/15 text-warn'
const BAD = 'border-bear/60 bg-bear/15 text-bear'

const BUTTON =
  'rounded border border-border px-2.5 py-1 hover:bg-bg-row disabled:opacity-50 disabled:hover:bg-transparent'
const PRIMARY =
  'rounded bg-accent px-2.5 py-1 font-medium text-bg hover:opacity-90 disabled:opacity-50'

type Note = { tone: 'ok' | 'error'; text: string } | null

/** the login in force, in a few words and a tone */
function stateText(s: UpstoxLoginOut): { text: string; tone: string } {
  if (!s.live) return { text: 'Not in use', tone: 'border-border text-fg-muted' }
  const token = s.method === 'analytics'
  if (s.state === 'valid') {
    return { text: token ? 'Analytics Token in use' : 'Daily login in use', tone: GOOD }
  }
  if (s.state === 'missing') return { text: token ? 'No token' : 'Login needed', tone: WAITING }
  if (token && s.refused) return { text: 'Token refused', tone: BAD }
  return { text: token ? 'Token expired' : 'Login expired', tone: BAD }
}

/**
 * Admin -> Upstox (enhancement 85): the daily login or Upstox's Analytics Token. A save
 * moves the feed to the login chosen with no restart; the other login is kept and neither
 * is revoked. Test tries a token with Upstox and saves nothing. The token comes back masked.
 * Read every 2 s while open; nothing reads it while closed.
 */
export function UpstoxDrawer({ onClose, api = API }: { onClose: () => void; api?: UpstoxApi }) {
  const [status, setStatus] = useState<UpstoxLoginOut | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  /** the login picked and not yet saved; null follows the server's */
  const [picked, setPicked] = useState<UpstoxMethod | null>(null)
  const [typed, setTyped] = useState('')
  const [busy, setBusy] = useState<'save' | 'test' | 'forget' | null>(null)
  const [note, setNote] = useState<Note>(null)
  const [tested, setTested] = useState<UpstoxTestOut | null>(null)

  useEffect(() => {
    const ctl = new AbortController()
    const read = () => {
      api
        .status(ctl.signal)
        .then((s) => {
          setStatus(s)
          setLoadError(null)
        })
        .catch((e: unknown) => {
          if (!ctl.signal.aborted) setLoadError(e instanceof Error ? e.message : String(e))
        })
    }
    read()
    const id = setInterval(read, POLL_MS)
    return () => {
      ctl.abort()
      clearInterval(id)
    }
  }, [api])

  const token = typed.trim()
  const method = picked ?? status?.method ?? 'daily'
  const switching = status !== null && method !== status.method
  const needsToken = status !== null && method === 'analytics' && !status.token && !token

  const run = useCallback(async (kind: 'save' | 'test' | 'forget', act: () => Promise<void>) => {
    setBusy(kind)
    setNote(null)
    setTested(null)
    try {
      await act()
    } catch (e) {
      setNote({ tone: 'error', text: e instanceof Error ? e.message : String(e) })
    } finally {
      setBusy(null)
    }
  }, [])

  const save = () =>
    run('save', async () => {
      const s = await api.save({
        ...(switching ? { method } : {}),
        ...(token ? { token } : {}),
      })
      setStatus(s)
      setPicked(null)
      setTyped('')
      setNote({ tone: 'ok', text: switching ? 'Saved. The feed follows this login.' : 'Saved.' })
    })
  const test = () =>
    run('test', async () => {
      setTested(await api.test(token ? { token } : {}))
    })
  const forget = () =>
    run('forget', async () => {
      setStatus(await api.forget())
      setNote({ tone: 'ok', text: 'Token forgotten here. It stays good at Upstox.' })
    })

  const state = status ? stateText(status) : null

  return (
    <Drawer
      name="Upstox"
      subtitle="how the app signs in for live prices · prices only"
      onClose={onClose}
    >
      <div className="flex flex-col gap-4 overflow-y-auto px-4 py-3">
        {loadError ? (
          <p className="text-bear" role="alert">
            Could not read the status: {loadError}
          </p>
        ) : null}
        {status && state ? (
          <section className="flex flex-col gap-1.5">
            <div>
              <span
                className={`rounded border px-1.5 text-[12px] font-semibold ${state.tone}`}
                data-testid="upstox-state"
              >
                {state.text}
              </span>
            </div>
            {status.live ? null : (
              <p className="text-fg-muted">
                This run is on a synthetic or replay feed, which needs no login. What you save here
                is used when the app runs on the live feed.
              </p>
            )}
          </section>
        ) : (
          <p className="text-fg-muted">Loading…</p>
        )}

        <form
          className="flex flex-col gap-3"
          aria-label="Upstox login"
          onSubmit={(e) => {
            e.preventDefault()
            void save()
          }}
        >
          <fieldset className="flex flex-col gap-2" disabled={status === null}>
            <legend className="mb-1 text-xs font-semibold tracking-wide text-fg-muted uppercase">
              Login
            </legend>
            {METHODS.map((m) => (
              <div key={m.id}>
                <label className="flex items-center gap-2 font-medium">
                  <input
                    type="radio"
                    name="upstox-method"
                    className="accent-accent"
                    checked={method === m.id}
                    onChange={() => {
                      setPicked(m.id)
                    }}
                  />
                  {m.label}
                </label>
                <p className="pl-6 text-fg-muted">{m.help}</p>
              </div>
            ))}
          </fieldset>

          <label className="grid grid-cols-[9rem_1fr] items-center gap-2">
            <span className="text-fg-muted">Analytics Token</span>
            <input
              type="password"
              autoComplete="off"
              spellCheck={false}
              aria-label="Analytics Token value"
              className="rounded border border-border bg-bg px-2 py-1 font-mono text-[12px]"
              placeholder={status?.token ? `set ${status.token} · blank keeps it` : 'not set'}
              value={typed}
              onChange={(e) => {
                setTyped(e.target.value)
                setTested(null)
              }}
            />
          </label>
          {status?.saved_at != null ? (
            <p className="text-fg-muted" data-testid="upstox-token-dates">
              Saved {fmtDate(status.saved_at)}, lasts to about {fmtDate(status.expires_at)}
            </p>
          ) : null}
          {status?.refused ? (
            <p className="text-bear">
              Upstox refused this token. Paste a new one, or press Test: if it passes now, the app
              uses it again.
            </p>
          ) : null}
          {needsToken ? (
            <p className="text-fg-muted">Paste a token to use it, or choose the daily login.</p>
          ) : null}

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="submit"
              className={PRIMARY}
              disabled={busy !== null || needsToken || (!switching && !token)}
            >
              {busy === 'save' ? 'Saving…' : 'Save'}
            </button>
            <button
              type="button"
              className={BUTTON}
              disabled={busy !== null || (!token && !status?.token)}
              title="Ask Upstox for a price and the live stream with this token; saves nothing"
              onClick={() => {
                void test()
              }}
            >
              {busy === 'test' ? 'Testing…' : 'Test'}
            </button>
            <button
              type="button"
              className={BUTTON}
              disabled={busy !== null || !status?.token}
              title={
                status?.method === 'analytics' && status.live
                  ? 'Drop the token from this app; the live feed stops, as it is the login in use'
                  : 'Drop the token from this app'
              }
              onClick={() => {
                void forget()
              }}
            >
              Forget token
            </button>
          </div>
          {tested ? (
            <div className="flex flex-col gap-1" role="status">
              <Check id="prices" label="Prices" check={tested.prices} />
              <Check id="stream" label="Live stream" check={tested.stream} />
            </div>
          ) : null}
          {note ? (
            <p
              role={note.tone === 'error' ? 'alert' : 'status'}
              className={note.tone === 'error' ? 'text-bear' : 'text-bull'}
            >
              {note.text}
            </p>
          ) : null}
        </form>

        <section className="text-fg-muted">
          <h3 className="mb-1 text-xs font-semibold tracking-wide uppercase">Getting a token</h3>
          <p>
            On{' '}
            <a
              className="text-accent underline"
              href="https://account.upstox.com/developer/apps"
              target="_blank"
              rel="noreferrer"
            >
              Upstox&apos;s Developer Apps page
            </a>
            , open the Analytics tab and generate the token (one per account). It is read-only: it
            can fetch prices and cannot place an order. To end it for good, revoke it on that page.
          </p>
        </section>
      </div>
    </Drawer>
  )
}

function Check({ id, label, check }: { id: string; label: string; check: UpstoxCheckOut }) {
  return (
    <p className={check.ok ? 'text-bull' : 'text-bear'} data-testid={`upstox-test-${id}`}>
      {check.ok ? '✓' : '✗'} {label}: {check.detail}
    </p>
  )
}
