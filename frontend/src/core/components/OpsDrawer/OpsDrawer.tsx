import type {
  BackupFailedOut,
  BackupReason,
  MoveDoneOut,
  MoveReason,
  NotMovedOut,
  OpsAlertOut,
} from '../../api/types'
import { fmtBytes, fmtCount, fmtDate, fmtIstTime } from '../../lib/format'
import { Drawer } from '../Drawer/Drawer'

interface Words<T> {
  title: string
  /** what the admin can do about it */
  todo: (a: T) => string
}

const LOGS = 'Admin → Logs has the details.'

const freeSpace = (a: { folder: string; free_bytes: number | null }): string =>
  `Free some space on the disk that holds ${a.folder}` +
  (a.free_bytes === null ? '.' : ` (${fmtBytes(a.free_bytes)} was free).`)

const WORDS: Record<MoveReason, Words<OpsAlertOut>> = {
  disk_full: {
    title: 'The disk is full',
    todo: freeSpace,
  },
  not_writable: {
    title: 'The app may not write its files',
    todo: (a) => `Let the app write to ${a.folder} and the folder it is in.`,
  },
  memory: {
    title: 'Not enough memory for the move',
    todo: () =>
      'Raise TRADEDISHA_DAY_FILES_MEMORY_MB in the .env file (256 unless set) and restart the app.',
  },
  mismatch: {
    title: "A day's file did not match the database",
    todo: () =>
      'Nothing to do yet. If this is still here after the next try, look in Admin → Logs.',
  },
  stopped: {
    title: 'The move was cut short',
    todo: () => `Check that the machine has memory free. ${LOGS}`,
  },
  other: { title: 'The move failed', todo: () => LOGS },
}

const BACKUP_WORDS: Record<BackupReason, Words<BackupFailedOut>> = {
  disk_full: { title: 'The books were not backed up: the disk is full', todo: freeSpace },
  not_writable: {
    title: 'The books were not backed up: the app may not write there',
    todo: (a) => `Let the app write to ${a.folder}. If it is on another disk, connect that disk.`,
  },
  damaged: {
    title: 'The books were not backed up: the copy is damaged',
    todo: () => `The books themselves may be damaged: keep the backups there are. ${LOGS}`,
  },
  one_file: {
    title: 'The books are not backed up',
    todo: () =>
      'The books and the recorded data are still one file. Stop the app and divide the database with make split.',
  },
  other: { title: 'The books were not backed up', todo: () => LOGS },
}

interface Props {
  alerts: readonly OpsAlertOut[]
  /** the books' last backup, where it failed */
  backup?: BackupFailedOut | null
  /** the last move that went well */
  done?: MoveDoneOut | null
  onClose: () => void
}

/**
 * What the admin has to see to, one block for each thing to do: a backup of the books that
 * failed, and earlier days' market data that was not moved to day files, why, and when it is
 * tried again. They come with the health frame, so the pane follows them while it is open; each
 * goes when a backup, or a move, succeeds, and what that move did is shown in its place. Information (a file that did not match, a move that
 * went well) is in a plain frame, and not in the Admin button's number.
 */
export function OpsDrawer({ alerts, backup = null, done = null, onClose }: Props) {
  return (
    <Drawer name="Ops" subtitle="what needs your attention" onClose={onClose}>
      <div className="min-h-0 flex-1 overflow-auto p-4">
        {alerts.length === 0 && backup === null && done === null ? (
          <div className="py-6 text-center text-fg-muted">No alerts.</div>
        ) : (
          <ul className="flex flex-col gap-3">
            {backup ? <NotBackedUp failed={backup} /> : null}
            {alerts.map((a) => (
              <Alert key={a.reason} alert={a} />
            ))}
            {done ? <Done done={done} /> : null}
          </ul>
        )}
      </div>
    </Drawer>
  )
}

function Alert({ alert: a }: { alert: OpsAlertOut }) {
  const words = WORDS[a.reason]
  const info = a.level === 'info'
  return (
    <li
      className={`rounded border p-3 ${info ? 'border-border' : 'border-warn/60'}`}
      data-testid={info ? 'ops-info' : 'ops-alert'}
    >
      <h3 className={`font-semibold ${info ? 'text-accent' : 'text-warn'}`}>
        {info ? 'Info: ' : ''}
        {words.title}
      </h3>
      <p className="mt-1">{words.todo(a)}</p>
      <p className="mt-1 text-fg-muted">
        Earlier market data was not moved to day files. It is safe in the database, and prices and
        trades are not affected. Failed {when(a.at_ms)}; the app tries again after{' '}
        {when(a.retry_ms)}.
      </p>
      <table className="mt-2 w-full text-xs">
        <thead className="text-left text-fg-muted">
          <tr>
            <th className="pr-3 font-normal">day</th>
            <th className="pr-3 font-normal">data</th>
            <th className="font-normal">error</th>
          </tr>
        </thead>
        <tbody>
          {a.failed.map((f) => (
            <Failed key={`${f.day ?? ''}-${f.table ?? ''}-${f.error}`} row={f} />
          ))}
        </tbody>
      </table>
    </li>
  )
}

/** the books' last backup failed */
function NotBackedUp({ failed: f }: { failed: BackupFailedOut }) {
  const words = BACKUP_WORDS[f.reason]
  return (
    <li className="rounded border border-warn/60 p-3" data-testid="ops-alert">
      <h3 className="font-semibold text-warn">{words.title}</h3>
      <p className="mt-1">{words.todo(f)}</p>
      <p className="mt-1 text-fg-muted">
        The books are your trades, the bank, the signals and the settings. The app goes on as
        before, but a lost disk or a fault in them would cost what was done since the last backup.{' '}
        {f.newest_ms === null
          ? 'There is no backup in that folder yet.'
          : `The newest backup is from ${when(f.newest_ms)}.`}{' '}
        Failed {when(f.at_ms)}; the app tries again after {when(f.retry_ms)}.
      </p>
      <p className="mt-2 text-xs break-all text-fg-muted">{f.error}</p>
    </li>
  )
}

/** the last move that went well: for information */
function Done({ done }: { done: MoveDoneOut }) {
  return (
    <li className="rounded border border-border p-3" data-testid="ops-info">
      <h3 className="font-semibold text-accent">Info: Earlier market data moved</h3>
      <p className="mt-1 text-fg-muted">
        Moved to day files, every row compared, by {when(done.at_ms)}. Nothing to do.
      </p>
      <table className="mt-2 text-xs">
        <thead className="text-left text-fg-muted">
          <tr>
            <th className="pr-3 font-normal">day</th>
            <th className="pr-3 font-normal">data</th>
            <th className="text-right font-normal">rows</th>
          </tr>
        </thead>
        <tbody>
          {done.moved.map((m) => (
            <tr key={`${m.day}-${m.table}`}>
              <td className="whitespace-nowrap pr-3 font-mono">{fmtDate(m.day)}</td>
              <td className="whitespace-nowrap pr-3">{m.table}</td>
              <td className="text-right font-mono">{fmtCount(m.rows)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </li>
  )
}

function Failed({ row }: { row: NotMovedOut }) {
  return (
    <tr className="align-top">
      <td className="whitespace-nowrap pr-3 font-mono">
        {row.day === null ? '—' : fmtDate(row.day)}
      </td>
      <td className="whitespace-nowrap pr-3">{row.table ?? 'the whole move'}</td>
      <td className="break-all text-fg-muted">{row.error}</td>
    </tr>
  )
}

function when(ms: number): string {
  return `${fmtDate(ms)} ${fmtIstTime(ms)}`
}
