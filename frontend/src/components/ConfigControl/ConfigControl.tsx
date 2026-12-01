import { useCallback, useEffect, useId, useRef, useState } from 'react'

import {
  ConfigRejected,
  fetchParameterSchema,
  getConfigVersion,
  listConfigVersions,
  revertConfigVersion,
  saveParameters,
  setFactor,
  type ConfigError,
} from '../../api/client'
import type {
  ConfigVersionDetail,
  ConfigVersionOut,
  ParameterField,
  ParametersOut,
  ParamValues,
} from '../../api/types'
import { FACTOR_SCOPES, factorSwitches, offNames } from '../../lib/factors'
import { fmtDate, fmtIstTime } from '../../lib/format'
import { marketNow, useMarketNow } from '../../lib/marketClock'
import { toolClass } from '../../lib/toolbar'
import { ConfigIcon } from '../Icons/Icons'
import { FactorsTab } from './FactorsTab'
import { ParametersTab } from './ParametersTab'
import { VersionsTab } from './VersionsTab'

export interface ConfigApi {
  schema: () => Promise<ParameterField[]>
  save: (tag: string, params: ParamValues) => Promise<ParametersOut>
  versions: () => Promise<ConfigVersionOut[]>
  versionDetail?: (version: number) => Promise<ConfigVersionDetail>
  revert: (version: number, tag?: string) => Promise<ParametersOut>
  /** one factor switch flipped: a new version with a fixed tag (E16) */
  setFactor: (scope: string, name: string, enabled: boolean) => Promise<ParametersOut>
}

const API: ConfigApi = {
  schema: fetchParameterSchema,
  save: saveParameters,
  versions: listConfigVersions,
  versionDetail: getConfigVersion,
  revert: revertConfigVersion,
  setFactor,
}

interface Props {
  parameters: ParametersOut | null
  effectiveFrom: number | null
  /** a save or revert went through: the new config and the minute it applies from */
  onSaved: (p: ParametersOut, effectiveFrom: number) => void
  api?: ConfigApi
}

type TabId = 'parameters' | 'factors' | 'versions'
const TABS: readonly TabId[] = ['parameters', 'factors', 'versions']

/** The next minute close of the market clock, when a save applies (in replay, the day's). */
function nextMinute(): number {
  return (Math.floor(marketNow() / 60_000) + 1) * 60_000
}

function describeError(e: unknown): ConfigError[] {
  if (e instanceof ConfigRejected) return e.errors
  return [{ field: '<request>', message: e instanceof Error ? e.message : String(e) }]
}

export function ConfigControl({ parameters, effectiveFrom, onSaved, api = API }: Props) {
  const [open, setOpen] = useState(false)
  const [tab, setTab] = useState<TabId>('parameters')
  const [fields, setFields] = useState<ParameterField[] | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [dirtyCount, setDirtyCount] = useState(0)
  const [confirmClose, setConfirmClose] = useState(false)
  const [resetSignal, setResetSignal] = useState(0)
  const now = useMarketNow(5_000)
  const titleId = useId()
  const closeMsgId = useId()
  const keepEditingRef = useRef<HTMLButtonElement>(null)
  const tabRefs = useRef<Partial<Record<TabId, HTMLButtonElement | null>>>({})
  const triggerRef = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    if (!open || fields) return
    let live = true
    api.schema().then(
      (f) => {
        if (live) setFields(f)
      },
      (e: unknown) => {
        if (live) setLoadError(e instanceof Error ? e.message : String(e))
      },
    )
    return () => {
      live = false
    }
  }, [open, fields, api])

  const closeImmediately = useCallback(() => {
    setConfirmClose(false)
    setDirtyCount(0)
    setOpen(false)
    triggerRef.current?.focus()
  }, [])

  const requestClose = useCallback(() => {
    if (dirtyCount > 0) {
      setConfirmClose(true)
      queueMicrotask(() => {
        keepEditingRef.current?.focus()
      })
      return
    }
    closeImmediately()
  }, [dirtyCount, closeImmediately])

  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !document.querySelector('[role="tooltip"]')) requestClose()
    }
    window.addEventListener('keydown', onKey)
    return () => {
      window.removeEventListener('keydown', onKey)
    }
  }, [open, requestClose])

  // The store's minute is the one shown: this save's until the server's parameters frame
  // (which also carries changes made in another tab) replaces it.
  const saved = useCallback(
    (p: ParametersOut) => {
      onSaved(p, nextMinute())
    },
    [onSaved],
  )

  const handleSaveParams = useCallback(
    async (tag: string, params: ParamValues) => {
      const p = await api.save(tag, params)
      setConfirmClose(false)
      saved(p)
    },
    [api, saved],
  )

  const pending = effectiveFrom
  const factorsOff = FACTOR_SCOPES.reduce(
    (n, s) => n + offNames(factorSwitches(parameters?.params, s.scope)).length,
    0,
  )
  const versionDetail = api.versionDetail ?? getConfigVersion

  const switchTab = (next: TabId) => {
    setTab(next)
  }

  const onTabKeyDown = (e: React.KeyboardEvent, idx: number) => {
    if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return
    e.preventDefault()
    const nextIdx =
      e.key === 'ArrowRight' ? (idx + 1) % TABS.length : (idx - 1 + TABS.length) % TABS.length
    const nextTab = TABS[nextIdx]
    if (!nextTab) return
    setTab(nextTab)
    tabRefs.current[nextTab]?.focus()
  }

  return (
    <div className="relative flex items-center gap-2 text-xs">
      <button
        ref={triggerRef}
        type="button"
        className={`${toolClass(open)} ${open ? 'relative z-50 bg-bg-elev' : ''}`}
        aria-expanded={open}
        title={parameters ? `Config version ${String(parameters.version)}: ${parameters.tag}` : ''}
        onClick={() => {
          if (open) requestClose()
          else setOpen(true)
        }}
      >
        <ConfigIcon />
        Config {/* the tag is in the title and the drawer: a long one would push the bar wide */}
        <span className="font-mono text-fg">
          {parameters ? `v${String(parameters.version)}` : '—'}
        </span>
      </button>
      {pending && pending > now ? (
        <span className="text-fg-muted" role="status">
          applies from {fmtIstTime(pending)}
        </span>
      ) : null}
      {open && parameters ? (
        <>
          <div
            className="fixed inset-0 z-30 bg-black/45 backdrop-blur-[1px]"
            aria-hidden="true"
            data-testid="config-backdrop"
            onClick={requestClose}
          />
          <aside
            role="dialog"
            aria-modal="true"
            aria-labelledby={titleId}
            className="fixed inset-y-0 right-0 z-40 flex w-full flex-col whitespace-normal border-l border-border bg-bg-elev text-[13px] shadow-2xl md:w-3/4 md:min-w-[780px] md:max-w-[1280px]"
            data-testid="config-panel"
          >
            <div className="flex shrink-0 items-center gap-3 border-b border-border/60 px-5 py-3.5">
              <button
                type="button"
                title="Close config"
                className="flex min-w-0 flex-1 flex-wrap items-baseline gap-x-3 gap-y-0.5 text-left"
                onClick={requestClose}
              >
                <h2 id={titleId} className="text-base font-semibold text-fg">
                  Config
                </h2>
                <span className="truncate text-xs text-fg-muted">
                  in force: <span className="font-mono text-fg">v{parameters.version}</span>{' '}
                  {parameters.tag}, saved {fmtDate(parameters.created_ts)}{' '}
                  {fmtIstTime(parameters.created_ts)}
                </span>
              </button>
              <button
                type="button"
                aria-label="Close config"
                className="flex shrink-0 items-center gap-1.5 rounded border border-border bg-bg-row px-3 py-1.5 text-xs font-medium text-fg hover:border-accent hover:text-accent"
                onClick={requestClose}
              >
                <span aria-hidden="true" className="text-base leading-none">
                  ✕
                </span>
                Close
              </button>
            </div>

            {confirmClose ? (
              <div
                className="flex shrink-0 flex-wrap items-center justify-between gap-3 border-b border-warn/40 bg-warn/10 px-5 py-2.5 text-xs"
                data-testid="unsaved-close-bar"
                role="alert"
              >
                <span id={closeMsgId} className="text-fg">
                  You have {dirtyCount} unsaved parameter edit{dirtyCount === 1 ? '' : 's'}. Discard
                  changes and close?
                </span>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    className="rounded border border-bear/60 bg-bear/10 px-3 py-1 font-medium text-bear hover:bg-bear/20"
                    onClick={() => {
                      setResetSignal((s) => s + 1)
                      closeImmediately()
                    }}
                  >
                    Discard &amp; close
                  </button>
                  <button
                    ref={keepEditingRef}
                    type="button"
                    aria-describedby={closeMsgId}
                    className="rounded border border-border bg-bg-elev px-3 py-1 font-medium text-fg hover:border-accent hover:text-accent"
                    onClick={() => {
                      setConfirmClose(false)
                    }}
                  >
                    Keep editing
                  </button>
                </div>
              </div>
            ) : null}

            <div
              className="flex shrink-0 gap-2 border-b border-border/60 px-5"
              role="tablist"
              aria-label="Config sections"
            >
              {TABS.map((t, idx) => {
                const selected = tab === t
                const label =
                  t === 'versions'
                    ? 'Versions'
                    : t === 'parameters'
                      ? `Parameters${dirtyCount > 0 ? ` · ${String(dirtyCount)} edited` : ''}`
                      : `Factors${factorsOff > 0 ? ` · ${String(factorsOff)} off` : ''}`
                return (
                  <button
                    key={t}
                    ref={(el) => {
                      tabRefs.current[t] = el
                    }}
                    id={`cfg-tab-${t}`}
                    type="button"
                    role="tab"
                    tabIndex={selected ? 0 : -1}
                    aria-selected={selected}
                    className={`border-b-2 px-3 py-2.5 text-xs font-medium transition-colors ${
                      selected
                        ? 'border-accent text-accent'
                        : 'border-transparent text-fg-muted hover:text-fg'
                    }`}
                    onKeyDown={(e) => {
                      onTabKeyDown(e, idx)
                    }}
                    onClick={() => {
                      switchTab(t)
                    }}
                  >
                    {label}
                  </button>
                )
              })}
            </div>

            <div
              role="tabpanel"
              aria-labelledby="cfg-tab-parameters"
              hidden={tab !== 'parameters'}
              className={tab === 'parameters' ? 'flex min-h-0 flex-1 flex-col' : 'hidden'}
            >
              {fields ? (
                <ParametersTab
                  parameters={parameters}
                  fields={fields}
                  onSave={handleSaveParams}
                  describeError={describeError}
                  onDirtyChange={setDirtyCount}
                  resetSignal={resetSignal}
                />
              ) : (
                <div className="p-5 text-fg-muted" role={loadError ? 'alert' : undefined}>
                  {loadError ? `Could not load the parameters: ${loadError}` : 'Loading…'}
                </div>
              )}
            </div>

            {tab === 'factors' ? (
              <div
                role="tabpanel"
                aria-labelledby="cfg-tab-factors"
                className="flex min-h-0 flex-1 flex-col"
              >
                <FactorsTab
                  parameters={parameters}
                  setFactor={api.setFactor}
                  onSaved={saved}
                  describeError={describeError}
                />
              </div>
            ) : null}

            {tab === 'versions' ? (
              <div
                role="tabpanel"
                aria-labelledby="cfg-tab-versions"
                className="flex min-h-0 flex-1 flex-col"
              >
                <VersionsTab
                  key={parameters.version}
                  parameters={parameters}
                  fields={fields ?? []}
                  versions={api.versions}
                  versionDetail={versionDetail}
                  revert={api.revert}
                  onSaved={saved}
                  describeError={describeError}
                />
              </div>
            ) : null}
          </aside>
        </>
      ) : null}
    </div>
  )
}
