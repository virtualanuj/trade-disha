import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'

import type { AppInfoOut } from '../../api/types'
import { makeAppInfo, makeUpdates, T0 } from '../../test/fixtures'
import { AppDrawer, type AppApi } from './AppDrawer'

function api(info: AppInfoOut, over: Partial<AppApi> = {}): AppApi {
  return {
    app: vi.fn().mockResolvedValue(info),
    upgrade: vi
      .fn()
      .mockResolvedValue({ ...info, pending: { kind: 'upgrade', at_ms: Date.now() } }),
    rollback: vi
      .fn()
      .mockResolvedValue({ ...info, pending: { kind: 'rollback', at_ms: Date.now() } }),
    ...over,
  }
}

async function open(a: AppApi, update: 'none' | 'available' | 'failed' = 'available') {
  const view = render(<AppDrawer update={update} onClose={vi.fn()} api={a} />)
  await screen.findByTestId('app-about')
  return view
}

describe('AppDrawer', () => {
  it('says which app runs, its version and its build', async () => {
    await open(api(makeAppInfo()))
    const about = within(screen.getByTestId('app-about'))
    expect(about.getByText('full')).toBeInTheDocument()
    expect(about.getByText('nse, shares, bullion, macro')).toBeInTheDocument()
    expect(about.getByText('upstox, ctrader, coinbase')).toBeInTheDocument()
    expect(about.getByText('2.1.1 + 5 commits')).toBeInTheDocument()
    expect(about.getByText('4c48c1e')).toBeInTheDocument()
    // 28/12/2026 05:57:48 UTC is 11:27:48 IST
    expect(about.getByText(/built 28\/12\/2026 11:27:48/)).toBeInTheDocument()
  })

  it('shows an app run from source without updates or buttons', async () => {
    await open(api(makeAppInfo({ build: '', updates: null })), 'none')
    expect(screen.getByText('run from source')).toBeInTheDocument()
    expect(screen.getByText(/not set up to be updated from the page/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Upgrade|Roll back/ })).not.toBeInTheDocument()
    expect(screen.queryByTestId('app-history')).not.toBeInTheDocument()
  })

  it('lists the commits that wait and upgrades to the commit it showed', async () => {
    const a = api(makeAppInfo())
    await open(a)
    const update = within(screen.getByTestId('app-update'))
    expect(update.getByText('1 commit to install:')).toBeInTheDocument()
    expect(update.getByText('A new thing')).toBeInTheDocument()
    fireEvent.click(update.getByRole('button', { name: 'Upgrade to abc1234' }))
    await waitFor(() => {
      expect(a.upgrade).toHaveBeenCalledWith('abc1234def')
    })
    expect(await update.findByText(/Upgrading…/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Upgrade|Roll back/ })).not.toBeInTheDocument()
  })

  it('asks first while a market is open, naming it', async () => {
    const a = api(makeAppInfo({ open_markets: ['nse', 'bullion'] }))
    await open(a)
    fireEvent.click(screen.getByRole('button', { name: 'Upgrade to abc1234' }))
    const sure = within(screen.getByRole('alertdialog', { name: 'Upgrade to abc1234' }))
    expect(sure.getByText(/Open now: nse, bullion\./)).toBeInTheDocument()
    expect(a.upgrade).not.toHaveBeenCalled()
    fireEvent.click(sure.getByRole('button', { name: 'Cancel' }))
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Upgrade to abc1234' }))
    fireEvent.click(screen.getByRole('button', { name: 'Upgrade now' }))
    await waitFor(() => {
      expect(a.upgrade).toHaveBeenCalledTimes(1)
    })
  })

  it('shows why the server refused', async () => {
    const a = api(makeAppInfo(), {
      upgrade: vi.fn().mockRejectedValue(new Error('what there is to install has changed')),
    })
    await open(a)
    fireEvent.click(screen.getByRole('button', { name: 'Upgrade to abc1234' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'what there is to install has changed',
    )
  })

  it('says when the update changes the database', async () => {
    await open(api(makeAppInfo({ updates: makeUpdates({ migrates: true }) })))
    expect(screen.getByText(/changes the database and cannot be rolled back/)).toBeInTheDocument()
  })

  it('offers no upgrade over commits the source lacks', async () => {
    const updates = makeUpdates({ ahead: 2, target: null })
    await open(api(makeAppInfo({ updates, upgrade_refusal: 'the app runs commits' })))
    expect(screen.getByText(/runs 2 commits its source does not have/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Upgrade/ })).not.toBeInTheDocument()
  })

  it('is up to date with nothing waiting', async () => {
    const updates = makeUpdates({ available: [], target: null })
    await open(
      api(makeAppInfo({ updates, upgrade_refusal: 'there is no update to install' })),
      'none',
    )
    expect(screen.getByText('Up to date.')).toBeInTheDocument()
  })

  it('disables the button and says why when the updater is not running', async () => {
    const why = 'the updater is not running: nothing has looked for updates lately'
    await open(api(makeAppInfo({ upgrade_refusal: why, rollback_refusal: why })))
    expect(screen.getByRole('button', { name: 'Upgrade to abc1234' })).toBeDisabled()
    expect(screen.getByText(/The updater is not running/)).toBeInTheDocument()
  })

  it('shows a failed upgrade with its reason, and the source not reached', async () => {
    const action = { kind: 'upgrade', state: 'failed', at_ms: T0, message: 'the build failed' }
    const updates = makeUpdates({ action, error: 'the source was not reached: timeout' })
    await open(api(makeAppInfo({ updates })), 'failed')
    expect(screen.getByRole('alert')).toHaveTextContent('The last upgrade failed')
    expect(screen.getByRole('alert')).toHaveTextContent('the build failed')
    expect(screen.getByText('The source was not reached: timeout.')).toBeInTheDocument()
  })

  it('says a request nobody picked up is so', async () => {
    const pending = { kind: 'upgrade', at_ms: Date.now() - 180_000 }
    await open(api(makeAppInfo({ pending })))
    expect(screen.getByRole('alert')).toHaveTextContent('has not been picked up')
  })

  it('lists the last updates and rolls back to the release before', async () => {
    const a = api(makeAppInfo())
    await open(a)
    const history = within(screen.getByTestId('app-history'))
    expect(history.getByText('Quick releases')).toBeInTheDocument()
    expect(history.getByText('runs now')).toBeInTheDocument()
    fireEvent.click(history.getByRole('button', { name: 'Roll back to 42807a8' }))
    await waitFor(() => {
      expect(a.rollback).toHaveBeenCalledWith('20261228-103208-42807a8')
    })
    expect(await screen.findByText(/Rolling back…/)).toBeInTheDocument()
  })

  it('offers no way back without an earlier release', async () => {
    await open(api(makeAppInfo({ updates: makeUpdates({ rollback: null }) })))
    expect(screen.queryByRole('button', { name: /Roll back/ })).not.toBeInTheDocument()
  })

  it('shows the changelog, the unreleased part open', async () => {
    const changelog = [
      { name: 'Unreleased', date: null, text: '- An App pane.' },
      { name: '2.1.1', date: '2026-12-28', text: '- Day files.' },
    ]
    await open(api(makeAppInfo({ updates: makeUpdates({ changelog }) })))
    const log = within(screen.getByTestId('app-changelog'))
    expect(log.getByText('- An App pane.')).toBeVisible()
    expect(log.getByText(/28\/12\/2026/)).toBeInTheDocument()
  })

  it('reads again when the frame says the updates changed, and on ↻', async () => {
    const a = api(makeAppInfo())
    const view = await open(a, 'none')
    expect(a.app).toHaveBeenCalledTimes(1)
    view.rerender(<AppDrawer update="available" onClose={vi.fn()} api={a} />)
    await waitFor(() => {
      expect(a.app).toHaveBeenCalledTimes(2)
    })
    fireEvent.click(screen.getByRole('button', { name: "Refresh the app's details" }))
    await waitFor(() => {
      expect(a.app).toHaveBeenCalledTimes(3)
    })
  })

  it('says when the details cannot be read', async () => {
    const a = api(makeAppInfo(), { app: vi.fn().mockRejectedValue(new Error('/api/app 500')) })
    render(<AppDrawer onClose={vi.fn()} api={a} />)
    expect(await screen.findByRole('alert')).toHaveTextContent('/api/app 500')
  })
})
