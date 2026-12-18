import { fireEvent, render, screen } from '@testing-library/react'

import { ExpirySelect } from './ExpirySelect'

describe('ExpirySelect (E68)', () => {
  it('lists the two expiry dates as DD/MM/YYYY and says when one is picked', () => {
    const onChange = vi.fn()
    render(
      <ExpirySelect
        current="2026-12-15"
        next="2026-12-22"
        value="current"
        nextBlocked={null}
        onChange={onChange}
      />,
    )
    const select = screen.getByRole('combobox', { name: 'Expiry' })
    expect(select).toHaveValue('current')
    expect(screen.getAllByRole('option').map((o) => o.textContent)).toEqual([
      '15/12/2026',
      '22/12/2026',
    ])
    fireEvent.change(select, { target: { value: 'next' } })
    expect(onChange.mock.calls).toEqual([['next']])
  })

  it('keeps the next date off, with the reason, when it cannot be shown', () => {
    render(
      <ExpirySelect
        current="2026-12-15"
        next="2026-12-22"
        value="current"
        nextBlocked="Live feed only"
        onChange={vi.fn()}
      />,
    )
    const next = screen.getByRole('option', { name: '22/12/2026' })
    expect(next).toBeDisabled()
    expect(next).toHaveAttribute('title', 'Live feed only')
  })

  it('offers the current date alone when there is no next expiry', () => {
    render(
      <ExpirySelect
        current="2026-12-29"
        next={null}
        value="current"
        nextBlocked={null}
        onChange={vi.fn()}
      />,
    )
    expect(screen.getAllByRole('option').map((o) => o.textContent)).toEqual(['29/12/2026'])
  })
})
