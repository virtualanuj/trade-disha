import { act, fireEvent, render, screen } from '@testing-library/react'
import { beforeEach, describe, expect, it } from 'vitest'

import { useMarketStore } from '../../state/store'
import { stubFetch } from '../../test/fetch'
import { makeDisclaimer } from '../../test/fixtures'
import { Disclaimer } from './Disclaimer'

const waiting = makeDisclaimer({ accepted: false })
const show = (d: typeof waiting | null) => {
  act(() => {
    useMarketStore.setState({ disclaimer: d })
  })
}
const page = (onDecline = vi.fn()) => (
  <Disclaimer onDecline={onDecline}>
    <p>the page</p>
  </Disclaimer>
)
const box = () => screen.getByRole('checkbox', { name: 'I have read and accept this disclaimer' })
const accept = () => screen.getByRole('button', { name: 'Accept and continue' })

describe('Disclaimer', () => {
  beforeEach(() => {
    show(null)
  })

  it('leaves the page alone before the first hello and once accepted', () => {
    render(page())
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    show(makeDisclaimer())
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(screen.getByText('the page').closest('[inert]')).toBeNull()
  })

  it('covers the page, shows every point and starts at the box', () => {
    show(waiting)
    render(page())
    expect(screen.getByRole('dialog', { name: waiting.title })).toHaveAttribute(
      'aria-modal',
      'true',
    )
    const intro = screen.getByText(waiting.intro)
    const first = screen.getByText(waiting.points[0]?.title ?? '')
    expect(intro.compareDocumentPosition(first)).toBe(Node.DOCUMENT_POSITION_FOLLOWING)
    for (const { title, text } of waiting.points) {
      expect(screen.getByText(title)).toBeInTheDocument()
      expect(screen.getByText(text)).toBeInTheDocument()
    }
    expect(screen.getByText('the page').closest('[inert]')).not.toBeNull()
    expect(box()).toHaveFocus()
  })

  it('leaves the page in sight behind it', () => {
    show(waiting)
    render(page())
    const cover = screen.getByRole('dialog').parentElement
    expect(cover).toHaveClass('bg-black/50') // dimmed, not hidden
    expect(screen.getByRole('dialog')).toHaveClass('w-[67.5vw]')
  })

  it('can be turned down, ticked or not, and tells the server nothing', () => {
    const asked = stubFetch()
    const onDecline = vi.fn()
    show(waiting)
    render(page(onDecline))
    fireEvent.click(screen.getByRole('button', { name: 'I do not accept: close TradeDisha' }))
    expect(onDecline).toHaveBeenCalledOnce()
    expect(asked).toEqual([])
  })

  it('offers accepting beside the box, then not accepting', () => {
    show(waiting)
    render(page())
    expect(screen.getAllByRole('button').map((b) => b.textContent)).toEqual([
      'Accept and continue',
      'I do not accept: close TradeDisha',
    ])
    expect(accept().parentElement).toBe(box().closest('label')?.parentElement)
  })

  it('is accepted only once the box is ticked', async () => {
    const asked = stubFetch(makeDisclaimer())
    show(waiting)
    render(page())
    expect(accept()).toBeDisabled()
    fireEvent.click(box())
    fireEvent.click(accept())
    await act(async () => {
      await Promise.resolve()
    })
    expect(asked).toEqual([
      { method: 'POST', path: '/api/disclaimer/accept', body: { accepted: true } },
    ])
    await expect.poll(() => screen.queryByRole('dialog')).toBeNull()
  })

  it('stays, with the reason, when the server does not take it', async () => {
    stubFetch({ detail: 'the database is locked' }, 500)
    show(waiting)
    render(page())
    fireEvent.click(box())
    fireEvent.click(accept())
    expect(await screen.findByRole('alert')).toHaveTextContent('the database is locked')
    expect(screen.getByRole('dialog')).toBeInTheDocument()
    expect(accept()).toBeEnabled()
  })

  it('does not close on Escape', () => {
    show(waiting)
    render(page())
    fireEvent.keyDown(window, { key: 'Escape' })
    expect(screen.getByRole('dialog')).toBeInTheDocument()
  })

  it('asks afresh on a new day: the box is unticked', () => {
    show(waiting)
    render(page())
    fireEvent.click(box())
    expect(box()).toBeChecked()
    show({ ...waiting, day: '2026-12-26' })
    expect(box()).not.toBeChecked()
  })
})
