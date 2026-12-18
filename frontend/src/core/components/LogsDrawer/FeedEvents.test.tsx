import { fireEvent, render, screen } from '@testing-library/react'

import type { FeedEventOut } from '../../api/types'
import { FeedEvents, type FeedEventsApi } from './FeedEvents'

// 11/12/2026 14:31:57 IST, and the last tick 14:23:01
const END = Date.UTC(2026, 11, 11, 9, 1, 57)
const FROM = Date.UTC(2026, 11, 11, 8, 53, 1)

function event(over: Partial<FeedEventOut>): FeedEventOut {
  return {
    t: END,
    kind: 'gap',
    label: 'NSE feed silent',
    detail: '',
    source: 'nse',
    app: 'full',
    market: 'NSE',
    from_ms: FROM,
    duration_ms: 536_066,
    ended: 'feed_back',
    asleep: false,
    problem: true,
    ...over,
  }
}

const problems: FeedEventOut[] = [
  event({ asleep: true }),
  event({
    t: END - 600_000,
    label: 'MCX feed silent',
    source: 'bullion',
    market: 'MCX',
    from_ms: END - 700_000,
    duration_ms: 100_000,
    ended: 'market_closed',
  }),
  event({ t: END - 900_000, ended: null, duration_ms: null }),
  event({
    t: END - 1_000_000,
    kind: 'logout',
    label: 'Logged out',
    source: 'upstox',
    market: null,
    from_ms: null,
    duration_ms: null,
    ended: null,
    detail: 'socket closed until the next login',
  }),
]
const routine: FeedEventOut = event({
  t: END + 1_000,
  kind: 'session_start',
  label: 'Feed started',
  source: 'core',
  market: null,
  from_ms: null,
  duration_ms: null,
  ended: null,
  problem: false,
  detail: 'provider=upstox keys=197',
})

function api(): FeedEventsApi & { feedEvents: ReturnType<typeof vi.fn> } {
  return {
    feedEvents: vi.fn((onlyProblems: boolean) =>
      Promise.resolve(onlyProblems ? problems : [routine, ...problems]),
    ),
  }
}

describe('FeedEvents', () => {
  it('shows each gap as one line: the market, how long, from when, how it ended', async () => {
    render(<FeedEvents api={api()} />)
    const rows = await screen.findAllByTestId('feed-event')
    expect(rows).toHaveLength(4)
    expect(rows[0]).toHaveTextContent('11/12/2026 14:31:57')
    expect(rows[0]).toHaveTextContent('NSE feed silent')
    expect(rows[0]).toHaveTextContent('8m from 14:23:01 until the feed came back')
    expect(rows[0]).toHaveTextContent('the app was not running: the computer was probably asleep')
    expect(rows[1]).toHaveTextContent('MCX feed silent')
    expect(rows[1]).toHaveTextContent('until the market closed')
    expect(rows[1]).not.toHaveTextContent('asleep')
    expect(rows[2]).toHaveTextContent('still silent')
    expect(rows[3]).toHaveTextContent('Logged out')
    expect(rows[3]).toHaveTextContent('socket closed until the next login')
  })

  it('sums the gaps it shows, and those while the app was not running', async () => {
    render(<FeedEvents api={api()} />)
    expect(await screen.findByTestId('feed-events-status')).toHaveTextContent(
      '3 gaps · 10m silent · 1 while the app was not running',
    )
  })

  it('shows every event on All, and problems again on Problems', async () => {
    const a = api()
    render(<FeedEvents api={a} />)
    await screen.findAllByTestId('feed-event')
    expect(a.feedEvents).toHaveBeenLastCalledWith(true, false, expect.anything())
    fireEvent.click(screen.getByRole('button', { name: 'All events' }))
    expect(await screen.findByText('Feed started')).toBeInTheDocument()
    expect(a.feedEvents).toHaveBeenLastCalledWith(false, false, expect.anything())
    expect(screen.getByText('provider=upstox keys=197')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Problems' }))
    await vi.waitFor(() => {
      expect(screen.queryByText('Feed started')).not.toBeInTheDocument()
    })
  })

  it('shows each kind as its package names it', async () => {
    const next = event({
      kind: 'next_chain',
      label: "Next expiry's strikes added",
      source: 'nse',
      market: null,
      from_ms: null,
      duration_ms: null,
      ended: null,
      problem: false,
      detail: 'NIFTY next +42 -0',
    })
    render(<FeedEvents api={{ feedEvents: vi.fn().mockResolvedValue([next]) }} />)
    const [row] = await screen.findAllByTestId('feed-event')
    expect(row).toHaveTextContent("Next expiry's strikes added")
    expect(row).toHaveTextContent('NIFTY next +42 -0')
  })

  it("reads every app's events with All apps, and shows which app wrote each", async () => {
    const a = api()
    const onAllApps = vi.fn()
    const { rerender } = render(<FeedEvents api={a} onAllApps={onAllApps} />)
    await screen.findAllByTestId('feed-event')
    expect(screen.queryByRole('columnheader', { name: 'app' })).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'All apps' }))
    expect(onAllApps).toHaveBeenCalledWith(true)

    a.feedEvents.mockResolvedValue([event({ app: 'bullion' }), event({ app: null })])
    rerender(<FeedEvents api={a} allApps onAllApps={onAllApps} />)
    await vi.waitFor(() => {
      expect(a.feedEvents).toHaveBeenLastCalledWith(true, true, expect.anything())
    })
    expect(screen.getByRole('columnheader', { name: 'app' })).toBeInTheDocument()
    await vi.waitFor(() => {
      expect(screen.getAllByTestId('feed-event')).toHaveLength(2)
    })
    const rows = screen.getAllByTestId('feed-event')
    expect(rows[0]).toHaveTextContent('bullion')
    // written before events had an app
    expect(rows[1]).toHaveTextContent('—')
  })

  it('says so when there is nothing to show', async () => {
    render(<FeedEvents api={{ feedEvents: vi.fn().mockResolvedValue([]) }} />)
    expect(await screen.findByText('No feed problems recorded.')).toBeInTheDocument()
  })
})
