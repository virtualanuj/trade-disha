import { fireEvent, render, screen } from '@testing-library/react'

import { socketFactory } from '../../test/socket'
import { LiveFeedsDrawer } from './LiveFeedsDrawer'

describe('LiveFeedsDrawer', () => {
  it('takes nearly the whole window, for the ticks’ many columns', () => {
    render(<LiveFeedsDrawer onClose={vi.fn()} socketFactory={socketFactory().factory} />)
    expect(screen.getByTestId('live-feeds-panel').className).toContain('96vw')
  })

  it('opens itself in a new tab from its header, and stays open here', () => {
    const onClose = vi.fn()
    render(<LiveFeedsDrawer onClose={onClose} socketFactory={socketFactory().factory} />)
    const link = screen.getByRole('link', { name: /Open in a new tab/ })
    expect(link).toHaveAttribute('href', '#feeds')
    expect(link).toHaveAttribute('target', '_blank')
    expect(link).toHaveAttribute('rel', 'noopener')
    link.addEventListener('click', (e) => {
      e.preventDefault() // no tab to open in a test
    })
    fireEvent.click(link)
    expect(onClose).not.toHaveBeenCalled()
  })
})
