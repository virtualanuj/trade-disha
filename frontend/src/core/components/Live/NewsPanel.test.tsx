import { act, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { makeNews } from '../../test/fixtures'

/** how often the list of headlines was drawn */
const drawn = vi.hoisted(() => vi.fn())

vi.mock('../Headlines/Headlines', () => ({
  Headlines: () => {
    drawn()
    return <div data-testid="headlines" />
  },
}))

const { NewsPanel } = await import('./Live')

describe('NewsPanel', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    drawn.mockClear()
  })
  afterEach(() => {
    vi.useRealTimers()
  })

  it('reads the clock twice a minute: a headline’s age is its day and its hour', () => {
    render(
      <NewsPanel
        frame={{ id: 'news', minimised: false, onToggle: () => undefined }}
        news={makeNews()}
        seenTs={null}
      />,
    )
    expect(screen.getByTestId('headlines')).toBeInTheDocument()
    expect(drawn).toHaveBeenCalledTimes(1)
    act(() => {
      vi.advanceTimersByTime(29_000)
    })
    expect(drawn).toHaveBeenCalledTimes(1)
    act(() => {
      vi.advanceTimersByTime(2_000)
    })
    expect(drawn).toHaveBeenCalledTimes(2)
  })
})
