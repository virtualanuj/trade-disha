import { render, screen } from '@testing-library/react'

import type { PreOpenOut } from '../../types'
import { PreOpenNote } from './PreOpenNote'

const gap = { gap: -35.55, gap_pct: -0.14 }
const none = { gap: null, gap_pct: null }

describe('PreOpenNote', () => {
  it.each<['spot' | 'fut', PreOpenOut, string]>([
    ['spot', { state: 'waiting', ...none }, 'Pre-openwaiting for the first estimate'],
    ['spot', { state: 'estimate', ...gap }, 'Pre-open−35.55 (−0.14%)estimate, still changing'],
    ['spot', { state: 'settled', ...gap }, 'Pre-open−35.55 (−0.14%)expected open'],
    ['spot', { state: 'opened', ...gap }, 'Opened−35.55 (−0.14%)'],
    ['fut', { state: 'waiting', ...none }, 'Pre-openno auction price yet, last trade shown'],
    ['fut', { state: 'settled', ...gap }, 'Pre-open−35.55 (−0.14%)auction price'],
    ['fut', { state: 'opened', ...gap }, 'Opened−35.55 (−0.14%)'],
  ])('says of the %s, %o: %s', (of, reading, words) => {
    render(<PreOpenNote of={of} reading={reading} />)
    expect(screen.getByTestId(`pre-open-${of}`).textContent).toBe(words)
  })

  it('has GIFT Nifty beside it when there is a reading', () => {
    render(<PreOpenNote of="spot" reading={{ state: 'settled', ...gap }} gift={-0.09} />)
    expect(screen.getByTestId('pre-open-spot')).toHaveTextContent('GIFT Nifty −0.09% overnight')
  })

  it('shows nothing at any other time', () => {
    const { container } = render(<PreOpenNote of="spot" reading={null} gift={-0.09} />)
    expect(container).toBeEmptyDOMElement()
  })
})
