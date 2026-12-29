import { asHiddenExchanges, fallbackTab, shownGroups, tabGroups, tabIds } from './tabs'

const TWO = [
  { exchange: 'NSE', tabs: ['NIFTY', 'FINNIFTY'] },
  { exchange: 'MCX', tabs: ['GOLD', 'SILVER'] },
] as const satisfies readonly { exchange: string; tabs: readonly string[] }[]

describe('tabGroups', () => {
  it('puts the indices on NSE, and each metal on MCX', () => {
    const groups = tabGroups(TWO)
    expect(groups).toEqual([
      {
        exchange: 'NSE',
        tabs: [
          { id: 'NIFTY', label: 'NIFTY' },
          { id: 'FINNIFTY', label: 'FINNIFTY' },
        ],
      },
      {
        exchange: 'MCX',
        tabs: [
          { id: 'GOLD', label: 'GOLD' },
          { id: 'SILVER', label: 'SILVER' },
        ],
      },
    ])
    expect(tabIds(groups)).toEqual(['NIFTY', 'FINNIFTY', 'GOLD', 'SILVER'])
  })

  it('leaves out what has no data: no MCX group', () => {
    expect(tabGroups([TWO[0], { exchange: 'MCX', tabs: [] }])).toEqual([
      {
        exchange: 'NSE',
        tabs: [
          { id: 'NIFTY', label: 'NIFTY' },
          { id: 'FINNIFTY', label: 'FINNIFTY' },
        ],
      },
    ])
  })

  it('puts two markets of one exchange in one group, at the first one’s place', () => {
    const shares = { exchange: 'NSE', tabs: ['SHARES'], labels: { SHARES: 'Equity' } }
    const joined = [
      {
        exchange: 'NSE',
        tabs: [
          { id: 'NIFTY', label: 'NIFTY' },
          { id: 'FINNIFTY', label: 'FINNIFTY' },
          { id: 'SHARES', label: 'Equity' },
        ],
      },
      {
        exchange: 'MCX',
        tabs: [
          { id: 'GOLD', label: 'GOLD' },
          { id: 'SILVER', label: 'SILVER' },
        ],
      },
    ]
    expect(tabGroups([TWO[0], shares, TWO[1]])).toEqual(joined)
    expect(tabGroups([TWO[0], TWO[1], shares])).toEqual(joined) // not side by side
    expect(tabGroups([...TWO, { ...shares, tabs: [] }])).toEqual(tabGroups(TWO))
  })
})

describe('hiding an exchange’s tabs', () => {
  const groups = tabGroups(TWO)

  it('collapses a hidden exchange while another stays open', () => {
    expect(shownGroups(groups, ['NSE']).map((g) => [g.exchange, g.collapsed])).toEqual([
      ['NSE', true],
      ['MCX', false],
    ])
    expect(shownGroups(groups, []).every((g) => !g.collapsed)).toBe(true)
  })

  it('never collapses the last open exchange', () => {
    expect(shownGroups(groups, ['NSE', 'MCX']).map((g) => g.collapsed)).toEqual([false, false])
    const nseOnly = tabGroups([{ exchange: 'NSE', tabs: ['NIFTY'] }])
    expect(shownGroups(nseOnly, ['NSE'])[0]?.collapsed).toBe(false)
  })

  it('finds a tab to show when the selected one is hidden', () => {
    const shown = shownGroups(groups, ['NSE'])
    expect(fallbackTab(shown, 'NIFTY')).toBe('GOLD')
    expect(fallbackTab(shown, 'SILVER')).toBeNull() // visible: stays
  })

  it('reads a stored choice safely: names only; one this app lacks is kept and ignored', () => {
    expect(asHiddenExchanges(['NSE', 'bogus', 3])).toEqual(['NSE', 'bogus'])
    expect(shownGroups(groups, ['bogus']).every((g) => !g.collapsed)).toBe(true)
    expect(asHiddenExchanges('NSE')).toEqual([])
  })
})
