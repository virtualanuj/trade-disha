import { fireEvent, render, screen } from '@testing-library/react'

import { asShowBias } from '../../lib/biasBar'
import { ChartBias } from './ChartBias'

describe('ChartBias (E75)', () => {
  it('is a checkbox that says when it is flipped', () => {
    const onChange = vi.fn()
    render(<ChartBias value onChange={onChange} />)
    const box = screen.getByRole('checkbox', { name: 'Bias' })
    expect(box).toBeChecked()
    fireEvent.click(box)
    expect(onChange.mock.calls).toEqual([[false]])
  })

  it('shows unchecked when off', () => {
    render(<ChartBias value={false} onChange={vi.fn()} />)
    expect(screen.getByRole('checkbox', { name: 'Bias' })).not.toBeChecked()
  })

  it('reads a stored choice back, on unless it was turned off', () => {
    expect(asShowBias(false)).toBe(false)
    expect(asShowBias(undefined)).toBe(true)
    expect(asShowBias('no')).toBe(true)
  })
})
