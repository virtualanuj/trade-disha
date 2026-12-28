import type { ReactNode } from 'react'

import type { AppDiskOut, DiskOut, OtherDiskOut } from '../../api/types'
import { fmtBytes, fmtCount } from '../../lib/format'
import { NotRead, Section } from './Section'
import type { Load } from './useLoad'

const APP_LINES: Record<AppDiskOut['id'], { label: string; hint: string }> = {
  database: { label: 'Database', hint: 'trades, settings and recorded data in one file' },
  books: { label: 'Trades and settings', hint: 'trades, the bank, signals, parameters, logins' },
  recorded: { label: 'Recorded data', hint: 'today’s ticks; candles, option chain, feed events' },
  day_files: { label: 'Earlier days', hint: 'earlier days’ ticks and bias, in day files' },
  backups: { label: 'Backups', hint: 'daily copies of trades and settings' },
  broker_files: { label: 'Instrument files', hint: 'the broker’s daily lists' },
  logs: { label: 'Logs', hint: 'every app’s log files' },
}

/**
 * What is on disk: the app's data and the other files in its folder, which add up to the
 * total, then each by its parts. Other files are for information: nothing here deletes them.
 */
export function DiskUse({ load }: { load: Load<DiskOut> }) {
  const { data: d, error } = load
  return (
    <Section title="On disk" note={d?.folder} testId="disk">
      {error ? <NotRead what="the disk" error={error} /> : null}
      <div className="flex flex-wrap items-end gap-x-4 gap-y-2">
        <Big label="Total" value={fmtBytes(d?.total_bytes)} />
        <Sign>=</Sign>
        <Big label="App data" value={fmtBytes(d?.app_bytes)} dot="bg-accent" />
        <Sign>+</Sign>
        <Big label="Other files" value={fmtBytes(d?.other_bytes)} dot="bg-fg-muted" />
        <span className="ml-auto text-right text-xs text-fg-muted">
          Disk free <span className="font-mono text-fg">{fmtBytes(d?.free_bytes)}</span>
        </span>
      </div>
      {d && d.total_bytes > 0 ? (
        <div className="mt-3 flex h-2 overflow-hidden rounded bg-bg-row" aria-hidden="true">
          <div
            className="bg-accent"
            style={{ width: `${String((100 * d.app_bytes) / d.total_bytes)}%` }}
          />
          <div className="flex-1 bg-fg-muted" />
        </div>
      ) : null}
      {d ? (
        <div className="mt-4 grid gap-x-8 gap-y-4 lg:grid-cols-2">
          <Sizes title="App data" total={d.app_bytes}>
            {d.app.map((a) => (
              <Size
                key={a.id}
                label={APP_LINES[a.id].label}
                hint={APP_LINES[a.id].hint}
                bytes={a.bytes}
              />
            ))}
          </Sizes>
          <Sizes title="Other files (for information)" total={d.other_bytes}>
            {d.other.length === 0 ? (
              <tr>
                <td className="py-1 text-fg-muted" colSpan={2}>
                  None.
                </td>
              </tr>
            ) : (
              d.other.map((o) => <Size key={o.name ?? ''} label={otherLabel(o)} bytes={o.bytes} />)
            )}
          </Sizes>
        </div>
      ) : null}
    </Section>
  )
}

function otherLabel(o: OtherDiskOut): string {
  return o.name ?? `${fmtCount(o.items)} smaller item${o.items === 1 ? '' : 's'}`
}

function Big({ label, value, dot }: { label: string; value: string; dot?: string }) {
  return (
    <div>
      <div className="flex items-center gap-1.5 text-xs text-fg-muted">
        {dot ? <span aria-hidden="true" className={`h-2 w-2 rounded-full ${dot}`} /> : null}
        {label}
      </div>
      <div className="font-mono text-xl text-fg">{value}</div>
    </div>
  )
}

function Sign({ children }: { children: string }) {
  return <span className="pb-0.5 text-lg text-fg-muted">{children}</span>
}

function Sizes(props: { title: string; total: number; children: ReactNode }) {
  return (
    <table className="w-full self-start text-xs" aria-label={props.title}>
      <thead>
        <tr>
          <th className="pb-1 text-left font-normal text-fg-muted" colSpan={2}>
            {props.title}
          </th>
        </tr>
      </thead>
      <tbody>{props.children}</tbody>
      <tfoot>
        <tr className="border-t border-border font-semibold">
          <td className="pt-1.5">Total</td>
          <td className="pt-1.5 text-right font-mono">{fmtBytes(props.total)}</td>
        </tr>
      </tfoot>
    </table>
  )
}

function Size({ label, hint, bytes }: { label: string; hint?: string; bytes: number }) {
  return (
    <tr className="align-top">
      <td className="py-1 pr-3">
        <span className="break-all text-fg">{label}</span>
        {hint ? <span className="block text-fg-muted">{hint}</span> : null}
      </td>
      <td className="whitespace-nowrap py-1 text-right font-mono text-fg">{fmtBytes(bytes)}</td>
    </tr>
  )
}
