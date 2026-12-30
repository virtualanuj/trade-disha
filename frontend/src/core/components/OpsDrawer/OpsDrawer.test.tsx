import { render, screen } from '@testing-library/react'

import type { BackupReason, MoveReason } from '../../api/types'
import { makeAlert, makeBackupFailed } from '../../test/fixtures'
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

  it('says a backup of the books failed, how old the newest one is, and when it is tried again', () => {
    render(<OpsDrawer alerts={[]} backup={makeBackupFailed()} onClose={vi.fn()} />)
    const alert = screen.getByTestId('ops-alert')
    expect(alert).toHaveTextContent('The books were not backed up: the disk is full')
    expect(alert).toHaveTextContent(
      'Free some space on the disk that holds /home/data/backups (1.0 MB was free).',
    )
    expect(alert).toHaveTextContent('The newest backup is from 28/12/2026 07:05:00')
    expect(alert).toHaveTextContent('Failed 28/12/2026 08:05:00')
    expect(alert).toHaveTextContent('tries again after 28/12/2026 09:05:00')
    expect(alert).toHaveTextContent('OperationalError: database or disk is full')
    expect(screen.queryByText('No alerts.')).not.toBeInTheDocument()
  })

  it.each<[BackupReason, string]>([
    ['not_writable', 'Let the app write to /home/data/backups'],
    ['damaged', 'The books themselves may be damaged: keep the backups there are'],
    ['one_file', 'Stop the app and divide the database with make split'],
    ['other', 'Admin → Logs has the details'],
  ])('says what to do about the backup when the reason is %s', (reason, todo) => {
    render(<OpsDrawer alerts={[]} backup={makeBackupFailed({ reason })} onClose={vi.fn()} />)
    expect(screen.getByTestId('ops-alert')).toHaveTextContent(todo)
  })

  it('says there is no backup at all, beside what else there is to see to', () => {
    const backup = makeBackupFailed({ newest_ms: null })
    render(<OpsDrawer alerts={[makeAlert()]} backup={backup} onClose={vi.fn()} />)
    const [books, move] = screen.getAllByTestId('ops-alert')
    expect(books).toHaveTextContent('There is no backup in that folder yet')
    expect(move).toHaveTextContent('Earlier market data was not moved')
  })

  it('shows a move that failed as a whole without a day', () => {
    const failed = [{ day: null, table: null, error: 'the copy ended with 1' }]
    render(<OpsDrawer alerts={[makeAlert({ reason: 'stopped', failed })]} onClose={vi.fn()} />)
    expect(screen.getByText('the whole move')).toBeInTheDocument()
    expect(screen.getByText('the copy ended with 1')).toBeInTheDocument()
  })
})
