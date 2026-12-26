import { DataView } from './DataView'

/** The Data view over the whole main area, for a browser tab of its own (`#data`). */
export function DataPage() {
  return (
    <section
      aria-label="Data"
      className="flex min-w-0 flex-1 flex-col bg-bg-elev text-[13px]"
      data-testid="data-page"
    >
      <DataView />
    </section>
  )
}
