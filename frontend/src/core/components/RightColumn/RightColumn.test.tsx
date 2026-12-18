import { fireEvent, render, screen, within } from '@testing-library/react'
import type { ComponentProps } from 'react'

import { RightColumn } from './RightColumn'

type Props = ComponentProps<typeof RightColumn>

function setup(over: Partial<Props> = {}) {
  const props: Props = {
    chain: <div>chain rows</div>,
    chainName: 'option chain',
    chainMinimised: false,
    news: <div>headline rows</div>,
    newsMinimised: false,
    onOpen: vi.fn(),
    width: 640,
    onWidth: vi.fn(),
    newsHeight: 280,
    onNewsHeight: vi.fn(),
    ...over,
  }
  render(<RightColumn {...props} />)
  return props
}

const slot = (name: 'chain' | 'news') => screen.getByTestId(`right-${name}`)
const strip = () => screen.queryByRole('navigation', { name: 'Minimised panels' })
const theStrip = () => screen.getByRole('navigation', { name: 'Minimised panels' })

describe('RightColumn', () => {
  it('both expanded: chain fills, headlines below at their height, with both dividers', () => {
    setup()
    expect(screen.getByText('chain rows')).toBeInTheDocument()
    expect(screen.getByText('headline rows')).toBeInTheDocument()
    expect(slot('chain')).toHaveAttribute('data-fill', 'true')
    expect(slot('news')).not.toHaveAttribute('data-fill')
    expect(slot('news')).toHaveStyle({ height: '280px' })
    expect(screen.getByRole('separator', { name: 'Headlines height' })).toBeInTheDocument()
    expect(screen.getByRole('separator', { name: 'Option chain width' })).toBeInTheDocument()
    expect(screen.getByTestId('right-column')).toHaveStyle({ width: '640px' })
    expect(strip()).toBeNull()
  })

  it('dragging the headlines divider down makes the headlines shorter', () => {
    const props = setup()
    const sep = screen.getByRole('separator', { name: 'Headlines height' })
    fireEvent.keyDown(sep, { key: 'ArrowDown' })
    expect(props.onNewsHeight).toHaveBeenCalledWith(expect.any(Number))
    const [h] = (props.onNewsHeight as ReturnType<typeof vi.fn>).mock.calls[0] as [number]
    expect(h).toBeLessThan(280)
  })

  it('chain minimised: the headlines fill the column, the chain waits in the strip', () => {
    const props = setup({ chainMinimised: true })
    expect(screen.queryByTestId('right-chain')).toBeNull()
    expect(slot('news')).toHaveAttribute('data-fill', 'true')
    expect(screen.queryByRole('separator', { name: 'Headlines height' })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Show option chain' }))
    expect(props.onOpen).toHaveBeenCalledWith('chain')
  })

  it('headlines minimised (E72): the chain fills, the headlines wait in the strip', () => {
    const props = setup({ newsMinimised: true })
    expect(slot('chain')).toHaveAttribute('data-fill', 'true')
    expect(screen.queryByTestId('right-news')).toBeNull()
    expect(screen.queryByText('headline rows')).toBeNull()
    expect(screen.queryByRole('separator', { name: 'Headlines height' })).toBeNull()
    const show = within(theStrip()).getByRole('button', { name: 'Show headlines' })
    expect(show).toHaveAttribute('aria-expanded', 'false')
    fireEvent.click(show)
    expect(props.onOpen).toHaveBeenCalledWith('news')
  })

  it('both minimised: only the strip, a button for each, chain first', () => {
    const props = setup({ chainMinimised: true, newsMinimised: true })
    expect(screen.queryByText('chain rows')).toBeNull()
    expect(screen.queryByText('headline rows')).toBeNull()
    expect(screen.queryByRole('separator')).toBeNull()
    expect(screen.queryByTestId('right-column')).toBeNull()
    const buttons = within(theStrip()).getAllByRole('button')
    expect(buttons.map((b) => b.getAttribute('aria-label'))).toEqual([
      'Show option chain',
      'Show headlines',
    ])
    fireEvent.click(within(theStrip()).getByRole('button', { name: 'Show headlines' }))
    expect(props.onOpen).toHaveBeenCalledWith('news')
  })

  it('names the MCX options on a metal tab', () => {
    setup({ chainName: 'MCX options', chainMinimised: true })
    expect(screen.getByRole('button', { name: 'Show MCX options' })).toBeInTheDocument()
  })

  it('no chain: headlines alone, filling the column', () => {
    setup({ chain: null, chainMinimised: true })
    expect(screen.queryByTestId('right-chain')).toBeNull()
    expect(slot('news')).toHaveAttribute('data-fill', 'true')
    expect(screen.getByRole('separator', { name: 'Option chain width' })).toBeInTheDocument()
    expect(strip()).toBeNull() // no chain to show
  })
})
