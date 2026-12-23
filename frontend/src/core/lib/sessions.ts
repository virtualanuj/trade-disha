/**
 * The London and US sessions drawn on the bullion chart (enhancement 57). Display only.
 *
 * Hours are kept in each city's own time and turned into epoch ms through its IANA zone,
 * so daylight saving (and the weeks when the UK and US change on different dates) needs no
 * hand edits. Saturdays and Sundays, local time, have no session; holidays are not known.
 */

export type SessionId = 'LDN' | 'US'

/** A stored "show the sessions" choice back to a valid one: on unless it was turned off. */
export const asShowSessions = (v: unknown): boolean => v !== false

interface SessionDef {
  id: SessionId
  name: string
  zone: string
  open: string
  close: string
  /** moments inside the session worth a line of their own, local time */
  marks: readonly { label: string; at: string }[]
}

export const SESSIONS: readonly SessionDef[] = [
  {
    id: 'LDN',
    name: 'London',
    zone: 'Europe/London',
    open: '08:00',
    close: '16:30',
    // the LBMA gold price auctions
    marks: [
      { label: 'AM', at: '10:30' },
      { label: 'PM', at: '15:00' },
    ],
  },
  {
    id: 'US',
    name: 'New York',
    zone: 'America/New_York',
    open: '09:30',
    close: '16:00',
    marks: [],
  },
]

/** the band's colour, a CSS variable in `index.css` */
export const SESSION_COLOUR_VAR: Record<SessionId, string> = {
  LDN: '--session-ldn',
  US: '--session-us',
}

export interface Band {
  id: SessionId
  startMs: number
  endMs: number
  marks: { label: string; ms: number }[]
}

const DAY_MS = 86_400_000
const IST_MS = 19_800_000

const formatters = new Map<string, Intl.DateTimeFormat>()

/** one formatter per zone, made once: `wallClock` runs several times for every band */
function formatter(zone: string): Intl.DateTimeFormat {
  let f = formatters.get(zone)
  if (!f) {
    f = new Intl.DateTimeFormat('en-GB', {
      timeZone: zone,
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
      hourCycle: 'h23',
    })
    formatters.set(zone, f)
  }
  return f
}

/** The zone's wall clock at `ms`, read as if it were UTC (ms). */
export function wallClock(ms: number, zone: string): number {
  const p: Record<string, number> = {}
  for (const part of formatter(zone).formatToParts(new Date(ms))) {
    if (part.type !== 'literal') p[part.type] = Number(part.value)
  }
  return Date.UTC(
    p.year ?? 0,
    (p.month ?? 1) - 1,
    p.day ?? 1,
    p.hour ?? 0,
    p.minute ?? 0,
    p.second ?? 0,
  )
}

/** A local wall time (`YYYY-MM-DD`, `HH:MM`) in an IANA zone, as epoch ms. */
export function zonedToEpoch(date: string, hhmm: string, zone: string): number {
  const asUtc = Date.parse(`${date}T${hhmm}:00Z`)
  let ms = asUtc - (wallClock(asUtc, zone) - asUtc)
  // a second pass settles the offset when the first guess sat across a clock change
  ms = asUtc - (wallClock(ms, zone) - ms)
  return ms
}

/** `YYYY-MM-DD` of a day number (days since 1970-01-01). */
function isoDay(day: number): string {
  return new Date(day * DAY_MS).toISOString().slice(0, 10)
}

/** Every session band that overlaps [fromMs, toMs), in time order. */
export function sessionBands(fromMs: number, toMs: number): Band[] {
  if (toMs <= fromMs) return []
  const out: Band[] = []
  for (const s of SESSIONS) {
    // local days from the one before `fromMs` (a session still open then) to `toMs`'s
    const first = Math.floor(wallClock(fromMs, s.zone) / DAY_MS) - 1
    const last = Math.floor(wallClock(toMs, s.zone) / DAY_MS)
    for (let day = first; day <= last; day++) {
      const weekday = new Date(day * DAY_MS).getUTCDay()
      if (weekday === 0 || weekday === 6) continue
      const date = isoDay(day)
      const startMs = zonedToEpoch(date, s.open, s.zone)
      const endMs = zonedToEpoch(date, s.close, s.zone)
      if (endMs <= fromMs || startMs >= toMs) continue
      out.push({
        id: s.id,
        startMs,
        endMs,
        marks: s.marks.map((m) => ({ label: m.label, ms: zonedToEpoch(date, m.at, s.zone) })),
      })
    }
  }
  return out.sort((a, b) => a.startMs - b.startMs)
}

/** HH:MM IST of epoch ms; IST has no daylight saving, so a fixed offset will do */
function istHhmm(ms: number): string {
  return new Date(ms + IST_MS).toISOString().slice(11, 16)
}

/** Each session's hours in IST on the IST day holding `nowMs`: "LDN 13:30–22:00". */
export function sessionTimesText(nowMs: number): { id: SessionId; text: string }[] {
  const date = isoDay(Math.floor((nowMs + IST_MS) / DAY_MS))
  return SESSIONS.map((s) => ({
    id: s.id,
    text: `${s.id} ${istHhmm(zonedToEpoch(date, s.open, s.zone))}–${istHhmm(
      zonedToEpoch(date, s.close, s.zone),
    )}`,
  }))
}
