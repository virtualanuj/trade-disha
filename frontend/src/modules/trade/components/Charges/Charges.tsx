import { useState } from 'react'

import { fmtPrice, fmtRupees } from '../../../../core/lib/format'
import type { ChargeOut } from '../../types'

interface Props {
  label: string
  /** the label's hover help */
  title?: string
  charges: ChargeOut[]
  total: number | null
  className?: string
}

/** A round trip's charges (spec §29.2): the total, and each line once opened. Goes in a `dl`. */
export function Charges({ label, title, charges, total, className = '' }: Props) {
  const [open, setOpen] = useState(false)
  return (
    <div data-testid="charges" className={className}>
      <div className="flex items-baseline justify-between gap-3">
        <dt>
          {charges.length > 0 ? (
            <button
              type="button"
              className="text-fg-muted hover:text-fg"
              title={title}
              aria-expanded={open}
              onClick={() => {
                setOpen(!open)
              }}
            >
              {label} <span aria-hidden>{open ? '▾' : '▸'}</span>
            </button>
          ) : (
            <span className="text-fg-muted" title={title}>
              {label}
            </span>
          )}
        </dt>
        <dd className="text-right font-mono">{fmtRupees(total)}</dd>
      </div>
      {open ? (
        <div className="ml-3 text-fg-muted" data-testid="charge-lines">
          {charges.map((c) => (
            <div key={c.name} className="flex items-baseline justify-between gap-3">
              <dt>{c.name}</dt>
              <dd className="font-mono">₹{fmtPrice(c.amount)}</dd>
            </div>
          ))}
        </div>
      ) : null}
    </div>
  )
}
