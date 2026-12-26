import { fireEvent, render, screen } from '@testing-library/react'

import { socketFactory } from '../../test/socket'
import { DataDrawer } from './DataDrawer'

const storage = { usage: () => new Promise<never>(() => undefined), prune: vi.fn() }

describe('DataDrawer', () => {
  it('takes nearly the whole window, for the ticks’ many columns', () => {
    render(
      <DataDrawer onClose={vi.fn()} storage={storage} socketFactory={socketFactory().factory} />,
    )
    expect(screen.getByTestId('data-panel').className).toContain('96vw')
  })

  it('opens itself in a new tab from its header, and stays open here', () => {
    const onClose = vi.fn()
    render(
      <DataDrawer onClose={onClose} storage={storage} socketFactory={socketFactory().factory} />,
    )
    const link = screen.getByRole('link', { name: /Open in a new tab/ })
    expect(link).toHaveAttribute('href', '#data')
    expect(link).toHaveAttribute('target', '_blank')
    expect(link).toHaveAttribute('rel', 'noopener')
    link.addEventListener('click', (e) => {
      e.preventDefault() // no tab to open in a test
    })
    fireEvent.click(link)
    expect(onClose).not.toHaveBeenCalled()
  })
})
