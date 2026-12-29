import { fmtDate } from '../../../core/lib/format'
import type { ShareTaxOut, TaxGroup } from '../types'

/* The Tax report pane's words and its file (spec §8.19). */

export const GROUP_TEXT: Record<TaxGroup, { label: string; note: string }> = {
  INTRADAY: {
    label: 'Intraday',
    note: 'bought and sold the same day, or sold first: income of a business',
  },
  SHORT_TERM: { label: 'Short-term', note: 'held twelve months or less' },
  LONG_TERM: { label: 'Long-term', note: 'held more than twelve months' },
}

/** "2026-27", the year that begins in April 2026 */
export function yearLabel(year: number): string {
  return `${String(year)}-${String((year + 1) % 100).padStart(2, '0')}`
}

/** a cell as a CSV file takes it: quoted when it holds a comma, a quote or a line end */
function cell(v: string | number): string {
  const text = typeof v === 'number' ? String(v) : v
  return /[",\n\r]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text
}

const line = (cells: (string | number)[]): string => cells.map(cell).join(',')

/**
 * The report as a CSV file: the sales, then each group's totals, the dividends and what else
 * the company events brought, each part under a heading of its own. Dates as on the page,
 * amounts as plain numbers.
 */
export function taxCsv(r: ShareTaxOut): string {
  const out: string[] = [
    line([
      `Shares sold, tax year ${yearLabel(r.year)}`,
      `${fmtDate(r.first)} to ${fmtDate(r.last)}`,
    ]),
    line(['The figures a return is filled in from; no tax is worked out']),
    '',
    line([
      'Group',
      'Share',
      'Quantity',
      'Bought',
      'Sold',
      'Days held',
      'Cost',
      'Proceeds',
      'Charges taken off',
      'Gain',
      'Transaction tax',
      'Interest',
      'Note',
    ]),
  ]
  for (const x of r.rows) {
    const note = [x.bonus ? 'bonus shares' : '', x.short ? 'sold first' : ''].filter(Boolean)
    out.push(
      line([
        GROUP_TEXT[x.group].label,
        x.symbol,
        x.qty,
        fmtDate(x.bought),
        fmtDate(x.sold),
        x.days,
        x.cost,
        x.proceeds,
        x.charges,
        x.gain,
        x.transaction_tax,
        x.interest,
        note.join('; '),
      ]),
    )
  }
  out.push(
    '',
    line([
      'Totals',
      'Sales',
      'Cost',
      'Proceeds',
      'Charges taken off',
      'Gain',
      'Transaction tax',
      'Interest',
    ]),
  )
  for (const t of r.totals) {
    out.push(
      line([
        GROUP_TEXT[t.group].label,
        t.sales,
        t.cost,
        t.proceeds,
        t.charges,
        t.gain,
        t.transaction_tax,
        t.interest,
      ]),
    )
  }
  if (r.dividends.length > 0) {
    out.push(
      '',
      line(['Dividends', 'Share', 'Ex-date', 'Paid', 'Shares', 'Gross', 'Tax held back', 'Net']),
    )
    for (const d of r.dividends) {
      out.push(
        line([d.label, d.symbol, fmtDate(d.ex_day), fmtDate(d.paid), d.qty, d.gross, d.tax, d.net]),
      )
    }
    out.push(
      line([
        'Total',
        '',
        '',
        '',
        '',
        r.dividend_gross,
        r.dividend_tax,
        Math.round((r.dividend_gross - r.dividend_tax) * 100) / 100,
      ]),
    )
  }
  if (r.others.length > 0) {
    out.push('', line(['Other', 'Share', 'Day', 'Amount', 'Note']))
    for (const o of r.others) out.push(line([o.kind, o.symbol, fmtDate(o.day), o.amount, o.note]))
  }
  return `${out.join('\r\n')}\r\n`
}
