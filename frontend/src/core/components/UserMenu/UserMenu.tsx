import { useState } from 'react'

import { signOut, useSession } from '../../lib/session'
import { toolClass } from '../../lib/toolbar'
import { Rule } from '../TopBar/TopBar'

/** Who is signed in to the app, and Sign out, at the bar's end, apart from the broker's Logout;
 * nothing where nobody signs in (spec §10.6). */
export function UserMenu() {
  const name = useSession((s) => s.name)
  const [failed, setFailed] = useState(false)
  if (name === null) return null
  return (
    <>
      <Rule />
      <span className="max-w-40 truncate px-1 text-fg-muted" title={`Signed in as ${name}`}>
        {name}
      </span>
      <button
        type="button"
        className={toolClass()}
        title="Sign this browser out of TradeDisha; the live feed is not affected"
        onClick={() => {
          setFailed(false)
          void signOut().then((done) => {
            setFailed(!done)
          })
        }}
      >
        Sign out
      </button>
      {failed ? (
        <span role="alert" className="text-bear">
          not signed out; try again
        </span>
      ) : null}
    </>
  )
}
