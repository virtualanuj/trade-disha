import type { StoreUsageOut, UsageOut } from '../../api/types'
import { fmtCount, fmtDate } from '../../lib/format'
import { NotRead, Section } from './Section'
import type { Load } from './useLoad'

/**
 * The raw ticks recorded, by the app's stores and together: in the database and in the
 * day files. Counting them takes seconds.
 */
export function StoredTicks({ load }: { load: Load<UsageOut> }) {
  const { data: u, error, loading } = load
  return (
    <Section title="Recorded ticks" note={loading ? 'Counting…' : undefined} testId="stored-ticks">
      {error ? <NotRead what="the ticks" error={error} /> : null}
      {u ? (
        <table className="w-full text-xs">
          <thead className="text-fg-muted">
            <tr>
              <th className="pb-1 text-left font-normal">Store</th>
              <th className="pb-1 text-right font-normal">Ticks</th>
              <th className="pb-1 text-right font-normal">Days</th>
              <th className="pb-1 text-right font-normal">Oldest</th>
              <th className="pb-1 text-right font-normal">Newest</th>
            </tr>
          </thead>
          <tbody>
            {u.stores.map((s) => (
              <Row key={s.id} label={s.label} held={s} />
            ))}
          </tbody>
          <tfoot>
            <Row
              label="All together"
              held={{ rows: u.tick_rows, days: u.tick_days, oldest: u.oldest, newest: u.newest }}
              all
            />
          </tfoot>
        </table>
      ) : null}
    </Section>
  )
}

type Held = Pick<StoreUsageOut, 'rows' | 'days' | 'oldest' | 'newest'>

function Row({ label, held, all = false }: { label: string; held: Held; all?: boolean }) {
  const cell = 'py-1 text-right font-mono whitespace-nowrap'
  return (
    <tr
      className={all ? 'border-t border-border font-semibold' : undefined}
      title={all ? 'A tick two stores share is counted once' : undefined}
    >
      <td className="py-1">{label}</td>
      <td className={cell}>{fmtCount(held.rows)}</td>
      <td className={cell}>{fmtCount(held.days)}</td>
      <td className={cell}>{fmtDate(held.oldest)}</td>
      <td className={cell}>{fmtDate(held.newest)}</td>
    </tr>
  )
}
