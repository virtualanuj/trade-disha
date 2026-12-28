import { render, screen } from '@testing-library/react'

import type { MoveReason } from '../../api/types'
import { makeAlert } from '../../test/fixtures'
import { OpsDrawer } from './OpsDrawer'

describe('OpsDrawer', () => {
  it('says there are no alerts when there are none', () => {
    render(<OpsDrawer alerts={[]} onClose={vi.fn()} />)
    expect(screen.getByRole('dialog', { name: 'Ops' })).toHaveTextContent('No alerts.')
  })

  it('says a full disk needs space, what was not moved, and when it is tried again', () => {
    render(<OpsDrawer alerts={[makeAlert()]} onClose={vi.fn()} />)
    const alert = screen.getByTestId('ops-alert')
    expect(alert).toHaveTextContent('The disk is full')
    expect(alert).toHaveTextContent(
      'Free some space on the disk that holds /home/data/live.days (1.0 MB was free).',
    )
    expect(alert).toHaveTextContent('It is safe in the database')
    expect(alert).toHaveTextContent('Failed 28/12/2026 08:05:00')
    expect(alert).toHaveTextContent('tries again after 28/12/2026 08:35:00')
    expect(screen.getByText('26/12/2026')).toBeInTheDocument()
    expect(screen.getByText('ticks')).toBeInTheDocument()
  })

  it.each<[MoveReason, string]>([
    ['not_writable', 'Let the app write to /home/data/live.days'],
    ['memory', 'Raise TRADEDISHA_DAY_FILES_MEMORY_MB'],
    ['stopped', 'Check that the machine has memory free'],
    ['other', 'Admin → Logs has the details'],
  ])('says what to do when the reason is %s', (reason, todo) => {
    render(<OpsDrawer alerts={[makeAlert({ reason })]} onClose={vi.fn()} />)
    expect(screen.getByTestId('ops-alert')).toHaveTextContent(todo)
  })

  it('gives a file that did not match as information', () => {
    const alert = makeAlert({ level: 'info', reason: 'mismatch' })
    render(<OpsDrawer alerts={[alert]} onClose={vi.fn()} />)
    expect(screen.queryByTestId('ops-alert')).not.toBeInTheDocument()
    expect(screen.getByTestId('ops-info')).toHaveTextContent(
      "Info: A day's file did not match the databaseNothing to do yet.",
    )
  })

  it('gives a move that went well as information, with what it moved', () => {
    const at_ms = Date.UTC(2026, 11, 28, 2, 35)
    const moved = [{ day: '2026-12-26', table: 'ticks', rows: 50 }]
    render(<OpsDrawer alerts={[]} done={{ at_ms, moved }} onClose={vi.fn()} />)
    const info = screen.getByTestId('ops-info')
    expect(info).toHaveTextContent('Info: Earlier market data moved')
    expect(info).toHaveTextContent('28/12/2026 08:05:00')
    expect(info).toHaveTextContent('26/12/2026ticks50')
    expect(screen.queryByText('No alerts.')).not.toBeInTheDocument()
  })

  it('shows a move that failed as a whole without a day', () => {
    const failed = [{ day: null, table: null, error: 'the copy ended with 1' }]
    render(<OpsDrawer alerts={[makeAlert({ reason: 'stopped', failed })]} onClose={vi.fn()} />)
    expect(screen.getByText('the whole move')).toBeInTheDocument()
    expect(screen.getByText('the copy ended with 1')).toBeInTheDocument()
  })
})
