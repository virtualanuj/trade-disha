import { type ReactNode, useCallback, useEffect, useState } from 'react'
import { createPortal } from 'react-dom'

/** The id of the element drawers open in: the page's main area, below the top bar, the
 * rates band and any status banner, so those stay in view and usable. */
export const DRAWER_HOST = 'drawer-host'

interface Props {
  /** its name: the dialog's label, and in the test ids (`config-panel`, `live-feeds-backdrop`) */
  name: string
  /** beside the name in the header */
  subtitle?: ReactNode
  /** controls of its own in the header, before Close */
  actions?: ReactNode
  onClose: () => void
  children: ReactNode
  /** `wide`: about three quarters of the window (76vw), for the trade chart;
   * `full`: nearly all of it (96vw), for Data's many columns; the default is two thirds
   * (66vw). Each at least 600px, at most the page. `narrow`: 480px, for a short list. */
  width?: 'narrow' | 'default' | 'wide' | 'full'
  /** what closing now would lose, in words ("2 changed values"); while set, every way of
   * closing asks first */
  unsaved?: string | undefined
}

/** a box being typed in: a text area, or an input that takes text and has some */
function typedIn(el: Element | null): el is HTMLInputElement | HTMLTextAreaElement {
  if (el instanceof HTMLTextAreaElement) return el.value !== ''
  if (!(el instanceof HTMLInputElement)) return false
  return !NOT_TEXT.has(el.type) && el.value !== ''
}

/** input types that hold no typed text */
const NOT_TEXT = new Set(['checkbox', 'radio', 'button', 'submit', 'reset', 'range', 'file'])

/** whole class names, so the stylesheet has them */
const WIDTH = {
  narrow: 'w-[min(100%,480px)]',
  default: 'w-[min(100%,max(600px,66vw))]',
  wide: 'w-[min(100%,max(600px,76vw))]',
  full: 'w-[min(100%,max(600px,96vw))]',
} as const

/**
 * A right-hand drawer over the main area (Config, Storage): a backdrop, a header whose name
 * and close button both close it, and Escape, unless a tooltip, a menu or a dialog of the
 * drawer's own is open (Escape closes that first) or a box with text in it has the focus
 * (Escape leaves the box, and the next one closes). With `unsaved` work, each of those asks before it closes.
 */
export function Drawer(props: Props) {
  const { name, subtitle, actions, onClose, children, width = 'default', unsaved } = props
  const id = name.toLowerCase()
  const slug = id.replaceAll(' ', '-')
  const [asked, setAsked] = useState(false)
  /** the question shows: asked, and there is still something to lose */
  const asking = asked && unsaved !== undefined
  // saved or discarded meanwhile: the question is withdrawn, not kept for the next change
  if (asked && unsaved === undefined) setAsked(false)

  const close = useCallback(() => {
    if (unsaved === undefined) onClose()
    else setAsked(true)
  }, [unsaved, onClose])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return
      // a tooltip or menu open over the drawer takes Escape first, and so does a dialog a
      // drawer has opened over itself (an order's ticket)
      if (
        document.querySelector('[role="tooltip"], [role="menu"], [role="dialog"] [role="dialog"]')
      )
        return
      const box = document.activeElement
      if (typedIn(box)) box.blur()
      else if (asking) setAsked(false)
      else close()
    }
    window.addEventListener('keydown', onKey)
    return () => {
      window.removeEventListener('keydown', onKey)
    }
  }, [asking, close])

  return (
    <InHost>
      <div
        className="absolute inset-0 z-30 bg-black/30"
        aria-hidden="true"
        data-testid={`${slug}-backdrop`}
        onClick={close}
      />
      <aside
        role="dialog"
        aria-label={name}
        className={`absolute inset-y-0 right-0 z-40 flex ${WIDTH[width]} flex-col whitespace-normal border-l border-border bg-bg-elev text-[13px] shadow-xl`}
        data-testid={`${slug}-panel`}
      >
        <div className="flex shrink-0 items-center gap-2 border-b border-border/60 px-4 py-3">
          <button
            type="button"
            title={`Close ${id}`}
            className="flex min-w-0 flex-1 items-baseline gap-2 text-left"
            onClick={close}
          >
            <h2 className="text-sm font-semibold text-fg">{name}</h2>
            {subtitle ? <span className="truncate text-xs text-fg-muted">{subtitle}</span> : null}
          </button>
          {actions}
          <button
            type="button"
            aria-label={`Close ${id}`}
            className="flex shrink-0 items-center gap-1 rounded border border-border bg-bg-row px-2.5 py-1 text-xs font-medium text-fg hover:border-accent hover:text-accent"
            onClick={close}
          >
            <span aria-hidden="true" className="text-base leading-none">
              ✕
            </span>
            Close
          </button>
        </div>
        {asking ? (
          <div
            role="alert"
            className="flex shrink-0 flex-wrap items-center gap-2 border-b border-warn/40 bg-warn/10 px-4 py-2 text-xs"
            data-testid={`${slug}-unsaved`}
          >
            <span className="mr-auto text-fg">Close and lose {unsaved}?</span>
            <button
              type="button"
              className="rounded border border-border bg-bg-row px-2.5 py-1 font-medium text-fg hover:border-accent hover:text-accent"
              onClick={() => {
                setAsked(false)
              }}
            >
              Keep editing
            </button>
            <button
              type="button"
              className="rounded border border-bear/60 px-2.5 py-1 font-medium text-bear hover:bg-bear/10"
              onClick={onClose}
            >
              Close and lose them
            </button>
          </div>
        ) : null}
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
