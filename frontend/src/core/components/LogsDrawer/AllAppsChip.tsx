/**
 * The Logs drawer's "All apps" switch (E77.9c): off, this app's entries; on, every app's
 * in this home (its log files merged by time, and the whole `feed_events` table). One
 * switch for the drawer: each tab shows it, and the drawer holds it.
 */
export function AllAppsChip({ on, onChange }: { on: boolean; onChange: (on: boolean) => void }) {
  return (
    <button
      type="button"
      className={`rounded px-2 py-0.5 ${on ? 'bg-bg-row text-fg' : 'text-fg-muted hover:text-fg'}`}
      aria-pressed={on}
      title="Every app's entries in this home, merged by time"
      onClick={() => {
        onChange(!on)
      }}
    >
      All apps
    </button>
  )
}
