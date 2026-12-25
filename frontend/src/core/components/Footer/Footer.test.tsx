import { render, screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { Footer } from './Footer'

describe('Footer', () => {
  it('names the author and links to the licence', () => {
    render(<Footer />)
    const footer = screen.getByRole('contentinfo')
    expect(footer).toHaveTextContent('TradeDisha by Anuj Jain')
    expect(
      within(footer).getByRole('link', { name: 'PolyForm Noncommercial 1.0.0' }),
    ).toHaveAttribute('href', 'https://polyformproject.org/licenses/noncommercial/1.0.0')
  })
})
