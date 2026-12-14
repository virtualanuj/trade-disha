import { useCallback, useEffect, useRef, useState } from 'react'

import type { CtraderState, ParametersOut } from '../../api/types'
import { toolClass } from '../../lib/toolbar'
import { ConfigDrawer } from '../ConfigDrawer/ConfigDrawer'
import { CtraderDrawer } from '../CtraderDrawer/CtraderDrawer'
import { DataDrawer } from '../DataDrawer/DataDrawer'
import { ConfigIcon, DataIcon, KeyIcon, LatencyIcon, LogsIcon, ToolsIcon } from '../Icons/Icons'
import { LogsDrawer } from '../LogsDrawer/LogsDrawer'

type Open = 'config' | 'data' | 'logs' | 'ctrader' | null

interface Props {
  parameters: ParametersOut | null
  effectiveFrom: number | null
  /** a save or revert went through: the new config and the minute it applies from */
  onSaved: (p: ParametersOut, effectiveFrom: number) => void
  /** the latency overlay is on screen (`?debug=1`) */
  latency: boolean
  onToggleLatency: () => void
  /** cTrader's credentials (E65): a lapsed or missing token shows a chip that opens its drawer */
  ctrader?: CtraderState | undefined
}

const ITEM =
  'flex w-full items-center gap-2 rounded px-2 py-1 text-left text-fg hover:bg-bg-row disabled:opacity-50 disabled:hover:bg-transparent'

/**
 * The top bar's Tools menu (enhancement 56): Config, Data, Logs (E60) and cTrader (E65), each a right-hand
 * drawer, and Latency, which turns the latency overlay on or off (ticked while it is on). A
 * plain button; the version in force and when a save applies are in the Config drawer.
 */
export function ToolsMenu(props: Props) {
  const { parameters, effectiveFrom, onSaved, latency, onToggleLatency, ctrader } = props
  const [menu, setMenu] = useState(false)
  const [open, setOpen] = useState<Open>(null)
  const box = useRef<HTMLDivElement>(null)
  const close = useCallback(() => {
    setOpen(null)
  }, [])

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

  const choose = (which: Open) => {
    setMenu(false)
    setOpen(which)
  }

  const lapsed = ctrader === 'missing' || ctrader === 'expired'
  return (
    <div className="relative flex items-center gap-1.5 text-xs" ref={box}>
      {lapsed ? (
        <button
          type="button"
          className="rounded border border-warn/60 px-1.5 py-0.5 text-warn hover:bg-warn/10"
          title={
            ctrader === 'expired'
              ? 'The cTrader token has expired: spot gold and silver are off. Open to paste a new one.'
              : 'No cTrader token: spot gold and silver are off. Open to paste one.'
          }
          onClick={() => {
            choose('ctrader')
          }}
        >
          cTrader {ctrader === 'expired' ? 'expired' : 'token'}
        </button>
      ) : null}
      <button
        type="button"
        className={toolClass(menu || open !== null)}
        aria-haspopup="menu"
        aria-expanded={menu}
        onClick={() => {
          setMenu((m) => !m)
        }}
      >
        <ToolsIcon />
        Tools
      </button>
      {menu ? (
        // above an open drawer and its backdrop (z-30, z-40), which it hangs over: with
        // Config open, Data must still be in reach
        <div
          role="menu"
          aria-label="Tools"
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
          <button
            type="button"
            role="menuitem"
            className={ITEM}
            onClick={() => {
              choose('ctrader')
            }}
          >
            <KeyIcon />
            cTrader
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
        </div>
      ) : null}
      {open === 'config' && parameters ? (
        <ConfigDrawer
          parameters={parameters}
          effectiveFrom={effectiveFrom}
          onSaved={onSaved}
          onClose={close}
        />
      ) : null}
      {open === 'data' ? <DataDrawer onClose={close} /> : null}
      {open === 'logs' ? <LogsDrawer onClose={close} /> : null}
      {open === 'ctrader' ? <CtraderDrawer onClose={close} /> : null}
    </div>
  )
}
