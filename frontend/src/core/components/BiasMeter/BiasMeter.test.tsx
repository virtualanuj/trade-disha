import { render, screen } from '@testing-library/react'

import { labelColour } from '../../lib/format'
import { makeBias } from '../../test/fixtures'
import { BiasMeter } from './BiasMeter'

const bias = makeBias()

describe('BiasMeter', () => {
  it('shows strength, label and a meter value', () => {
    render(<BiasMeter bias={bias} />)
    expect(screen.getByTestId('bias-meter')).toHaveTextContent('62 Bullish')
    expect(screen.getByRole('meter')).toHaveAttribute('aria-valuenow', '62')
  })
  it('renders a waiting state without bias', () => {
    render(<BiasMeter bias={undefined} />)
    expect(screen.getByTestId('bias-meter')).toHaveTextContent('waiting for first minute')
  })
  it('maps labels to colours', () => {
    expect(labelColour('Bullish')).toBe('text-bull')
    expect(labelColour('Bearish')).toBe('text-bear')
    expect(labelColour(undefined)).toBe('text-neutral')
  })
})

describe('the neutral band', () => {
  it('is drawn at the band it is given, centred on zero', () => {
    render(<BiasMeter bias={bias} band={0.3} />)
    const drawn = screen.getByTestId('neutral-band')
    expect(drawn.style.left).toBe('35%')
    expect(drawn.style.width).toBe('30%')
  })
})
