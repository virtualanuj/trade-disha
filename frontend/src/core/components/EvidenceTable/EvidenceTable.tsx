import type { BiasOut, EvidenceInfo, IndicatorOut } from '../../api/types'
import { FACTOR_LABEL, offNames, type Switches } from '../../lib/factors'
import { fmtDate, fmtIstTime, fmtSigned } from '../../lib/format'
import { FactorSwitch } from '../FactorSwitch/FactorSwitch'
import { HoverCard } from '../HoverCard/HoverCard'
import { InfoIcon } from '../Icons/Icons'

const GROUP_LABEL: Record<IndicatorOut['group'], string> = {
  trend: 'Price trend',
  oi: 'Open interest',
  premium: 'Premium behaviour',
  flow: 'Order flow',
  macro: 'Macro: dollar, crude, metals',
  options: 'Options (MCX)',
}

/** a score from −1 to +1 as a bar growing right (bullish) or left (bearish) from the centre */
function ScoreBar({ score }: { score: number }) {
  const w = Math.abs(score) * 50
  const pos = score >= 0
  return (
    <div className="relative h-2 w-24 rounded bg-bg-row" aria-hidden="true">
      <div className="absolute inset-y-0 left-1/2 w-px bg-border" />
      <div
        className={`absolute inset-y-0 rounded ${pos ? 'bg-bull' : 'bg-bear'}`}
        style={
          pos ? { left: '50%', width: `${String(w)}%` } : { right: '50%', width: `${String(w)}%` }
        }
      />
    </div>
  )
}

/** an indicator's raw inputs, one `name: value` per line, for the reading's hover title */
function valueTitle(v: Record<string, number>): string {
  return Object.entries(v)
    .map(([k, x]) => `${k}: ${Number.isInteger(x) ? String(x) : x.toFixed(3)}`)
    .join('\n')
}

const MINUTE_MS = 60_000

/** HH:MM, with the day in front when it is not `day` (US hours, GIFT Nifty). */
function when(ms: number, day: string, seconds = false): string {
  const t = seconds ? fmtIstTime(ms) : fmtIstTime(ms).slice(0, 5)
  return fmtDate(ms) === day ? t : `${fmtDate(ms)} ${t}`
}

/** A span of minutes; both ends dated when either is not on the reading's day. */
function spanText(from: number, to: number, day: string): string {
  const dated = fmtDate(from) !== day || fmtDate(to) !== day ? '' : day
  const minutes = Math.round((to - from) / MINUTE_MS) + 1
  return `${when(from, dated)} to ${when(to, dated)} (${String(minutes)} min)`
}

/** The hover card of one evidence row (E48): source, hours, the data it had. */
export function InfoCard({ info, minuteTs }: { info: EvidenceInfo; minuteTs: number }) {
  const day = fmtDate(minuteTs)
  const { data_from: from, data_to: to, last_tick_ts: tick } = info
  const span = from != null && to != null ? spanText(from, to, day) : 'none yet'
  return (
    <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
      <dt className="text-fg-muted">Source</dt>
      <dd>{info.source}</dd>
      {info.hours ? (
        <>
          <dt className="text-fg-muted">Hours</dt>
          <dd>{info.hours}</dd>
        </>
      ) : null}
      <dt className="text-fg-muted">Data</dt>
      <dd>{span}</dd>
      {tick != null ? (
        <>
          <dt className="text-fg-muted">Last tick</dt>
          <dd>{when(tick, day, true)}</dd>
        </>
      ) : null}
    </dl>
  )
}

interface Props {
  bias: BiasOut | undefined
  /** the switches in force for this index or metal (E16); each row shows its own, read only */
  switches?: Switches | undefined
}

/**
 * A bias's full breakdown: each group's score, weight and contribution, then its indicators.
 * A row that is off or not `ok` is dimmed and its bar drawn empty; a switch flipped since
 * this bias was worked out is marked as applying from the next minute close.
 */
export function EvidenceTable({ bias, switches }: Props) {
  if (!bias) {
    return <p className="text-xs text-fg-muted">Evidence appears after the first minute closes.</p>
  }
  // A group with no indicators and no weight plays no part: bullion has no premium group
  // and the index no MCX options (spec §25), the index has no flow group, and without the
  // live feed there is no macro data (spec §16.2).
  const offCount = offNames(switches).length
  const groups = (['trend', 'oi', 'options', 'premium', 'flow', 'macro'] as const).filter(
    (g) => (bias.group_weights[g] ?? 0) > 0 || bias.indicators.some((i) => i.group === g),
  )
  return (
    <div className="text-xs" data-testid="evidence">
      <table className="w-full">
        <thead className="text-fg-muted">
          <tr className="h-6">
            <th className="text-left font-normal">Evidence</th>
            <th className="text-left font-normal">Reading</th>
            <th className="text-left font-normal">Score</th>
            <th className="pl-3 text-right font-normal">Weight</th>
            <th className="pl-3 text-right font-normal">Contrib.</th>
          </tr>
        </thead>
        <tbody>
          {groups.map((g) => {
            const rows = bias.indicators.filter((i) => i.group === g)
            const gw = bias.group_weights[g] ?? 0
            const gs = bias.group_scores[g] ?? 0
            return [
              <tr key={`${g}-head`} className="h-6 border-t border-border bg-bg-row/40">
                <td colSpan={3} className="font-semibold">
                  {GROUP_LABEL[g]}
                  <span className="ml-2 font-normal text-fg-muted">score {fmtSigned(gs, 2)}</span>
                </td>
                <td className="text-right font-mono">{gw.toFixed(3)}</td>
                <td className="text-right font-mono">{fmtSigned(gs * gw, 3)}</td>
              </tr>,
              ...rows.map((r) => {
                const label = FACTOR_LABEL[r.name] ?? r.name
                const on = switches?.[r.name] !== 'off' // in force; unknown counts as on
                const pending = switches !== undefined && on !== r.enabled // bias predates it
                const dim = r.quality !== 'ok' || !r.enabled
                const marker = !r.enabled ? 'off' : r.quality !== 'info' ? r.quality : null
                return (
                  <tr key={r.name} className={`h-7 ${dim ? 'text-fg-muted/70' : ''}`}>
                    <td className="pr-2">
                      <div className="flex items-center gap-2">
                        {switches ? (
                          <FactorSwitch
                            on={on}
                            label={`${label}: ${on ? 'on' : 'off'}`}
                            title={`${on ? 'On' : 'Off'}: change it in Config, Factors`}
                          />
                        ) : null}
                        {label}
                        {r.info ? (
                          <HoverCard
                            align="left"
                            label={`${label}: source and data`}
                            card={<InfoCard info={r.info} minuteTs={bias.minute_ts} />}
                          >
                            <button
                              type="button"
                              aria-label={`About ${label}`}
                              className="flex text-fg-muted hover:text-fg"
                            >
                              <InfoIcon />
                            </button>
                          </HoverCard>
                        ) : null}
                      </div>
                    </td>
                    <td className="pr-2" title={valueTitle(r.value)}>
                      {r.note}
                      {pending ? (
                        <span className="ml-1 italic text-warn">
                          ({on ? 'on' : 'off'} from the next minute close)
                        </span>
                      ) : dim && marker ? (
                        <span className="ml-1 italic">({marker})</span>
                      ) : null}
                    </td>
                    <td className="pr-2">
                      <div className="flex items-center gap-2">
                        <ScoreBar score={dim ? 0 : r.score} />
                        <span className="font-mono">{fmtSigned(r.score, 2)}</span>
                      </div>
                    </td>
                    <td className="text-right font-mono">{r.weight.toFixed(3)}</td>
                    <td className="text-right font-mono">{fmtSigned(r.contribution, 3)}</td>
                  </tr>
                )
              }),
            ]
          })}
          <tr className="h-7 border-t border-border font-semibold">
            <td colSpan={4}>Bias</td>
            <td className="text-right font-mono">{fmtSigned(bias.bias, 3)}</td>
          </tr>
        </tbody>
      </table>
      {offCount > 0 ? (
        <p className="mt-2 text-fg-muted">
          {offCount} factor{offCount === 1 ? '' : 's'} switched off. Change in Config, Factors.
        </p>
      ) : null}
    </div>
  )
}
