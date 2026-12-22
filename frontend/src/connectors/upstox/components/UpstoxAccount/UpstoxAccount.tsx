import { useEffect, useState } from 'react'

import { logout } from '../../api'
import type { HealthResponse } from '../../../../core/api/types'
import { LoginIcon, LogoutIcon } from '../../../../core/components/Icons/Icons'
import { openLogin } from '../../../../core/lib/adminLock'
import { Rule } from '../../../../core/components/TopBar/TopBar'

const CONFIRM_MS = 4000

/**
 * The Upstox connector's account control (E77.9), the top bar's rightmost: Login or Logout,
 * set apart from the tools by a rule; nothing when neither applies, as on the Analytics Token.
 */
export function UpstoxAccount({
  health,
  onLogout,
}: {
  health: HealthResponse | null
  /** ends the Upstox login; resolves once the server has done it. Undefined hides Logout. */
  onLogout?: (() => Promise<void>) | undefined
}) {
  const auth = health?.auth
  if (health?.login === 'token') return null // kept in Admin → Upstox (E85), never ended here
  const shown = auth === 'valid' ? onLogout !== undefined : auth === 'missing' || auth === 'expired'
  if (!shown) return null
  return (
    <>
      <Rule />
      <AuthButton health={health} onLogout={onLogout} />
    </>
  )
}

/**
 * The rightmost control, and the only sign of the login (E70): Logout, green, while it is
 * valid; Login while it is missing or expired; nothing when the feed needs none.
 */
function AuthButton({
  health,
  onLogout,
}: {
  health: HealthResponse | null
  onLogout?: (() => Promise<void>) | undefined
}) {
  const auth = health?.auth
  if (auth === 'valid') {
    return onLogout ? <LogoutButton onLogout={onLogout} /> : null
  }
  if (auth === 'missing' || auth === 'expired') {
    return (
      <a
        href="/api/auth/login"
        onClick={(e) => {
          e.preventDefault()
          void openLogin()
        }}
        className="inline-flex items-center gap-1.5 rounded-md bg-accent px-2.5 py-1 font-medium whitespace-nowrap text-bg hover:opacity-90"
        title="Sign in to Upstox to start the live feed (needed once a day)"
      >
        <LoginIcon />
        Login
      </a>
    )
  }
  return null
}

/** Two clicks: the first asks, the second logs out. The ask lapses after a few seconds. */
function LogoutButton({ onLogout }: { onLogout: () => Promise<void> }) {
  const [step, setStep] = useState<'idle' | 'confirm' | 'busy'>('idle')
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (step !== 'confirm') return
    const t = setTimeout(() => {
      setStep('idle')
    }, CONFIRM_MS)
    return () => {
      clearTimeout(t)
    }
  }, [step])

  const click = () => {
    if (step === 'idle') {
      setError(null)
      setStep('confirm')
      return
    }
    setStep('busy')
    onLogout()
      .catch((e: unknown) => {
        setError(e instanceof Error ? e.message : 'logout failed')
      })
      .finally(() => {
        setStep('idle')
      })
  }

  const label = step === 'confirm' ? 'Confirm logout?' : step === 'busy' ? 'Logging out…' : 'Logout'
  return (
    <>
      <button
        type="button"
        onClick={click}
        disabled={step === 'busy'}
        className={`inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 font-medium whitespace-nowrap hover:border-bear hover:bg-bear/10 hover:text-bear disabled:opacity-60 ${
          step === 'confirm'
            ? 'border-warn bg-warn/10 text-warn'
            : 'border-bull bg-bull/10 text-bull'
        }`}
        data-testid="logout"
        title="Logged in to Upstox. Click to end the login now; the live feed stops until you log in again"
      >
        <LogoutIcon />
        {label}
      </button>
      {error ? <span className="text-bear">{error}</span> : null}
    </>
  )
}

/** The account control as the page shows it: Logout ends the login on the server. */
export function LiveUpstoxAccount({ health }: { health: HealthResponse | null }) {
  return <UpstoxAccount health={health} onLogout={logout} />
}
