import { Fragment } from 'react'

import type { Exchange, ShownGroup, TabGroup } from '../../lib/tabs'

interface Props {
  /** a plain group is always open; a shown group may be collapsed to its label */
  groups: (TabGroup | ShownGroup)[]
  selected: string
  onSelect: (id: string) => void
  /** with it, an exchange's label shows or hides its tabs (there must stay one open) */
  onToggle?: (exchange: Exchange) => void
}

/** only a shown group carries `collapsed`; a plain one is always open */
const collapsedOf = (g: TabGroup | ShownGroup): boolean => 'collapsed' in g && g.collapsed

/**
 * The dashboard's tabs grouped by exchange (E32): NSE (indices, BULLION ETFs), MCX (metals).
 * With `onToggle` (enhancement 42), an exchange's label hides its tabs to "NSE ▸ 3" and shows
 * them again; display only, the data and signals carry on.
 */
export function IndexTabs({ groups, selected, onSelect, onToggle }: Props) {
  const openCount = groups.filter((g) => !collapsedOf(g)).length
  return (
    <div
      role="tablist"
      aria-label="Market"
      className="flex flex-wrap items-end gap-1 border-b border-border"
    >
      {groups.map((g, gi) => {
        const collapsed = collapsedOf(g)
        // the only open exchange cannot be hidden: its label stays plain text
        const toggles = onToggle !== undefined && (collapsed || openCount > 1)
        const label = 'mr-1 mb-2 text-[10px] font-semibold tracking-wide text-fg-muted'
        return (
          <Fragment key={g.exchange}>
            {gi > 0 ? (
              <span aria-hidden="true" className="mx-2 mb-2 h-4 w-px self-end bg-border" />
            ) : null}
            {toggles ? (
              <button
                type="button"
                className={`${label} rounded px-1 hover:bg-accent/10 hover:text-fg`}
                aria-expanded={!collapsed}
                aria-label={
                  collapsed
                    ? `Show the ${g.exchange} tabs (${String(g.tabs.length)})`
                    : `Hide the ${g.exchange} tabs`
                }
                title={collapsed ? `Show the ${g.exchange} tabs` : `Hide the ${g.exchange} tabs`}
                onClick={() => {
                  onToggle(g.exchange)
                }}
              >
                {g.exchange} {collapsed ? `▸ ${String(g.tabs.length)}` : '▾'}
              </button>
            ) : (
              <span className={label}>{g.exchange}</span>
            )}
            {collapsed
              ? null
              : g.tabs.map((t) => {
                  const active = t.id === selected
                  return (
                    <button
                      key={t.id}
                      role="tab"
                      type="button"
                      aria-selected={active}
                      aria-label={`${g.exchange} ${t.label}`}
                      onClick={() => {
                        onSelect(t.id)
                      }}
                      className={`-mb-px border-b-2 px-3 py-1.5 text-sm font-medium ${
                        active
                          ? 'border-accent text-fg'
                          : 'border-transparent text-fg-muted hover:text-fg'
                      }`}
                    >
                      {t.label}
                    </button>
                  )
                })}
          </Fragment>
        )
      })}
    </div>
  )
}
