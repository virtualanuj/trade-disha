import { useCallback, useState } from 'react'

import type { PruneOut, StoreUsageOut, UsageOut } from '../../api/types'
import { fmtBytes, fmtCount, fmtDate } from '../../lib/format'
import { NotRead, Section } from './Section'
import type { StorageApi } from './StorageDrawer'
import { useLoad } from './useLoad'

type Result =
  | { kind: 'none' }
  | { kind: 'busy' }
  | { kind: 'done'; out: PruneOut }
  | { kind: 'error'; message: string }

interface Props {
  api: Pick<StorageApi, 'usage' | 'prune'>
  /** what is recorded, for the stores to choose from; null until it is counted */
  held: UsageOut | null
  onDeleted: () => void
}

/**
 * Deleting raw ticks up to and including a chosen date from the app's tick stores that are
 * ticked (all by default). A row another market still needs is kept, and the preview says
 * for whom.
 */
export function DeleteTicks({ api, held, onDeleted }: Props) {
  const [deleting, setDeleting] = useState(false)
  const [until, setUntil] = useState('')
  const [typed, setTyped] = useState('')
  const [result, setResult] = useState<Result>({ kind: 'none' })
  /** what a delete changes: the preview is counted again after one */
  const [revision, setRevision] = useState(0)
  /** the store ids left unticked; every other store of the app is pruned */
  const [unticked, setUnticked] = useState<readonly string[]>([])
  /** the stores asked about when some are unticked; '' asks about every one */
  const [only, setOnly] = useState('')

  const ask = useCallback(
    (signal: AbortSignal) => api.usage(until, signal, only ? only.split(',') : undefined),
    [api, until, only],
  )
  /** counting ticks takes seconds: until the answer to this question is in, no preview is
   * offered, as the figures at hand are an earlier question's */
  const { data, error, loading: counting } = useLoad(until ? ask : null, revision)

  const stores = held?.stores ?? data?.stores ?? []
  const ticked = stores.map((s) => s.id).filter((id) => !unticked.includes(id))

  const tick = (id: string, on: boolean) => {
    const off = on ? unticked.filter((x) => x !== id) : [...unticked, id]
    setUnticked(off)
    const left = stores.map((s) => s.id).filter((x) => !off.includes(x))
    setOnly(off.length > 0 ? left.join(',') : '')
    setTyped('')
    setResult({ kind: 'none' })
  }

  /** the chosen date as it is shown, which is also what must be typed to confirm */
  const shown = fmtDate(until)
  /** the stores are known and every one is unticked */
  const noneTicked = stores.length > 0 && ticked.length === 0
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
        onDeleted()
      })
      .catch((e: unknown) => {
        setResult({ kind: 'error', message: e instanceof Error ? e.message : 'failed' })
      })
  }

  const field = 'rounded border border-border bg-bg px-2 py-1 font-mono text-fg'
  return (
    <Section title="Delete old ticks" testId="delete-ticks">
      <button
        type="button"
        className="rounded border border-border px-2.5 py-1 text-xs text-fg-muted hover:text-fg"
        aria-expanded={deleting}
        onClick={() => {
          setDeleting((d) => !d)
        }}
      >
        Delete old ticks…
      </button>
      {deleting ? (
        <div className="mt-3 max-w-[480px] text-xs" data-testid="prune-form">
          <p className="text-fg-muted">
            Removes ticks up to and including the chosen date. Candles, option-chain history, market
            views, signals and paper trades are not affected. Days whose ticks are deleted can no
            longer be replayed.
          </p>
          <fieldset className="mt-2" data-testid="stores">
            <legend className="text-fg-muted">From</legend>
            {stores.map((s) => (
              <StoreRow
                key={s.id}
                store={s}
                checked={!unticked.includes(s.id)}
                onToggle={(on) => {
                  tick(s.id, on)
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
          {error && !counting ? <NotRead what="what would be deleted" error={error} /> : null}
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
    </Section>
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
