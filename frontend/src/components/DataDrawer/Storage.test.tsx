import { fireEvent, render, screen } from '@testing-library/react'

import type { UsageOut } from '../../api/types'
import { Storage, type StorageApi } from './Storage'

const held: UsageOut = {
  db_bytes: 157_286_400,
  tick_rows: 2_100_000,
  tick_days: 3,
  oldest: '2026-11-11',
  newest: '2026-11-13',
  prune_rows: 0,
  prune_days: 0,
  prune_bytes_estimate: 0,
}
const preview: UsageOut = {
  ...held,
  prune_rows: 1_400_000,
  prune_days: 2,
  prune_bytes_estimate: 104_857_600,
}

function api(over: Partial<StorageApi> = {}): StorageApi {
  return {
    usage: vi.fn((until?: string) => Promise.resolve(until ? preview : held)),
    prune: vi.fn().mockResolvedValue({
      until_date: '2026-11-12',
      rows_deleted: 1_400_000,
      bytes_freed: 99_614_720,
    }),
    ...over,
  }
}

describe('Storage', () => {
  it('shows what is held, and reads it again on ↻', async () => {
    const a = api()
    render(<Storage api={a} />)
    const strip = screen.getByTestId('storage')
    expect(await screen.findByText('150 MB')).toBeInTheDocument()
    expect(strip).toHaveTextContent('Raw ticks 21,00,000')
    expect(strip).toHaveTextContent('Oldest 11/11/2026')
    expect(strip).toHaveTextContent('Newest 13/11/2026')
    expect(screen.queryByTestId('prune-form')).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Refresh the stored figures' }))
    await vi.waitFor(() => {
      expect(a.usage).toHaveBeenCalledTimes(2)
    })
  })

  it('previews, requires the date to be typed, then deletes', async () => {
    const a = api()
    render(<Storage api={a} />)
    await screen.findByText('150 MB')
    fireEvent.click(screen.getByRole('button', { name: 'Delete old ticks…' }))

    fireEvent.change(screen.getByLabelText('Up to and including'), {
      target: { value: '2026-11-12' },
    })
    const line = await screen.findByTestId('prune-preview')
    expect(line).toHaveTextContent('2 days, 14,00,000 ticks, about 100 MB')

    const del = screen.getByRole('button', { name: 'Delete ticks' })
    expect(del).toBeDisabled()
    const confirm = screen.getByLabelText('Type 12/11/2026 to confirm')
    fireEvent.change(confirm, { target: { value: '2026-11-12' } })
    expect(del).toBeDisabled() // the date must be typed as it is shown
    fireEvent.change(confirm, { target: { value: '12/11/2026' } })
    expect(del).toBeEnabled()
    fireEvent.click(del)

    expect(a.prune).toHaveBeenCalledWith('2026-11-12')
    expect(await screen.findByRole('status')).toHaveTextContent(
      'Deleted 14,00,000 ticks up to 12/11/2026',
    )
  })

  it('offers nothing to delete when no ticks fall in range', async () => {
    render(<Storage api={api({ usage: vi.fn().mockResolvedValue(held) })} />)
    fireEvent.click(screen.getByRole('button', { name: 'Delete old ticks…' }))
    fireEvent.change(screen.getByLabelText('Up to and including'), {
      target: { value: '2026-11-01' },
    })
    expect(await screen.findByTestId('prune-preview')).toHaveTextContent(
      'No ticks on or before 01/11/2026',
    )
    expect(screen.queryByRole('button', { name: 'Delete ticks' })).not.toBeInTheDocument()
  })
})
