import { useEffect, useId, useState } from 'react'

import { useShareSearch } from '../../useShareSearch'

/** how many suggestions are shown: the closest come first */
const MOST = 8

/**
 * A field that finds a share as it is typed (spec §27.8): the symbols and companies on NSE that
 * match, the closest first, to pick with the pointer or with the arrows and Enter. Only a share
 * the search found can be picked, so a name typed wrong puts nothing on a list.
 */
export function SharePicker({
  label,
  has,
  busy,
  onPick,
}: {
  /** what the field is for, read out */
  label: string
  /** the symbols that cannot be picked: on the list already */
  has: readonly string[]
  busy: boolean
  onPick: (symbol: string) => void
}) {
  const id = useId()
  const [typed, setTyped] = useState('')
  const [at, setAt] = useState(0)
  const found = useShareSearch(typed)
  const shown = found.shares.slice(0, MOST)
  const open = found.q !== ''
  const marked = Math.min(at, Math.max(shown.length - 1, 0))

  // the marked share stays in sight when the arrows go past the end of what shows
  useEffect(() => {
    if (open)
      document.getElementById(`${id}-${String(marked)}`)?.scrollIntoView({ block: 'nearest' })
  }, [open, id, marked])

  const pick = (symbol: string) => {
    if (busy || has.includes(symbol)) return
    onPick(symbol)
    setTyped('')
    setAt(0)
  }

  return (
    <div>
      <input
        role="combobox"
        aria-label={label}
        aria-expanded={open}
        aria-controls={`${id}-found`}
        aria-autocomplete="list"
        aria-activedescendant={open && shown[marked] ? `${id}-${String(marked)}` : undefined}
        autoComplete="off"
        placeholder="Type a symbol or a company"
        className="w-full rounded border border-border bg-bg px-2 py-1 text-xs text-fg focus:border-accent focus:outline-none"
        value={typed}
        onChange={(e) => {
          setTyped(e.target.value)
          setAt(0)
        }}
        onKeyDown={(e) => {
          if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
            e.preventDefault()
            if (shown.length > 0) {
              const by = e.key === 'ArrowDown' ? 1 : -1
              // from the state as it is, so two presses before a repaint move two steps
              const n = shown.length
              setAt((was) => (Math.min(was, n - 1) + by + n) % n)
            }
          } else if (e.key === 'Enter') {
            e.preventDefault()
            const one = shown[marked]
            if (one) pick(one.symbol)
          } else if (e.key === 'Escape' && typed !== '') {
            e.stopPropagation()
            setTyped('')
          }
        }}
      />
      {open ? (
        <ul
          id={`${id}-found`}
          role="listbox"
          aria-label="Shares found"
          // in the pane's own flow: a list hung over it is cut off at the edge of a small panel
          className="mt-1 max-h-64 overflow-auto rounded border border-border bg-bg-elev py-1"
        >
          {found.failed ? (
            <li className="px-2 py-1 text-warn">The search did not answer. Try again.</li>
          ) : shown.length === 0 ? (
            <li className="px-2 py-1 text-fg-muted">No share on NSE matches “{found.q}”.</li>
          ) : (
            shown.map((s, n) => {
              const on = has.includes(s.symbol)
              return (
                <li
                  key={s.symbol}
                  id={`${id}-${String(n)}`}
                  role="option"
                  aria-selected={n === marked}
                  aria-disabled={on || busy}
                  className={`flex cursor-pointer items-center gap-2 px-2 py-1 ${
                    n === marked ? 'bg-bg-row' : ''
                  } ${on ? 'cursor-default opacity-60' : ''}`}
                  // on the press, which also keeps the focus in the field: the next share can
                  // be typed at once (the keys are the field's own)
                  onMouseDown={(e) => {
                    e.preventDefault()
                    pick(s.symbol)
                  }}
                  onMouseEnter={() => {
                    setAt(n)
                  }}
                >
                  <span className="shrink-0 font-medium">{s.symbol}</span>
                  <span className="min-w-0 flex-1 truncate text-fg-muted" title={s.name}>
                    {s.name}
                  </span>
                  {on ? <span className="shrink-0 text-fg-muted">on it</span> : null}
                </li>
              )
            })
          )}
        </ul>
      ) : null}
    </div>
  )
}
