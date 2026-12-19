import { chainTicket, defaultPaperLots } from './ticket'

describe('chainTicket', () => {
  it('buys the call or the put at the strike clicked (E23)', () => {
    expect(chainTicket('NIFTY', 25000, 'ce')).toEqual({
      index: 'NIFTY',
      direction: 'BUY_CE',
      strike: 25000,
    })
    expect(chainTicket('NIFTY', 25000, 'pe').direction).toBe('BUY_PE')
  })
})

describe('defaultPaperLots', () => {
  it('is the index default lots in force, when there is one', () => {
    expect(defaultPaperLots({ nse: { paper: { lots: 2 } } })).toBe(2)
    expect(defaultPaperLots({ nse: { paper: {} } })).toBeUndefined()
    expect(defaultPaperLots(undefined)).toBeUndefined()
  })
})
