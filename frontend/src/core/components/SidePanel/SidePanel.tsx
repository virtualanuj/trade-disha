import type { ReactNode } from 'react'

/** The right-hand column's expanded panels, at the column's width. */
export function SidePanel({
  width,
  className = '',
  children,
}: {
  /** pixels */
  width: number
  className?: string
  children: ReactNode
}) {
  return (
    <aside
      className={`flex shrink-0 flex-col p-4 pl-2 ${className}`}
      style={{ width }}
      data-testid="right-column"
    >
      {children}
    </aside>
  )
}

export interface StripItem {
  /** what the panel holds, for its button: "option chain", "headlines" */
  name: string
  onShow: () => void
}

/**
 * The narrow strip on the right edge holding the right-hand column's minimised panels (E72):
 * a button each, its name written down the strip. The panels are not rendered, but the
 * data behind them keeps updating. Nothing when no panel is minimised.
 */
export function SideStrip({ items }: { items: StripItem[] }) {
  if (items.length === 0) return null
  return (
    <nav
      className="flex w-7 shrink-0 flex-col items-center border-l border-border bg-bg-elev"
      aria-label="Minimised panels"
    >
      {items.map((it) => (
        <button
          key={it.name}
          type="button"
          className="flex w-full flex-col items-center gap-2 border-b border-border py-3 text-xs text-fg-muted hover:bg-bg-row hover:text-fg"
          aria-expanded={false}
          aria-label={`Show ${it.name}`}
          title={`Show ${it.name}`}
          onClick={it.onShow}
        >
          <span aria-hidden="true">‹</span>
          <span aria-hidden="true" className="[writing-mode:vertical-rl]">
            {it.name}
          </span>
        </button>
      ))}
    </nav>
  )
}
