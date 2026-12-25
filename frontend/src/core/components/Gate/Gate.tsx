import { type ReactNode, useEffect } from 'react'

import { refreshSession, useSession } from '../../lib/session'
import { SignIn } from '../SignIn/SignIn'

/**
 * The app, or the sign-in first where the server asks for one (spec §10.6). The server is what
 * keeps people out; this only shows the right screen. Once the day's sign-in is over the app goes
 * whole, its socket with it.
 */
export function Gate({ children }: { children: ReactNode }) {
  const asked = useSession((s) => s.asked)
  const closed = useSession((s) => s.signIn && s.name === null)
  useEffect(() => {
    void refreshSession()
  }, [])
  if (!asked) return null
  return closed ? <SignIn /> : children
}
