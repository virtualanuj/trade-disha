interface Props {
  value: boolean
  onChange: (next: boolean) => void
}

/** Shows or hides the bias bar along the top of the price chart (E75), for the chart's side
 * column. */
export function ChartBias({ value, onChange }: Props) {
  return (
    <label
      className="mt-1 flex cursor-pointer items-center gap-1 text-[11px] text-fg-muted hover:text-fg"
      title="A bar of the bias at each minute close along the top of the chart"
    >
      <input
        type="checkbox"
        className="accent-accent"
        checked={value}
        onChange={(e) => {
          onChange(e.target.checked)
        }}
      />
      Bias
    </label>
  )
}
