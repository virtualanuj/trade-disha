import { useEffect, useState } from 'react'

import { fetchUsage, pruneTicks } from '../../api/client'
import type { PruneOut, StoreUsageOut, UsageOut } from '../../api/types'
import { fmtBytes, fmtCount, fmtDate } from '../../lib/format'

export interface StorageApi {
  usage: (untilDate?: string, signal?: AbortSignal, stores?: readonly string[]) => Promise<UsageOut>
  prune: (untilDate: string, stores: readonly string[]) => Promise<PruneOut>
}

const API: StorageApi = { usage: fetchUsage, prune: pruneTicks }

type Result =
  | { kind: 'none' }
  | { kind: 'busy' }
  | { kind: 'done'; out: PruneOut }
  | { kind: 'error'; message: string }

/**
 * The top of the Data drawer: what the database holds, read once as the drawer opens
 * (counting the ticks is not cheap, so there is no timer: ↻ reads it again), and deleting
 * raw ticks up to and including a chosen date from the app's tick stores that are ticked
 * (all by default). A row another market still needs is kept, and the preview says for whom.
 */
export function Storage({ api = API }: { api?: StorageApi | undefined }) {
  const [deleting, setDeleting] = useState(false)
  const [until, setUntil] = useState('')
  const [typed, setTyped] = useState('')
  /** the last figures read, or why they could not be, and the question they answer (date,
   * stores, revision) */
  const [answer, setAnswer] = useState<{
    asked: string
    data: UsageOut | null
    error: string | null
  } | null>(null)
  const data = answer?.data ?? null
  const [result, setResult] = useState<Result>({ kind: 'none' })
  const [revision, setRevision] = useState(0)
  /** the store ids left unticked; every other store of the app is pruned */
  const [unticked, setUnticked] = useState<readonly string[]>([])

  const ids = data?.stores.map((s) => s.id) ?? []
  const ticked = ids.filter((id) => !unticked.includes(id))
  /** the stores asked about when some are unticked; '' asks about every one */
  const filterKey = unticked.length > 0 ? ticked.join(',') : ''

  const asking = `${until}|${filterKey}|${String(revision)}`
  /** counting ticks takes seconds: until the answer to this question is in, the figures
   * shown are an earlier question's, and no preview is offered */
  const counting = answer?.asked !== asking

  useEffect(() => {
    const ctl = new AbortController()
    api
      .usage(until || undefined, ctl.signal, filterKey ? filterKey.split(',') : undefined)
      .then((out) => {
        setAnswer({ asked: asking, data: out, error: null })
      })
      .catch((e: unknown) => {
        if (ctl.signal.aborted) return
        // a dash for every figure would read as an empty database: say it was not read
        const error = e instanceof Error ? e.message : 'failed'
        setAnswer({ asked: asking, data: null, error })
      })
    return () => {
      ctl.abort()
    }
  }, [until, filterKey, api, asking])

  /** the chosen date as it is shown, which is also what must be typed to confirm */
  const shown = fmtDate(until)
  /** the stores are known and every one is unticked */
  const noneTicked = data !== null && ticked.length === 0
  const confirmed = until !== '' && typed === shown && !noneTicked
  const nothing = counting || !data || data.prune_rows === 0 || noneTicked

  const run = () => {
    setResult({ kind: 'busy' })
    api
      .prune(until, ticked)
      .then((out) => {
        setResult({ kind: 'done', out })
        setTyped('')
        setRevision((r) => r + 1)
      })
      .catch((e: unknown) => {
        setResult({ kind: 'error', message: e instanceof Error ? e.message : 'failed' })
      })
  }

  const field = 'rounded border border-border bg-bg px-2 py-1 font-mono text-fg'
  return (
    <div className="shrink-0 border-b border-border/60 px-4 py-2 text-xs" data-testid="storage">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
        <Figure label="Database" value={fmtBytes(data?.db_bytes)} />
        <Figure label="Earlier days" value={fmtBytes(data?.day_files_bytes)} />
        <Figure label="Raw ticks" value={fmtCount(data?.tick_rows)} />
        <Figure label="Days" value={fmtCount(data?.tick_days)} />
        <Figure label="Oldest" value={fmtDate(data?.oldest)} />
        <Figure label="Newest" value={fmtDate(data?.newest)} />
        {answer?.error ? (
          <span className="text-bear" role="alert">
            Could not read what is stored: {answer.error}
          </span>
        ) : null}
        <span className="ml-auto flex items-center gap-2">
          <button
            type="button"
            className="rounded px-1.5 py-0.5 text-fg-muted hover:bg-bg-row hover:text-fg"
            title="Read the figures again"
            aria-label="Refresh the stored figures"
            onClick={() => {
              setRevision((r) => r + 1)
            }}
          >
            ↻
          </button>
          <button
            type="button"
            className="rounded border border-border px-2 py-0.5 text-fg-muted hover:text-fg"
            aria-expanded={deleting}
            onClick={() => {
              setDeleting((d) => !d)
            }}
          >
            Delete old ticks…
          </button>
        </span>
      </div>
      {deleting ? (
        <div className="mt-2 max-w-[420px] border-t border-border pt-2" data-testid="prune-form">
          <p className="text-fg-muted">
            Removes ticks up to and including the chosen date. Candles, option-chain history, market
            views, signals and paper trades are not affected. Days whose ticks are deleted can no
            longer be replayed.
          </p>
          <fieldset className="mt-2" data-testid="stores">
            <legend className="text-fg-muted">From</legend>
            {data?.stores.map((s) => (
              <StoreRow
                key={s.id}
                store={s}
                checked={!unticked.includes(s.id)}
                onToggle={(on) => {
                  setUnticked((u) => (on ? u.filter((x) => x !== s.id) : [...u, s.id]))
                  setTyped('')
                  setResult({ kind: 'none' })
                }}
              />
            ))}
          </fieldset>
          <label className="mt-2 flex items-center justify-between gap-2 text-fg-muted">
            Up to and including
            <input
              type="date"
              className={field}
              value={until}
              onChange={(e) => {
                setUntil(e.target.value)
                setTyped('')
                setResult({ kind: 'none' })
              }}
            />
          </label>
          {until && (data || counting) ? (
            <div className="mt-2" data-testid="prune-preview">
              {noneTicked ? (
                <span className="text-fg-muted">Tick a store to delete from.</span>
              ) : counting || !data ? (
                <span className="text-fg-muted">Counting…</span>
              ) : nothing ? (
                <span className="text-fg-muted">No ticks on or before {shown}.</span>
              ) : (
                <span>
                  This deletes <b>{fmtCount(data.prune_days)}</b> day
                  {data.prune_days === 1 ? '' : 's'}, <b>{fmtCount(data.prune_rows)}</b> ticks,
                  about <b>{fmtBytes(data.prune_bytes_estimate)}</b>. It cannot be undone.
                </span>
              )}
              {(counting ? [] : (data?.stores ?? []))
                .filter((s) => ticked.includes(s.id))
                .flatMap((s) =>
                  s.kept.map((k) => (
                    <div key={`${s.id}-${k.market}`} className="text-fg-muted" data-testid="kept">
                      {s.label}: {fmtCount(k.rows)} rows kept: still needed by {k.market}
                    </div>
                  )),
                )}
            </div>
          ) : null}
          {until && !nothing ? (
            <>
              <label className="mt-2 flex items-center justify-between gap-2 text-fg-muted">
                Type {shown} to confirm
                <input
                  type="text"
                  className={`${field} w-32`}
                  value={typed}
                  placeholder={shown}
                  onChange={(e) => {
                    setTyped(e.target.value.trim())
                  }}
                />
              </label>
              <button
                type="button"
                className="mt-2 rounded border border-bear px-3 py-1 font-medium text-bear hover:bg-bear/10 disabled:opacity-50"
                disabled={!confirmed || result.kind === 'busy'}
                onClick={run}
              >
                {result.kind === 'busy' ? 'Deleting…' : 'Delete ticks'}
              </button>
            </>
          ) : null}
          {result.kind === 'done' ? (
            <div className="mt-2 text-bull" role="status">
              Deleted {fmtCount(result.out.rows_deleted)} ticks up to{' '}
              {fmtDate(result.out.until_date)}; {fmtBytes(result.out.bytes_freed)} freed.
              {result.out.files_removed.length > 0 ? (
                <> Instrument files removed: {result.out.files_removed.join(', ')}.</>
              ) : null}
            </div>
          ) : null}
          {result.kind === 'error' ? (
            <div className="mt-2 text-bear" role="alert">
              Not deleted: {result.message}
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  )
}

/** one of the app's stores, its holding and a tick box to prune it or leave it */
function StoreRow({
  store,
  checked,
  onToggle,
}: {
  store: StoreUsageOut
  checked: boolean
  onToggle: (on: boolean) => void
}) {
  return (
    <label className="flex items-center gap-2">
      <input
        type="checkbox"
        checked={checked}
        onChange={(e) => {
          onToggle(e.target.checked)
        }}
      />
      <span className="text-fg">{store.label}</span>
      <span className="ml-auto font-mono text-fg-muted">
        {fmtCount(store.rows)} · {fmtCount(store.days)} day{store.days === 1 ? '' : 's'}
        {store.oldest ? ` · ${fmtDate(store.oldest)}–${fmtDate(store.newest)}` : ''}
      </span>
    </label>
  )
}

/** one inline label and value of the storage summary */
function Figure({ label, value }: { label: string; value: string }) {
  return (
    <span className="whitespace-nowrap">
      <span className="text-fg-muted">{label} </span>
      <span className="font-mono text-fg">{value}</span>
    </span>
  )
}
