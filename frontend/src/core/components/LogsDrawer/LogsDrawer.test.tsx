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
})
