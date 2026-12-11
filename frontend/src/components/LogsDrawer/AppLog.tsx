import { memo, useEffect, useState } from 'react'

import { fetchLogs, type LogQuery } from '../../api/client'
import type { LogEntryOut, LogLevel, LogsOut } from '../../api/types'
import { fmtCount, fmtDate, fmtIstTime } from '../../lib/format'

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

/**
 * The Logs drawer's App log tab (E60): the server's log file, newest first. Warnings and
 * errors to start with; a search on the message, module or traceback. Read when the tab
 * opens, when a choice changes and on ↻: the log is not pushed, and nothing here polls.
 */
export function AppLog({ api = API }: { api?: AppLogApi | undefined }) {
  const [level, setLevel] = useState<LogLevel>('WARNING')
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
      .logs({ level, q }, ctl.signal)
      .then((out) => {
        setLoad({ kind: 'done', out })
        setOpen(null)
      })
      .catch((e: unknown) => {
        if (!ctl.signal.aborted)
          setLoad({ kind: 'error', message: e instanceof Error ? e.message : 'failed' })
      })
    return () => {
      ctl.abort()
    }
  }, [api, level, q, revision])

  const entries = load.kind === 'done' ? load.out.entries : []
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
            <span className="font-mono" title="the log file on the server">
              {load.out.path}
            </span>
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
                onToggle={setOpen}
              />
            ))}
          </tbody>
        </table>
        {load.kind === 'done' && entries.length === 0 ? (
          <div className="py-6 text-center text-fg-muted">
            {q ? 'Nothing matches the search.' : 'Nothing logged at this level.'}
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
  onToggle,
}: {
  entry: LogEntryOut
  index: number
  open: boolean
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
          <td colSpan={4} className="pb-2">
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
