import { memo, useEffect, useMemo, useState } from 'react'

import { fetchLogs, type LogQuery } from '../../api/client'
import type { LogEntryOut, LogLevel, LogsOut } from '../../api/types'
import { fmtCount, fmtDate, fmtIstTime } from '../../lib/format'
import { AllAppsChip } from './AllAppsChip'

export interface AppLogApi {
  logs: (query: LogQuery, signal?: AbortSignal) => Promise<LogsOut>
}

const API: AppLogApi = { logs: fetchLogs }

/** the level choices: each shows its level and the ones above it */
const LEVELS: readonly { id: LogLevel; label: string }[] = [
  { id: 'ERROR', label: 'Errors' },
  { id: 'WARNING', label: 'Warnings' },
  { id: 'INFO', label: 'Everything' },
]

const CHIP = 'rounded px-2 py-0.5'
const SEARCH_DELAY_MS = 300

const TONE: Record<LogLevel, string> = {
  CRITICAL: 'text-bear',
  ERROR: 'text-bear',
  WARNING: 'text-warn',
  INFO: 'text-fg-muted',
  DEBUG: 'text-fg-muted',
}

type Load =
  { kind: 'loading' } | { kind: 'done'; out: LogsOut } | { kind: 'error'; message: string }

interface Props {
  api?: AppLogApi | undefined
  /** the app's packages, in order: `core`, its markets, its connectors */
  packages?: readonly string[] | undefined
  /** every app's log (the drawer holds the switch, so it outlives the tab) */
  allApps?: boolean | undefined
  onAllApps?: ((on: boolean) => void) | undefined
}

const NO_PACKAGES: readonly string[] = ['core']

function ignore(): void {
  // a standalone tab has no drawer to keep the switch
}

/** the package choices: the app's own in its order, then any other seen, sorted */
function packageChoices(own: readonly string[], seen: readonly string[]): string[] {
  const extra = seen.filter((p) => !own.includes(p)).sort()
  return [...own, ...extra]
}

/**
 * The Logs drawer's App log tab (E60): the server's log file, newest first. Warnings and
 * errors to start with; a search on the message, module or traceback. Read when the tab
 * opens, when a choice changes and on ↻: the log is not pushed, and nothing here polls.
 * A package filter, and All apps for every app's file merged by time (E77.9c), which adds
 * the app column.
 */
export function AppLog({
  api = API,
  packages = NO_PACKAGES,
  allApps = false,
  onAllApps = ignore,
}: Props) {
  const [level, setLevel] = useState<LogLevel>('WARNING')
  const [pkg, setPkg] = useState('')
  // packages seen in an answer that are not the app's own: a library, another app's
  const [seen, setSeen] = useState<readonly string[]>([])
  const [text, setText] = useState('')
  const [q, setQ] = useState('')
  const [revision, setRevision] = useState(0)
  const [load, setLoad] = useState<Load>({ kind: 'loading' })
  const [open, setOpen] = useState<number | null>(null)

  // the search is sent once typing pauses, not on every key
  useEffect(() => {
    const id = setTimeout(() => {
      setQ(text.trim())
    }, SEARCH_DELAY_MS)
    return () => {
      clearTimeout(id)
    }
  }, [text])

  useEffect(() => {
    const ctl = new AbortController()
    api
      .logs({ level, q, pkg, allApps }, ctl.signal)
      .then((out) => {
        setLoad({ kind: 'done', out })
        setOpen(null)
        setSeen((before) => {
          const added = out.entries
            .map((e) => e.pkg)
            .filter((p, i, all) => p && all.indexOf(p) === i && !before.includes(p))
          return added.length ? [...before, ...added] : before
        })
      })
      .catch((e: unknown) => {
        if (!ctl.signal.aborted)
          setLoad({ kind: 'error', message: e instanceof Error ? e.message : 'failed' })
      })
    return () => {
      ctl.abort()
    }
  }, [api, level, q, pkg, allApps, revision])

  const entries = load.kind === 'done' ? load.out.entries : []
  const choices = useMemo(() => packageChoices(packages, seen), [packages, seen])
  const columns = allApps ? 5 : 4
  return (
    <div className="flex min-h-0 flex-1 flex-col" data-testid="app-log">
      <div className="flex shrink-0 flex-wrap items-center gap-1.5 px-4 py-2 text-xs">
        {LEVELS.map((l) => (
          <button
            key={l.id}
            type="button"
            className={`${CHIP} ${level === l.id ? 'bg-bg-row text-fg' : 'text-fg-muted hover:text-fg'}`}
            aria-pressed={level === l.id}
            onClick={() => {
              setLevel(l.id)
            }}
          >
            {l.label}
          </button>
        ))}
        <select
          aria-label="Package"
          title="the package that wrote the line"
          className="ml-2 rounded border border-border bg-bg px-1 py-0.5 text-fg focus:border-accent focus:outline-none"
          value={pkg}
          onChange={(e) => {
            setPkg(e.target.value)
          }}
        >
          <option value="">All packages</option>
          {choices.map((p) => (
            <option key={p} value={p}>
              {p}
            </option>
          ))}
        </select>
        <AllAppsChip on={allApps} onChange={onAllApps} />
        <input
          type="search"
          aria-label="Search the log"
          placeholder="message, module or traceback"
          className="ml-2 w-60 rounded border border-border bg-bg px-2 py-0.5 text-fg focus:border-accent focus:outline-none"
          value={text}
          onChange={(e) => {
            setText(e.target.value)
          }}
        />
        <button
          type="button"
          className="ml-auto rounded px-1.5 py-0.5 text-fg-muted hover:bg-bg-row hover:text-fg"
          title="Read the log again"
          aria-label="Read the log again"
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
        data-testid="app-log-status"
      >
        {load.kind === 'loading' ? <span>reading…</span> : null}
        {load.kind === 'done' ? (
          <>
            {allApps ? (
              <span title="every app's log file in this home, merged by time">
                every app&apos;s log
              </span>
            ) : (
              <span className="font-mono" title="the log file on the server">
                {load.out.path}
              </span>
            )}
            <span>showing {fmtCount(entries.length)}</span>
            {load.out.more ? (
              <span className="text-accent">older entries also match: search to narrow</span>
            ) : null}
          </>
        ) : null}
      </div>
      {load.kind === 'error' ? (
        <div className="px-4 pb-2 text-xs text-bear" role="alert">
          The log could not be read: {load.message}
        </div>
      ) : null}
      <div className="min-h-0 flex-1 overflow-auto px-4 pb-3">
        <table className="w-full text-xs">
          <thead className="sticky top-0 bg-bg-elev text-left text-fg-muted">
            <tr>
              <th className="pr-3 font-normal">time</th>
              {allApps ? <th className="pr-3 font-normal">app</th> : null}
              <th className="pr-3 font-normal">level</th>
              <th className="pr-3 font-normal">module</th>
              <th className="font-normal">message</th>
            </tr>
          </thead>
          <tbody>
            {entries.map((e, i) => (
              <EntryRow
                key={`${String(e.t)}-${String(i)}`}
                entry={e}
                index={i}
                open={open === i}
                columns={columns}
                onToggle={setOpen}
              />
            ))}
          </tbody>
        </table>
        {load.kind === 'done' && entries.length === 0 ? (
          <div className="py-6 text-center text-fg-muted">
            {q
              ? 'Nothing matches the search.'
              : pkg
                ? 'Nothing logged by this package at this level.'
                : 'Nothing logged at this level.'}
          </div>
        ) : null}
      </div>
    </div>
  )
}

/** the app's own modules without the package name: `market.session` */
function moduleName(logger: string): string {
  return logger.startsWith('tradedisha.') ? logger.slice('tradedisha.'.length) : logger
}

const EntryRow = memo(function EntryRow({
  entry,
  index,
  open,
  columns,
  onToggle,
}: {
  entry: LogEntryOut
  index: number
  open: boolean
  /** 5 with the app column (All apps) */
  columns: number
  onToggle: (index: number | null) => void
}) {
  const firstLine = entry.msg.split('\n', 1)[0] ?? ''
  return (
    <>
      <tr
        className="cursor-pointer align-top hover:bg-bg-row"
        aria-expanded={open}
        data-testid="log-row"
        onClick={() => {
          onToggle(open ? null : index)
        }}
      >
        <td className="whitespace-nowrap pr-3 font-mono text-fg-muted">
          {fmtDate(entry.t)} {fmtIstTime(entry.t)}
        </td>
        {columns === 5 ? <td className="pr-3 text-fg-muted">{entry.app}</td> : null}
        <td className={`pr-3 font-medium ${TONE[entry.level]}`}>{entry.level}</td>
        <td className="max-w-[14rem] truncate pr-3 font-mono text-fg-muted" title={entry.logger}>
          {moduleName(entry.logger)}
        </td>
        <td className="max-w-0 truncate text-fg" title={firstLine}>
          {entry.exc ? (
            <span aria-hidden="true" className="mr-1 text-fg-muted">
              {open ? '▾' : '▸'}
            </span>
          ) : null}
          {firstLine}
        </td>
      </tr>
      {open ? (
        <tr data-testid="log-detail">
          <td colSpan={columns} className="pb-2">
            <pre className="max-h-80 overflow-auto whitespace-pre-wrap rounded bg-bg-row px-2 py-1 font-mono text-[11px] text-fg">
              {entry.msg}
              {entry.exc ? `\n\n${entry.exc}` : ''}
            </pre>
          </td>
        </tr>
      ) : null}
    </>
  )
})
