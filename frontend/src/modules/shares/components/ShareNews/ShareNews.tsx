import type { ReactNode } from 'react'

import type { HeadlineOut } from '../../../../core/api/types'
import { Group } from '../../../../core/components/Facts/Facts'
import { fmtDate, isoDay } from '../../../../core/lib/format'
import { useMarketNow } from '../../../../core/lib/marketClock'
import { dayLabel, fmtNewsClock, safeLink } from '../../../../core/lib/news'
import type { CompanyEventOut } from '../../types'
import type { Asked } from '../../useShareNews'
import { useShareNews } from '../../useShareNews'
import { eventsShown, eventText } from '../../views'

/** the most of each shown: the panel is for a glance, the broker has the rest */
const MOST = 6

function Story({ h, now }: { h: HeadlineOut; now: number }) {
  const href = safeLink(h.link)
  return (
    <li className="flex gap-2">
      <span className="shrink-0 font-mono text-fg-muted">
        {dayLabel(h.published_ts, now)} {fmtNewsClock(h.published_ts)}
      </span>
      {href ? (
        <a
          href={href}
          target="_blank"
          rel="noopener noreferrer"
          className="min-w-0 hover:underline"
          title={h.summary ?? undefined}
        >
          {h.heading}
        </a>
      ) : (
        <span className="min-w-0" title={h.summary ?? undefined}>
          {h.heading}
        </span>
      )}
    </li>
  )
}

function Event({ e, coming }: { e: CompanyEventOut; coming: boolean }) {
  return (
    <li className="flex gap-2" title={e.note}>
      <span className="shrink-0 font-mono text-fg-muted">{fmtDate(e.ex_day)}</span>
      <span className="min-w-0">{eventText(e)}</span>
      {coming ? <span className="shrink-0 text-accent">to come</span> : null}
    </li>
  )
}

/** what a group says in place of its rows: waiting, the server's reason, or that it is empty */
function gap<T>(asked: Asked<T>, shown: number, none: string): ReactNode {
  if (asked.error) return <p className="text-warn">{asked.error}</p>
  if (asked.items === null) return <p className="text-fg-muted">…</p>
  return shown === 0 ? <p className="text-fg-muted">{none}</p> : null
}

/**
 * The open share's headlines of the last days and its company events: those to come, then
 * the year's past ones (spec §32.9). Asked for when the share changes; display only.
 */
export function ShareNews({ symbol }: { symbol: string }) {
  const { news, events } = useShareNews(symbol)
  const now = useMarketNow(60_000)
  const stories = (news.items ?? []).slice(0, MOST)
  const { coming, past } = eventsShown(events.items ?? [], isoDay(now))
  const rows = [...coming, ...past].slice(0, MOST)
  return (
    <div className="grid gap-x-6 gap-y-3 text-xs lg:grid-cols-2" data-testid="share-news">
      <Group title="Headlines">
        {gap(news, stories.length, 'None in the last days')}
        <ul className="flex flex-col gap-1">
          {stories.map((h) => (
            <Story key={`${String(h.published_ts)}-${h.heading}`} h={h} now={now} />
          ))}
        </ul>
      </Group>
      <Group title="Company events">
        {gap(events, rows.length, 'None in the last year or to come')}
        <ul className="flex flex-col gap-1">
          {rows.map((e) => (
            <Event key={`${e.ex_day}-${e.kind}-${e.label}`} e={e} coming={coming.includes(e)} />
          ))}
        </ul>
      </Group>
    </div>
  )
}
