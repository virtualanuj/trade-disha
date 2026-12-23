import { useEffect, useState } from 'react'

import { fetchFeedEvents } from '../../api/client'
import type { FeedEventOut, GapEnd } from '../../api/types'
import { fmtDate, fmtDuration, fmtIstTime } from '../../lib/format'
import { AllAppsChip } from './AllAppsChip'

export interface FeedEventsApi {
  feedEvents: (problems: boolean, allApps: boolean, signal?: AbortSignal) => Promise<FeedEventOut[]>
}

const API: FeedEventsApi = { feedEvents: fetchFeedEvents }

const CHIP = 'rounded px-2 py-0.5'

const ENDED: Record<GapEnd, string> = {
  feed_back: 'until the feed came back',
  market_closed: 'until the market closed',
  app_stopped: 'until the app stopped',
}

type Load =
  { kind: 'loading' } | { kind: 'done'; rows: FeedEventOut[] } | { kind: 'error'; message: string }

interface Props {
  api?: FeedEventsApi | undefined
  /** every app's events (the drawer holds the switch, so it outlives the tab) */
  allApps?: boolean | undefined
  onAllApps?: ((on: boolean) => void) | undefined
}

function ignore(): void {
  // a standalone tab has no drawer to keep the switch
}

/**
 * The Logs drawer's Feed events tab: `feed_events` in words, newest first. A gap's
 * start and end are one line with its length; a gap noted long after its last tick says
 * the app was not running then (the computer asleep). Problems (gaps and logouts) to
 * start with; All adds starts, stops, backfills, re-centres and prunes. What each kind is
 * called comes from the server: each package declares its own (`label`). This app's
 * packages' events; All apps shows the whole table, with the app that wrote each.
 */
export function FeedEvents({ api = API, allApps = false, onAllApps = ignore }: Props) {
  const [problems, setProblems] = useState(true)
  const [revision, setRevision] = useState(0)
  const [load, setLoad] = useState<Load>({ kind: 'loading' })

  useEffect(() => {
    const ctl = new AbortController()
    api
      .feedEvents(problems, allApps, ctl.signal)
      .then((rows) => {
        setLoad({ kind: 'done', rows })
      })
      .catch((e: unknown) => {
        if (!ctl.signal.aborted)
          setLoad({ kind: 'error', message: e instanceof Error ? e.message : 'failed' })
      })
    return () => {
      ctl.abort()
    }
  }, [api, problems, allApps, revision])

  const rows = load.kind === 'done' ? load.rows : []
  const gaps = rows.filter((r) => r.kind === 'gap')
  const silent = gaps.reduce((sum, g) => sum + (g.duration_ms ?? 0), 0)
  const asleep = gaps.filter((g) => g.asleep).length
  return (
    <div className="flex min-h-0 flex-1 flex-col" data-testid="feed-events">
      <div className="flex shrink-0 flex-wrap items-center gap-1.5 px-4 py-2 text-xs">
        {[
          { on: true, label: 'Problems' },
          { on: false, label: 'All events' },
        ].map((c) => (
          <button
            key={c.label}
            type="button"
            className={`${CHIP} ${problems === c.on ? 'bg-bg-row text-fg' : 'text-fg-muted hover:text-fg'}`}
            aria-pressed={problems === c.on}
            onClick={() => {
              setProblems(c.on)
            }}
          >
            {c.label}
          </button>
        ))}
        <AllAppsChip on={allApps} onChange={onAllApps} />
        <button
          type="button"
          className="ml-auto rounded px-1.5 py-0.5 text-fg-muted hover:bg-bg-row hover:text-fg"
          title="Read the events again"
          aria-label="Read the events again"
          onClick={() => {
            setRevision((r) => r + 1)
          }}
        >
          ↻
        </button>
      </div>
      <div
        className="flex shrink-0 flex-wrap gap-x-3 px-4 pb-2 text-xs text-fg-muted"
        role="status"
        data-testid="feed-events-status"
      >
        {load.kind === 'loading' ? <span>reading…</span> : null}
        {load.kind === 'done' ? (
          <span>
            {gaps.length} gap{gaps.length === 1 ? '' : 's'} · {fmtDuration(silent)} silent
            {asleep > 0 ? ` · ${String(asleep)} while the app was not running` : ''}
          </span>
        ) : null}
      </div>
      {load.kind === 'error' ? (
        <div className="px-4 pb-2 text-xs text-bear" role="alert">
          The events could not be read: {load.message}
        </div>
      ) : null}
      <div className="min-h-0 flex-1 overflow-auto px-4 pb-3">
        <table className="w-full text-xs">
          <thead className="sticky top-0 bg-bg-elev text-left text-fg-muted">
            <tr>
              <th className="pr-3 font-normal">time</th>
              {allApps ? <th className="pr-3 font-normal">app</th> : null}
              <th className="pr-3 font-normal">what</th>
              <th className="font-normal">details</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r, i) => (
              <EventRow key={`${String(r.t)}-${r.kind}-${String(i)}`} row={r} showApp={allApps} />
            ))}
          </tbody>
        </table>
        {load.kind === 'done' && rows.length === 0 ? (
          <div className="py-6 text-center text-fg-muted">
            {problems ? 'No feed problems recorded.' : 'No feed events recorded.'}
          </div>
        ) : null}
      </div>
    </div>
  )
}

/** One feed event; a silence is one row, with its length. */
function EventRow({ row, showApp }: { row: FeedEventOut; showApp: boolean }) {
  const gap = row.kind === 'gap'
  return (
    <tr className="align-top hover:bg-bg-row" data-testid="feed-event">
      <td className="whitespace-nowrap pr-3 font-mono text-fg-muted">
        {fmtDate(row.t)} {fmtIstTime(row.t)}
      </td>
      {showApp ? (
        <td
          className="whitespace-nowrap pr-3 text-fg-muted"
          title={row.app === null ? 'written before events had an app' : undefined}
        >
          {row.app ?? '—'}
        </td>
      ) : null}
      <td className={`whitespace-nowrap pr-3 ${row.problem ? 'text-warn' : 'text-fg'}`}>
        {row.label}
      </td>
      <td className="text-fg">
        {gap ? gapText(row) : row.market != null ? fmtDuration(row.duration_ms) : row.detail}
        {row.asleep ? (
          <span className="ml-2 text-fg-muted">
            the app was not running: the computer was probably asleep
          </span>
        ) : null}
      </td>
    </tr>
  )
}

/** "8m from 14:23:01 until the feed came back"; "from 14:23:01, still silent" */
function gapText(g: FeedEventOut): string {
  const from = g.from_ms == null ? '' : `from ${fmtIstTime(g.from_ms)}`
  if (g.ended == null) return `${from}, still silent`
  const length = g.duration_ms == null ? '' : `${fmtDuration(g.duration_ms)} `
  return `${length}${from} ${ENDED[g.ended]}`.trim()
}
