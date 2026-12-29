import { fireEvent, render, screen, within } from '@testing-library/react'

import { stubFetch } from '../../../../core/test/fetch'
import { makeTax, makeTaxRow } from '../../test/fixtures'
import { ShareTax } from './ShareTax'
import { ShareTaxDrawer } from './ShareTaxDrawer'

const shown = { failed: null, year: null, onYear: () => undefined } as const

describe('ShareTax', () => {
  it('shows each group with its sales and totals, and says no tax is worked out', () => {
    render(<ShareTax data={makeTax()} {...shown} />)
    expect(screen.getByText(/No tax is worked out/)).toBeInTheDocument()
    expect(screen.getByText('01/04/2026 to 31/03/2027')).toBeInTheDocument()
    expect(screen.getByTestId('tax-intraday')).toHaveTextContent('Nothing sold.')
    expect(screen.getByTestId('tax-long-term')).toHaveTextContent('Nothing sold.')
    const rows = within(screen.getByTestId('tax-short-term')).getAllByRole('row')
    expect(rows.map((r) => r.textContent)).toEqual([
      'ShareQuantityBoughtSoldCostProceedsChargesGainTransaction taxInterest',
      'RELIANCE1010/05/202610/12/20261,000.001,200.0012.50187.502.500.00',
      '1 sale1,000.001,200.0012.50187.502.500.00',
    ])
  })

  it('marks bonus shares and short sales', () => {
    const rows = [makeTaxRow({ group: 'INTRADAY', short: true }), makeTaxRow({ bonus: true })]
    render(<ShareTax data={makeTax({ rows })} {...shown} />)
    expect(within(screen.getByTestId('tax-intraday')).getByText('sold first')).toBeInTheDocument()
    expect(within(screen.getByTestId('tax-short-term')).getByText('bonus')).toBeInTheDocument()
  })

  it('lists the dividends with the tax held back, and what else there was', () => {
    const others = [
      { symbol: 'TCS', kind: 'SPLIT', day: '2026-10-05', note: 'cash for a part', amount: 12.5 },
    ]
    const { rerender } = render(<ShareTax data={makeTax({ others })} {...shown} />)
    expect(screen.getByTestId('tax-dividends')).toHaveTextContent('Total500.0050.00450.00')
    const other = screen.getByRole('region', { name: 'Other' })
    expect(other).toHaveTextContent('05/10/2026TCS+₹13cash for a part')
    rerender(<ShareTax data={makeTax({ dividends: [] })} {...shown} />)
    expect(screen.getByText('None paid in this year.')).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Other' })).not.toBeInTheDocument()
  })

  it('offers the years there is anything for, and the file', () => {
    const onYear = vi.fn()
    const onDownload = vi.fn()
    const data = makeTax()
    render(
      <ShareTax data={data} failed={null} year={null} onYear={onYear} onDownload={onDownload} />,
    )
    const select = screen.getByRole('combobox', { name: 'Tax year' })
    expect(
      within(select)
        .getAllByRole('option')
        .map((o) => o.textContent),
    ).toEqual(['2026-27', '2025-26'])
    fireEvent.change(select, { target: { value: '2025' } })
    expect(onYear).toHaveBeenCalledWith(2025)
    fireEvent.click(screen.getByRole('button', { name: 'Download CSV' }))
    expect(onDownload).toHaveBeenCalledWith(data)
  })

  it('says why when it could not be fetched', () => {
    render(<ShareTax data={null} {...shown} failed="request failed (500)" />)
    expect(screen.getByRole('alert')).toHaveTextContent('request failed (500)')
    expect(screen.queryByRole('button', { name: 'Download CSV' })).not.toBeInTheDocument()
  })
})

describe('ShareTaxDrawer', () => {
  it('asks for this year, then for the one chosen, and saves the file from its rows', async () => {
    const asked = stubFetch(makeTax())
    const made: Blob[] = []
    vi.stubGlobal('URL', {
      ...URL,
      createObjectURL: (b: Blob) => {
        made.push(b)
        return 'blob:made'
      },
      revokeObjectURL: () => undefined,
    })
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined)
    render(<ShareTaxDrawer onClose={() => undefined} />)
    expect(await screen.findByTestId('tax-short-term')).toBeInTheDocument()
    expect(asked[0]?.path).toBe('/api/share-book/tax')
    fireEvent.click(screen.getByRole('button', { name: 'Download CSV' }))
    expect(click).toHaveBeenCalledOnce()
    expect(await made[0]?.text()).toContain('Short-term,RELIANCE,10,')
    fireEvent.change(screen.getByRole('combobox', { name: 'Tax year' }), {
      target: { value: '2025' },
    })
    await vi.waitFor(() => {
      expect(asked.at(-1)?.path).toBe('/api/share-book/tax?year=2025')
    })
    click.mockRestore()
  })
})
