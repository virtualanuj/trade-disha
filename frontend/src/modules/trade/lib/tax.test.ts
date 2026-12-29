import { makeTax, makeTaxRow } from '../test/fixtures'
import { taxCsv, yearLabel } from './tax'

describe('the tax report’s file', () => {
  it('names a tax year by its two years', () => {
    expect([2026, 1999, 2009].map(yearLabel)).toEqual(['2026-27', '1999-00', '2009-10'])
  })

  it('has the sales, each group’s totals and the dividends, a part under each heading', () => {
    const lines = taxCsv(makeTax()).split('\r\n')
    expect(lines[0]).toBe('"Shares sold, tax year 2026-27",01/04/2026 to 31/03/2027')
    expect(lines).toContain(
      'Short-term,RELIANCE,10,10/05/2026,10/12/2026,214,1000,1200,12.5,187.5,2.5,0,',
    )
    expect(lines).toContain('Intraday,0,0,0,0,0,0,0')
    expect(lines).toContain('Short-term,1,1000,1200,12.5,187.5,2.5,0')
    expect(lines).toContain('Final,RELIANCE,14/08/2026,20/08/2026,100,500,50,450')
    expect(lines).toContain('Total,,,,,500,50,450')
    expect(lines.at(-1)).toBe('')
    expect(lines.some((l) => l.startsWith('Other'))).toBe(false)
  })

  it('notes bonus shares and short sales, and quotes what holds a comma', () => {
    const report = makeTax({
      rows: [makeTaxRow({ bonus: true, short: true })],
      dividends: [],
      others: [
        {
          symbol: 'TCS',
          kind: 'HAND',
          day: '2026-11-01',
          note: 'put right, "by hand"',
          amount: -300,
        },
      ],
    })
    const csv = taxCsv(report)
    expect(csv).toContain(',bonus shares; sold first\r\n')
    expect(csv).toContain('HAND,TCS,01/11/2026,-300,"put right, ""by hand"""')
    expect(csv).not.toContain('Dividends')
  })
})
