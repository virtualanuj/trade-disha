import { useEffect, useMemo, useRef, useState } from 'react'

import {
  ConfigRejected,
  fetchParameterSchema,
  listConfigVersions,
  revertConfigVersion,
  saveParameters,
  setFactor,
  type ConfigError,
} from '../../api/client'
import type {
  ConfigVersionOut,
  ParameterField,
  ParametersOut,
  ParamSectionRef,
  ParamValues,
} from '../../api/types'
import { changedPaths, flatten, rangeHint, same, toValues, type Draft } from '../../lib/config'
import { FACTOR_HELP, FACTOR_LABEL, factorSwitches, offNames } from '../../lib/factors'
import { useFactorScopes } from '../../lib/modules'
import { fmtDate, fmtIstTime } from '../../lib/format'
import { marketNow, useMarketNow } from '../../lib/marketClock'
import { Drawer, DrawerTabs } from '../Drawer/Drawer'
import { FactorSwitch } from '../FactorSwitch/FactorSwitch'

export interface ConfigApi {
  schema: () => Promise<ParameterField[]>
  save: (tag: string, params: ParamValues) => Promise<ParametersOut>
  versions: () => Promise<ConfigVersionOut[]>
  revert: (version: number, tag?: string, shared?: boolean) => Promise<ParametersOut>
  /** one factor switch flipped: a new version with a fixed tag */
  setFactor: (scope: string, name: string, enabled: boolean) => Promise<ParametersOut>
}

const API: ConfigApi = {
  schema: fetchParameterSchema,
  save: saveParameters,
  versions: listConfigVersions,
  revert: revertConfigVersion,
  setFactor,
}

interface Props {
  parameters: ParametersOut
  effectiveFrom: number | null
  /** a save or revert went through: the new config and the minute it applies from */
  onSaved: (p: ParametersOut, effectiveFrom: number) => void
  onClose: () => void
  api?: ConfigApi
}

const MAX_TAG = 60
const BOX = 'rounded border bg-bg px-1.5 py-0.5 text-fg focus:border-accent focus:outline-none'
const INPUT = `${BOX} w-28 shrink-0 text-right font-mono`
const TEXT = `${BOX} min-w-0 flex-1 border-border`
const BUTTON =
  'rounded border border-border px-2 py-0.5 text-fg-muted hover:text-fg disabled:opacity-50 disabled:hover:text-fg-muted'

type Tab = 'parameters' | 'factors' | 'versions'

/** The next minute close of the market clock, when a save reaches the bias and the signals (in replay, the day's). */
function nextMinute(): number {
  return (Math.floor(marketNow() / 60_000) + 1) * 60_000
}

/** a failed call as field errors: the server's own when it rejects one, else a `<request>` one */
function describe(e: unknown): ConfigError[] {
  if (e instanceof ConfigRejected) return e.errors
  return [{ field: '<request>', message: e instanceof Error ? e.message : String(e) }]
}

/** The parameters, factor switches and versions, in a drawer opened from the Admin menu. */
export function ConfigDrawer({ parameters, effectiveFrom, onSaved, onClose, api = API }: Props) {
  /** the loaded markets' indices and metals with factor switches */
  const scopes = useFactorScopes()
  const [tab, setTab] = useState<Tab>('parameters')
  const [fields, setFields] = useState<ParameterField[] | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  /** how many values the editor holds changed and not saved */
  const [unsaved, setUnsaved] = useState(0)
  const now = useMarketNow(5_000)

  useEffect(() => {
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
  }, [api])

  // The store's minute is the one shown: this save's until the server's parameters frame
  // (which also carries changes made in another tab) replaces it.
  const saved = (p: ParametersOut) => {
    onSaved(p, nextMinute())
  }
  const factorsOff = scopes.reduce(
    (n, s) => n + offNames(factorSwitches(parameters.params, s)).length,
    0,
  )
  const tabs: { id: Tab; label: string }[] = [
    { id: 'parameters', label: 'Parameters' },
    { id: 'factors', label: `Factors${factorsOff > 0 ? ` · ${String(factorsOff)} off` : ''}` },
    { id: 'versions', label: 'Versions' },
  ]

  return (
    <Drawer
      name="Config"
      onClose={onClose}
      unsaved={
        unsaved > 0 ? `${String(unsaved)} changed value${unsaved === 1 ? '' : 's'}` : undefined
      }
      subtitle={
        <>
          in force: <span className="font-mono text-fg">v{parameters.version}</span>{' '}
          {parameters.tag}, saved {fmtDate(parameters.created_ts)}{' '}
          {fmtIstTime(parameters.created_ts)}
          {effectiveFrom && effectiveFrom > now ? (
            <span className="ml-2 text-accent" role="status">
              the bias and signals from {fmtIstTime(effectiveFrom)}
            </span>
          ) : null}
        </>
      }
    >
      <DrawerTabs tabs={tabs} active={tab} onSelect={setTab} />
      {fields ? (
        // the editor stays while another tab shows, so a look at the factors or the versions
        // loses no unsaved value
        <div hidden={tab !== 'parameters'} className={tab === 'parameters' ? 'contents' : 'hidden'}>
          <Editor
            parameters={parameters}
            fields={fields}
            save={api.save}
            onSaved={saved}
            onUnsaved={setUnsaved}
          />
        </div>
      ) : tab === 'parameters' ? (
        <div className="p-4 text-fg-muted" role={loadError ? 'alert' : undefined}>
          {loadError ? `Could not load the parameters: ${loadError}` : 'Loading…'}
        </div>
      ) : null}
      {tab === 'parameters' ? null : tab === 'factors' ? (
        <div className="min-h-0 flex-1 overflow-auto px-4 py-3">
          <FactorsTab parameters={parameters} setFactor={api.setFactor} onSaved={saved} />
        </div>
      ) : (
        <History key={parameters.version} api={api} parameters={parameters} onSaved={saved} />
      )}
    </Drawer>
  )
}

interface EditorProps {
  parameters: ParametersOut
  fields: ParameterField[]
  save: ConfigApi['save']
  onSaved: (p: ParametersOut) => void
  /** told how many values are changed and not saved, as that changes */
  onUnsaved: (count: number) => void
}

/** Values the user has not touched follow `next`; edited ones are kept. */
function rebase(prev: Draft, next: Draft, draft: Draft): Draft {
  const out: Draft = { ...next }
  for (const [k, v] of Object.entries(draft)) if (v !== prev[k]) out[k] = v
  return out
}

/**
 * The typed parameter form, grouped as the schema groups it. Each field shows its help, what
 * raising and lowering it does, and its default; a save needs a tag and makes the next version.
 */
function Editor({ parameters, fields, save, onSaved, onUnsaved }: EditorProps) {
  const base = useMemo(() => flatten(parameters.params), [parameters])
  const [draft, setDraft] = useState<Draft>(base)
  const prevBase = useRef(base)
  useEffect(() => {
    // a factor flip or a save made a new version: keep unsaved edits, take the rest
    if (prevBase.current === base) return
    const prev = prevBase.current
    prevBase.current = base
    setDraft((d) => rebase(prev, base, d))
  }, [base])
  const [tag, setTag] = useState('')
  const [busy, setBusy] = useState(false)
  const [errors, setErrors] = useState<ConfigError[]>([])

  const changed = useMemo(() => new Set(changedPaths(base, draft)), [base, draft])
  useEffect(() => {
    onUnsaved(changed.size)
  }, [changed.size, onUnsaved])
  const groups = useMemo(() => {
    const out = new Map<string, ParameterField[]>()
    for (const f of fields) out.set(f.group, [...(out.get(f.group) ?? []), f])
    return [...out.entries()]
  }, [fields])
  const labels = useMemo(() => new Map(fields.map((f) => [f.group, f.label])), [fields])

  // an error on a field, a group or the tag shows beside it; any other at the top
  const known = new Set<string>([...fields.map((f) => f.path), ...groups.map(([g]) => g), 'tag'])
  const errorAt = (where: string) => errors.filter((e) => e.field === where)
  const general = errors.filter((e) => !known.has(e.field))

  const submit = async () => {
    setBusy(true)
    setErrors([])
    try {
      const p = await save(tag.trim(), toValues(parameters.params, fields, draft))
      setTag('')
      onSaved(p)
    } catch (e: unknown) {
      setErrors(describe(e))
    } finally {
      setBusy(false)
    }
  }

  const set = (path: string, value: string) => {
    setDraft((d) => ({ ...d, [path]: value }))
  }

  return (
    <form
      className="flex min-h-0 flex-col"
      onSubmit={(e) => {
        e.preventDefault()
        void submit()
      }}
    >
      <div className="min-h-0 flex-1 overflow-auto px-4 py-3">
        {general.map((e) => (
          <div key={`${e.field}:${e.message}`} className="mb-2 text-bear" role="alert">
            {e.message}
          </div>
        ))}
        {groups.map(([group, members]) => (
          <fieldset key={group} className="mb-4">
            <legend className="mb-1 text-xs font-semibold uppercase tracking-wide text-fg">
              {labels.get(group) ?? group}
            </legend>
            {errorAt(group).map((e) => (
              <div key={e.message} className="text-bear" role="alert">
                {e.message}
              </div>
            ))}
            {members.map((f) => {
              const hint = rangeHint(f)
              const hintId = `cfg-hint-${f.path}`
              const bad = errorAt(f.path)
              const border = bad.length
                ? 'border-bear'
                : changed.has(f.path)
                  ? 'border-accent'
                  : 'border-border'
              const common = {
                id: `cfg-${f.path}`,
                'aria-label': f.path,
                'aria-invalid': bad.length > 0,
                'aria-describedby': hint ? hintId : undefined,
                className: `${INPUT} ${border}`,
                value: draft[f.path] ?? '',
              }
              const [up, down] = f.kind === 'time' ? ['Later', 'Earlier'] : ['Higher', 'Lower']
              const dflt = f.default == null ? null : String(f.default)
              return (
                <div
                  key={f.path}
                  className="flex items-start gap-6 border-t border-border/40 py-2.5"
                  data-testid={`cfg-row-${f.path}`}
                >
                  <div className="min-w-0 flex-1">
                    <label htmlFor={`cfg-${f.path}`} className="font-mono">
                      {f.key}
                    </label>
                    {changed.has(f.path) ? (
                      <span className="ml-2 text-xs text-accent">was {base[f.path]}</span>
                    ) : null}
                    <p className="mt-0.5 text-xs leading-relaxed text-fg-muted">{f.help}</p>
                    {f.higher || f.lower ? (
                      <dl className="mt-1 grid grid-cols-[auto_1fr] gap-x-2 text-xs leading-relaxed">
                        {f.higher ? (
                          <>
                            <dt className="text-fg">{up}: </dt>
                            <dd className="text-fg-muted">{f.higher}</dd>
                          </>
                        ) : null}
                        {f.lower ? (
                          <>
                            <dt className="text-fg">{down}: </dt>
                            <dd className="text-fg-muted">{f.lower}</dd>
                          </>
                        ) : null}
                      </dl>
                    ) : null}
                    {dflt !== null || f.doc ? (
                      <p className="mt-1 text-[11px] text-fg-muted/80">
                        {dflt !== null ? (
                          <>
                            default <span className="font-mono text-fg-muted">{dflt}</span>
                            {same(dflt, base[f.path]) ? null : (
                              <span className="text-warn"> · in force differs</span>
                            )}
                          </>
                        ) : null}
                        {dflt !== null && f.doc ? ' · ' : null}
                        {f.doc ? <span title="in the docs folder">{f.doc}</span> : null}
                      </p>
                    ) : null}
                    {bad.map((e) => (
                      <span key={e.message} className="block text-bear" role="alert">
                        {e.message}
                      </span>
                    ))}
                  </div>
                  <div className="flex w-40 shrink-0 flex-col items-end gap-0.5">
                    {f.kind === 'choice' ? (
                      <select
                        {...common}
                        className={`${BOX} ${border} w-36 font-mono`}
                        onChange={(e) => {
                          set(f.path, e.target.value)
                        }}
                      >
                        {(f.choices ?? []).map((c) => (
                          <option key={c} value={c}>
                            {c}
                          </option>
                        ))}
                      </select>
                    ) : (
                      <input
                        {...common}
                        type={f.kind === 'time' ? 'time' : 'text'}
                        inputMode={f.kind === 'time' ? undefined : 'decimal'}
                        onChange={(e) => {
                          set(f.path, e.target.value)
                        }}
                      />
                    )}
                    {hint ? (
                      <span id={hintId} className="text-right text-[11px] text-fg-muted">
                        {hint}
                      </span>
                    ) : null}
                  </div>
                </div>
              )
            })}
          </fieldset>
        ))}
      </div>
      <div className="shrink-0 border-t border-border/60 px-4 py-3">
        {errorAt('tag').map((e) => (
          <div key={e.message} className="mb-1 text-bear" role="alert">
            Tag: {e.message}
          </div>
        ))}
        <div className="flex items-center gap-2">
          <input
            aria-label="Tag for this version"
            placeholder="Tag for this version, e.g. higher entry bar"
            className={TEXT}
            maxLength={MAX_TAG}
            value={tag}
            onChange={(e) => {
              setTag(e.target.value)
            }}
          />
          <button
            type="button"
            className={BUTTON}
            disabled={busy || changed.size === 0}
            onClick={() => {
              setDraft(base)
              setErrors([])
            }}
          >
            Discard
          </button>
          <button
            type="submit"
            className={`${BUTTON} border-accent text-accent hover:text-accent`}
            disabled={busy || changed.size === 0 || tag.trim() === ''}
          >
            {busy ? 'Saving…' : `Save as v${String(parameters.version + 1)}`}
          </button>
        </div>
        <div className="mt-1 text-[11px] text-fg-muted">
          {changed.size === 0
            ? 'Nothing changed yet.'
            : `${String(changed.size)} value${changed.size === 1 ? '' : 's'} changed. The bias and the signals take a save from the next minute close; the rest, such as the trades and the bank, at once.`}
        </div>
      </div>
    </form>
  )
}

/** Factor switches per index and metal. Each flip is saved at once as its own version,
 * tagged `Factor NIFTY.pcr: off`, and applies from the next minute close. */
function FactorsTab({
  parameters,
  setFactor: flip,
  onSaved,
}: {
  parameters: ParametersOut
  setFactor: ConfigApi['setFactor']
  onSaved: (p: ParametersOut) => void
}) {
  const scopes = useFactorScopes()
  const [busy, setBusy] = useState<string | null>(null)
  const [errors, setErrors] = useState<ConfigError[]>([])

  const change = async (scope: string, name: string, enabled: boolean) => {
    setBusy(`${scope}.${name}`)
    setErrors([])
    try {
      const p = await flip(scope, name, enabled)
      if (p.version !== parameters.version) onSaved(p)
    } catch (e: unknown) {
      setErrors(describe(e))
    } finally {
      setBusy(null)
    }
  }

  return (
    <section className="mb-4" data-testid="factors-tab">
      <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-fg">Factors</h3>
      <p className="mb-2 text-xs leading-relaxed text-fg-muted">
        A factor switched off is shown in the Evidence panel but carries no weight in that
        index&apos;s or metal&apos;s bias. Each switch is saved at once as a new version and applies
        from the next minute close.
      </p>
      {errors.map((e) => (
        <div key={e.message} className="mb-2 text-bear" role="alert">
          {e.message}
        </div>
      ))}
      {scopes.map((s) => {
        const { scope, label } = s
        const switches = factorSwitches(parameters.params, s)
        if (!switches) return null
        const off = offNames(switches).length
        return (
          <fieldset key={scope} className="mb-3">
            <legend className="text-[10px] uppercase tracking-wide text-fg-muted">
              {label}
              {off > 0 ? <span className="ml-2 normal-case text-warn">{off} off</span> : null}
            </legend>
            {Object.entries(switches).map(([name, value]) => {
              const on = value !== 'off'
              const factor = FACTOR_LABEL[name] ?? name
              const help = FACTOR_HELP[name]
              return (
                <div
                  key={name}
                  className={`flex items-start gap-3 border-t border-border/40 py-2 ${on ? '' : 'opacity-60'}`}
                >
                  <FactorSwitch
                    on={on}
                    label={`${label}: ${factor}`}
                    busy={busy !== null}
                    title={on ? `Leave ${factor} out of ${label}` : `Count ${factor} in ${label}`}
                    onChange={(enabled) => {
                      void change(scope, name, enabled)
                    }}
                  />
                  <div className="min-w-0 flex-1">
                    <div className="text-fg">{factor}</div>
                    {help ? <p className="text-xs leading-relaxed text-fg-muted">{help}</p> : null}
                  </div>
                  {busy === `${scope}.${name}` ? (
                    <span className="shrink-0 text-xs text-fg-muted">saving…</span>
                  ) : null}
                </div>
              )
            })}
          </fieldset>
        )
      })}
    </section>
  )
}

const SOURCE: Record<ConfigVersionOut['source'], string> = {
  seed: 'from the seed files',
  edit: 'edited',
  revert: 'revert',
}

/** "NIFTY · Bullion" */
function labels(sections: ParamSectionRef[]): string {
  return sections.map((s) => s.label).join(' · ')
}

interface HistoryProps {
  api: ConfigApi
  /** the version in force, with the sections this app loads */
  parameters: ParametersOut
  onSaved: (p: ParametersOut) => void
}

/**
 * The versions that changed a section this app loads, and the one in force ("Show all" lists
 * every version). Each but the one in force has a Revert that asks for a tag first: it
 * restores this app's markets, and the shared settings only when that box is ticked. Keyed
 * by the version in force, so a save or revert reloads it.
 */
function History({ api, parameters, onSaved }: HistoryProps) {
  const { sections, params } = parameters
  const [rows, setRows] = useState<ConfigVersionOut[] | null>(null)
  const [errors, setErrors] = useState<ConfigError[]>([])
  const [target, setTarget] = useState<{ version: number; tag: string; shared: boolean } | null>(
    null,
  )
  const [busy, setBusy] = useState(false)
  const [showAll, setShowAll] = useState(false)
  const loaded = new Set(sections.map((s) => s.name))
  const markets = sections.filter((s) => !s.shared)
  // "news, hints, bank": the groups of the sections that are no market's
  const shared = sections
    .filter((s) => s.shared)
    .flatMap((s) => Object.keys(params[s.name] ?? {}))
    .join(', ')
  const mine = (v: ConfigVersionOut) => v.active || v.changed.some((c) => loaded.has(c.name))
  const shown = (rows ?? []).filter((v) => showAll || mine(v))
  const hidden = (rows?.length ?? 0) - shown.length

  useEffect(() => {
    let live = true
    api.versions().then(
      (v) => {
        if (live) setRows(v)
      },
      (e: unknown) => {
        if (live) setErrors(describe(e))
      },
    )
    return () => {
      live = false
    }
  }, [api])

  const revert = async () => {
    if (!target) return
    setBusy(true)
    setErrors([])
    try {
      // no reset of `busy` on success: the new version remounts this list
      onSaved(await api.revert(target.version, target.tag.trim() || undefined, target.shared))
    } catch (e: unknown) {
      setErrors(describe(e))
      setBusy(false)
    }
  }

  return (
    <div className="min-h-0 flex-1 overflow-auto px-4 py-3" data-testid="config-history">
      {errors.map((e) => (
        <div key={`${e.field}:${e.message}`} className="mb-2 text-bear" role="alert">
          {e.message}
        </div>
      ))}
      {rows === null && errors.length === 0 ? <div className="text-fg-muted">Loading…</div> : null}
      {rows !== null ? (
        <div className="mb-2 flex items-baseline gap-2 text-xs text-fg-muted">
          <span className="min-w-0 flex-1">
            {showAll
              ? 'Every version.'
              : `The versions that changed ${labels(sections)}${
                  hidden > 0
                    ? `; ${String(hidden)} ${hidden === 1 ? 'other' : 'others'} hidden`
                    : ''
                }.`}
          </span>
          <label className="flex shrink-0 items-center gap-1">
            <input
              type="checkbox"
              checked={showAll}
              onChange={(e) => {
                setShowAll(e.target.checked)
              }}
            />
            Show all
          </label>
        </div>
      ) : null}
      {shown.map((v) => (
        <div
          key={v.version}
          className="border-t border-border/40 py-1.5"
          data-testid={`config-version-${String(v.version)}`}
        >
          <div className="flex items-baseline gap-2">
            <span className="w-8 shrink-0 font-mono text-fg">v{v.version}</span>
            <span className="min-w-0 flex-1 truncate" title={v.tag}>
              {v.tag}
            </span>
            {v.active ? (
              <span className="shrink-0 rounded border border-bull px-1.5 text-xs text-bull">
                in force
              </span>
            ) : (
              <button
                type="button"
                className={BUTTON}
                disabled={busy}
                aria-label={`Revert to version ${String(v.version)}`}
                onClick={() => {
                  setTarget({
                    version: v.version,
                    tag: `Revert to v${String(v.version)}`,
                    shared: false,
                  })
                }}
              >
                Revert
              </button>
            )}
          </div>
          <div className="pl-10 text-[11px] text-fg-muted">
            {fmtDate(v.created_ts)} {fmtIstTime(v.created_ts)} · {SOURCE[v.source]}
            {v.reverted_from != null ? ` to v${String(v.reverted_from)}` : ''}
            {' · '}
            {v.changed.length > 0 ? `changed ${labels(v.changed)}` : 'no value changed'}
          </div>
          {target?.version === v.version ? (
            <div className="mt-1 flex items-center gap-2 pl-10">
              <input
                aria-label="Tag for the reverted version"
                className={TEXT}
                maxLength={MAX_TAG}
                value={target.tag}
                onChange={(e) => {
                  setTarget({ ...target, tag: e.target.value })
                }}
              />
              <button
                type="button"
                className={BUTTON}
                disabled={busy}
                onClick={() => {
                  setTarget(null)
                }}
              >
                Cancel
              </button>
              <button
                type="button"
                className={`${BUTTON} border-accent text-accent hover:text-accent`}
                disabled={busy}
                onClick={() => {
                  void revert()
                }}
              >
                {busy ? 'Reverting…' : 'Confirm revert'}
              </button>
            </div>
          ) : null}
          {target?.version === v.version ? (
            <div className="mt-1 pl-10 text-[11px] text-fg-muted">
              <div>
                Restores {labels(markets)} as in v{v.version}; other apps&apos; markets keep their
                values.
              </div>
              <label className="mt-0.5 flex items-center gap-1">
                <input
                  type="checkbox"
                  checked={target.shared}
                  disabled={busy}
                  onChange={(e) => {
                    setTarget({ ...target, shared: e.target.checked })
                  }}
                />
                also restore shared settings ({shared})
              </label>
            </div>
          ) : null}
        </div>
      ))}
    </div>
  )
}
