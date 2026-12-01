import { useEffect, useMemo, useState } from 'react'

import type { ConfigError } from '../../api/client'
import type {
  ConfigVersionDetail,
  ConfigVersionOut,
  ParameterField,
  ParametersOut,
} from '../../api/types'
import { flatten } from '../../lib/config'
import { versionDiffs } from '../../lib/configMeta'
import { fmtDate, fmtIstTime } from '../../lib/format'

const MAX_TAG = 60
const BUTTON =
  'rounded border border-border px-3 py-1 text-xs font-medium text-fg-muted hover:border-fg-muted hover:text-fg disabled:opacity-50'

const SOURCE: Record<ConfigVersionOut['source'], string> = {
  seed: 'from params.toml',
  edit: 'edited',
  revert: 'revert',
}

interface Props {
  parameters: ParametersOut
  fields: ParameterField[]
  versions: () => Promise<ConfigVersionOut[]>
  versionDetail: (version: number) => Promise<ConfigVersionDetail>
  revert: (version: number, tag?: string) => Promise<ParametersOut>
  onSaved: (p: ParametersOut) => void
  describeError: (e: unknown) => ConfigError[]
}

export function VersionsTab({
  parameters,
  fields,
  versions,
  versionDetail,
  revert: runRevert,
  onSaved,
  describeError,
}: Props) {
  const [rows, setRows] = useState<ConfigVersionOut[] | null>(null)
  const [errors, setErrors] = useState<ConfigError[]>([])
  const [selectedVersion, setSelectedVersion] = useState<number>(parameters.version)
  const [detail, setDetail] = useState<{ version: number; data: ConfigVersionDetail } | null>(null)
  const [detailError, setDetailError] = useState<string | null>(null)
  const [showAllValues, setShowAllValues] = useState(false)
  const [revertTarget, setRevertTarget] = useState<{ version: number; tag: string } | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let live = true
    versions().then(
      (v) => {
        if (live) setRows(v)
      },
      (e: unknown) => {
        if (live) setErrors(describeError(e))
      },
    )
    return () => {
      live = false
    }
  }, [versions, describeError])

  useEffect(() => {
    let live = true
    versionDetail(selectedVersion).then(
      (data) => {
        if (live) {
          setDetail({ version: selectedVersion, data })
          setDetailError(null)
        }
      },
      (e: unknown) => {
        if (live) setDetailError(e instanceof Error ? e.message : String(e))
      },
    )
    return () => {
      live = false
    }
  }, [selectedVersion, versionDetail])

  const activeDetail = detail?.version === selectedVersion ? detail.data : null
  const selectedRow = (rows ?? []).find((r) => r.version === selectedVersion) ?? null

  const diffs = useMemo(() => {
    if (!activeDetail) return []
    return versionDiffs(activeDetail.params, parameters.params, fields)
  }, [activeDetail, parameters.params, fields])

  const allEntries = useMemo(() => {
    if (!activeDetail) return []
    return Object.entries(flatten(activeDetail.params))
  }, [activeDetail])

  const confirmRevert = async () => {
    if (!revertTarget) return
    setBusy(true)
    setErrors([])
    try {
      onSaved(await runRevert(revertTarget.version, revertTarget.tag.trim() || undefined))
    } catch (e: unknown) {
      setErrors(describeError(e))
      setBusy(false)
    }
  }

  return (
    <div
      className="flex min-h-0 flex-1 flex-col md:grid md:grid-cols-[minmax(260px,340px)_1fr]"
      data-testid="config-history"
    >
      <div className="min-h-0 overflow-y-auto overscroll-contain border-b border-border/60 bg-bg/40 p-3 md:border-r md:border-b-0">
        {errors.map((e) => (
          <div
            key={`${e.field}:${e.message}`}
            className="mb-2 rounded border border-bear/50 bg-bear/10 px-2.5 py-1.5 text-xs text-bear"
            role="alert"
          >
            {e.message}
          </div>
        ))}
        {rows === null && errors.length === 0 ? (
          <div className="p-2 text-xs text-fg-muted">Loading versions…</div>
        ) : null}
        <div className="flex flex-col gap-1.5">
          {(rows ?? []).map((v) => {
            const selected = v.version === selectedVersion
            return (
              <div
                key={v.version}
                className={`rounded-md border p-2.5 transition-colors ${
                  selected ? 'border-accent bg-accent/10' : 'border-border/70 bg-bg hover:bg-bg-row'
                }`}
                data-testid={`config-version-${String(v.version)}`}
              >
                <div className="flex items-start justify-between gap-2">
                  <button
                    type="button"
                    className="min-w-0 flex-1 text-left"
                    aria-current={selected ? 'true' : undefined}
                    onClick={() => {
                      setSelectedVersion(v.version)
                      setRevertTarget(null)
                    }}
                  >
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-xs font-semibold text-fg">v{v.version}</span>
                      {v.active ? (
                        <span className="rounded border border-bull/60 bg-bull/10 px-1.5 py-0.5 text-[10px] text-bull">
                          in force
                        </span>
                      ) : null}
                    </div>
                    <div className="mt-0.5 truncate text-xs text-fg" title={v.tag}>
                      {v.tag}
                    </div>
                    <div className="mt-0.5 text-[11px] text-fg-muted">
                      {fmtDate(v.created_ts)} {fmtIstTime(v.created_ts)} · {SOURCE[v.source]}
                      {v.reverted_from != null ? ` to v${String(v.reverted_from)}` : ''}
                    </div>
                  </button>
                  {!v.active ? (
                    <button
                      type="button"
                      className={BUTTON}
                      disabled={busy}
                      aria-label={`Revert to version ${String(v.version)}`}
                      onClick={() => {
                        setSelectedVersion(v.version)
                        setRevertTarget({
                          version: v.version,
                          tag: `Revert to v${String(v.version)}`,
                        })
                      }}
                    >
                      Revert
                    </button>
                  ) : null}
                </div>
              </div>
            )
          })}
        </div>
      </div>

      <div
        className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-6 py-5"
        data-testid="version-inspector"
      >
        <div className="mb-4 flex flex-wrap items-start justify-between gap-3 border-b border-border/60 pb-3">
          <div>
            <div className="flex items-center gap-2">
              <h3 className="text-base font-semibold text-fg">
                Version v{selectedVersion}
                {selectedRow ? ` — ${selectedRow.tag}` : ''}
              </h3>
              {selectedRow?.active ? (
                <span className="rounded border border-bull/60 bg-bull/10 px-1.5 py-0.5 text-xs text-bull">
                  in force
                </span>
              ) : null}
            </div>
            {selectedRow ? (
              <p className="mt-1 text-[13px] text-fg/80">
                Saved {fmtDate(selectedRow.created_ts)} {fmtIstTime(selectedRow.created_ts)} ·{' '}
                {SOURCE[selectedRow.source]}
                {selectedRow.reverted_from != null
                  ? ` to v${String(selectedRow.reverted_from)}`
                  : ''}
              </p>
            ) : null}
          </div>
          <button
            type="button"
            className={BUTTON}
            onClick={() => {
              setShowAllValues((s) => !s)
            }}
          >
            {showAllValues ? 'Show differences only' : 'Show all values'}
          </button>
        </div>

        {revertTarget?.version === selectedVersion ? (
          <div className="mb-4 rounded-md border border-accent/50 bg-accent/10 p-4">
            <div className="mb-2 text-[13px] font-medium text-fg">
              Revert to v{revertTarget.version} (creates a new version at the top of history)
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <input
                aria-label="Tag for the reverted version"
                className="min-w-48 flex-1 rounded border border-border bg-bg px-3 py-1.5 text-[13px] text-fg focus-visible:outline-2 focus-visible:outline-accent"
                maxLength={MAX_TAG}
                value={revertTarget.tag}
                onChange={(e) => {
                  setRevertTarget({ version: revertTarget.version, tag: e.target.value })
                }}
              />
              <button
                type="button"
                className={BUTTON}
                disabled={busy}
                onClick={() => {
                  setRevertTarget(null)
                }}
              >
                Cancel
              </button>
              <button
                type="button"
                className="rounded border border-accent bg-accent/20 px-3 py-1.5 text-xs font-medium text-accent hover:bg-accent/30 disabled:opacity-50"
                disabled={busy}
                onClick={() => {
                  void confirmRevert()
                }}
              >
                {busy ? 'Reverting…' : 'Confirm revert'}
              </button>
            </div>
          </div>
        ) : null}

        {detailError ? (
          <div className="text-[13px] text-bear" role="alert">
            Could not load version v{selectedVersion}: {detailError}
          </div>
        ) : !activeDetail ? (
          <div className="text-[13px] text-fg/80">Loading version details…</div>
        ) : showAllValues ? (
          <div className="overflow-x-auto rounded-md border border-border bg-bg">
            <table className="w-full text-left text-[13px]">
              <thead className="border-b border-border bg-bg-elev text-fg-muted">
                <tr>
                  <th scope="col" className="px-4 py-2.5 font-medium">
                    Path
                  </th>
                  <th scope="col" className="px-4 py-2.5 text-right font-medium">
                    v{selectedVersion}
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/50 font-mono">
                {allEntries.map(([path, val]) => (
                  <tr key={path}>
                    <td className="px-4 py-2 text-fg">{path}</td>
                    <td className="px-4 py-2 text-right text-fg/80">{val}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : selectedVersion === parameters.version ? (
          <div className="max-w-prose rounded border border-border bg-bg p-4 text-[13px] leading-6 text-fg/80">
            This version is currently in force. Select any earlier version on the left to compare
            its values against v{parameters.version} or revert to it.
          </div>
        ) : diffs.length === 0 ? (
          <div className="max-w-prose rounded border border-border bg-bg p-4 text-[13px] leading-6 text-fg/80">
            v{selectedVersion} has identical values to the active version (v{parameters.version}).
          </div>
        ) : (
          <div>
            <div className="mb-2.5 text-[13px] text-fg/80">
              {diffs.length} difference{diffs.length === 1 ? '' : 's'} vs current v
              {parameters.version}:
            </div>
            <div className="overflow-x-auto rounded-md border border-border bg-bg">
              <table className="w-full text-left text-[13px]">
                <thead className="border-b border-border bg-bg-elev text-fg-muted">
                  <tr>
                    <th scope="col" className="px-4 py-2.5 font-medium">
                      Setting
                    </th>
                    <th scope="col" className="px-4 py-2.5 text-right font-medium">
                      v{selectedVersion}
                    </th>
                    <th scope="col" className="px-4 py-2.5 text-right font-medium">
                      In force (v{parameters.version})
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/50">
                  {diffs.map((d) => (
                    <tr key={d.path}>
                      <td className="px-4 py-2.5">
                        <div className="font-medium text-fg">{d.label}</div>
                        <div className="mt-0.5 font-mono text-xs text-fg-muted">
                          {d.groupTitle} · {d.path}
                        </div>
                      </td>
                      <td className="px-4 py-2.5 text-right font-mono text-accent">
                        {d.selectedValue}
                      </td>
                      <td className="px-4 py-2.5 text-right font-mono text-fg/80">
                        {d.currentValue}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
