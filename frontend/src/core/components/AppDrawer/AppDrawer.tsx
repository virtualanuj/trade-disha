import { useCallback, useState, type ReactNode } from 'react'

import { fetchApp, rollbackApp, upgradeApp } from '../../api/client'
import type { AppInfoOut, UpdateOut, UpdateState, UpdatesOut } from '../../api/types'
import { fmtDate, fmtIstTime } from '../../lib/format'
import { useNow } from '../../lib/useNow'
import { Drawer } from '../Drawer/Drawer'
import { NotRead, Section } from '../StorageDrawer/Section'
import { useLoad } from '../StorageDrawer/useLoad'

export interface AppApi {
  app: (signal?: AbortSignal) => Promise<AppInfoOut>
  upgrade: (commit: string) => Promise<AppInfoOut>
  rollback: (release: string) => Promise<AppInfoOut>
}

const API: AppApi = { app: fetchApp, upgrade: upgradeApp, rollback: rollbackApp }

/** a request nobody has taken up for this long is said to be so, not "Upgrading…" for ever */
const NOT_TAKEN_MS = 120_000

const BUTTON =
  'rounded border border-accent px-3 py-1 font-medium text-accent hover:bg-accent/10 disabled:opacity-50'
const QUIET = 'rounded border border-border px-3 py-1 text-fg-muted hover:text-fg'

interface Props {
  /** the health frame's word on the updates: the pane asks again when it changes */
  update?: UpdateState
  onClose: () => void
  api?: AppApi
}

/**
 * Which app this is and at what version, the update that waits with its Upgrade button, the
 * last updates with a way back to the one before, and the changelog (spec §2.6). The app
 * replaces nothing itself: a button leaves a request, the restart follows, and a page of the
 * earlier build reloads itself (spec §2.5). Read as it opens, on ↻ and when the health frame
 * says the updates changed.
 */
export function AppDrawer({ update = 'none', onClose, api = API }: Props) {
  const [revision, setRevision] = useState(0)
  /** the answer to a button, newer than the last one read */
  const [asked, setAsked] = useState<{ at: number; info: AppInfoOut } | null>(null)
  const ask = useCallback((signal: AbortSignal) => api.app(signal), [api])
  /** a new reading at each ↻ and each change of the frame's word */
  const stamp = revision * STATES.length + STATES.indexOf(update)
  const load = useLoad(ask, stamp)
  const info = asked?.at === stamp && !load.loading ? asked.info : load.data
  const adopt = useCallback(
    (next: AppInfoOut) => {
      setAsked({ at: stamp, info: next })
    },
    [stamp],
  )
  return (
    <Drawer
      name="App"
      subtitle="what runs, and its updates"
      actions={
        <button
          type="button"
          className="shrink-0 rounded border border-border px-2.5 py-1 text-xs text-fg-muted hover:border-accent hover:text-accent"
          title="Read it again"
          aria-label="Refresh the app's details"
          onClick={() => {
            setRevision((r) => r + 1)
          }}
        >
          ↻
        </button>
      }
      onClose={onClose}
    >
      <div className="flex min-h-0 flex-1 flex-col gap-4 overflow-auto p-4" data-testid="app-info">
        {load.error ? <NotRead what="the app's details" error={load.error} /> : null}
        {info ? (
          <>
            <About info={info} />
            <Update info={info} api={api} onAnswer={adopt} />
            <History info={info} api={api} onAnswer={adopt} />
            <Changelog updates={info.updates} />
          </>
        ) : load.error ? null : (
          <div className="text-fg-muted">Reading…</div>
        )}
      </div>
    </Drawer>
  )
}

const STATES: readonly UpdateState[] = ['none', 'available', 'upgrading', 'failed']

function when(ms: number): string {
  return `${fmtDate(ms)} ${fmtIstTime(ms)}`
}

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <>
      <dt className="text-fg-muted">{label}</dt>
      <dd className="min-w-0 break-words">{children}</dd>
    </>
  )
}

/** the app and its version */
function About({ info }: { info: AppInfoOut }) {
  const running = info.updates?.running ?? null
  const [commit, ...rest] = info.build.split('-')
  const built = Date.parse(rest.join('-'))
  return (
    <Section title="App" testId="app-about">
      <dl className="grid grid-cols-[7rem_1fr] gap-x-3 gap-y-1">
        <Fact label="Flavour">{info.app}</Fact>
        <Fact label="Markets">{info.markets.join(', ') || '—'}</Fact>
        <Fact label="Features">{info.features.join(', ') || '—'}</Fact>
        <Fact label="Connectors">{info.connectors.join(', ') || '—'}</Fact>
        <Fact label="Version">{running?.version ?? info.version}</Fact>
        <Fact label="Build">
          {info.build === '' ? (
            'run from source'
          ) : (
            <>
              <span className="font-mono">{commit}</span>
              {Number.isNaN(built) ? null : `, built ${when(built)}`}
            </>
          )}
        </Fact>
        {running ? <Fact label="Live since">{when(running.at_ms)}</Fact> : null}
      </dl>
    </Section>
  )
}

interface Acts {
  info: AppInfoOut
  api: AppApi
  onAnswer: (info: AppInfoOut) => void
}

/** A button that leaves a request: pressed a second time, with the open markets named, while
 * any is open. The fill of the restart is the server's, so nothing is shown before it answers. */
function Ask(props: {
  label: string
  again: string
  open: readonly string[]
  refusal: string | null
  send: () => Promise<AppInfoOut>
  onAnswer: (info: AppInfoOut) => void
}) {
  const { label, again, open, refusal, send, onAnswer } = props
  const [sure, setSure] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const go = () => {
    setBusy(true)
    setError(null)
    send()
      .then(onAnswer)
      .catch((e: unknown) => {
        setError(e instanceof Error ? e.message : 'failed')
      })
      .finally(() => {
        setBusy(false)
        setSure(false)
      })
  }
  return (
    <div className="mt-3">
      {sure ? (
        <div className="rounded border border-warn/60 p-3" role="alertdialog" aria-label={label}>
          <p>
            Open now: {open.join(', ')}. The restart loses about 20 seconds of their ticks, and a
            paper trade whose target or stop is touched meanwhile is filled after the gap.
          </p>
          <div className="mt-2 flex gap-2">
            <button type="button" className={BUTTON} disabled={busy} onClick={go}>
              {again}
            </button>
            <button
              type="button"
              className={QUIET}
              onClick={() => {
                setSure(false)
              }}
            >
              Cancel
            </button>
          </div>
        </div>
      ) : (
        <button
          type="button"
          className={BUTTON}
          disabled={busy || refusal !== null}
          title={refusal ?? undefined}
          onClick={() => {
            if (open.length > 0) setSure(true)
            else go()
          }}
        >
          {label}
        </button>
      )}
      {error ? (
        <div className="mt-2 text-bear" role="alert">
          {error}
        </div>
      ) : null}
    </div>
  )
}

/** the update that waits, the request under way, or why there is nothing to press */
function Update({ info, api, onAnswer }: Acts) {
  const now = useNow(5000)
  const u = info.updates
  if (u === null) {
    return (
      <Section title="Update" testId="app-update">
        <p className="text-fg-muted">This app is not set up to be updated from the page.</p>
      </Section>
    )
  }
  const under = info.pending ?? (u.action?.state === 'running' ? u.action : null)
  const stuck = info.pending !== null && now - info.pending.at_ms > NOT_TAKEN_MS
  const failed = under === null && u.action?.state === 'failed' ? u.action : null
  const target = u.target
  return (
    <Section title="Update" note={`looked ${when(u.checked_ms)}`} testId="app-update">
      {u.error ? (
        <p className="mb-2 text-warn" role="status">
          {sentence(u.error)}
        </p>
      ) : null}
      {failed ? (
        <p className="mb-2 text-bear" role="alert">
          The last {failed.kind} failed ({when(failed.at_ms)}): {failed.message}
        </p>
      ) : null}
      {under ? (
        stuck ? (
          <p className="text-warn" role="alert">
            The {under.kind} asked for at {fmtIstTime(under.at_ms)} has not been picked up: the
            updater is not running.
          </p>
        ) : (
          <p className="text-accent" role="status">
            {under.kind === 'rollback' ? 'Rolling back…' : 'Upgrading…'} The page reloads itself
            when the app is back.
          </p>
        )
      ) : u.available.length === 0 ? (
        <p className="text-fg-muted">
          {u.ahead > 0
            ? `Nothing to install. The app runs ${commits(u.ahead)} its source does not have yet.`
            : 'Up to date.'}
        </p>
      ) : (
        <>
          <p>{commits(u.available.length)} to install:</p>
          <ul className="mt-2 flex flex-col gap-1">
            {u.available.map((c) => (
              <li key={c.commit} className="flex gap-2">
                <span className="shrink-0 font-mono text-fg-muted">{c.commit}</span>
                <span className="min-w-0">
                  {c.title}
                  <span className="text-fg-muted">
                    {' '}
                    · {c.author}, {when(c.at_ms)}
                  </span>
                </span>
              </li>
            ))}
          </ul>
          {u.migrates ? (
            <p className="mt-2 text-warn">
              This update changes the database and cannot be rolled back.
            </p>
          ) : null}
          {target === null ? (
            <p className="mt-2 text-warn">
              {u.ahead > 0
                ? `The app runs ${commits(u.ahead)} its source does not have, which an upgrade would take away: push them, or release from development.`
                : sentence(info.upgrade_refusal ?? 'it cannot be installed from the page')}
            </p>
          ) : (
            <>
              <Ask
                label={`Upgrade to ${target.slice(0, 7)}`}
                again="Upgrade now"
                open={info.open_markets}
                refusal={info.upgrade_refusal}
                send={() => api.upgrade(target)}
                onAnswer={onAnswer}
              />
              {info.upgrade_refusal ? (
                <p className="mt-2 text-fg-muted">{sentence(info.upgrade_refusal)}</p>
              ) : null}
            </>
          )}
        </>
      )}
    </Section>
  )
}

/** the last updates, the one that runs first, with the way back to the one before it */
function History({ info, api, onAnswer }: Acts) {
  const u = info.updates
  if (u === null || u.history.length === 0) return null
  const back = u.rollback
  const idle = info.pending === null && u.action?.state !== 'running'
  return (
    <Section title={`Last ${commits(u.history.length, 'update')}`} testId="app-history">
      <ul className="flex flex-col gap-3">
        {u.history.map((h) => (
          <Went key={h.release} update={h} runs={h.release === u.running?.release} />
        ))}
      </ul>
      {back && idle ? (
        <Ask
          label={`Roll back to ${back.commit}`}
          again="Roll back now"
          open={info.open_markets}
          refusal={info.rollback_refusal}
          send={() => api.rollback(back.release)}
          onAnswer={onAnswer}
        />
      ) : null}
      {back === null && idle && u.history.length > 1 ? (
        <p className="mt-3 text-fg-muted">
          No way back from here: the database has changed since the release before ran.
        </p>
      ) : null}
    </Section>
  )
}

function Went({ update: h, runs }: { update: UpdateOut; runs: boolean }) {
  return (
    <li>
      <div className="flex flex-wrap items-baseline gap-x-2">
        <span className="font-mono">{h.commit}</span>
        <span className="text-fg-muted">{when(h.at_ms)}</span>
        {runs ? <span className="text-accent">runs now</span> : null}
      </div>
      <ul className="mt-1 list-disc pl-5 text-fg-muted">
        {h.titles.map((t, i) => (
          // titles may repeat within an update
          <li key={`${String(i)}-${t}`}>{t}</li>
        ))}
      </ul>
    </li>
  )
}

/** the changelog as the running commit has it: what is not yet in a release, and the last one */
function Changelog({ updates }: { updates: UpdatesOut | null }) {
  if (updates === null || updates.changelog.length === 0) return null
  return (
    <Section title="Changelog" testId="app-changelog">
      {updates.changelog.map((s, i) => (
        <details key={s.name} open={i === 0} className="mb-2">
          <summary className="cursor-pointer font-medium">
            {s.name}
            {s.date ? <span className="text-fg-muted"> · {fmtDate(s.date)}</span> : null}
          </summary>
          <div className="mt-2 text-xs whitespace-pre-wrap text-fg-muted">{s.text}</div>
        </details>
      ))}
    </Section>
  )
}

function commits(n: number, word = 'commit'): string {
  return `${String(n)} ${word}${n === 1 ? '' : 's'}`
}

/** the server's reasons are lower-case clauses: as a sentence here */
function sentence(text: string): string {
  return `${text.charAt(0).toUpperCase()}${text.slice(1)}${/[.!?]$/.test(text) ? '' : '.'}`
}
