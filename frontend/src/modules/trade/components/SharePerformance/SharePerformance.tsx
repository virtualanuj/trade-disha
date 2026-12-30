import { fmtDate, fmtMoney, fmtRupees, fmtSigned, pnlColour } from '../../../../core/lib/format'
import { RANGES, type PerformanceRange } from '../../lib/performance'
import type { SharePerformanceOut } from '../../types'
import { ReturnChart } from './ReturnChart'

interface Props {
  /** null while it is being fetched */
  data: SharePerformanceOut | null
  /** why it could not be fetched */
  failed: string | null
  range: PerformanceRange
  onRange: (range: PerformanceRange) => void
}

const pct = (v: number | null): string => (v === null ? '—' : `${fmtSigned(v, 2)}%`)

/**
 * How the shares kept from day to day have done (spec §30.7): their return over the days
 * chosen beside the index's, and what they are worth, what went in, and what they made.
 * Money put in or taken out is not read as a gain or a loss.
 */
export function SharePerformance({ data, failed, range, onRange }: Props) {
  const index = data?.benchmark ?? ''
  return (
    <div className="flex min-h-0 flex-1 flex-col gap-4 overflow-auto p-4 text-xs">
      <div className="flex flex-wrap items-center gap-2">
        <div role="radiogroup" aria-label="Days shown" className="flex gap-1">
          {RANGES.map((r) => (
            <button
              key={r.id}
              type="button"
              role="radio"
              aria-checked={range === r.id}
              className={`rounded px-2.5 py-1 ${
                range === r.id ? 'bg-bg-row text-fg' : 'text-fg-muted hover:text-fg'
              }`}
              onClick={() => {
                onRange(r.id)
              }}
            >
              {r.label}
            </button>
          ))}
        </div>
        {data?.first_day ? (
          <span className="ml-auto text-fg-muted">
            On record since {fmtDate(data.first_day)}; nothing is worked out for the days before
          </span>
        ) : null}
      </div>
      {failed ? (
        <p role="alert" className="text-warn">
          {failed}
        </p>
      ) : data === null ? (
        <p className="text-fg-muted">…</p>
      ) : data.points.length === 0 ? (
        <p className="text-fg-muted" data-testid="performance-none">
          {data.first_day
            ? 'No evening in these days.'
            : 'Nothing on record yet: the first evening with shares held starts it, and each evening after adds a day.'}
        </p>
      ) : (
        <>
          <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4" data-testid="performance-figures">
            <Figure
              label="Return"
              value={pct(data.pct)}
              tone={data.pct}
              sub={index ? `${index} ${pct(data.benchmark_pct)}` : undefined}
              title="Each day measured on what was at work in it, so money put in or taken out is not a gain or a loss"
            />
            <Figure
              label="Largest fall"
              value={
                data.largest_fall_pct === 0 ? '0.00%' : `−${data.largest_fall_pct.toFixed(2)}%`
              }
              title="From a highest point to the lowest after it"
            />
            <Figure
              label="Worth now"
              value={fmtRupees(data.worth)}
              sub={data.borrowed > 0 ? `${fmtRupees(data.borrowed)} borrowed` : undefined}
            />
            <Figure
              label="Money put in"
              value={fmtRupees(data.put_in)}
              title="Bought less sold over these days, charges included, with the cash of holdings corrected by hand"
            />
            <Figure
              label="Unrealised"
              value={fmtMoney(data.unrealised)}
              tone={data.unrealised}
              title="What is held now against what it cost, before the charges of selling"
            />
            <Figure
              label="Realised"
              value={fmtMoney(data.realised)}
              tone={data.realised}
              title="From the shares sold, after charges, and the holdings corrected by hand"
            />
            <Figure label="Dividends" value={fmtRupees(data.dividends)} title="Before tax" />
          </dl>
          <ReturnChart points={data.points} name="Portfolio" compared={index} />
          <details>
            <summary className="cursor-pointer text-fg-muted hover:text-fg">
              The days as a table
            </summary>
            <table className="mt-2 font-mono whitespace-nowrap [&_td+td]:pl-6 [&_th+th]:pl-6">
              <thead className="font-sans text-fg-muted">
                <tr>
                  <th className="text-left font-normal">Day</th>
                  <th className="text-right font-normal">Worth</th>
                  <th className="text-right font-normal">Portfolio</th>
                  {index ? <th className="text-right font-normal">{index}</th> : null}
                </tr>
              </thead>
              <tbody>
                {[...data.points].reverse().map((p) => (
                  <tr key={p.day} className="h-6 border-t border-border/60">
                    <td>{fmtDate(p.day)}</td>
                    <td className="text-right">{fmtRupees(p.worth)}</td>
                    <td className={`text-right ${pnlColour(p.pct)}`}>{pct(p.pct)}</td>
                    {index ? <td className="text-right">{pct(p.benchmark_pct)}</td> : null}
                  </tr>
                ))}
              </tbody>
            </table>
          </details>
        </>
      )}
    </div>
  )
}

function Figure(props: {
  label: string
  value: string
  sub?: string | undefined
  tone?: number
  title?: string
}) {
  const { label, value, sub, tone, title } = props
  return (
    <div className="rounded border border-border bg-bg p-3" title={title}>
      <dt className="text-[10px] tracking-wide text-fg-muted uppercase">{label}</dt>
      <dd className={`font-mono text-base ${tone === undefined ? '' : pnlColour(tone)}`}>
        {value}
      </dd>
      {sub ? <dd className="font-mono text-fg-muted">{sub}</dd> : null}
    </div>
  )
}
