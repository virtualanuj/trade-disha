/** The credit line along the foot of every page: the author and the licence (spec §11.1). */
export function Footer() {
  return (
    <footer className="flex shrink-0 justify-end gap-1.5 border-t border-border px-4 py-0.5 text-xs text-fg-muted">
      <span>TradeDisha by Anuj Jain</span>
      <span aria-hidden="true">·</span>
      <a
        className="hover:text-fg hover:underline"
        href="https://polyformproject.org/licenses/noncommercial/1.0.0"
        target="_blank"
        rel="noreferrer"
      >
        PolyForm Noncommercial 1.0.0
      </a>
    </footer>
  )
}
