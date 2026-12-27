import type { ParameterField } from '../api/types'
import { changedPaths, flatten, rangeHint, toValues } from './config'

const params = {
  bias: { entry_threshold: 0.5, neutral_band: 0.2 },
  signal: {
    entry_mode: 'minute_close',
    last_signal_time: '15:00:00',
    expiry_points: { NIFTY: { target: 40, stop: 20 } },
  },
}

function field(path: string, kind: ParameterField['kind']): ParameterField {
  const [group = '', ...rest] = path.split('.')
  return {
    path,
    group,
    key: rest.join('.'),
    label: group,
    kind,
    help: '',
    ge: null,
    gt: null,
    le: null,
    lt: null,
    choices: null,
    default: null,
    higher: null,
    lower: null,
    doc: '',
    optional: false,
    when_empty: null,
  }
}

describe('flatten', () => {
  it('gives one text value per path, however deep', () => {
    expect(flatten(params)).toEqual({
      'bias.entry_threshold': '0.5',
      'bias.neutral_band': '0.2',
      'signal.entry_mode': 'minute_close',
      'signal.last_signal_time': '15:00',
      'signal.expiry_points.NIFTY.target': '40',
      'signal.expiry_points.NIFTY.stop': '20',
    })
  })
})

describe('changedPaths', () => {
  it('lists the paths whose text differs, ignoring spaces and number spelling', () => {
    const base = flatten(params)
    expect(changedPaths(base, { ...base })).toEqual([])
    expect(changedPaths(base, { ...base, 'bias.entry_threshold': ' 0.50 ' })).toEqual([])
    expect(
      changedPaths(base, {
        ...base,
        'bias.entry_threshold': '0.6',
        'signal.entry_mode': 'trigger',
      }),
    ).toEqual(['bias.entry_threshold', 'signal.entry_mode'])
  })

  it('counts a path that only one side has', () => {
    expect(changedPaths({ 'a.b': '1' }, { 'a.c': '1' })).toEqual(['a.b', 'a.c'])
  })
})

describe('toValues', () => {
  const fields = [
    field('bias.entry_threshold', 'number'),
    field('signal.entry_mode', 'choice'),
    field('signal.last_signal_time', 'time'),
    field('signal.expiry_points.NIFTY.target', 'number'),
  ]

  it('puts the draft back into the nested shape, numbers as numbers', () => {
    const draft = {
      ...flatten(params),
      'bias.entry_threshold': '0.6',
      'signal.entry_mode': 'trigger',
      'signal.last_signal_time': '14:30',
      'signal.expiry_points.NIFTY.target': '45',
    }
    const out = toValues(params, fields, draft)
    expect(out).toEqual({
      bias: { entry_threshold: 0.6, neutral_band: 0.2 },
      signal: {
        entry_mode: 'trigger',
        last_signal_time: '14:30',
        expiry_points: { NIFTY: { target: 45, stop: 20 } },
      },
    })
    // the values it started from are untouched
    expect(params.bias.entry_threshold).toBe(0.5)
  })

  it('leaves text that is not a number as typed, for the server to refuse', () => {
    const out = toValues(params, fields, { ...flatten(params), 'bias.entry_threshold': 'abc' })
    expect(out.bias?.entry_threshold).toBe('abc')
    const empty = toValues(params, fields, { ...flatten(params), 'bias.entry_threshold': ' ' })
    expect(empty.bias?.entry_threshold).toBe('')
  })
})

describe('a value that may be left empty', () => {
  const moveTime: ParameterField = {
    ...field('storage.move_time', 'time'),
    optional: true,
    when_empty: '08:00',
  }

  it('is not sent while it was never set, so a save of something else leaves it unset', () => {
    expect(toValues(params, [moveTime], flatten(params))).toEqual(params)
  })

  it('is sent as typed into a group the config does not hold yet, and as null when cleared', () => {
    const set = toValues(params, [moveTime], { ...flatten(params), 'storage.move_time': '00:30' })
    expect(set).toEqual({ ...params, storage: { move_time: '00:30' } })
    const cleared = toValues(set, [moveTime], { ...flatten(set), 'storage.move_time': '' })
    expect(cleared).toEqual({ ...params, storage: { move_time: null } })
  })

  it('never set and an empty box are the same; a time typed is a change', () => {
    const base = flatten(params)
    expect(changedPaths(base, { ...base, 'storage.move_time': '' })).toEqual([])
    expect(changedPaths(base, { ...base, 'storage.move_time': '00:30' })).toEqual([
      'storage.move_time',
    ])
  })

  it('is hinted with what applies while it is empty', () => {
    expect(rangeHint(moveTime)).toBe('HH:MM IST; empty: 08:00')
    expect(rangeHint({ ...moveTime, when_empty: null })).toBe('HH:MM IST, or empty')
  })
})

describe('rangeHint', () => {
  const bounds = (kind: ParameterField['kind'], b: Partial<ParameterField>): ParameterField => ({
    ...field('x.y', kind),
    ...b,
  })

  it.each([
    ['both inclusive', bounds('number', { ge: 0, le: 1 }), '0 – 1'],
    ['negative lower', bounds('number', { ge: -1, le: 0 }), '−1 – 0'],
    ['above only', bounds('number', { gt: 0 }), '> 0'],
    ['at least only', bounds('number', { ge: 0 }), '≥ 0'],
    ['above and at most', bounds('number', { gt: 0, le: 1 }), '> 0, ≤ 1'],
    ['at least and below', bounds('number', { ge: 0, lt: 1 }), '≥ 0, < 1'],
    ['below only', bounds('number', { lt: 1 }), '< 1'],
    ['negative upper', bounds('number', { gt: -100, lt: 0 }), '> −100, < 0'],
    [
      'big numbers grouped',
      bounds('number', { gt: 0, le: 10_000_000_000 }),
      '> 0, ≤ 10,00,00,00,000',
    ],
    ['no bounds', bounds('number', {}), 'any number'],
    ['integer', bounds('integer', { ge: 2, le: 200 }), '2 – 200, whole number'],
    ['integer unbounded above', bounds('integer', { ge: 1 }), '≥ 1, whole number'],
    ['integer, no bounds', bounds('integer', {}), 'whole number'],
    ['time', bounds('time', {}), 'HH:MM IST'],
  ])('%s', (_, f, hint) => {
    expect(rangeHint(f)).toBe(hint)
  })

  it('gives a choice none', () => {
    expect(rangeHint(bounds('choice', { choices: ['a', 'b'] }))).toBeNull()
  })
})
