import type { AppDefinition } from '../core/lib/modules'
import { APP as BULLION } from './bullion'
import { APP as FULL } from './full'
import { APP as NSE } from './nse'
import BULLION_DECL from '../../../backend/apps/bullion/src/tradedisha/apps/bullion.py?raw'
import FULL_DECL from '../../../backend/apps/full/src/tradedisha/apps/full.py?raw'
import NSE_DECL from '../../../backend/apps/nse/src/tradedisha/apps/nse.py?raw'

/*
 * Each page lists the markets, features and connectors of its backend app (E77.9b): the same names,
 * in the same order, as `backend/apps/<app>`'s declaration, read as text.
 */

const DECLARATION: Record<string, string> = {
  full: FULL_DECL,
  nse: NSE_DECL,
  bullion: BULLION_DECL,
}

/** a tuple of names from the declaration: `markets=("nse", "macro")` */
function names(source: string, field: string): string[] {
  const m = new RegExp(`${field}=\\(([^)]*)\\)`).exec(source)
  if (!m) throw new Error(`no ${field} in the declaration`)
  return [...(m[1] ?? '').matchAll(/"([^"]+)"/g)].map((n) => n[1] ?? '')
}

describe.each([FULL, NSE, BULLION])('the $name app', (app: AppDefinition) => {
  const source = DECLARATION[app.name] ?? ''

  it('has the backend app’s markets, features and connectors, in its order', () => {
    expect(app.modules.map((m) => m.name)).toEqual([
      ...names(source, 'markets'),
      ...names(source, 'features'),
    ])
    expect(app.connectors.map((c) => c.name)).toEqual(names(source, 'connectors'))
  })
})
