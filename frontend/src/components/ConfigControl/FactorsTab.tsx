import { useState } from 'react'

import type { ConfigError } from '../../api/client'
import type { ParametersOut } from '../../api/types'
import {
  FACTOR_HELP,
  FACTOR_LABEL,
  FACTOR_SCOPES,
  factorSwitches,
  offNames,
} from '../../lib/factors'
import { FactorSwitch } from '../FactorSwitch/FactorSwitch'

interface Props {
  parameters: ParametersOut
  setFactor: (scope: string, name: string, enabled: boolean) => Promise<ParametersOut>
  onSaved: (p: ParametersOut) => void
  describeError: (e: unknown) => ConfigError[]
}

/**
 * Factor switches per index and metal (E16). Each flip saves immediately as its own
 * version and applies from the next minute close.
 */
export function FactorsTab({ parameters, setFactor: flip, onSaved, describeError }: Props) {
  const [busy, setBusy] = useState<string | null>(null)
  const [errors, setErrors] = useState<ConfigError[]>([])
  const [scopeFilter, setScopeFilter] = useState<string>('all')

  const change = async (scope: string, name: string, enabled: boolean) => {
    setBusy(`${scope}.${name}`)
    setErrors([])
    try {
      const p = await flip(scope, name, enabled)
      if (p.version !== parameters.version) onSaved(p)
    } catch (e: unknown) {
      setErrors(describeError(e))
    } finally {
      setBusy(null)
    }
  }

  const availableScopes = FACTOR_SCOPES.filter((s) => factorSwitches(parameters.params, s.scope))
  const visibleScopes =
    scopeFilter === 'all' ? availableScopes : availableScopes.filter((s) => s.scope === scopeFilter)

  return (
    <section
      className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-6 py-5"
      data-testid="factors-tab"
    >
      <div className="mb-5 flex flex-col gap-3 border-b border-border/60 pb-4">
        <div>
          <h3 className="text-base font-semibold text-fg">Evidence Factors</h3>
          <p className="mt-1 max-w-prose text-[13px] leading-6 text-fg/80">
            A factor switched off remains visible in the Evidence panel but carries 0 weight in that
            market&apos;s bias. Each toggle saves immediately as a new version and applies from the
            next minute close.
          </p>
        </div>
        <div className="flex flex-wrap gap-1.5" role="group" aria-label="Filter by market">
          <button
            type="button"
            className={`rounded border px-2.5 py-1 text-xs ${
              scopeFilter === 'all'
                ? 'border-accent bg-accent/15 font-medium text-accent'
                : 'border-border text-fg-muted hover:text-fg'
            }`}
            onClick={() => {
              setScopeFilter('all')
            }}
          >
            All markets
          </button>
          {availableScopes.map(({ scope, label }) => {
            const switches = factorSwitches(parameters.params, scope)
            const off = offNames(switches).length
            const selected = scopeFilter === scope
            return (
              <button
                key={scope}
                type="button"
                className={`inline-flex items-center gap-1.5 rounded border px-2.5 py-1 text-xs ${
                  selected
                    ? 'border-accent bg-accent/15 font-medium text-accent'
                    : 'border-border text-fg-muted hover:text-fg'
                }`}
                onClick={() => {
                  setScopeFilter(scope)
                }}
              >
                <span>{label}</span>
                {off > 0 ? (
                  <span className="font-mono text-[10px] text-warn">{off} off</span>
                ) : null}
              </button>
            )
          })}
        </div>
      </div>

      {errors.map((e) => (
        <div
          key={e.message}
          className="mb-3 rounded border border-bear/50 bg-bear/10 px-3 py-2 text-xs text-bear"
          role="alert"
        >
          {e.message}
        </div>
      ))}

      {visibleScopes.map(({ scope, label }) => {
        const switches = factorSwitches(parameters.params, scope)
        if (!switches) return null
        const off = offNames(switches).length
        return (
          <fieldset key={scope} className="mb-6 last:mb-2">
            <legend className="mb-2 flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-fg">
              <span>{label}</span>
              {off > 0 ? (
                <span className="rounded bg-warn/15 px-1.5 py-0.5 font-mono text-[10px] font-normal normal-case text-warn">
                  {off} off
                </span>
              ) : (
                <span className="font-normal normal-case text-fg-muted">all active</span>
              )}
            </legend>
            <div className="grid grid-cols-1 gap-2.5 lg:grid-cols-2">
              {Object.entries(switches).map(([name, value]) => {
                const on = value !== 'off'
                const factor = FACTOR_LABEL[name] ?? name
                const help = FACTOR_HELP[name]
                const isSaving = busy === `${scope}.${name}`
                return (
                  <div
                    key={name}
                    className={`flex items-start gap-3 rounded-md border p-4 ${
                      on ? 'border-border bg-bg' : 'border-border/60 bg-bg/50'
                    }`}
                  >
                    <div className="pt-0.5">
                      <FactorSwitch
                        on={on}
                        label={`${label}: ${factor}`}
                        busy={busy !== null}
                        title={
                          on ? `Leave ${factor} out of ${label}` : `Count ${factor} in ${label}`
                        }
                        onChange={(enabled) => {
                          void change(scope, name, enabled)
                        }}
                      />
                    </div>
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span
                          className={`text-[14px] font-semibold ${on ? 'text-fg' : 'text-fg-muted'}`}
                        >
                          {factor}
                        </span>
                        <span
                          className={`rounded px-1.5 py-0.5 font-mono text-[11px] ${
                            on ? 'bg-bull/10 text-bull' : 'bg-warn/15 text-warn'
                          }`}
                        >
                          {isSaving ? 'saving…' : on ? 'active' : 'off · 0 weight'}
                        </span>
                      </div>
                      {help ? (
                        <p className="mt-1.5 text-[13px] leading-6 text-fg/80">{help}</p>
                      ) : null}
                    </div>
                  </div>
                )
              })}
            </div>
          </fieldset>
        )
      })}
    </section>
  )
}
