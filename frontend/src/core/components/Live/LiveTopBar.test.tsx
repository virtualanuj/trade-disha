import { act, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { resetMarketClock } from '../../lib/marketClock'
import { makeHealth } from '../../test/fixtures'

/** how often the bar itself was drawn */
const drawn = vi.hoisted(() => vi.fn())

vi.mock('../TopBar/TopBar', async (original) => {
  const real = await original<typeof import('../TopBar/TopBar')>()
  const TopBar: typeof real.TopBar = (props) => {
    drawn()
    return <real.TopBar {...props} />
  }
  return { ...real, TopBar }
})

const { LiveTopBar } = await import('./Live')

const WALL = 1_795_700_000_000

describe('LiveTopBar', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    vi.setSystemTime(WALL)
    resetMarketClock()
    drawn.mockClear()
  })
  afterEach(() => {
    vi.useRealTimers()
  })

  it('moves its clock and its feed age without drawing the rest of the bar again', () => {
    render(
      <LiveTopBar
        market={undefined}
        health={makeHealth()}
        ws="open"
        theme="dark"
        onToggleTheme={() => undefined}
      />,
    )
    const clock = () => screen.getByTestId('market-pill').textContent
    const before = clock()
    expect(screen.getByTestId('feed-pill')).toHaveTextContent('Feed')
    expect(drawn).toHaveBeenCalledTimes(1)
    act(() => {
      vi.advanceTimersByTime(3_000)
    })
    expect(clock()).not.toBe(before)
    expect(drawn).toHaveBeenCalledTimes(1) // the pages, the tools and the account stood still
  })
})
