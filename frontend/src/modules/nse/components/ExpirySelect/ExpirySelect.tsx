import { fmtDate } from '../../../../core/lib/format'
import type { ExpiryChoice } from './expiryChoice'

interface Props {
  /** the current options expiry, ISO */
  current: string
  /** the one after it, ISO; null: none listed, so only the current date is offered */
  next: string | null
  /** the expiries before the current one, ISO, the newest first */
  past: readonly string[]
  value: ExpiryChoice
  /** why the next expiry cannot be shown (a replay); null: it can */
  nextBlocked: string | null
  onChange: (next: ExpiryChoice) => void
}

/** The option chain's expiry: the current, the next and the past dates, DD/MM/YYYY, where the
 * chain's expiry date was shown. All but the current one are for viewing only. */
export function ExpirySelect({ current, next, past, value, nextBlocked, onChange }: Props) {
  return (
    <select
      aria-label="Expiry"
      className="rounded border border-border bg-bg-elev px-1 py-0.5 font-normal text-fg-muted"
      value={value}
      onChange={(e) => {
        onChange(e.target.value as ExpiryChoice) // one of the values below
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
      {past.length > 0 ? (
        <optgroup label="Past, at the close">
          {past.map((day) => (
            <option key={day} value={`past:${day}`} title="How this expiry closed, to view">
              {fmtDate(day)}
            </option>
          ))}
        </optgroup>
      ) : null}
    </select>
  )
}
