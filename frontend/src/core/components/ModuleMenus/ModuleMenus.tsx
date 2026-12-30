import { startTransition, Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react'

import type { MenuEntry } from '../../lib/modules'
import { toolClass } from '../../lib/toolbar'

interface Props {
  /** every module's entries, in the app's order (`menuEntries`) */
  entries: readonly MenuEntry[]
  /** the drawer now open, by its label and its menu's name, or none: for the browser's tab */
  onDrawer?: (name: string | null, menu: string | null) => void
}

const ITEM = 'flex w-full items-center gap-2 rounded px-2 py-1 text-left text-fg hover:bg-bg-row'

/**
 * The modules' menus on the top bar (spec §10.5): one button for each name the entries give,
 * its entries under it, each a right-hand drawer. Nothing with no entries.
 */
export function ModuleMenus({ entries, onDrawer }: Props) {
  const menus = useMemo(() => {
    const by = new Map<string, MenuEntry[]>()
    for (const e of entries) by.set(e.menu, [...(by.get(e.menu) ?? []), e])
    return [...by]
  }, [entries])
  const [open, setOpen] = useState<MenuEntry | null>(null)
  /** an entry whose module stopped running closes with it */
  const shown = open !== null && entries.includes(open) ? open : null
  const close = useCallback(() => {
    setOpen(null)
  }, [])
  const label = shown?.label ?? null
  const under = shown?.menu ?? null
  useEffect(() => {
    onDrawer?.(label, under)
  }, [label, under, onDrawer])
  const choose = useCallback((entry: MenuEntry) => {
    // as a transition: the page stays as it is until the pane's file is here
    startTransition(() => {
      setOpen(entry)
    })
  }, [])
  return (
    <>
      {menus.map(([name, items]) => (
        <Menu
          key={name}
          name={name}
          items={items}
          active={shown?.menu === name}
          onChoose={choose}
        />
      ))}
      <Suspense fallback={null}>{shown ? <shown.Drawer onClose={close} /> : null}</Suspense>
    </>
  )
}

function Menu(props: {
  name: string
  items: readonly MenuEntry[]
  /** one of its drawers is open */
  active: boolean
  onChoose: (entry: MenuEntry) => void
}) {
  const { name, items, active, onChoose } = props
  const [menu, setMenu] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!menu) return
    const onDown = (e: MouseEvent) => {
      if (!box.current?.contains(e.target as Node)) setMenu(false)
    }
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setMenu(false)
    }
    document.addEventListener('mousedown', onDown)
    window.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', onDown)
      window.removeEventListener('keydown', onKey)
    }
  }, [menu])
  const Icon = items[0]?.Icon
  return (
    <div className="relative flex items-center text-xs" ref={box}>
      <button
        type="button"
        className={toolClass(menu || active)}
        aria-haspopup="menu"
        aria-expanded={menu}
        onClick={() => {
          setMenu((m) => !m)
        }}
      >
        {Icon ? <Icon /> : null}
        {name}
      </button>
      {menu ? (
        // above an open drawer and its backdrop, as the Admin menu is
        <div
          role="menu"
          aria-label={name}
          className="absolute top-7 right-0 z-50 w-40 rounded border border-border bg-bg-elev p-1 shadow-lg"
        >
          {items.map((e) => (
            <button
              key={e.id}
              type="button"
              role="menuitem"
              className={ITEM}
              onClick={() => {
                setMenu(false)
                onChoose(e)
              }}
            >
              <e.Icon />
              {e.label}
            </button>
          ))}
        </div>
      ) : null}
    </div>
  )
}
