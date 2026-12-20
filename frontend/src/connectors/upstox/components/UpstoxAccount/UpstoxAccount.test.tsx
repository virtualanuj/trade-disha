import { act, fireEvent, render, screen } from '@testing-library/react'
import type { ComponentProps } from 'react'

import { TopBar } from '../../../../core/components/TopBar/TopBar'
import { makeHealth } from '../../../../core/test/fixtures'
import { UpstoxAccount } from './UpstoxAccount'

/* Upstox's account control in the top bar (E70; the connector's since E77.9b) */

const health = makeHealth()

const noop = () => undefined

/** the bar as the page draws it, with the Upstox login as its account control */
function Bar({
  onLogout,
  ...props
}: ComponentProps<typeof TopBar> & { onLogout?: () => Promise<void> }) {
  return <TopBar {...props} account={<UpstoxAccount health={props.health} onLogout={onLogout} />} />
}

describe('the Upstox login in the top bar', () => {
  it('puts Logout last, after every other button, and offers the theme by name', () => {
    render(
      <Bar
        health={{ ...health, auth: 'valid' }}
        ws="open"
        now={1400}
        lastTickTs={1000}
        theme="dark"
        onToggleTheme={noop}
        view="dashboard"
        onView={noop}
        onLogout={() => Promise.resolve()}
      />,
    )
    const buttons = screen.getAllByRole('button')
    expect(buttons.at(-1)).toHaveTextContent('Logout')
    expect(screen.getByRole('button', { name: 'Switch to light theme' })).toBeInTheDocument()
    expect(screen.getByRole('group', { name: 'Status' })).not.toHaveTextContent(/login/i)
  })

  it('offers the Upstox login when the live feed has no valid login', () => {
    render(
      <Bar
        health={{ ...health, auth: 'missing' }}
        ws="open"
        now={0}
        lastTickTs={null}
        theme="dark"
        onToggleTheme={noop}
      />,
    )
    const login = screen.getByRole('link', { name: 'Login' })
    expect(login).toHaveAttribute('href', '/api/auth/login')
    expect(login.parentElement?.lastElementChild).toBe(login)
  })

  it('shows a valid login as a green Logout instead of Login (E70)', () => {
    render(
      <Bar
        health={{ ...health, auth: 'valid' }}
        ws="open"
        now={0}
        lastTickTs={null}
        theme="dark"
        onToggleTheme={noop}
        onLogout={() => Promise.resolve()}
      />,
    )
    expect(screen.queryByRole('link', { name: 'Login' })).not.toBeInTheDocument()
    const logout = screen.getByRole('button', { name: 'Logout' })
    expect(logout).toHaveClass('text-bull', 'border-bull')
    fireEvent.click(logout) // asking to confirm: amber, not green
    expect(logout).toHaveClass('text-warn')
    expect(logout).not.toHaveClass('text-bull')
  })

  it('offers Login again once the login has expired', () => {
    render(
      <Bar
        health={{ ...health, auth: 'expired' }}
        ws="open"
        now={0}
        lastTickTs={null}
        theme="dark"
        onToggleTheme={noop}
        onLogout={() => Promise.resolve()}
      />,
    )
    expect(screen.getByRole('link', { name: 'Login' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Logout' })).not.toBeInTheDocument()
  })

  it('logs out after a confirm and waits for the server', async () => {
    let finish: () => void = noop
    const onLogout = vi.fn(
      () =>
        new Promise<void>((resolve) => {
          finish = resolve
        }),
    )
    render(
      <Bar
        health={{ ...health, auth: 'valid' }}
        ws="open"
        now={0}
        lastTickTs={null}
        theme="dark"
        onToggleTheme={noop}
        onLogout={onLogout}
      />,
    )
    const button = screen.getByRole('button', { name: 'Logout' })
    expect(button.parentElement?.lastElementChild).toBe(button)
    fireEvent.click(button)
    expect(onLogout).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'Confirm logout?' }))
    expect(onLogout).toHaveBeenCalledOnce()
    expect(screen.getByRole('button', { name: 'Logging out…' })).toBeDisabled()
    await act(async () => {
      finish()
      await Promise.resolve()
    })
    expect(screen.getByRole('button', { name: 'Logout' })).toBeEnabled()
  })

  it('shows why a logout failed', async () => {
    const onLogout = vi.fn(() => Promise.reject(new Error('Upstox is down')))
    render(
      <Bar
        health={{ ...health, auth: 'valid' }}
        ws="open"
        now={0}
        lastTickTs={null}
        theme="dark"
        onToggleTheme={noop}
        onLogout={onLogout}
      />,
    )
    fireEvent.click(screen.getByRole('button', { name: 'Logout' }))
    fireEvent.click(screen.getByRole('button', { name: 'Confirm logout?' }))
    expect(await screen.findByText('Upstox is down')).toBeInTheDocument()
  })

  it.each(['valid', 'missing', 'expired'] as const)(
    'offers neither on the Analytics Token, %s (E85)',
    (auth) => {
      render(
        <Bar
          health={{ ...health, auth, login: 'token' }}
          ws="open"
          now={0}
          lastTickTs={null}
          theme="dark"
          onToggleTheme={noop}
          onLogout={() => Promise.resolve()}
        />,
      )
      expect(screen.queryByRole('link', { name: 'Login' })).not.toBeInTheDocument()
      expect(screen.queryByRole('button', { name: 'Logout' })).not.toBeInTheDocument()
    },
  )

  it('offers no logout without a valid login or a handler', () => {
    const { rerender } = render(
      <Bar
        health={{ ...health, auth: 'missing' }}
        ws="open"
        now={0}
        lastTickTs={null}
        theme="dark"
        onToggleTheme={noop}
        onLogout={() => Promise.resolve()}
      />,
    )
    expect(screen.queryByRole('button', { name: 'Logout' })).not.toBeInTheDocument()
    rerender(
      <Bar
        health={{ ...health, auth: 'valid' }}
        ws="open"
        now={0}
        lastTickTs={null}
        theme="dark"
        onToggleTheme={noop}
      />,
    )
    expect(screen.queryByRole('button', { name: 'Logout' })).not.toBeInTheDocument()
  })
})
