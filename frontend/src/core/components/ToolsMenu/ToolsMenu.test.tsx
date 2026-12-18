import { fireEvent, render, screen } from '@testing-library/react'

import type { CtraderState, HealthResponse, ParametersOut } from '../../api/types'
import { APP } from '../../../apps/full'
import { ToolsMenu } from './ToolsMenu'

vi.mock('../../api/client', async (importOriginal) => {
  const real = await importOriginal<typeof import('../../api/client')>()
  return {
    ...real,
    fetchParameterSchema: vi.fn().mockResolvedValue([]),
    fetchUsage: vi.fn().mockResolvedValue({
      db_bytes: 1_048_576,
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

class NoSocket {
  onopen = null
  onmessage = null
  onclose = null
  onerror = null
  send() {
    /* never opens */
  }
  close() {
    /* nothing to close */
  }
}

const params: ParametersOut = {
  version: 7,
  tag: 'wider stop',
  created_ts: 0,
  params: {},
  sections: [],
}

describe('ToolsMenu', () => {
  beforeEach(() => {
    vi.stubGlobal('WebSocket', NoSocket)
  })
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  function setup(
    parameters: ParametersOut | null = params,
    latency = false,
    onToggleLatency = vi.fn(),
    ctrader: CtraderState = 'valid',
  ) {
    render(
      <ToolsMenu
        parameters={parameters}
        effectiveFrom={null}
        onSaved={vi.fn()}
        latency={latency}
        onToggleLatency={onToggleLatency}
        tools={APP.connectors.flatMap((c) => c.tools)}
        health={{ ctrader } as HealthResponse}
      />,
    )
    return screen.getByRole('button', { name: 'Tools' })
  }

  it('is a plain Tools button whose menu holds Config, Data, Logs, cTrader and Latency', () => {
    const button = setup()
    expect(button).toHaveTextContent(/^Tools$/)
    expect(screen.queryByRole('menu')).not.toBeInTheDocument()
    fireEvent.click(button)
    expect(button).toHaveAttribute('aria-expanded', 'true')
    const items = screen.getAllByRole('menuitem')
    expect(items.map((i) => i.textContent)).toEqual(['Config', 'Data', 'Logs', 'cTrader'])
    expect(screen.getByRole('menuitemcheckbox', { name: 'Latency' })).toHaveAttribute(
      'aria-checked',
      'false',
    )
  })

  it('turns the latency overlay on or off from the menu, ticked while on', () => {
    const toggle = vi.fn()
    fireEvent.click(setup(params, true, toggle))
    const item = screen.getByRole('menuitemcheckbox', { name: /Latency/ })
    expect(item).toHaveAttribute('aria-checked', 'true')
    expect(item).toHaveTextContent('✓')
    fireEvent.click(item)
    expect(toggle).toHaveBeenCalledTimes(1)
    expect(screen.queryByRole('menu')).not.toBeInTheDocument()
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument() // an overlay, not a drawer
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

  it('opens the Data drawer with the stored figures and both feeds', async () => {
    fireEvent.click(setup())
    fireEvent.click(screen.getByRole('menuitem', { name: 'Data' }))
    const drawer = await screen.findByRole('dialog', { name: 'Data' })
    expect(await screen.findByText('1.0 MB')).toBeInTheDocument()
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

  it('opens the Logs drawer on the app log', async () => {
    fireEvent.click(setup())
    fireEvent.click(screen.getByRole('menuitem', { name: 'Logs' }))
    const drawer = await screen.findByRole('dialog', { name: 'Logs' })
    expect(drawer).toContainElement(await screen.findByTestId('app-log'))
    expect(await screen.findByText('Nothing logged at this level.')).toBeInTheDocument()
    fireEvent.keyDown(window, { key: 'Escape' })
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })

  it('opens the cTrader drawer from the menu', async () => {
    fireEvent.click(setup())
    fireEvent.click(screen.getByRole('menuitem', { name: 'cTrader' }))
    const drawer = await screen.findByRole('dialog', { name: 'cTrader' })
    expect(await screen.findByTestId('ctrader-state')).toHaveTextContent('No token')
    expect(drawer).toContainElement(screen.getByTestId('ctrader-access_token'))
  })

  it('shows a cTrader chip only while the token is missing or expired, and it opens the drawer', async () => {
    setup(params, false, vi.fn(), 'expired')
    const chip = screen.getByRole('button', { name: 'cTrader expired' })
    fireEvent.click(chip)
    expect(await screen.findByRole('dialog', { name: 'cTrader' })).toBeInTheDocument()
  })

  it.each<CtraderState>(['valid', 'not_configured'])('shows no chip when cTrader is %s', (st) => {
    setup(params, false, vi.fn(), st)
    expect(screen.queryByRole('button', { name: /^cTrader/ })).not.toBeInTheDocument()
  })

  it('reaches Data from the menu while Config is open, and swaps the drawers', async () => {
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
    fireEvent.click(screen.getByRole('menuitem', { name: 'Data' }))
    expect(await screen.findByRole('dialog', { name: 'Data' })).toBeInTheDocument()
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
