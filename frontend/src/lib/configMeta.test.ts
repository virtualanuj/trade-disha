import type { ParameterField } from '../api/types'
import { fieldLabel, groupInfo, versionDiffs } from './configMeta'

function makeField(path: string, kind: ParameterField['kind'] = 'number'): ParameterField {
  const [group = '', ...rest] = path.split('.')
  return {
    path,
    group,
    key: rest.join('.'),
    kind,
    help: '',
    ge: null,
    gt: null,
    le: null,
    lt: null,
    choices: null,
  }
}

describe('configMeta', () => {
  it('formats parameter keys into readable titles with acronyms', () => {
    expect(fieldLabel(makeField('bias.entry_threshold'))).toBe('Entry Threshold')
    expect(fieldLabel(makeField('trend.ema_fast'))).toBe('EMA Fast')
    expect(fieldLabel(makeField('trend.vwap_full_pct'))).toBe('VWAP Full %')
    expect(fieldLabel(makeField('signal.expiry_points.NIFTY.target'))).toBe(
      'Expiry Points · NIFTY · Target',
    )
    expect(fieldLabel(makeField('macro.usdinr_full_pct'))).toBe('USD/INR Full %')
  })

  it('provides human metadata and unread notice for chain', () => {
    expect(groupInfo('weights').title).toBe('Bias Weights')
    expect(groupInfo('chain').notice).toMatch(/TRADEDISHA_STRIKE_WINDOW/)
    expect(groupInfo('custom_group').title).toBe('Custom_group')
  })

  it('computes parameter and factor differences between two versions', () => {
    const fields = [
      makeField('bias.entry_threshold'),
      makeField('bias.neutral_band'),
      makeField('signal.last_signal_time', 'time'),
    ]
    const v1 = {
      bias: { entry_threshold: 0.5, neutral_band: 0.2 },
      signal: { last_signal_time: '15:00:00' },
      factors: { nifty: { pcr: 'on' } },
    }
    const v2 = {
      bias: { entry_threshold: 0.6, neutral_band: 0.2 },
      signal: { last_signal_time: '15:00:00' },
      factors: { nifty: { pcr: 'off' } },
    }
    expect(versionDiffs(v1, v2, fields)).toEqual([
      {
        path: 'bias.entry_threshold',
        label: 'Entry Threshold',
        groupTitle: 'Bias Thresholds',
        selectedValue: '0.5',
        currentValue: '0.6',
      },
      {
        path: 'factors.nifty.pcr',
        label: 'NIFTY: Put-call ratio',
        groupTitle: 'Factors',
        selectedValue: 'on',
        currentValue: 'off',
      },
    ])
  })
})
