import { useCallback, useEffect, useState } from 'react'

import type { CtraderState } from '../../../../core/api/types'
import { fetchCtrader, forgetCtrader, refreshCtrader, saveCtrader } from '../../api'
import type { CtraderCredentialsIn, CtraderStatusOut } from '../../types'
import { fmtDate, fmtIstTime } from '../../../../core/lib/format'
import { Drawer } from '../../../../core/components/Drawer/Drawer'

export interface CtraderApi {
  status: (signal?: AbortSignal) => Promise<CtraderStatusOut>
  save: (body: CtraderCredentialsIn) => Promise<CtraderStatusOut>
  refresh: () => Promise<CtraderStatusOut>
  forget: () => Promise<CtraderStatusOut>
}

const API: CtraderApi = {
  status: fetchCtrader,
  save: saveCtrader,
  refresh: refreshCtrader,
  forget: forgetCtrader,
}

/** the status is read again this often while the drawer is open, to show the reconnect */
const POLL_MS = 2000
const DAY_MS = 86_400_000

type Field = keyof Required<CtraderCredentialsIn>
const FIELDS: { id: Field; label: string; secret: boolean }[] = [
  { id: 'client_id', label: 'Client id', secret: false },
  { id: 'client_secret', label: 'Client secret', secret: true },
  { id: 'access_token', label: 'Access token', secret: true },
  { id: 'refresh_token', label: 'Refresh token', secret: true },
]
const EMPTY: Record<Field, string> = {
  client_id: '',
  client_secret: '',
  access_token: '',
  refresh_token: '',
}

const STATE_TEXT: Record<CtraderState, string> = {
  valid: 'Token valid',
  expired: 'Token expired',
  missing: 'No token',
  not_configured: 'Not set up',
}
const STATE_TONE: Record<CtraderState, string> = {
  valid: 'border-bull/60 bg-bull/15 text-bull',
  expired: 'border-bear/60 bg-bear/15 text-bear',
  missing: 'border-warn/60 bg-warn/15 text-warn',
  not_configured: 'border-border text-fg-muted',
}

const BUTTON =
  'rounded border border-border px-2.5 py-1 hover:bg-bg-row disabled:opacity-50 disabled:hover:bg-transparent'
const PRIMARY =
  'rounded bg-accent px-2.5 py-1 font-medium text-bg hover:opacity-90 disabled:opacity-50'

type Note = { tone: 'ok' | 'error'; text: string } | null

function expiryText(expiresAt: number | null, now: number): string {
  if (expiresAt == null) return 'no expiry known'
  const days = Math.floor((expiresAt - now) / DAY_MS)
  const when = fmtDate(expiresAt)
  if (expiresAt <= now) return `expired ${when}`
  return `expires ${when} · ${days === 1 ? '1 day' : `${String(days)} days`}`
}

function streamText(s: CtraderStatusOut): { text: string; tone: string } {
  if (s.connected) return { text: 'Connected', tone: 'text-bull' }
  if (s.rejected) return { text: `Refused: ${s.error ?? 'no reason given'}`, tone: 'text-bear' }
  if (s.streaming) {
    const why = s.error ? ` (${s.error})` : ''
    return { text: `Connecting…${why}`, tone: 'text-warn' }
  }
  return { text: 'Not running', tone: 'text-fg-muted' }
}

/**
 * Admin -> cTrader: the credentials for spot gold and silver (XAUUSD,
 * XAGUSD), pasted from cTrader's Playground, and how the stream is doing. A save reconnects
 * at once, with no restart; a blank field keeps what is saved. Secrets come back masked.
 * Read every 2 s while open, to show the reconnect; nothing reads it while closed.
 */
export function CtraderDrawer({
  onClose,
  api = API,
  now = Date.now,
}: {
  onClose: () => void
  api?: CtraderApi
  now?: () => number
}) {
  const [status, setStatus] = useState<CtraderStatusOut | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [form, setForm] = useState(EMPTY)
  const [busy, setBusy] = useState<'save' | 'refresh' | 'forget' | null>(null)
  const [note, setNote] = useState<Note>(null)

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

  const run = useCallback(
    async (kind: 'save' | 'refresh' | 'forget', done: string) => {
      setBusy(kind)
      setNote(null)
      try {
        let s: CtraderStatusOut
        if (kind === 'save') {
          const body: CtraderCredentialsIn = {}
          for (const f of FIELDS) {
            const v = form[f.id].trim()
            if (v) body[f.id] = v
          }
          s = await api.save(body)
          setForm(EMPTY)
        } else {
          s = kind === 'refresh' ? await api.refresh() : await api.forget()
        }
        setStatus(s)
        setNote({ tone: 'ok', text: done })
      } catch (e) {
        setNote({ tone: 'error', text: e instanceof Error ? e.message : String(e) })
      } finally {
        setBusy(null)
      }
    },
    [api, form],
  )

  const filled = FIELDS.some((f) => form[f.id].trim() !== '')

  return (
    <Drawer
      name="cTrader"
      subtitle="spot gold and silver (XAUUSD, XAGUSD) for the bullion bias · prices only"
      onClose={onClose}
    >
      <div className="flex flex-col gap-4 overflow-y-auto px-4 py-3">
        {loadError ? (
          <p className="text-bear" role="alert">
            Could not read the status: {loadError}
          </p>
        ) : null}
        {status ? <Status s={status} now={now()} /> : <p className="text-fg-muted">Loading…</p>}

        <form
          className="flex flex-col gap-2"
          aria-label="cTrader credentials"
          onSubmit={(e) => {
            e.preventDefault()
            void run('save', 'Saved. Reconnecting with these credentials…')
          }}
        >
          <h3 className="text-xs font-semibold tracking-wide text-fg-muted uppercase">
            Credentials
          </h3>
          {FIELDS.map((f) => {
            const stored = status?.[f.id] ?? null
            return (
              <label key={f.id} className="grid grid-cols-[9rem_1fr] items-center gap-2">
                <span className="text-fg-muted">{f.label}</span>
                <input
                  type={f.secret ? 'password' : 'text'}
                  autoComplete="off"
                  spellCheck={false}
                  className="rounded border border-border bg-bg px-2 py-1 font-mono text-[12px]"
                  placeholder={stored ? `set ${stored} · blank keeps it` : 'not set'}
                  value={form[f.id]}
                  onChange={(e) => {
                    setForm((v) => ({ ...v, [f.id]: e.target.value }))
                  }}
                  data-testid={`ctrader-${f.id}`}
                />
              </label>
            )
          })}
          <div className="mt-1 flex flex-wrap items-center gap-2">
            <button type="submit" className={PRIMARY} disabled={busy !== null || !filled}>
              {busy === 'save' ? 'Saving…' : 'Save and connect'}
            </button>
            <button
              type="button"
              className={BUTTON}
              disabled={busy !== null || !status?.refresh_token}
              title="Swap the refresh token for a new access token now"
              onClick={() => {
                void run('refresh', 'Token refreshed. Reconnecting…')
              }}
            >
              {busy === 'refresh' ? 'Refreshing…' : 'Refresh token now'}
            </button>
            <button
              type="button"
              className={BUTTON}
              disabled={busy !== null || (!status?.access_token && !status?.refresh_token)}
              title="Drop both tokens and stop the spot prices; the client id and secret stay"
              onClick={() => {
                void run('forget', 'Tokens forgotten. Spot prices are off.')
              }}
            >
              Forget tokens
            </button>
          </div>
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
              href="https://openapi.ctrader.com/apps"
              target="_blank"
              rel="noreferrer"
            >
              openapi.ctrader.com/apps
            </a>
            , open your application&apos;s Playground, grant access to the demo account and copy the
            access token and the refresh token here. The client id and secret are on the same page
            (they default to .env). The app refreshes the token itself before its 30 days run out.
            Prices only: TradeDisha never sends an order.
          </p>
        </section>
      </div>
    </Drawer>
  )
}

/** The top of the drawer: whether the credentials are good, how long the token lasts, and what
 * the stream is doing. */
function Status({ s, now }: { s: CtraderStatusOut; now: number }) {
  const stream = streamText(s)
  return (
    <section className="flex flex-col gap-1.5" data-testid="ctrader-status">
      <div className="flex flex-wrap items-center gap-2">
        <span
          className={`rounded border px-1.5 text-[12px] font-semibold ${STATE_TONE[s.state]}`}
          data-testid="ctrader-state"
        >
          {STATE_TEXT[s.state]}
        </span>
        {s.access_token ? (
          <span className="text-fg-muted">{expiryText(s.expires_at, now)}</span>
        ) : null}
        <span className="text-fg-muted">· {s.host} server</span>
      </div>
      <div>
        <span className="text-fg-muted">Stream: </span>
        <span className={stream.tone} data-testid="ctrader-stream">
          {stream.text}
        </span>
        {s.reconnects > 0 ? (
          <span className="text-fg-muted"> · {String(s.reconnects)} reconnects</span>
        ) : null}
      </div>
      {s.account_id != null ? (
        <div className="text-fg-muted">
          Account {String(s.account_id)}
          {s.broker ? ` · ${s.broker}` : ''}
          {s.scope ? ` · token scope ${s.scope}` : ''}
        </div>
      ) : null}
      {s.missing.length > 0 ? (
        <div className="text-warn">Not on this account: {s.missing.join(', ')}</div>
      ) : null}
      {s.symbols.length > 0 ? (
        <table className="mt-1 w-max text-[12px]">
          <tbody>
            {s.symbols.map((q) => (
              <tr key={q.symbol} data-testid={`ctrader-symbol-${q.symbol}`}>
                <td className="pr-3 font-mono">{q.symbol}</td>
                <td className="pr-3 text-right font-mono tabular-nums">
                  {q.ltp == null ? '—' : q.ltp.toFixed(q.ltp >= 100 ? 2 : 3)}
                </td>
                <td className="text-fg-muted">
                  {q.updated_ts == null ? 'no price yet' : `at ${fmtIstTime(q.updated_ts)}`}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}
    </section>
  )
}
