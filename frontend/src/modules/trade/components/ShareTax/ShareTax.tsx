import { fmtCount, fmtDate, fmtMoney, fmtPrice, pnlColour } from '../../../../core/lib/format'
import { GROUP_TEXT, yearLabel } from '../../lib/tax'
import type { ShareTaxOut, TaxGroup, TaxRowOut, TaxTotalOut } from '../../types'

interface Props {
  /** null while it is being fetched */
  data: ShareTaxOut | null
  /** why it could not be fetched */
  failed: string | null
  /** the year shown, by its April; null: this one */
  year: number | null
  onYear: (year: number) => void
  /** saves the report as a file; absent: no button */
  onDownload?: (report: ShareTaxOut) => void
}

/** an amount to the paisa, as a return is filled in */
const money = (v: number): string => fmtPrice(v)

/**
 * The tax report (spec §8.19): a tax year's sales of shares as a return asks for them, each
 * lot sold as intraday, short-term or long-term with the charges that are taken off, then the
 * dividends paid in the year. The figures only: no tax is worked out.
 */
export function ShareTax({ data, failed, year, onYear, onDownload }: Props) {
  const years = data?.years ?? []
  const shown = year ?? data?.year ?? null
  return (
    <div className="flex min-h-0 flex-1 flex-col gap-4 overflow-auto p-4 text-xs">
      <div className="flex flex-wrap items-center gap-3">
        <label className="flex items-center gap-2">
          <span className="text-fg-muted">Tax year</span>
          <select
            className="rounded border border-border bg-bg px-2 py-1"
            value={shown ?? ''}
            disabled={years.length === 0}
            onChange={(e) => {
              onYear(Number(e.target.value))
            }}
          >
            {(shown !== null && !years.includes(shown) ? [shown, ...years] : years).map((y) => (
              <option key={y} value={y}>
                {yearLabel(y)}
              </option>
            ))}
          </select>
        </label>
        {data ? (
          <span className="text-fg-muted">
            {fmtDate(data.first)} to {fmtDate(data.last)}
          </span>
        ) : null}
        {data && onDownload ? (
          <button
            type="button"
            className="ml-auto rounded border border-border px-2.5 py-1 text-fg-muted hover:border-accent hover:text-accent"
            onClick={() => {
              onDownload(data)
            }}
          >
            Download CSV
          </button>
        ) : null}
      </div>
      <p className="text-fg-muted">
        The figures a return is filled in from, as the book stands now. No tax is worked out, and a
        company event that comes late can still change a year gone by.
      </p>
      {failed ? (
        <p role="alert" className="text-warn">
          {failed}
        </p>
      ) : data === null ? (
        <p className="text-fg-muted">…</p>
      ) : (
        <>
          {data.totals.map((t) => (
            <GroupBox key={t.group} total={t} rows={data.rows.filter((r) => r.group === t.group)} />
          ))}
          <section aria-label="Dividends" className="rounded border border-border bg-bg-elev p-3">
            <h3 className="mb-1 font-semibold">
              Dividends
              <span className="ml-2 font-normal text-fg-muted">
                by the day they are paid; the tax is what was held back
              </span>
            </h3>
            {data.dividends.length === 0 ? (
              <p className="text-fg-muted">None paid in this year.</p>
            ) : (
              <table className="w-full font-mono whitespace-nowrap [&_td+td]:pl-3 [&_th+th]:pl-3">
                <thead className="font-sans text-fg-muted">
                  <tr className="h-6">
                    <th className="text-left font-normal">Share</th>
                    <th className="text-left font-normal">Ex-date</th>
                    <th className="text-left font-normal">Paid</th>
                    <th className="text-right font-normal">Shares</th>
                    <th className="text-right font-normal">Gross</th>
                    <th className="text-right font-normal">Tax held back</th>
                    <th className="text-right font-normal">Net</th>
                  </tr>
                </thead>
                <tbody>
                  {data.dividends.map((d) => (
                    <tr
                      key={`${d.symbol}-${d.ex_day}-${d.label}`}
                      className="h-6 border-t border-border/60"
                    >
                      <td>
                        {d.symbol} <span className="font-sans text-fg-muted">{d.label}</span>
                      </td>
                      <td>{fmtDate(d.ex_day)}</td>
                      <td>{fmtDate(d.paid)}</td>
                      <td className="text-right">{fmtCount(d.qty)}</td>
                      <td className="text-right">{money(d.gross)}</td>
                      <td className="text-right">{money(d.tax)}</td>
                      <td className="text-right">{money(d.net)}</td>
                    </tr>
                  ))}
                </tbody>
                <tfoot>
                  <tr
                    className="h-7 border-t border-border font-semibold"
                    data-testid="tax-dividends"
                  >
                    <td className="font-sans" colSpan={4}>
                      Total
                    </td>
                    <td className="text-right">{money(data.dividend_gross)}</td>
                    <td className="text-right">{money(data.dividend_tax)}</td>
                    <td className="text-right">{money(data.dividend_gross - data.dividend_tax)}</td>
                  </tr>
                </tfoot>
              </table>
            )}
          </section>
          {data.others.length > 0 ? (
            <section aria-label="Other" className="rounded border border-border bg-bg-elev p-3">
              <h3 className="mb-1 font-semibold">
                Other
                <span className="ml-2 font-normal text-fg-muted">
                  cash for a part of a share, and holdings put right by hand: no sale is behind them
                </span>
              </h3>
              <ul className="flex flex-col gap-1">
                {data.others.map((o) => (
                  <li key={`${o.symbol}-${o.day}-${o.kind}`} className="flex gap-3">
                    <span className="font-mono">{fmtDate(o.day)}</span>
                    <span className="font-mono">{o.symbol}</span>
                    <span className={`font-mono ${pnlColour(o.amount)}`}>{fmtMoney(o.amount)}</span>
                    <span className="text-fg-muted">{o.note}</span>
                  </li>
                ))}
              </ul>
            </section>
          ) : null}
        </>
      )}
    </div>
  )
}

const TEST_ID: Record<TaxGroup, string> = {
  INTRADAY: 'tax-intraday',
  SHORT_TERM: 'tax-short-term',
  LONG_TERM: 'tax-long-term',
}

/** One group: its total, and its sales behind a click when there are many. */
function GroupBox({ total, rows }: { total: TaxTotalOut; rows: TaxRowOut[] }) {
  const text = GROUP_TEXT[total.group]
  return (
    <section
      aria-label={text.label}
      className="rounded border border-border bg-bg-elev p-3"
      data-testid={TEST_ID[total.group]}
    >
      <h3 className="mb-1 font-semibold">
        {text.label}
        <span className="ml-2 font-normal text-fg-muted">{text.note}</span>
      </h3>
      {rows.length === 0 ? (
        <p className="text-fg-muted">Nothing sold.</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[60rem] table-fixed font-mono whitespace-nowrap [&_td+td]:pl-3 [&_th+th]:pl-3">
            <thead className="font-sans text-fg-muted">
              <tr className="h-6">
                <th className="w-[18%] text-left font-normal">Share</th>
                <th className="text-right font-normal">Quantity</th>
                <th className="text-left font-normal">Bought</th>
                <th className="text-left font-normal">Sold</th>
                <th className="text-right font-normal">Cost</th>
                <th className="text-right font-normal">Proceeds</th>
                <th
                  className="text-right font-normal"
                  title="Brokerage, the exchange’s and SEBI’s fees, stamp duty, GST and the depository’s charge"
                >
                  Charges
                </th>
                <th
                  className="text-right font-normal"
                  title="The proceeds less the cost and the charges"
                >
                  Gain
                </th>
                <th className="text-right font-normal" title="Not taken off the gain">
                  Transaction tax
                </th>
                <th
                  className="text-right font-normal"
                  title="On borrowed money; not taken off the gain"
                >
                  Interest
                </th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r, i) => (
                <tr
                  key={`${r.symbol}-${r.bought}-${r.sold}-${String(i)}`}
                  className="h-6 border-t border-border/60"
                >
                  <td>
                    {r.symbol}
                    {r.bonus ? (
                      <Tag text="bonus" title="Shares a bonus gave: they cost nothing" />
                    ) : null}
                    {r.short ? <Tag text="sold first" title="A short sale" /> : null}
                  </td>
                  <td className="text-right">{fmtCount(r.qty)}</td>
                  <td>{fmtDate(r.bought)}</td>
                  <td>{fmtDate(r.sold)}</td>
                  <td className="text-right">{money(r.cost)}</td>
                  <td className="text-right">{money(r.proceeds)}</td>
                  <td className="text-right">{money(r.charges)}</td>
                  <td className={`text-right ${pnlColour(r.gain)}`}>{money(r.gain)}</td>
                  <td className="text-right text-fg-muted">{money(r.transaction_tax)}</td>
                  <td className="text-right text-fg-muted">{money(r.interest)}</td>
                </tr>
              ))}
            </tbody>
            <tfoot>
              <tr className="h-7 border-t border-border font-semibold">
                <td className="font-sans" colSpan={4}>
                  {String(total.sales)} sale{total.sales === 1 ? '' : 's'}
                </td>
                <td className="text-right">{money(total.cost)}</td>
                <td className="text-right">{money(total.proceeds)}</td>
                <td className="text-right">{money(total.charges)}</td>
                <td className={`text-right ${pnlColour(total.gain)}`}>{money(total.gain)}</td>
                <td className="text-right">{money(total.transaction_tax)}</td>
                <td className="text-right">{money(total.interest)}</td>
              </tr>
            </tfoot>
          </table>
        </div>
      )}
    </section>
  )
}

function Tag({ text, title }: { text: string; title: string }) {
  return (
    <span
      className="ml-2 rounded border border-border px-1 font-sans text-[10px] text-fg-muted"
      title={title}
    >
      {text}
    </span>
  )
}
