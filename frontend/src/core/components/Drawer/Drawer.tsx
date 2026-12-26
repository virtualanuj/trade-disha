import { type ReactNode, useEffect } from 'react'
import { createPortal } from 'react-dom'

/** The id of the element drawers open in: the page's main area, below the top bar, the
 * rates band and any status banner, so those stay in view and usable. */
export const DRAWER_HOST = 'drawer-host'

interface Props {
  /** its name: the dialog's label, and in the test ids (`config-panel`, `data-backdrop`) */
  name: string
  /** beside the name in the header */
  subtitle?: ReactNode
  /** controls of its own in the header, before Close */
  actions?: ReactNode
  onClose: () => void
  children: ReactNode
  /** `wide`: about three quarters of the window (76vw), for the trade chart;
   * `full`: nearly all of it (96vw), for Data's many columns; the default is two thirds
   * (66vw). Each at least 600px, at most the page. */
  width?: 'default' | 'wide' | 'full'
}

/** whole class names, so the stylesheet has them */
const WIDTH = {
  default: 'w-[min(100%,max(600px,66vw))]',
  wide: 'w-[min(100%,max(600px,76vw))]',
  full: 'w-[min(100%,max(600px,96vw))]',
} as const

/**
 * A right-hand drawer over the main area (Config, Data): a backdrop, a header whose name
 * and close button both close it, and Escape, unless a tooltip or menu is open (Escape
 * closes that first).
 */
export function Drawer(props: Props) {
  const { name, subtitle, actions, onClose, children, width = 'default' } = props
  const id = name.toLowerCase()

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      // a tooltip or menu open over the drawer takes Escape first
      if (e.key === 'Escape' && !document.querySelector('[role="tooltip"], [role="menu"]'))
        onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => {
      window.removeEventListener('keydown', onKey)
    }
  }, [onClose])

  return (
    <InHost>
      <div
        className="absolute inset-0 z-30 bg-black/30"
        aria-hidden="true"
        data-testid={`${id}-backdrop`}
        onClick={onClose}
      />
      <aside
        role="dialog"
        aria-label={name}
        className={`absolute inset-y-0 right-0 z-40 flex ${WIDTH[width]} flex-col whitespace-normal border-l border-border bg-bg-elev text-[13px] shadow-xl`}
        data-testid={`${id}-panel`}
      >
        <div className="flex shrink-0 items-center gap-2 border-b border-border/60 px-4 py-3">
          <button
            type="button"
            title={`Close ${id}`}
            className="flex min-w-0 flex-1 items-baseline gap-2 text-left"
            onClick={onClose}
          >
            <h2 className="text-sm font-semibold text-fg">{name}</h2>
            {subtitle ? <span className="truncate text-xs text-fg-muted">{subtitle}</span> : null}
          </button>
          {actions}
          <button
            type="button"
            aria-label={`Close ${id}`}
            className="flex shrink-0 items-center gap-1 rounded border border-border bg-bg-row px-2.5 py-1 text-xs font-medium text-fg hover:border-accent hover:text-accent"
            onClick={onClose}
          >
            <span aria-hidden="true" className="text-base leading-none">
              ✕
            </span>
            Close
          </button>
        </div>
        {children}
      </aside>
    </InHost>
  )
}

/** Renders its children in the drawer host (`DRAWER_HOST`, which is `relative`); with no
 * host on the page, in a box over the whole window. */
function InHost({ children }: { children: ReactNode }) {
  const host = document.getElementById(DRAWER_HOST)
  if (host) return createPortal(children, host)
  return <div className="fixed inset-0 z-30">{children}</div>
}

/** A drawer's tab strip (Config's Parameters · Factors · Versions; Data's two feeds). */
export function DrawerTabs<T extends string>({
  tabs,
  active,
  onSelect,
}: {
  tabs: readonly { id: T; label: string }[]
  active: T
  onSelect: (id: T) => void
}) {
  return (
    <div className="flex shrink-0 gap-1 border-b border-border/60 px-4 py-2" role="tablist">
      {tabs.map((t) => (
        <button
          key={t.id}
          type="button"
          role="tab"
          aria-selected={active === t.id}
          className={`rounded px-3 py-1 ${
            active === t.id ? 'bg-bg-row text-fg' : 'text-fg-muted hover:text-fg'
          }`}
          onClick={() => {
            onSelect(t.id)
          }}
        >
          {t.label}
        </button>
      ))}
    </div>
  )
}
