import { fireEvent, render, screen, within } from '@testing-library/react'

import type { SpotLogin, OpsAlertOut, ParametersOut } from '../../api/types'
import { APP } from '../../../apps/full'
import { makeAlert, makeAppInfo, makeBackupFailed, makeHealth } from '../../test/fixtures'
import { FakeSocket } from '../../test/socket'
import { fetchApp } from '../../api/client'
import { AdminMenu } from './AdminMenu'

vi.mock('../../api/client', async (importOriginal) => {
  const real = await importOriginal<typeof import('../../api/client')>()
  return {
    ...real,
    fetchParameterSchema: vi.fn().mockResolvedValue([]),
    fetchApp: vi.fn(),
    fetchDisk: vi.fn().mockResolvedValue({
      folder: '/home/data',
      total_bytes: 1_048_576,
      data_bytes: 1_048_576,
      app_bytes: 0,
      other_bytes: 0,
      free_bytes: null,
      data: [{ id: 'books', bytes: 1_048_576 }],
      app: [],
      other: [],
    }),
    fetchUsage: vi.fn().mockResolvedValue({
      db_bytes: 1_048_576,
      day_files_bytes: 0,
      tick_rows: 10,
      tick_days: 1,
      oldest: '2026-12-10',
      newest: '2026-12-10',
      prune_rows: 0,
      prune_days: 0,
      prune_bytes_estimate: 0,
      stores: [],
    }),
    fetchLogs: vi.fn().mockResolvedValue({
      path: 'data/logs/tradedisha-full.log',
      entries: [],
      more: false,
    }),
  }
})
// the cTrader entry is its connector's (the full app's list): its drawer reads its own API
vi.mock('../../../connectors/ctrader/api', () => ({
  saveCtrader: vi.fn(),
  refreshCtrader: vi.fn(),
  forgetCtrader: vi.fn(),
  fetchCtrader: vi.fn().mockResolvedValue({
    state: 'missing',
    host: 'demo',
    client_id: 'app-id',
    client_secret: '••••cret',
    access_token: null,
    refresh_token: null,
    expires_at: null,
    saved_at: null,
    source: null,
    streaming: false,
    connected: false,
    rejected: false,
    error: null,
    reconnects: 0,
    account_id: null,
    broker: null,
    scope: null,
    missing: [],
    symbols: [],
  }),
}))

const params: ParametersOut = {
  version: 7,
  tag: 'wider stop',
  created_ts: 0,
  params: {},
  sections: [],
}

describe('AdminMenu', () => {
  beforeEach(() => {
    vi.stubGlobal('WebSocket', FakeSocket)
  })
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  function setup(parameters: ParametersOut | null = params, ctrader: SpotLogin = 'valid') {
    render(
      <AdminMenu
        parameters={parameters}
        effectiveFrom={null}
        onSaved={vi.fn()}
        tools={APP.connectors.flatMap((c) => c.tools)}
        health={makeHealth({ ctrader })}
      />,
    )
    return screen.getByRole('button', { name: 'Admin' })
  }

  it('is a plain Admin button whose menu holds Config, Live Feeds, Storage, Logs, Latency, Ops, App, Upstox and cTrader', () => {
    const button = setup()
    expect(button).toHaveTextContent(/^Admin$/)
    expect(screen.queryByRole('menu')).not.toBeInTheDocument()
    fireEvent.click(button)
    expect(button).toHaveAttribute('aria-expanded', 'true')
    const items = screen.getAllByRole('menuitem')
    expect(items.map((i) => i.textContent)).toEqual([
      'Config',
      'Live Feeds',
      'Storage',
      'Logs',
      'Latency',
      'Ops',
      'App',
      'Upstox',
      'cTrader',
    ])
    expect(screen.queryByRole('menuitemcheckbox')).not.toBeInTheDocument()
  })

  it('opens the Latency pane, and the menu closes', async () => {
    fireEvent.click(setup())
    fireEvent.click(screen.getByRole('menuitem', { name: 'Latency' }))
    expect(screen.queryByRole('menu')).not.toBeInTheDocument()
    expect(await screen.findByRole('dialog', { name: 'Latency' })).toBeInTheDocument()
  })

  it('opens the Config drawer, and the menu closes', async () => {
    fireEvent.click(setup())
    fireEvent.click(screen.getByRole('menuitem', { name: 'Config' }))
    expect(screen.queryByRole('menu')).not.toBeInTheDocument()
    expect(await screen.findByRole('dialog', { name: 'Config' })).toHaveTextContent(
      'in force: v7 wider stop',
    )
    fireEvent.click(screen.getByRole('button', { name: 'Close config' }))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })

  it('opens the Live Feeds drawer with both feeds', async () => {
    fireEvent.click(setup())
    fireEvent.click(screen.getByRole('menuitem', { name: 'Live Feeds' }))
    const drawer = await screen.findByRole('dialog', { name: 'Live Feeds' })
    expect(screen.getByRole('tab', { name: 'Broker ticks' })).toHaveAttribute(
      'aria-selected',
      'true',
    )
    expect(drawer).toContainElement(screen.getByTestId('broker-ticks'))
    fireEvent.click(screen.getByRole('tab', { name: 'Sent to browser' }))
    expect(screen.getByTestId('sent-frames')).toBeInTheDocument()
    expect(screen.queryByTestId('broker-ticks')).not.toBeInTheDocument()
    fireEvent.keyDown(window, { key: 'Escape' })
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })

  it('opens the Storage drawer with what is on disk', async () => {
    fireEvent.click(setup())
    fireEvent.click(screen.getByRole('menuitem', { name: 'Storage' }))
    const drawer = await screen.findByRole('dialog', { name: 'Storage' })
    await within(drawer).findByText('Trades and settings')
    expect(within(drawer).getByTestId('disk')).toHaveTextContent('Total1.0 MB')
  })

  it('opens the Logs drawer on the app log', async () => {
    fireEvent.click(setup())
    fireEvent.click(screen.getByRole('menuitem', { name: 'Logs' }))
    const drawer = await screen.findByRole('dialog', { name: 'Logs' })
    expect(drawer).toContainElement(await screen.findByTestId('app-log'))
    expect(await screen.findByText('Nothing logged at this level.')).toBeInTheDocument()
    fireEvent.keyDown(window, { key: 'Escape' })
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })

  it('counts the alerts on the button and on Ops, which lists them until they go', async () => {
    const menu = (alerts: OpsAlertOut[]) => (
      <AdminMenu
        parameters={params}
        effectiveFrom={null}
        onSaved={vi.fn()}
        health={makeHealth({ alerts })}
      />
    )
    const { rerender } = render(menu([makeAlert(), makeAlert({ reason: 'stopped' })]))
    fireEvent.click(screen.getByRole('button', { name: /^Admin.*2 alerts$/ }))
    fireEvent.click(screen.getByRole('menuitem', { name: /^Ops.*2 alerts$/ }))
    expect(await screen.findAllByTestId('ops-alert')).toHaveLength(2)

    // information is in the pane, not in the number
    rerender(menu([makeAlert({ level: 'info', reason: 'mismatch' })]))
    expect(screen.getByRole('button', { name: 'Admin' })).toHaveTextContent(/^Admin$/)
    expect(screen.getByTestId('ops-info')).toBeInTheDocument()

    rerender(menu([])) // a health frame after a move that succeeded
    expect(screen.getByRole('button', { name: 'Admin' })).toHaveTextContent(/^Admin$/)
    expect(screen.getByRole('dialog', { name: 'Ops' })).toHaveTextContent('No alerts.')
  })

  it('counts a backup of the books that failed among the alerts', async () => {
    const menu = (health: ReturnType<typeof makeHealth>) => (
      <AdminMenu parameters={params} effectiveFrom={null} onSaved={vi.fn()} health={health} />
    )
    const failed = { backup_failed: makeBackupFailed() }
    const { rerender } = render(menu(makeHealth(failed)))
    fireEvent.click(screen.getByRole('button', { name: /^Admin.*1 alert$/ }))
    fireEvent.click(screen.getByRole('menuitem', { name: /^Ops.*1 alert$/ }))
    expect(await screen.findByTestId('ops-alert')).toHaveTextContent('The books were not backed up')

    rerender(menu(makeHealth({ ...failed, alerts: [makeAlert()] })))
    expect(screen.getByRole('button', { name: /^Admin.*2 alerts$/ })).toBeInTheDocument()

    rerender(menu(makeHealth())) // a health frame after a good backup
    expect(screen.getByRole('button', { name: 'Admin' })).toHaveTextContent(/^Admin$/)
    expect(screen.getByRole('dialog', { name: 'Ops' })).toHaveTextContent('No alerts.')
  })

  it('marks the button and App while an update waits, and App opens its pane', async () => {
    vi.mocked(fetchApp).mockResolvedValue(makeAppInfo())
    const menu = (update: 'none' | 'available' | 'failed') => (
      <AdminMenu
        parameters={params}
        effectiveFrom={null}
        onSaved={vi.fn()}
        health={makeHealth({ update })}
      />
    )
    const { rerender } = render(menu('available'))
    fireEvent.click(screen.getByRole('button', { name: /^Admin.*Update$/ }))
    fireEvent.click(screen.getByRole('menuitem', { name: /^App.*Update$/ }))
    const pane = within(await screen.findByRole('dialog', { name: 'App' }))
    expect(await pane.findByRole('button', { name: 'Upgrade to abc1234' })).toBeInTheDocument()

    rerender(menu('failed'))
    expect(screen.getByTestId('update-mark')).toHaveTextContent('Update failed')
    rerender(menu('none'))
    expect(screen.queryByTestId('update-mark')).not.toBeInTheDocument()
  })

  it('opens the cTrader drawer from the menu', async () => {
    fireEvent.click(setup())
    fireEvent.click(screen.getByRole('menuitem', { name: 'cTrader' }))
    const drawer = await screen.findByRole('dialog', { name: 'cTrader' })
    expect(await screen.findByTestId('ctrader-state')).toHaveTextContent('No token')
    expect(drawer).toContainElement(screen.getByTestId('ctrader-access_token'))
  })

  it('shows a cTrader chip only while the token is missing or expired, and it opens the drawer', async () => {
    setup(params, 'expired')
    const chip = screen.getByRole('button', { name: 'cTrader expired' })
    fireEvent.click(chip)
    expect(await screen.findByRole('dialog', { name: 'cTrader' })).toBeInTheDocument()
  })

  it('says that cTrader refuses the login, though its token has time left', async () => {
    setup(params, 'refused')
    const chip = screen.getByRole('button', { name: 'cTrader refused' })
    expect(chip).toHaveAttribute('title', expect.stringContaining('spot gold and silver are off'))
    fireEvent.click(chip)
    expect(await screen.findByRole('dialog', { name: 'cTrader' })).toBeInTheDocument()
  })

  it.each<SpotLogin>(['valid', 'not_configured'])('shows no chip when cTrader is %s', (st) => {
    setup(params, st)
    expect(screen.queryByRole('button', { name: /^cTrader/ })).not.toBeInTheDocument()
  })

  it('reaches Live Feeds from the menu while Config is open, and swaps the drawers', async () => {
    const button = setup()
    fireEvent.click(button)
    fireEvent.click(screen.getByRole('menuitem', { name: 'Config' }))
    await screen.findByRole('dialog', { name: 'Config' })

    fireEvent.click(button)
    fireEvent.keyDown(window, { key: 'Escape' }) // closes the menu, not the drawer under it
    expect(screen.queryByRole('menu')).not.toBeInTheDocument()
    expect(screen.getByRole('dialog', { name: 'Config' })).toBeInTheDocument()

    fireEvent.click(button)
    const menu = screen.getByRole('menu')
    // drawn over the drawer (z-40) and its backdrop (z-30) that it hangs over
    expect(menu.className).toContain('z-50')
    fireEvent.click(screen.getByRole('menuitem', { name: 'Live Feeds' }))
    expect(await screen.findByRole('dialog', { name: 'Live Feeds' })).toBeInTheDocument()
    expect(screen.queryByRole('dialog', { name: 'Config' })).not.toBeInTheDocument()
  })

  it('closes the menu on a click outside or Escape', () => {
    const button = setup()
    fireEvent.click(button)
    fireEvent.mouseDown(document.body)
    expect(screen.queryByRole('menu')).not.toBeInTheDocument()
    fireEvent.click(button)
    fireEvent.keyDown(window, { key: 'Escape' })
    expect(screen.queryByRole('menu')).not.toBeInTheDocument()
  })

  it('cannot open Config before the parameters have come', () => {
    fireEvent.click(setup(null))
    expect(screen.getByRole('menuitem', { name: 'Config' })).toBeDisabled()
  })
})
