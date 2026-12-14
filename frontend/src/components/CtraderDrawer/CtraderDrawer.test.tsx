import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'

import type { CtraderStatusOut } from '../../api/types'
import { type CtraderApi, CtraderDrawer } from './CtraderDrawer'

const NOW = Date.UTC(2026, 11, 14, 10, 0, 0)
const DAY = 86_400_000

function status(over: Partial<CtraderStatusOut> = {}): CtraderStatusOut {
  return {
    state: 'valid',
    host: 'demo',
    client_id: 'app-id',
    client_secret: '••••cret',
    access_token: '••••ab12',
    refresh_token: '••••cd34',
    expires_at: NOW + 28 * DAY + 3_600_000,
    saved_at: NOW - DAY,
    source: 'saved',
    streaming: true,
    connected: true,
    rejected: false,
    error: null,
    reconnects: 0,
    account_id: 9001,
    broker: 'Demo Broker',
    scope: 'SCOPE_VIEW',
    missing: [],
    symbols: [
      { name: 'gold', symbol: 'XAUUSD', ltp: 2600.1, updated_ts: NOW - 1_000 },
      { name: 'silver', symbol: 'XAGUSD', ltp: null, updated_ts: null },
    ],
    ...over,
  }
}

function api(first: CtraderStatusOut = status()): CtraderApi & {
  [K in keyof CtraderApi]: ReturnType<typeof vi.fn>
} {
  return {
    status: vi.fn().mockResolvedValue(first),
    save: vi.fn().mockResolvedValue(status()),
    refresh: vi.fn().mockResolvedValue(status({ source: 'refreshed' })),
    forget: vi.fn().mockResolvedValue(status({ state: 'missing', access_token: null })),
  }
}

describe('CtraderDrawer', () => {
  it('shows the token, its expiry, the stream and each spot price', async () => {
    render(<CtraderDrawer onClose={vi.fn()} api={api()} now={() => NOW} />)
    expect(await screen.findByTestId('ctrader-state')).toHaveTextContent('Token valid')
    const box = screen.getByTestId('ctrader-status')
    expect(box).toHaveTextContent('28 days')
    expect(box).toHaveTextContent('demo server')
    expect(screen.getByTestId('ctrader-stream')).toHaveTextContent('Connected')
    expect(box).toHaveTextContent('Account 9001 · Demo Broker · token scope SCOPE_VIEW')
    expect(screen.getByTestId('ctrader-symbol-XAUUSD')).toHaveTextContent('2600.10')
    expect(screen.getByTestId('ctrader-symbol-XAGUSD')).toHaveTextContent('no price yet')
  })

  it('shows each stored secret masked, never its value, in password fields', async () => {
    render(<CtraderDrawer onClose={vi.fn()} api={api()} now={() => NOW} />)
    await screen.findByTestId('ctrader-state')
    const token = screen.getByTestId('ctrader-access_token')
    expect(token).toHaveAttribute('type', 'password')
    expect(token).toHaveAttribute('placeholder', 'set ••••ab12 · blank keeps it')
    expect(token).toHaveValue('')
    expect(screen.getByTestId('ctrader-client_id')).toHaveAttribute('type', 'text')
  })

  it('sends only the fields filled in, then clears them and says it reconnects', async () => {
    const a = api()
    render(<CtraderDrawer onClose={vi.fn()} api={a} now={() => NOW} />)
    await screen.findByTestId('ctrader-state')
    const save = screen.getByRole('button', { name: 'Save and connect' })
    expect(save).toBeDisabled()
    fireEvent.change(screen.getByTestId('ctrader-access_token'), { target: { value: ' new-a ' } })
    fireEvent.change(screen.getByTestId('ctrader-refresh_token'), { target: { value: 'new-r' } })
    fireEvent.click(save)
    await waitFor(() => {
      expect(a.save).toHaveBeenCalledWith({ access_token: 'new-a', refresh_token: 'new-r' })
    })
    expect(await screen.findByRole('status')).toHaveTextContent('Reconnecting')
    expect(screen.getByTestId('ctrader-access_token')).toHaveValue('')
  })

  it('refreshes and forgets through the API, and shows a refusal', async () => {
    const a = api()
    a.refresh.mockRejectedValueOnce(new Error('cTrader refused the refresh: expired'))
    render(<CtraderDrawer onClose={vi.fn()} api={a} now={() => NOW} />)
    await screen.findByTestId('ctrader-state')
    fireEvent.click(screen.getByRole('button', { name: 'Refresh token now' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('refused the refresh: expired')
    fireEvent.click(screen.getByRole('button', { name: 'Forget tokens' }))
    await waitFor(() => {
      expect(a.forget).toHaveBeenCalledTimes(1)
    })
    expect(await screen.findByTestId('ctrader-state')).toHaveTextContent('No token')
  })

  it('says why cTrader refused the stream', async () => {
    const s = status({ connected: false, rejected: true, error: 'CH_ACCESS_TOKEN_INVALID' })
    render(<CtraderDrawer onClose={vi.fn()} api={api(s)} now={() => NOW} />)
    expect(await screen.findByTestId('ctrader-stream')).toHaveTextContent(
      'Refused: CH_ACCESS_TOKEN_INVALID',
    )
  })

  it('reads the status again every two seconds while open, and stops once closed', async () => {
    vi.useFakeTimers()
    try {
      const a = api()
      const { unmount } = render(<CtraderDrawer onClose={vi.fn()} api={a} now={() => NOW} />)
      expect(a.status).toHaveBeenCalledTimes(1)
      await act(async () => {
        await vi.advanceTimersByTimeAsync(4_000)
      })
      expect(a.status).toHaveBeenCalledTimes(3)
      unmount()
      await act(async () => {
        await vi.advanceTimersByTimeAsync(4_000)
      })
      expect(a.status).toHaveBeenCalledTimes(3)
    } finally {
      vi.useRealTimers()
    }
  })
})
