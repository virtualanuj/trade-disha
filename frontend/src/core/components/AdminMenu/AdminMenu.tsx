import { useCallback, useEffect, useRef, useState } from 'react'

import type { HealthResponse, ParametersOut } from '../../api/types'
import type { ToolEntry } from '../../lib/modules'
import {
  askForCode,
  lockAdmin,
  refreshLock,
  touchAdmin,
  useAdminLock,
  withAdmin,
} from '../../lib/adminLock'
import { useSession } from '../../lib/session'
import { toolClass } from '../../lib/toolbar'
import { AccessDrawer } from '../AccessDrawer/AccessDrawer'
import { AdminUnlock } from '../AdminUnlock/AdminUnlock'
import { ConfigDrawer } from '../ConfigDrawer/ConfigDrawer'
import { DataDrawer } from '../DataDrawer/DataDrawer'
import { DrawersHidden } from '../Drawer/hidden'
import { AdminIcon, ConfigIcon, DataIcon, LatencyIcon, LockIcon, LogsIcon } from '../Icons/Icons'
import { LogsDrawer } from '../LogsDrawer/LogsDrawer'
import { UsersDrawer } from '../UsersDrawer/UsersDrawer'

/** core's drawers, or a connector's entry by its id */
type Open = string | null

interface Props {
  parameters: ParametersOut | null
  effectiveFrom: number | null
  /** a save or revert went through: the new config and the minute it applies from */
  onSaved: (p: ParametersOut, effectiveFrom: number) => void
  /** the latency overlay is on screen (`?debug=1`) */
  latency: boolean
  onToggleLatency: () => void
  /** the connectors' entries (E77.9): cTrader's drawer (E65) */
  tools?: readonly ToolEntry[]
  /** for the entries' chips: a lapsed or missing token shows one that opens its drawer */
  health?: HealthResponse | null
  /** the app's packages, for the Logs drawer's package filter (E77.9c) */
  packages?: readonly string[]
}

const NO_TOOLS: readonly ToolEntry[] = []

const ITEM =
  'flex w-full items-center gap-2 rounded px-2 py-1 text-left text-fg hover:bg-bg-row disabled:opacity-50 disabled:hover:bg-transparent'

/**
 * The top bar's Admin menu (enhancement 56): Config, Data, Logs (E60) and the connectors'
 * entries (cTrader, E65), each a right-hand drawer, and Latency, which turns the latency overlay on or off (ticked while it is on). A
 * plain button; the version in force and when a save applies are in the Config drawer.
 * Once a key exists it asks for a code first, and Access and Lock work the lock (enhancement
 * 93). When it locks under an open drawer, the drawer is hidden, edits kept, until a code.
 */
export function AdminMenu(props: Props) {
  const { parameters, effectiveFrom, onSaved, latency, onToggleLatency } = props
  const { tools = NO_TOOLS, health = null, packages } = props
  const [menu, setMenu] = useState(false)
  const [open, setOpen] = useState<Open>(null)
  const box = useRef<HTMLDivElement>(null)
  const enabled = useAdminLock((s) => s.enabled)
  const locked = useAdminLock((s) => s.locked)
  /** where people sign in, who they are takes the place of the phones that open Admin (E94) */
  const accounts = useSession((s) => s.accounts)
  const close = useCallback(() => {
    setOpen(null)
  }, [])

  useEffect(() => {
    void refreshLock()
  }, [])

  const inUse = open !== null
  useEffect(() => {
    if (!inUse) return
    if (locked) return askForCode(() => undefined, close)
    // working in a drawer is use; its own polling is not
    document.addEventListener('pointerdown', touchAdmin)
    document.addEventListener('keydown', touchAdmin)
    return () => {
      document.removeEventListener('pointerdown', touchAdmin)
      document.removeEventListener('keydown', touchAdmin)
    }
  }, [inUse, locked, close])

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

  const choose = (which: string) => {
    setMenu(false)
    setOpen(which)
  }

  return (
    <div className="relative flex items-center gap-1.5 text-xs" ref={box}>
      {tools.map((t) => {
        const chip = t.chip?.(health)
        return chip ? (
          <button
            key={t.id}
            type="button"
            className="rounded border border-warn/60 px-1.5 py-0.5 text-warn hover:bg-warn/10"
            title={chip.title}
            onClick={() => {
              withAdmin(() => {
                choose(t.id)
              })
            }}
          >
            {chip.text}
          </button>
        ) : null
      })}
      <button
        type="button"
        className={toolClass(menu || open !== null)}
        aria-haspopup="menu"
        aria-expanded={menu}
        onClick={() => {
          if (menu) setMenu(false)
          else
            withAdmin(() => {
              touchAdmin()
              setMenu(true)
            })
        }}
      >
        <AdminIcon />
        Admin
      </button>
      {menu ? (
        // above an open drawer and its backdrop (z-30, z-40), which it hangs over: with
        // Config open, Data must still be in reach
        <div
          role="menu"
          aria-label="Admin"
          className="absolute top-7 right-0 z-50 w-40 rounded border border-border bg-bg-elev p-1 shadow-lg"
        >
          <button
            type="button"
            role="menuitem"
            className={ITEM}
            disabled={!parameters}
            onClick={() => {
              choose('config')
            }}
          >
            <ConfigIcon />
            Config
          </button>
          <button
            type="button"
            role="menuitem"
            className={ITEM}
            onClick={() => {
              choose('data')
            }}
          >
            <DataIcon />
            Data
          </button>
          <button
            type="button"
            role="menuitem"
            className={ITEM}
            onClick={() => {
              choose('logs')
            }}
          >
            <LogsIcon />
            Logs
          </button>
          {tools.map((t) => (
            <button
              key={t.id}
              type="button"
              role="menuitem"
              className={ITEM}
              onClick={() => {
                choose(t.id)
              }}
            >
              <t.Icon />
              {t.label}
            </button>
          ))}
          <button
            type="button"
            role="menuitem"
            className={ITEM}
            onClick={() => {
              choose(accounts ? 'users' : 'access')
            }}
          >
            <LockIcon />
            {accounts ? 'Users' : 'Access'}
          </button>
          <button
            type="button"
            role="menuitemcheckbox"
            aria-checked={latency}
            className={ITEM}
            onClick={() => {
              setMenu(false)
              onToggleLatency()
            }}
          >
            <LatencyIcon />
            Latency
            {latency ? (
              <span aria-hidden="true" className="ml-auto text-accent">
                ✓
              </span>
            ) : null}
          </button>
          {enabled ? (
            <button
              type="button"
              role="menuitem"
              className={ITEM}
              onClick={() => {
                setMenu(false)
                setOpen(null)
                void lockAdmin()
              }}
            >
              <LockIcon />
              Lock
            </button>
          ) : null}
        </div>
      ) : null}
      <AdminUnlock />
      <DrawersHidden value={locked}>
        {open === 'config' && parameters ? (
          <ConfigDrawer
            parameters={parameters}
            effectiveFrom={effectiveFrom}
            onSaved={onSaved}
            onClose={close}
          />
        ) : null}
        {open === 'data' ? <DataDrawer onClose={close} /> : null}
        {open === 'logs' ? (
          <LogsDrawer onClose={close} {...(packages ? { packages } : {})} />
        ) : null}
        {open === 'access' ? <AccessDrawer onClose={close} /> : null}
        {open === 'users' ? <UsersDrawer onClose={close} /> : null}
        {tools.map((t) => (open === t.id ? <t.Drawer key={t.id} onClose={close} /> : null))}
      </DrawersHidden>
    </div>
  )
}
