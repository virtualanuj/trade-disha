import { fmtDate } from '../../../../core/lib/format'

export type ExpiryChoice = 'current' | 'next'

interface Props {
  /** the current options expiry, ISO */
  current: string
  /** the one after it, ISO; null: none listed, so only the current date is offered */
  next: string | null
  value: ExpiryChoice
  /** why the next expiry cannot be shown (a replay); null: it can */
  nextBlocked: string | null
  onChange: (next: ExpiryChoice) => void
}

/** The option chain's expiry (E68): the current and the next date, DD/MM/YYYY, where the
 * chain's expiry date was shown. The next one is for viewing only. */
export function ExpirySelect({ current, next, value, nextBlocked, onChange }: Props) {
  return (
    <select
      aria-label="Expiry"
      className="rounded border border-border bg-bg-elev px-1 py-0.5 font-normal text-fg-muted"
      value={value}
      onChange={(e) => {
        onChange(e.target.value === 'next' ? 'next' : 'current')
      }}
    >
      <option value="current" title="The expiry the signals and trades use">
        {fmtDate(current)}
      </option>
      {next ? (
        <option
          value="next"
          disabled={nextBlocked !== null}
          title={nextBlocked ?? 'The next expiry, to view; no trades from it'}
        >
          {fmtDate(next)}
        </option>
      ) : null}
    </select>
  )
}
