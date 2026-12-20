import { fireEvent, render, screen, waitFor } from '@testing-library/react'

import type { UpstoxLoginOut } from '../../types'
import { type UpstoxApi, UpstoxDrawer } from './UpstoxDrawer'

const SAVED = Date.UTC(2026, 11, 21, 6, 0, 0)
const DAY = 86_400_000

function status(over: Partial<UpstoxLoginOut> = {}): UpstoxLoginOut {
  return {
    method: 'daily',
    state: 'valid',
    live: true,
    token: null,
    saved_at: null,
    expires_at: null,
    refused: false,
    ...over,
  }
}

const STORED = {
  token: '••••ab12',
  saved_at: SAVED,
  expires_at: SAVED + 365 * DAY,
} as const

type Fake = UpstoxApi & { [K in keyof UpstoxApi]: ReturnType<typeof vi.fn> }

function api(first: UpstoxLoginOut = status()): Fake {
  return {
    status: vi.fn().mockResolvedValue(first),
    save: vi.fn().mockResolvedValue(status({ method: 'analytics', ...STORED })),
    test: vi.fn().mockResolvedValue({
      prices: { ok: true, detail: 'NIFTY 50 at 25,010.00' },
      stream: { ok: false, detail: 'Upstox refused the stream (HTTP 403)' },
    }),
    forget: vi.fn().mockResolvedValue(status({ method: 'analytics', state: 'missing' })),
  }
}

async function open(a: Fake) {
  render(<UpstoxDrawer onClose={vi.fn()} api={a} />)
  await screen.findByTestId('upstox-state')
}

const daily = () => screen.getByRole('radio', { name: /Daily login/ })
const yearly = () => screen.getByRole('radio', { name: /Analytics Token/ })
const button = (name: string) => screen.getByRole('button', { name })
const typeToken = (value: string) => {
  fireEvent.change(screen.getByLabelText('Analytics Token value'), { target: { value } })
}

describe('UpstoxDrawer', () => {
  it('shows the login in use, and the saved token masked with its dates', async () => {
    await open(api(status({ method: 'analytics', ...STORED })))
    expect(yearly()).toBeChecked()
    expect(daily()).not.toBeChecked()
    expect(screen.getByTestId('upstox-state')).toHaveTextContent('Analytics Token in use')
    const field = screen.getByLabelText('Analytics Token value')
    expect(field).toHaveAttribute('type', 'password')
    expect(field).toHaveAttribute('placeholder', 'set ••••ab12 · blank keeps it')
    expect(screen.getByTestId('upstox-token-dates')).toHaveTextContent(
      'Saved 21/12/2026, lasts to about 21/12/2027',
    )
  })

  it('cannot choose the token until one is saved or pasted', async () => {
    const a = api()
    await open(a)
    expect(button('Save')).toBeDisabled() // nothing changed
    fireEvent.click(yearly())
    expect(button('Save')).toBeDisabled()
    expect(screen.getByText(/Paste a token to use it/)).toBeInTheDocument()
    typeToken(' new-token ')
    fireEvent.click(button('Save'))
    await waitFor(() => {
      expect(a.save).toHaveBeenCalledWith({ method: 'analytics', token: 'new-token' })
    })
    expect(await screen.findByRole('status')).toHaveTextContent('Saved')
    expect(screen.getByLabelText('Analytics Token value')).toHaveValue('')
    expect(yearly()).toBeChecked()
  })

  it('asks a new app for a token, which is then used at once', async () => {
    const a = api(status({ method: 'analytics', state: 'missing' }))
    await open(a)
    expect(yearly()).toBeChecked()
    expect(button('Save')).toBeDisabled()
    expect(screen.getByText(/Paste a token to use it/)).toBeInTheDocument()
    typeToken('first-token')
    fireEvent.click(button('Save'))
    await waitFor(() => {
      expect(a.save).toHaveBeenCalledWith({ token: 'first-token' })
    })
  })

  it('switches back to the daily login and keeps the token', async () => {
    const a = api(status({ method: 'analytics', ...STORED }))
    a.save.mockResolvedValue(status({ method: 'daily', state: 'missing', ...STORED }))
    await open(a)
    fireEvent.click(daily())
    fireEvent.click(button('Save'))
    await waitFor(() => {
      expect(a.save).toHaveBeenCalledWith({ method: 'daily' })
    })
    expect(await screen.findByTestId('upstox-state')).toHaveTextContent('Login needed')
  })

  it('tests the pasted token before it is saved, and shows each part', async () => {
    const a = api()
    await open(a)
    expect(button('Test')).toBeDisabled()
    typeToken('try-me')
    fireEvent.click(button('Test'))
    await waitFor(() => {
      expect(a.test).toHaveBeenCalledWith({ token: 'try-me' })
    })
    expect(await screen.findByTestId('upstox-test-prices')).toHaveTextContent(
      '✓ Prices: NIFTY 50 at 25,010.00',
    )
    expect(screen.getByTestId('upstox-test-stream')).toHaveTextContent(
      '✗ Live stream: Upstox refused the stream (HTTP 403)',
    )
    expect(a.save).not.toHaveBeenCalled()
    expect(screen.getByLabelText('Analytics Token value')).toHaveValue('try-me')
  })

  it('drops a test result once the token typed is another', async () => {
    await open(api())
    typeToken('try-me')
    fireEvent.click(button('Test'))
    await screen.findByTestId('upstox-test-prices')
    typeToken('another')
    expect(screen.queryByTestId('upstox-test-prices')).not.toBeInTheDocument()
  })

  it('tests the saved token when none is typed', async () => {
    const a = api(status(STORED))
    await open(a)
    fireEvent.click(button('Test'))
    await waitFor(() => {
      expect(a.test).toHaveBeenCalledWith({})
    })
  })

  it('forgets the token, and says the feed stops when it is the one in use', async () => {
    const a = api(status({ method: 'analytics', ...STORED }))
    await open(a)
    expect(button('Forget token')).toHaveAttribute('title', expect.stringContaining('feed stops'))
    fireEvent.click(button('Forget token'))
    await waitFor(() => {
      expect(a.forget).toHaveBeenCalledOnce()
    })
    expect(await screen.findByTestId('upstox-state')).toHaveTextContent('No token')
  })

  it('says when Upstox refused the token', async () => {
    await open(api(status({ method: 'analytics', state: 'expired', refused: true, ...STORED })))
    expect(screen.getByTestId('upstox-state')).toHaveTextContent('Token refused')
  })

  it('shows why a save failed and keeps what was typed', async () => {
    const a = api()
    a.save.mockRejectedValueOnce(new Error('Saved, but the feed did not start: no file'))
    await open(a)
    fireEvent.click(yearly())
    typeToken('new-token')
    fireEvent.click(button('Save'))
    expect(await screen.findByRole('alert')).toHaveTextContent('the feed did not start: no file')
    expect(screen.getByLabelText('Analytics Token value')).toHaveValue('new-token')
  })

  it('says the choice waits for the live feed on a synthetic or replay one', async () => {
    await open(api(status({ live: false, state: 'not_required' })))
    expect(screen.getByTestId('upstox-state')).toHaveTextContent('Not in use')
  })
})
