import { useEffect, useMemo, useRef, useState } from 'react'

import type { ConfigError } from '../../api/client'
import type { ParameterField, ParametersOut, ParamValues } from '../../api/types'
import { changedPaths, flatten, limitsText, toValues, type Draft } from '../../lib/config'
import { fieldLabel, groupInfo } from '../../lib/configMeta'

const MAX_TAG = 60
const INPUT_BASE =
  'rounded border bg-bg px-2.5 py-1.5 text-sm text-fg focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-accent'
const BUTTON =
  'rounded border border-border px-3 py-1.5 text-xs font-medium text-fg-muted hover:border-fg-muted hover:text-fg disabled:opacity-50 disabled:hover:border-border disabled:hover:text-fg-muted'

interface Props {
  parameters: ParametersOut
  fields: ParameterField[]
  onSave: (tag: string, params: ParamValues) => Promise<void>
  describeError: (e: unknown) => ConfigError[]
  onDirtyChange: (count: number) => void
  resetSignal: number
}

/** Values the user has not touched follow `next`; edited ones are kept. */
function rebase(prev: Draft, next: Draft, draft: Draft): Draft {
  const out: Draft = { ...next }
  for (const [k, v] of Object.entries(draft)) if (v !== prev[k]) out[k] = v
  return out
}

export function ParametersTab({
  parameters,
  fields,
  onSave,
  describeError,
  onDirtyChange,
  resetSignal,
}: Props) {
  const base = useMemo(() => flatten(parameters.params), [parameters])
  const [draft, setDraft] = useState<Draft>(base)
  const prevBase = useRef(base)
  const prevReset = useRef(resetSignal)

  useEffect(() => {
    if (prevBase.current === base) return
    const prev = prevBase.current
    prevBase.current = base
    setDraft((d) => rebase(prev, base, d))
  }, [base])

  const [tag, setTag] = useState('')
  const [busy, setBusy] = useState(false)
  const [errors, setErrors] = useState<ConfigError[]>([])
  const [activeGroup, setActiveGroup] = useState<string>('all')
  const [query, setQuery] = useState('')
  const [onlyChanged, setOnlyChanged] = useState(false)

  useEffect(() => {
    if (prevReset.current === resetSignal) return
    prevReset.current = resetSignal
    setDraft(base)
    setTag('')
    setErrors([])
    setOnlyChanged(false)
  }, [resetSignal, base])

  const changed = useMemo(() => new Set(changedPaths(base, draft)), [base, draft])
  useEffect(() => {
    onDirtyChange(changed.size)
  }, [changed.size, onDirtyChange])

  const groups = useMemo(() => {
    const out = new Map<string, ParameterField[]>()
    for (const f of fields) out.set(f.group, [...(out.get(f.group) ?? []), f])
    return [...out.entries()]
  }, [fields])

  const known = useMemo(
    () => new Set<string>([...fields.map((f) => f.path), ...groups.map(([g]) => g), 'tag']),
    [fields, groups],
  )
  const errorAt = (where: string) => errors.filter((e) => e.field === where)
  const general = errors.filter((e) => !known.has(e.field))

  const normalizedQuery = query.trim().toLowerCase()
  const visibleGroups = useMemo(() => {
    return groups
      .filter(([g]) => activeGroup === 'all' || g === activeGroup)
      .map(([g, members]) => {
        const info = groupInfo(g)
        const filtered = members.filter((f) => {
          if (onlyChanged && !changed.has(f.path)) return false
          if (!normalizedQuery) return true
          const hay = `${fieldLabel(f)} ${f.path} ${f.help} ${info.title}`.toLowerCase()
          return hay.includes(normalizedQuery)
        })
        return [g, filtered] as const
      })
      .filter(([, members]) => members.length > 0)
  }, [groups, activeGroup, onlyChanged, changed, normalizedQuery])

  const changedGroupTitles = useMemo(() => {
    const titles = new Set<string>()
    for (const f of fields) if (changed.has(f.path)) titles.add(groupInfo(f.group).title)
    return [...titles]
  }, [fields, changed])

  const set = (path: string, value: string) => {
    setDraft((d) => ({ ...d, [path]: value }))
  }

  const submit = async () => {
    setBusy(true)
    setErrors([])
    try {
      await onSave(tag.trim(), toValues(parameters.params, fields, draft))
      setTag('')
      setOnlyChanged(false)
    } catch (e: unknown) {
      const nextErrors = describeError(e)
      setErrors(nextErrors)
      const firstField = nextErrors.find((err) => err.field !== '<request>')?.field
      if (firstField) {
        const el =
          document.getElementById(`cfg-${firstField}`) ??
          (firstField === 'tag' ? document.getElementById('cfg-version-tag') : null)
        el?.focus()
      }
    } finally {
      setBusy(false)
    }
  }

  return (
    <form
      className="flex min-h-0 flex-1 flex-col"
      onSubmit={(e) => {
        e.preventDefault()
        void submit()
      }}
    >
      <div className="flex min-h-0 flex-1 flex-col md:flex-row">
        <aside
          aria-label="Parameter sections"
          className="flex shrink-0 flex-col gap-2 border-b border-border/60 bg-bg/40 p-3 md:w-60 md:overflow-y-auto md:border-r md:border-b-0"
        >
          <div role="search" className="flex items-center gap-1.5">
            <input
              type="search"
              aria-label="Search parameters"
              placeholder="Search settings…"
              className={`${INPUT_BASE} w-full border-border py-1 text-xs`}
              value={query}
              onChange={(e) => {
                setQuery(e.target.value)
              }}
            />
          </div>

          <label className="flex cursor-pointer items-center justify-between rounded border border-border/70 bg-bg-elev px-2.5 py-1.5 text-xs">
            <span className="flex items-center gap-2 text-fg">
              <input
                type="checkbox"
                className="accent-accent"
                checked={onlyChanged}
                onChange={(e) => {
                  setOnlyChanged(e.target.checked)
                }}
              />
              Edited only
            </span>
            <span className="font-mono text-[11px] text-fg-muted">{changed.size}</span>
          </label>

          <nav
            aria-label="Groups"
            className="flex gap-1 overflow-x-auto md:flex-col md:overflow-visible"
          >
            <button
              type="button"
              className={`flex shrink-0 items-center justify-between rounded px-2.5 py-1.5 text-left text-xs ${
                activeGroup === 'all'
                  ? 'bg-accent/15 font-medium text-accent'
                  : 'text-fg-muted hover:bg-bg-row hover:text-fg'
              }`}
              onClick={() => {
                setActiveGroup('all')
              }}
            >
              <span>All groups</span>
              <span className="font-mono text-[11px] opacity-80">{fields.length}</span>
            </button>
            {groups.map(([group, members]) => {
              const info = groupInfo(group)
              const dirtyCount = members.filter((f) => changed.has(f.path)).length
              const hasErr =
                errorAt(group).length > 0 || members.some((f) => errorAt(f.path).length > 0)
              const selected = activeGroup === group
              return (
                <button
                  key={group}
                  type="button"
                  className={`flex shrink-0 items-center justify-between gap-2 rounded px-2.5 py-1.5 text-left text-xs ${
                    selected
                      ? 'bg-accent/15 font-medium text-accent'
                      : 'text-fg-muted hover:bg-bg-row hover:text-fg'
                  }`}
                  onClick={() => {
                    setActiveGroup(group)
                  }}
                >
                  <span className="truncate">{info.title}</span>
                  <span className="flex shrink-0 items-center gap-1.5 font-mono text-[11px]">
                    {hasErr ? (
                      <span className="text-bear" title="Validation error in this group">
                        !
                      </span>
                    ) : null}
                    {dirtyCount > 0 ? (
                      <span className="rounded bg-accent/20 px-1 text-[10px] text-accent">
                        {dirtyCount}
                      </span>
                    ) : (
                      <span className="opacity-70">{members.length}</span>
                    )}
                  </span>
                </button>
              )
            })}
          </nav>
        </aside>

        <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-6 py-5">
          {general.map((e) => (
            <div
              key={`${e.field}:${e.message}`}
              className="mb-4 rounded border border-bear/50 bg-bear/10 px-4 py-2.5 text-[13px] text-bear"
              role="alert"
            >
              {e.message}
            </div>
          ))}

          {visibleGroups.length === 0 ? (
            <div className="rounded border border-border bg-bg p-8 text-center text-[13px] text-fg/80">
              <p>No parameters match your current filter.</p>
              <button
                type="button"
                className={`${BUTTON} mt-3`}
                onClick={() => {
                  setQuery('')
                  setOnlyChanged(false)
                  setActiveGroup('all')
                }}
              >
                Show all parameters
              </button>
            </div>
          ) : (
            visibleGroups.map(([group, members]) => {
              const info = groupInfo(group)
              return (
                <fieldset key={group} className="mb-7 last:mb-2">
                  <legend className="text-base font-semibold text-fg">{info.title}</legend>
                  <p className="mt-1 mb-3 max-w-prose text-[13px] leading-relaxed text-fg/80">
                    {info.description}
                  </p>
                  {info.notice ? (
                    <div className="mb-3 max-w-prose rounded border border-warn/40 bg-warn/10 px-3.5 py-2.5 text-[13px] leading-relaxed text-warn">
                      {info.notice}
                    </div>
                  ) : null}
                  {errorAt(group).map((e) => (
                    <div
                      key={e.message}
                      className="mb-3 rounded border border-bear/50 bg-bear/10 px-3.5 py-2 text-[13px] text-bear"
                      role="alert"
                    >
                      {e.message}
                    </div>
                  ))}
                  <div className="divide-y divide-border/60 rounded-md border border-border bg-bg">
                    {members.map((f) => {
                      const limits = limitsText(f)
                      const bad = errorAt(f.path)
                      const isChanged = changed.has(f.path)
                      const border = bad.length
                        ? 'border-bear'
                        : isChanged
                          ? 'border-accent'
                          : 'border-border'
                      const inputId = `cfg-${f.path}`
                      const helpId = `${inputId}-help`
                      const limitsId = `${inputId}-limits`
                      const errId = `${inputId}-err`
                      const describedBy = [helpId, limits ? limitsId : '', bad.length ? errId : '']
                        .filter(Boolean)
                        .join(' ')
                      const val = draft[f.path] ?? ''
                      const choices = f.choices ?? []
                      const useSegmented =
                        f.kind === 'choice' && choices.length >= 2 && choices.length <= 5

                      return (
                        <div
                          key={f.path}
                          className={`flex flex-col gap-4 px-5 py-4 sm:flex-row sm:items-start sm:justify-between ${
                            isChanged ? 'bg-accent/5' : ''
                          }`}
                        >
                          <div className="min-w-0 flex-1">
                            {useSegmented ? (
                              <div className="flex flex-wrap items-baseline gap-x-2.5 gap-y-1">
                                <span className="text-[15px] font-semibold text-fg">
                                  {fieldLabel(f)}
                                </span>
                                <code className="rounded bg-bg-elev px-1.5 py-0.5 font-mono text-xs text-fg-muted">
                                  {f.path}
                                </code>
                                {isChanged ? (
                                  <span className="rounded bg-accent/15 px-2 py-0.5 text-xs font-medium text-accent">
                                    was {base[f.path]}
                                  </span>
                                ) : null}
                              </div>
                            ) : (
                              <div className="flex flex-wrap items-baseline gap-x-2.5 gap-y-1">
                                <label
                                  htmlFor={inputId}
                                  className="text-[15px] font-semibold text-fg"
                                >
                                  {fieldLabel(f)}{' '}
                                  <code className="ml-1 rounded bg-bg-elev px-1.5 py-0.5 font-mono text-xs font-normal text-fg-muted">
                                    {f.path}
                                  </code>
                                </label>
                                {isChanged ? (
                                  <span className="rounded bg-accent/15 px-2 py-0.5 text-xs font-medium text-accent">
                                    was {base[f.path]}
                                  </span>
                                ) : null}
                              </div>
                            )}

                            <p
                              id={helpId}
                              className="mt-2 max-w-prose text-sm leading-6 text-fg/90"
                            >
                              {f.help}
                            </p>

                            {bad.length > 0 ? (
                              <div
                                id={errId}
                                role="alert"
                                className="mt-1.5 text-[13px] font-medium text-bear"
                              >
                                {bad.map((e) => (
                                  <div key={e.message}>{e.message}</div>
                                ))}
                              </div>
                            ) : null}
                          </div>

                          <div className="flex shrink-0 flex-col items-start gap-1.5 sm:items-end sm:pt-0.5">
                            <div className="flex items-center gap-2">
                              {useSegmented ? (
                                <fieldset
                                  aria-label={f.path}
                                  aria-describedby={describedBy}
                                  className={`inline-flex rounded border p-0.5 ${border} bg-bg-elev`}
                                >
                                  <legend className="sr-only">{f.path}</legend>
                                  {choices.map((c) => {
                                    const selected = val === c
                                    const radioId = `${inputId}-${c}`
                                    return (
                                      <label
                                        key={c}
                                        htmlFor={radioId}
                                        className={`cursor-pointer rounded-sm px-3 py-1.5 font-mono text-[13px] transition-colors has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-accent ${
                                          selected
                                            ? 'bg-accent/20 font-semibold text-accent'
                                            : 'text-fg-muted hover:text-fg'
                                        }`}
                                      >
                                        <input
                                          id={radioId}
                                          type="radio"
                                          name={f.path}
                                          value={c}
                                          checked={selected}
                                          className="sr-only"
                                          onChange={() => {
                                            set(f.path, c)
                                          }}
                                        />
                                        {c}
                                      </label>
                                    )
                                  })}
                                </fieldset>
                              ) : f.kind === 'choice' ? (
                                <select
                                  id={inputId}
                                  aria-invalid={bad.length > 0}
                                  aria-describedby={describedBy}
                                  className={`${INPUT_BASE} ${border} w-44 font-mono text-[13px]`}
                                  value={val}
                                  onChange={(e) => {
                                    set(f.path, e.target.value)
                                  }}
                                >
                                  {choices.map((c) => (
                                    <option key={c} value={c}>
                                      {c}
                                    </option>
                                  ))}
                                </select>
                              ) : (
                                <input
                                  id={inputId}
                                  type={f.kind === 'time' ? 'time' : 'text'}
                                  inputMode={f.kind === 'time' ? undefined : 'decimal'}
                                  aria-invalid={bad.length > 0}
                                  aria-describedby={describedBy}
                                  className={`${INPUT_BASE} ${border} w-36 text-right font-mono text-[13px]`}
                                  value={val}
                                  onChange={(e) => {
                                    set(f.path, e.target.value)
                                  }}
                                />
                              )}
                              {isChanged ? (
                                <button
                                  type="button"
                                  className="rounded border border-border px-2.5 py-1.5 text-xs text-fg-muted hover:border-fg-muted hover:text-fg"
                                  aria-label={`Reset ${fieldLabel(f)}`}
                                  title={`Reset to ${base[f.path] ?? ''}`}
                                  onClick={() => {
                                    set(f.path, base[f.path] ?? '')
                                  }}
                                >
                                  Reset
                                </button>
                              ) : null}
                            </div>
                            {limits ? (
                              <span id={limitsId} className="font-mono text-xs text-fg/75">
                                Allowed: {limits}
                              </span>
                            ) : null}
                          </div>
                        </div>
                      )
                    })}
                  </div>
                </fieldset>
              )
            })
          )}
        </div>
      </div>

      <div className="shrink-0 border-t border-border/60 bg-bg-elev px-5 py-3">
        {errorAt('tag').map((e) => (
          <div key={e.message} className="mb-2 text-xs text-bear" role="alert">
            Tag: {e.message}
          </div>
        ))}
        <div className="flex flex-wrap items-center gap-2">
          <input
            id="cfg-version-tag"
            aria-label="Tag for this version"
            placeholder="Tag for this version, e.g. higher entry bar"
            className={`${INPUT_BASE} min-w-52 flex-1 border-border py-1.5 text-xs`}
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
              setOnlyChanged(false)
            }}
          >
            Discard
          </button>
          <button
            type="submit"
            className="rounded border border-accent bg-accent/15 px-3 py-1.5 text-xs font-medium text-accent hover:bg-accent/25 disabled:opacity-50 disabled:hover:bg-accent/15"
            disabled={busy || changed.size === 0 || tag.trim() === ''}
          >
            {busy ? 'Saving…' : `Save as v${String(parameters.version + 1)}`}
          </button>
        </div>
        <div className="mt-1.5 text-[11px] text-fg-muted">
          {changed.size === 0
            ? 'No edits yet. Changes apply from the next minute close after saving.'
            : `${String(changed.size)} value${changed.size === 1 ? '' : 's'} changed (${changedGroupTitles.join(', ')}). A save applies from the next minute close.`}
        </div>
      </div>
    </form>
  )
}
