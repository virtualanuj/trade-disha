import { fireEvent, render, screen } from '@testing-library/react'

import { SidePanel, SideStrip } from './SidePanel'

describe('SidePanel', () => {
  it('shows its contents at the given width; hiding is left to the panel frame inside', () => {
    render(
      <SidePanel width={640}>
        <div>chain rows</div>
      </SidePanel>,
    )
    expect(screen.getByText('chain rows')).toBeInTheDocument()
    expect(screen.getByRole('complementary')).toHaveStyle({ width: '640px' })
    expect(screen.queryByRole('button')).not.toBeInTheDocument()
  })
})

describe('SideStrip', () => {
  it('offers each minimised panel by name, written down the strip', () => {
    const chain = vi.fn()
    const news = vi.fn()
    render(
      <SideStrip
        items={[
          { name: 'option chain', onShow: chain },
          { name: 'headlines', onShow: news },
        ]}
      />,
    )
    const show = screen.getByRole('button', { name: 'Show headlines' })
    expect(show).toHaveAttribute('aria-expanded', 'false')
    expect(show).toHaveTextContent('headlines')
    fireEvent.click(show)
    expect(news).toHaveBeenCalledTimes(1)
    expect(chain).not.toHaveBeenCalled()
  })

  it('is nothing while no panel is minimised', () => {
    const { container } = render(<SideStrip items={[]} />)
    expect(container).toBeEmptyDOMElement()
  })
})
