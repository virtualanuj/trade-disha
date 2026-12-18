import { fireEvent, render, screen } from '@testing-library/react'

import { asShowSessions } from '../../../../core/lib/sessions'
import { ChartSessions } from './ChartSessions'

describe('ChartSessions', () => {
  it('is a checkbox that says when it is flipped', () => {
    const onChange = vi.fn()
    render(<ChartSessions value onChange={onChange} />)
    const box = screen.getByRole('checkbox', { name: 'Sessions' })
    expect(box).toBeChecked()
    fireEvent.click(box)
    expect(onChange.mock.calls).toEqual([[false]])
  })

  it('shows unchecked when off', () => {
    render(<ChartSessions value={false} onChange={vi.fn()} />)
    expect(screen.getByRole('checkbox', { name: 'Sessions' })).not.toBeChecked()
  })

  it('reads a stored choice back, on unless it was turned off', () => {
    expect(asShowSessions(false)).toBe(false)
    expect(asShowSessions(true)).toBe(true)
    expect(asShowSessions(undefined)).toBe(true)
    expect(asShowSessions('no')).toBe(true)
  })
})
