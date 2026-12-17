import { fireEvent, render, screen, within } from '@testing-library/react'

import type { LogsOut } from '../../api/types'
import { AppLog, type AppLogApi } from './AppLog'

// 11/12/2026 14:31:53 IST
const T = Date.UTC(2026, 11, 11, 9, 1, 53)

const out: LogsOut = {
  path: '/repo/data/logs/tradedisha-full.log',
  entries: [
    {
      t: T,
      level: 'ERROR',
      logger: 'tradedisha.market.session',
      msg: 'the Upstox feed did not start',
      exc: 'Traceback (most recent call last):\nKeyError: NIFTY',
      app: 'full',
      pkg: 'market',
    },
    {
      t: T - 60_000,
      level: 'WARNING',
      logger: 'uvicorn.error',
      msg: 'feed gap: no ticks since 1796978164791',
      exc: null,
      app: 'full',
      pkg: 'uvicorn',
    },
  ],
  more: false,
}

function api(result: LogsOut | Error = out): AppLogApi & { logs: ReturnType<typeof vi.fn> } {
  return {
    logs: vi.fn(() => (result instanceof Error ? Promise.reject(result) : Promise.resolve(result))),
  }
}

describe('AppLog', () => {
  it('shows warnings and errors first, newest first, with the file it reads', async () => {
    const a = api()
    render(<AppLog api={a} />)
    const rows = await screen.findAllByTestId('log-row')
    expect(a.logs).toHaveBeenCalledWith({ level: 'WARNING', q: '' }, expect.anything())
    expect(rows).toHaveLength(2)
    expect(rows[0]).toHaveTextContent('11/12/2026 14:31:53')
    expect(rows[0]).toHaveTextContent('ERROR')
    // the app's own modules without their package name; others as they are
    expect(rows[0]).toHaveTextContent('market.session')
    expect(rows[0]).not.toHaveTextContent('tradedisha.')
    expect(rows[1]).toHaveTextContent('uvicorn.error')
    expect(screen.getByTestId('app-log-status')).toHaveTextContent(
      '/repo/data/logs/tradedisha-full.log',
    )
    expect(screen.getByRole('button', { name: 'Warnings' })).toHaveAttribute('aria-pressed', 'true')
  })

  it('opens a row to its whole message and traceback', async () => {
    render(<AppLog api={api()} />)
    const first = await screen.findByText('the Upstox feed did not start')
    expect(screen.queryByTestId('log-detail')).not.toBeInTheDocument()
    fireEvent.click(first) // anywhere on the row
    const detail = screen.getByTestId('log-detail')
    expect(detail).toHaveTextContent('KeyError: NIFTY')
    expect(within(detail).getByText(/Traceback/)).toBeInTheDocument()
    fireEvent.click(first)
    expect(screen.queryByTestId('log-detail')).not.toBeInTheDocument()
  })

  it('reads again for another level, a search and ↻', async () => {
    const a = api()
    render(<AppLog api={a} />)
    await screen.findAllByTestId('log-row')
    fireEvent.click(screen.getByRole('button', { name: 'Errors' }))
    await vi.waitFor(() => {
      expect(a.logs).toHaveBeenLastCalledWith({ level: 'ERROR', q: '' }, expect.anything())
    })
    fireEvent.click(screen.getByRole('button', { name: 'Everything' }))
    await vi.waitFor(() => {
      expect(a.logs).toHaveBeenLastCalledWith({ level: 'INFO', q: '' }, expect.anything())
    })
    fireEvent.change(screen.getByRole('searchbox', { name: 'Search the log' }), {
      target: { value: 'gap' },
    })
    await vi.waitFor(() => {
      expect(a.logs).toHaveBeenLastCalledWith({ level: 'INFO', q: 'gap' }, expect.anything())
    })
    const calls = a.logs.mock.calls.length
    fireEvent.click(screen.getByRole('button', { name: 'Read the log again' }))
    await vi.waitFor(() => {
      expect(a.logs.mock.calls.length).toBe(calls + 1)
    })
  })

  it('says when older entries also match', async () => {
    render(<AppLog api={api({ ...out, more: true })} />)
    expect(await screen.findByTestId('app-log-status')).toHaveTextContent(
      'older entries also match',
    )
  })

  it('says so when nothing is logged at the level', async () => {
    render(<AppLog api={api({ ...out, entries: [] })} />)
    expect(await screen.findByText('Nothing logged at this level.')).toBeInTheDocument()
  })

  it('says so when the log cannot be read', async () => {
    render(<AppLog api={api(new Error('/api/logs 500'))} />)
    expect(await screen.findByRole('alert')).toHaveTextContent('/api/logs 500')
  })
})
