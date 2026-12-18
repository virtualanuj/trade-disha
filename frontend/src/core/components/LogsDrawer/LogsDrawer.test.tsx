import { fireEvent, render, screen } from '@testing-library/react'

import { LogsDrawer, type LogsApi } from './LogsDrawer'

const api: LogsApi = {
  logs: vi
    .fn()
    .mockResolvedValue({ path: 'data/logs/tradedisha-full.log', entries: [], more: false }),
  feedEvents: vi.fn().mockResolvedValue([]),
}

describe('LogsDrawer', () => {
  it('opens on the app log, and switches to the feed events', async () => {
    const onClose = vi.fn()
    render(<LogsDrawer onClose={onClose} api={api} />)
    expect(screen.getByRole('dialog', { name: 'Logs' })).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: 'App log' })).toHaveAttribute('aria-selected', 'true')
    expect(await screen.findByTestId('app-log')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('tab', { name: 'Feed events' }))
    expect(await screen.findByTestId('feed-events')).toBeInTheDocument()
    expect(screen.queryByTestId('app-log')).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Close logs' }))
    expect(onClose).toHaveBeenCalled()
  })

  it("keeps All apps across its tabs, and lists the app's packages", async () => {
    render(<LogsDrawer onClose={vi.fn()} api={api} packages={['core', 'bullion', 'ctrader']} />)
    await screen.findByTestId('app-log')
    expect(screen.getAllByRole('option').map((o) => o.textContent)).toEqual([
      'All packages',
      'core',
      'bullion',
      'ctrader',
    ])
    fireEvent.click(screen.getByRole('button', { name: 'All apps' }))
    fireEvent.click(screen.getByRole('tab', { name: 'Feed events' }))
    await screen.findByTestId('feed-events')
    expect(screen.getByRole('button', { name: 'All apps' })).toHaveAttribute('aria-pressed', 'true')
    await vi.waitFor(() => {
      expect(api.feedEvents).toHaveBeenLastCalledWith(true, true, expect.anything())
    })
  })
})
