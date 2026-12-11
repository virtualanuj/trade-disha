interface Props {
  value: boolean
  onChange: (next: boolean) => void
}

/** Shows or hides the London and US session bands on a bullion chart (E57), for the
 * chart's side column. */
export function ChartSessions({ value, onChange }: Props) {
  return (
    <label
      className="mt-1 flex cursor-pointer items-center gap-1 text-[11px] text-fg-muted hover:text-fg"
      title="Shade the hours London and the US market are open"
    >
      <input
        type="checkbox"
        className="accent-accent"
        checked={value}
        onChange={(e) => {
          onChange(e.target.checked)
        }}
      />
      Sessions
    </label>
  )
}
