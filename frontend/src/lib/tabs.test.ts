import { ETF_TAB } from '../state/store'
import { asHiddenExchanges, fallbackTab, shownGroups, tabGroups, tabIds } from './tabs'

describe('tabGroups (E32)', () => {
  it('puts the indices and the ETFs on NSE, and each metal on MCX', () => {
    const groups = tabGroups(['NIFTY', 'BANKNIFTY'], true, ['GOLD', 'SILVER'])
    expect(groups).toEqual([
      {
        exchange: 'NSE',
        tabs: [
          { id: 'NIFTY', label: 'NIFTY' },
          { id: 'BANKNIFTY', label: 'BANKNIFTY' },
          { id: ETF_TAB, label: 'BULLION' },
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
    expect(tabIds(groups)).toEqual(['NIFTY', 'BANKNIFTY', ETF_TAB, 'GOLD', 'SILVER'])
  })

  it('leaves out what has no data: no ETF tab, no MCX group', () => {
    expect(tabGroups(['NIFTY', 'BANKNIFTY'], false, [])).toEqual([
      {
        exchange: 'NSE',
        tabs: [
          { id: 'NIFTY', label: 'NIFTY' },
          { id: 'BANKNIFTY', label: 'BANKNIFTY' },
        ],
      },
    ])
  })
})

describe('hiding an exchange’s tabs', () => {
  const groups = tabGroups(['NIFTY', 'BANKNIFTY'], true, ['GOLD', 'SILVER'])

  it('collapses a hidden exchange while another stays open', () => {
    expect(shownGroups(groups, ['NSE']).map((g) => [g.exchange, g.collapsed])).toEqual([
      ['NSE', true],
      ['MCX', false],
    ])
    expect(shownGroups(groups, []).every((g) => !g.collapsed)).toBe(true)
  })

  it('never collapses the last open exchange', () => {
    expect(shownGroups(groups, ['NSE', 'MCX']).map((g) => g.collapsed)).toEqual([false, false])
    const nseOnly = tabGroups(['NIFTY'], false, [])
    expect(shownGroups(nseOnly, ['NSE'])[0]?.collapsed).toBe(false)
  })

  it('finds a tab to show when the selected one is hidden', () => {
    const shown = shownGroups(groups, ['NSE'])
    expect(fallbackTab(shown, 'NIFTY')).toBe('GOLD')
    expect(fallbackTab(shown, 'SILVER')).toBeNull() // visible: stays
  })

  it('reads a stored choice safely', () => {
    expect(asHiddenExchanges(['NSE', 'bogus', 3])).toEqual(['NSE'])
    expect(asHiddenExchanges('NSE')).toEqual([])
  })
})
