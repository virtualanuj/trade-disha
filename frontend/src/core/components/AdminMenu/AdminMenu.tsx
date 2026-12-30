import { lazy, startTransition, Suspense, useCallback, useEffect, useRef, useState } from 'react'

import type { HealthResponse, OpsAlertOut, ParametersOut, UpdateState } from '../../api/types'
import type { ToolEntry } from '../../lib/modules'
import { toolClass } from '../../lib/toolbar'
import {
  AdminIcon,
  AppIcon,
  ConfigIcon,
  LatencyIcon,
  LiveFeedsIcon,
  LogsIcon,
  OpsIcon,
  StorageIcon,
} from '../Icons/Icons'

// Each drawer is loaded when it is first opened, so the page's first load carries none of them
const AppDrawer = lazy(() =>
  import('../AppDrawer/AppDrawer').then((m) => ({ default: m.AppDrawer })),
)
const ConfigDrawer = lazy(() =>
  import('../ConfigDrawer/ConfigDrawer').then((m) => ({ default: m.ConfigDrawer })),
)
const LatencyDrawer = lazy(() =>
  import('../LatencyDrawer/LatencyDrawer').then((m) => ({ default: m.LatencyDrawer })),
)
const LiveFeedsDrawer = lazy(() =>
  import('../LiveFeeds/LiveFeedsDrawer').then((m) => ({ default: m.LiveFeedsDrawer })),
)
const LogsDrawer = lazy(() =>
  import('../LogsDrawer/LogsDrawer').then((m) => ({ default: m.LogsDrawer })),
)
const OpsDrawer = lazy(() =>
  import('../OpsDrawer/OpsDrawer').then((m) => ({ default: m.OpsDrawer })),
)
const StorageDrawer = lazy(() =>
  import('../StorageDrawer/StorageDrawer').then((m) => ({ default: m.StorageDrawer })),
)

/** core's drawers, or a connector's entry by its id */
type Open = string | null

const CORE_NAMES: Readonly<Record<string, string>> = {
  config: 'Config',
  feeds: 'Live Feeds',
  storage: 'Storage',
  logs: 'Logs',
  ops: 'Ops',
  app: 'App',
  latency: 'Latency',
}

interface Props {
  parameters: ParametersOut | null
  effectiveFrom: number | null
  /** a save or revert went through: the new config and the minute it applies from */
  onSaved: (p: ParametersOut, effectiveFrom: number) => void
  /** the connectors' entries: cTrader's drawer */
  tools?: readonly ToolEntry[]
  /** for the entries' chips: a lapsed or missing token shows one that opens its drawer */
  health?: HealthResponse | null
  /** the app's packages, for the Logs drawer's package filter */
  packages?: readonly string[]
  /** the drawer now open, by its name in the menu, or none: for the browser's tab */
  onDrawer?: (name: string | null) => void
}

const NO_TOOLS: readonly ToolEntry[] = []
const NO_ALERTS: readonly OpsAlertOut[] = []

const ITEM =
  'flex w-full items-center gap-2 rounded px-2 py-1 text-left text-fg hover:bg-bg-row disabled:opacity-50 disabled:hover:bg-transparent'

/**
 * The top bar's Admin menu: Config, Live Feeds, Storage, Logs, Latency, Ops, App and the
 * connectors' entries (Upstox, cTrader), each a right-hand drawer. A plain button, with the number of Ops alerts while there are any and "Update"
 * while one waits for the app (spec §2.6); the version in force and when a save applies are in the
 * Config drawer.
 */
export function AdminMenu(props: Props) {
  const { parameters, effectiveFrom, onSaved } = props
  const { tools = NO_TOOLS, health = null, packages, onDrawer } = props
  const alerts = health?.alerts ?? NO_ALERTS
  /** what there is something to do about: information is in the pane alone */
  const backup = health?.backup_failed ?? null
  const toDo = alerts.filter((a) => a.level === 'alert').length + (backup === null ? 0 : 1)
  const update = health?.update ?? 'none'
  const [menu, setMenu] = useState(false)
  const [open, setOpen] = useState<Open>(null)
  const box = useRef<HTMLDivElement>(null)
  const close = useCallback(() => {
    setOpen(null)
  }, [])
  const name =
    open === null ? null : (CORE_NAMES[open] ?? tools.find((t) => t.id === open)?.label ?? null)
  useEffect(() => {
    onDrawer?.(name)
  }, [name, onDrawer])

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
    // as a transition: the page stays as it is until the pane's file is here, then the pane
    // shows at once (shown in place of a fallback, React would hold it back some 300 ms)
    startTransition(() => {
      setOpen(which)
    })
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
              choose(t.id)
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
          setMenu((m) => !m)
        }}
      >
        <AdminIcon />
        Admin
        <AlertCount n={toDo} />
        <UpdateMark state={update} />
      </button>
      {menu ? (
        // above an open drawer and its backdrop (z-30, z-40), which it hangs over: with
        // Config open, Logs must still be in reach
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
              choose('feeds')
            }}
          >
            <LiveFeedsIcon />
            Live Feeds
          </button>
          <button
            type="button"
            role="menuitem"
            className={ITEM}
            onClick={() => {
              choose('storage')
            }}
          >
            <StorageIcon />
            Storage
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
          <button
            type="button"
            role="menuitem"
            className={ITEM}
            onClick={() => {
              choose('latency')
            }}
          >
            <LatencyIcon />
            Latency
          </button>
          <button
            type="button"
            role="menuitem"
            className={ITEM}
            onClick={() => {
              choose('ops')
            }}
          >
            <OpsIcon />
            Ops
            <AlertCount n={toDo} />
          </button>
          <button
            type="button"
            role="menuitem"
            className={ITEM}
            onClick={() => {
              choose('app')
            }}
          >
            <AppIcon />
            App
            <UpdateMark state={update} />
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
        </div>
      ) : null}
      <Suspense fallback={null}>
        {open === 'config' && parameters ? (
          <ConfigDrawer
            parameters={parameters}
            effectiveFrom={effectiveFrom}
            onSaved={onSaved}
            onClose={close}
          />
        ) : null}
        {open === 'feeds' ? <LiveFeedsDrawer onClose={close} /> : null}
        {open === 'storage' ? <StorageDrawer onClose={close} /> : null}
        {open === 'logs' ? (
          <LogsDrawer onClose={close} {...(packages ? { packages } : {})} />
        ) : null}
        {open === 'latency' ? <LatencyDrawer onClose={close} /> : null}
        {open === 'ops' ? (
          <OpsDrawer
            alerts={alerts}
            backup={backup}
            done={health?.move_done ?? null}
            onClose={close}
          />
        ) : null}
        {open === 'app' ? <AppDrawer update={update} onClose={close} /> : null}
        {tools.map((t) => (open === t.id ? <t.Drawer key={t.id} onClose={close} /> : null))}
      </Suspense>
    </div>
  )
}

const MARKS: Readonly<Record<UpdateState, { text: string; tone: string } | null>> = {
  none: null,
  available: { text: 'Update', tone: 'bg-accent' },
  upgrading: { text: 'Updating', tone: 'bg-accent' },
  failed: { text: 'Update failed', tone: 'bg-bear' },
}

/** an update for the app waits, is being installed, or failed; nothing otherwise */
function UpdateMark({ state }: { state: UpdateState }) {
  const mark = MARKS[state]
  if (mark === null) return null
  return (
    <span
      className={`rounded-full px-1.5 text-[10px] leading-4 font-semibold text-bg ${mark.tone}`}
      data-testid="update-mark"
    >
      {mark.text}
    </span>
  )
}

/** how many alerts wait in the Ops pane; nothing at none */
function AlertCount({ n }: { n: number }) {
  if (n === 0) return null
  const words = `${String(n)} alert${n === 1 ? '' : 's'}`
  return (
    <span
      className="rounded-full bg-warn px-1.5 text-[10px] leading-4 font-semibold text-bg"
      title={words}
    >
      <span aria-hidden="true">{n}</span>
      <span className="sr-only">{words}</span>
    </span>
  )
}
