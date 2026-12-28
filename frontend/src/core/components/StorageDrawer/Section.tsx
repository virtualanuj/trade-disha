import type { ReactNode } from 'react'

/** One titled part of the Storage pane. */
export function Section({
  title,
  note,
  children,
  testId,
}: {
  title: string
  note?: ReactNode
  children: ReactNode
  testId: string
}) {
  return (
    <section aria-label={title} className="rounded border border-border p-4" data-testid={testId}>
      <div className="mb-3 flex flex-wrap items-baseline gap-x-3">
        <h3 className="font-semibold text-fg">{title}</h3>
        {note ? <span className="min-w-0 break-all text-xs text-fg-muted">{note}</span> : null}
      </div>
      {children}
    </section>
  )
}

/** why a part's figures are missing: dashes alone would read as an empty disk */
export function NotRead({ what, error }: { what: string; error: string }) {
  return (
    <p className="text-xs text-bear" role="alert">
      Could not read {what}: {error}
    </p>
  )
}
