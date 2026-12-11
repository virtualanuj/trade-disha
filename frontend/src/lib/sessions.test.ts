import { type Band, sessionBands, sessionTimesText, zonedToEpoch } from './sessions'

const IST_MS = 19_800_000

/** An IST wall time as epoch ms. */
function ist(date: string, hhmm: string): number {
  return Date.parse(`${date}T${hhmm}:00Z`) - IST_MS
}

/** A band as IST text, for readable expectations. */
function istText(b: Band): string {
  const f = (ms: number) => new Date(ms + IST_MS).toISOString().slice(0, 16).replace('T', ' ')
  return `${b.id} ${f(b.startMs)} → ${f(b.endMs)}`
}

describe('zonedToEpoch', () => {
  it.each([
    ['London in winter (GMT)', '2027-01-14', '08:00', 'Europe/London', '2027-01-14', '13:30'],
    ['London in summer (BST)', '2027-07-15', '08:00', 'Europe/London', '2027-07-15', '12:30'],
    ['New York in winter (EST)', '2027-01-14', '09:30', 'America/New_York', '2027-01-14', '20:00'],
    ['New York in summer (EDT)', '2027-07-15', '09:30', 'America/New_York', '2027-07-15', '19:00'],
    [
      'New York close past IST midnight',
      '2027-01-14',
      '16:00',
      'America/New_York',
      '2027-01-15',
      '02:30',
    ],
  ])('%s', (_, date, hhmm, zone, istDate, istTime) => {
    expect(zonedToEpoch(date, hhmm, zone)).toBe(ist(istDate, istTime))
  })
})

describe('sessionBands', () => {
  it('gives London and US on a winter weekday, with the LBMA auction marks', () => {
    const bands = sessionBands(ist('2027-01-14', '09:00'), ist('2027-01-14', '23:30'))
    expect(bands.map(istText)).toEqual([
      'LDN 2027-01-14 13:30 → 2027-01-14 22:00',
      'US 2027-01-14 20:00 → 2027-01-15 02:30',
    ])
    expect(bands[0]?.marks).toEqual([
      { label: 'AM', ms: ist('2027-01-14', '16:00') },
      { label: 'PM', ms: ist('2027-01-14', '20:30') },
    ])
    expect(bands[1]?.marks).toEqual([])
  })

  it('moves an hour earlier in summer', () => {
    const bands = sessionBands(ist('2027-07-15', '09:00'), ist('2027-07-15', '23:30'))
    expect(bands.map(istText)).toEqual([
      'LDN 2027-07-15 12:30 → 2027-07-15 21:00',
      'US 2027-07-15 19:00 → 2027-07-16 01:30',
    ])
  })

  it('follows each country’s own clock change: the US moves in March before the UK', () => {
    // US summer time from 14/03/2027, UK from 28/03/2027
    const bands = sessionBands(ist('2027-03-17', '09:00'), ist('2027-03-17', '23:30'))
    expect(bands.map(istText)).toEqual([
      'LDN 2027-03-17 13:30 → 2027-03-17 22:00',
      'US 2027-03-17 19:00 → 2027-03-18 01:30',
    ])
  })

  it('has no band on a Saturday or Sunday; Friday’s US session runs into Saturday IST', () => {
    // 15/01/2027 is a Friday
    const bands = sessionBands(ist('2027-01-15', '09:00'), ist('2027-01-17', '23:30'))
    expect(bands.map(istText)).toEqual([
      'LDN 2027-01-15 13:30 → 2027-01-15 22:00',
      'US 2027-01-15 20:00 → 2027-01-16 02:30',
    ])
  })

  it('gives one band per city per weekday over several days, in time order', () => {
    const bands = sessionBands(ist('2027-01-12', '09:00'), ist('2027-01-14', '23:30'))
    expect(bands.map((b) => b.id)).toEqual(['LDN', 'US', 'LDN', 'US', 'LDN', 'US'])
  })

  it('includes a band still open at the start of the range', () => {
    // the morning after: Wednesday's US session closed at 02:30 IST on Thursday
    const bands = sessionBands(ist('2027-01-14', '01:00'), ist('2027-01-14', '09:00'))
    expect(bands.map(istText)).toEqual(['US 2027-01-13 20:00 → 2027-01-14 02:30'])
  })

  it('is empty for an empty range', () => {
    expect(sessionBands(ist('2027-01-14', '12:00'), ist('2027-01-14', '12:00'))).toEqual([])
  })
})

describe('sessionTimesText', () => {
  it('names each session with its IST hours for the day', () => {
    expect(sessionTimesText(ist('2027-01-14', '10:00'))).toEqual([
      { id: 'LDN', text: 'LDN 13:30–22:00' },
      { id: 'US', text: 'US 20:00–02:30' },
    ])
    expect(sessionTimesText(ist('2027-07-15', '10:00'))).toEqual([
      { id: 'LDN', text: 'LDN 12:30–21:00' },
      { id: 'US', text: 'US 19:00–01:30' },
    ])
  })
})
