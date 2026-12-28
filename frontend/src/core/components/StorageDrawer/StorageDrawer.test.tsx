import { fireEvent, render, screen, within } from '@testing-library/react'

import type { DiskOut, StoreUsageOut, UsageOut } from '../../api/types'
import { StorageDrawer, type StorageApi } from './StorageDrawer'

function store(id: string, label: string, over: Partial<StoreUsageOut> = {}): StoreUsageOut {
  return {
    id,
    label,
    market: id,
    rows: 1_050_000,
    days: 3,
    oldest: '2026-11-11',
    newest: '2026-11-13',
    prune_rows: 0,
    prune_days: 0,
    prune_bytes_estimate: 0,
    kept: [],
    ...over,
  }
}

const MB = 1_048_576
const onDisk: DiskOut = {
  folder: '/home/data',
  total_bytes: 4000 * MB,
  data_bytes: 308 * MB,
  app_bytes: 122 * MB,
  other_bytes: 3570 * MB,
  free_bytes: 900 * MB,
  data: [
    { id: 'books', bytes: 11 * MB },
    { id: 'recorded', bytes: 51 * MB },
    { id: 'day_files', bytes: 224 * MB },
    { id: 'backups', bytes: 22 * MB },
  ],
  app: [
    { id: 'program', bytes: 100 * MB },
    { id: 'broker_files', bytes: 20 * MB },
    { id: 'logs', bytes: 2 * MB },
  ],
  other: [
    { name: 'before-split', bytes: 3000 * MB, items: 1 },
    { name: null, bytes: 570 * MB, items: 3 },
  ],
}

const held: UsageOut = {
  db_bytes: 157_286_400,
  day_files_bytes: 20_971_520,
  tick_rows: 2_100_000,
  tick_days: 3,
  oldest: '2026-11-11',
  newest: '2026-11-13',
  prune_rows: 0,
  prune_days: 0,
  prune_bytes_estimate: 0,
  stores: [store('bullion', 'MCX bullion ticks'), store('macro', 'Macro ticks')],
}
const preview: UsageOut = {
  ...held,
  prune_rows: 1_400_000,
  prune_days: 2,
  prune_bytes_estimate: 104_857_600,
  stores: [
    store('bullion', 'MCX bullion ticks', {
      prune_rows: 700_000,
      prune_days: 2,
      kept: [{ market: 'macro', rows: 12_340 }],
    }),
    store('macro', 'Macro ticks', { prune_rows: 700_000, prune_days: 2 }),
  ],
}

function api(over: Partial<StorageApi> = {}): StorageApi {
  return {
    disk: vi.fn().mockResolvedValue(onDisk),
    usage: vi.fn((until?: string) => Promise.resolve(until ? preview : held)),
    prune: vi.fn().mockResolvedValue({
      until_date: '2026-11-12',
      stores: ['bullion', 'macro'],
      rows_deleted: 1_400_000,
      bytes_freed: 99_614_720,
      files_removed: ['mcx-instruments-2026-11-11.json.gz'],
    }),
    ...over,
  }
}

describe('StorageDrawer', () => {
  it('shows your data, the app’s files and the others, which add up to what is on disk', async () => {
    render(<StorageDrawer onClose={vi.fn()} api={api()} />)
    const disk = screen.getByTestId('disk')
    const mine = within(await within(disk).findByRole('table', { name: 'Your data' }))
    const app = within(within(disk).getByRole('table', { name: 'App files' }))
    expect(disk).toHaveTextContent(
      'Total3.91 GB=Your data308 MB+App files122 MB+Other files3.49 GB',
    )
    expect(disk).toHaveTextContent('Disk free 900 MB')
    expect(disk).toHaveTextContent('/home/data')
    expect(mine.getByText('Earlier days').closest('tr')).toHaveTextContent('224 MB')
    expect(mine.getByText('Total').closest('tr')).toHaveTextContent('308 MB')
    expect(app.getByText('The app itself').closest('tr')).toHaveTextContent('100 MB')
    expect(app.getByText('Logs').closest('tr')).toHaveTextContent('2.0 MB')
    expect(app.getByText('Total').closest('tr')).toHaveTextContent('122 MB')
    const other = within(within(disk).getByRole('table', { name: /Other files/ }))
    expect(other.getByText('before-split')).toBeInTheDocument()
    expect(other.getByText('3 smaller items')).toBeInTheDocument()
    expect(other.getByText('Total').closest('tr')).toHaveTextContent('3.49 GB')
  })

  it('shows the ticks of each store and together, and reads everything again on ↻', async () => {
    const a = api()
    render(<StorageDrawer onClose={vi.fn()} api={a} />)
    const ticks = screen.getByTestId('stored-ticks')
    expect(ticks).toHaveTextContent('Counting…')
    const all = await within(ticks).findByText('All together')
    expect(ticks).not.toHaveTextContent('Counting…')
    expect(all.closest('tr')).toHaveTextContent('21,00,000311/11/202613/11/2026')
    expect(within(ticks).getByText('MCX bullion ticks').closest('tr')).toHaveTextContent(
      '10,50,000',
    )
    expect(screen.queryByTestId('prune-form')).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Refresh the stored figures' }))
    await vi.waitFor(() => {
      expect(a.usage).toHaveBeenCalledTimes(2)
      expect(a.disk).toHaveBeenCalledTimes(2)
    })
  })

  it('says which part could not be read, keeps the other, and reads it again on ↻', async () => {
    const usage = vi
      .fn()
      .mockRejectedValueOnce(new Error('/api/data/usage 500'))
      .mockResolvedValue(held)
    render(<StorageDrawer onClose={vi.fn()} api={api({ usage })} />)
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Could not read the ticks: /api/data/usage 500',
    )
    expect(await screen.findByText('before-split')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Refresh the stored figures' }))
    expect(await screen.findByText('All together')).toBeInTheDocument()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('says so when the disk cannot be read', async () => {
    const disk = vi.fn().mockRejectedValue(new Error('/api/data/disk 500'))
    render(<StorageDrawer onClose={vi.fn()} api={api({ disk })} />)
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Could not read the disk: /api/data/disk 500',
    )
    expect(await screen.findByText('All together')).toBeInTheDocument()
  })

  it('says so when what would be deleted cannot be counted', async () => {
    const usage = vi.fn((until?: string) =>
      until ? Promise.reject(new Error('/api/data/usage 500')) : Promise.resolve(held),
    )
    render(<StorageDrawer onClose={vi.fn()} api={api({ usage })} />)
    fireEvent.click(screen.getByRole('button', { name: 'Delete old ticks…' }))
    fireEvent.change(screen.getByLabelText('Up to and including'), {
      target: { value: '2026-11-12' },
    })
    expect(await screen.findByRole('alert')).toHaveTextContent('what would be deleted')
    expect(screen.queryByRole('button', { name: 'Delete ticks' })).not.toBeInTheDocument()
  })

  it('previews, requires the date to be typed, then deletes', async () => {
    const a = api()
    render(<StorageDrawer onClose={vi.fn()} api={a} />)
    await screen.findByText('All together')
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

    expect(a.prune).toHaveBeenCalledWith('2026-11-12', ['bullion', 'macro'])
    const done = await screen.findByRole('status')
    expect(done).toHaveTextContent('Deleted 14,00,000 ticks up to 12/11/2026')
    expect(done).toHaveTextContent('Instrument files removed: mcx-instruments-2026-11-11.json.gz')
    expect(a.disk).toHaveBeenCalledTimes(2) // the sizes are read again
  })

  it('says it is counting until the figures for the chosen date are in', async () => {
    let answer: (u: UsageOut) => void = () => undefined
    const a = api({
      usage: vi.fn((until?: string) =>
        until
          ? new Promise<UsageOut>((resolve) => {
              answer = resolve
            })
          : Promise.resolve(held),
      ),
    })
    render(<StorageDrawer onClose={vi.fn()} api={a} />)
    await screen.findByText('All together')
    fireEvent.click(screen.getByRole('button', { name: 'Delete old ticks…' }))
    fireEvent.change(screen.getByLabelText('Up to and including'), {
      target: { value: '2026-11-12' },
    })
    expect(screen.getByTestId('prune-preview')).toHaveTextContent('Counting…')
    expect(screen.queryByLabelText('Type 12/11/2026 to confirm')).not.toBeInTheDocument()
    answer(preview)
    expect(await screen.findByText(/This deletes/)).toBeInTheDocument()
    expect(screen.getByLabelText('Type 12/11/2026 to confirm')).toBeInTheDocument()
  })

  it('counts, not asks for a store, when the date is picked before the stores are in', async () => {
    const answers: ((u: UsageOut) => void)[] = []
    const a = api({
      usage: vi.fn(
        () =>
          new Promise<UsageOut>((resolve) => {
            answers.push(resolve)
          }),
      ),
    })
    render(<StorageDrawer onClose={vi.fn()} api={a} />)
    fireEvent.click(screen.getByRole('button', { name: 'Delete old ticks…' }))
    fireEvent.change(screen.getByLabelText('Up to and including'), {
      target: { value: '2026-11-12' },
    })
    expect(screen.getByTestId('prune-preview')).toHaveTextContent('Counting…')
    answers.at(-1)?.(preview)
    expect(await screen.findByText(/This deletes/)).toBeInTheDocument()
  })

  it('lists the stores with tick boxes and says what another market still needs', async () => {
    const a = api()
    render(<StorageDrawer onClose={vi.fn()} api={a} />)
    await screen.findByText('All together')
    fireEvent.click(screen.getByRole('button', { name: 'Delete old ticks…' }))
    const stores = screen.getByTestId('stores')
    expect(stores).toHaveTextContent('MCX bullion ticks10,50,000 · 3 days · 11/11/2026–13/11/2026')
    fireEvent.change(screen.getByLabelText('Up to and including'), {
      target: { value: '2026-11-12' },
    })
    expect(await screen.findByTestId('kept')).toHaveTextContent(
      'MCX bullion ticks: 12,340 rows kept: still needed by macro',
    )

    fireEvent.click(screen.getByRole('checkbox', { name: /Macro ticks/ }))
    await vi.waitFor(() => {
      expect(a.usage).toHaveBeenLastCalledWith('2026-11-12', expect.anything(), ['bullion'])
    })
    fireEvent.change(await screen.findByLabelText('Type 12/11/2026 to confirm'), {
      target: { value: '12/11/2026' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Delete ticks' }))
    expect(a.prune).toHaveBeenCalledWith('2026-11-12', ['bullion'])
  })

  it('deletes nothing with every store unticked', async () => {
    render(<StorageDrawer onClose={vi.fn()} api={api()} />)
    await screen.findByText('All together')
    fireEvent.click(screen.getByRole('button', { name: 'Delete old ticks…' }))
    for (const box of screen.getAllByRole('checkbox')) fireEvent.click(box)
    fireEvent.change(screen.getByLabelText('Up to and including'), {
      target: { value: '2026-11-12' },
    })
    expect(await screen.findByTestId('prune-preview')).toHaveTextContent(
      'Tick a store to delete from.',
    )
    expect(screen.queryByRole('button', { name: 'Delete ticks' })).not.toBeInTheDocument()
  })

  it('offers nothing to delete when no ticks fall in range', async () => {
    render(
      <StorageDrawer onClose={vi.fn()} api={api({ usage: vi.fn().mockResolvedValue(held) })} />,
    )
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
