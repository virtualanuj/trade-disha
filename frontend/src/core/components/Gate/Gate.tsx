import { useEffect, useMemo } from 'react'

import App from '../../App'
import type { AppDefinition } from '../../lib/modules'
import { canTrade, joinToken, refreshSession, useSession } from '../../lib/session'
import { useHash } from '../../lib/view'
import { Register } from '../Register/Register'
import { SignIn } from '../SignIn/SignIn'
import { NewTerms } from '../Terms/Terms'

/**
 * What the page shows: the app, or first the sign-in, an invitation or new terms on a server
 * with accounts (E94). The server is what keeps people out; this only shows the right screen.
 * A viewer's app has no trades module, as an app built without one.
 */
export function Gate({ app }: { app: AppDefinition }) {
  const { asked, accounts, user, termsNeeded } = useSession()
  const token = joinToken(useHash())
  const trades = useSession(canTrade)
  const shown = useMemo(
    () => (trades ? app : { ...app, modules: app.modules.filter((m) => !m.trading) }),
    [app, trades],
  )
  useEffect(() => {
    void refreshSession()
  }, [])

  if (!asked) return null
  if (accounts) {
    if (token !== null) return <Register key={token} token={token} />
    if (!user) return <SignIn />
    if (termsNeeded) return <NewTerms />
  }
  return <App app={shown} />
}
