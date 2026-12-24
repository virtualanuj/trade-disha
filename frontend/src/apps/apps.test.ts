import type { AppDefinition } from '../core/lib/modules'
import { APP as BULLION } from './bullion'
import { LISTED } from './choose'
import { APP as FULL } from './full'
import { joinApps } from './join'
import { APP as NSE } from './nse'
import { APP as SHARES } from './shares'
import BULLION_DECL from '../../../backend/apps/bullion/src/tradedisha/apps/bullion.py?raw'
import FULL_DECL from '../../../backend/apps/full/src/tradedisha/apps/full.py?raw'
import NSE_DECL from '../../../backend/apps/nse/src/tradedisha/apps/nse.py?raw'
import SHARES_DECL from '../../../backend/apps/shares/src/tradedisha/apps/shares.py?raw'

/*
 * Each page lists the markets, features and connectors of its backend app: the same names,
 * in the same order, as `backend/apps/<app>`'s declaration, read as text. Apps run together
 * (`nse,shares`) are joined as the backend joins them.
 */

const DECLARATION: Record<string, string> = {
  full: FULL_DECL,
  nse: NSE_DECL,
  shares: SHARES_DECL,
  bullion: BULLION_DECL,
}

/** a tuple of names from the declaration: `markets=("nse", "macro")` */
function names(source: string, field: string): string[] {
  const m = new RegExp(`${field}=\\(([^)]*)\\)`).exec(source)
  if (!m) throw new Error(`no ${field} in the declaration`)
  return [...(m[1] ?? '').matchAll(/"([^"]+)"/g)].map((n) => n[1] ?? '')
}

describe.each([FULL, NSE, SHARES, BULLION])('the $name app', (app: AppDefinition) => {
  const source = DECLARATION[app.name] ?? ''

  it('has the backend app’s markets, features and connectors, in its order', () => {
    expect(app.modules.map((m) => m.name)).toEqual([
      ...names(source, 'markets'),
      ...names(source, 'features'),
    ])
    expect(app.connectors.map((c) => c.name)).toEqual(names(source, 'connectors'))
  })
})

describe('apps in a list', () => {
  const joined = joinApps([NSE, SHARES, BULLION])

  it('are what the full app is, under their own names', () => {
    expect(joined.name).toBe('nse,shares,bullion')
    expect(joined.modules).toEqual(FULL.modules)
    expect(joined.connectors).toEqual(FULL.connectors)
  })

  it('put a feature after a market only a later app has', () => {
    const [market, macro, trade] = NSE.modules
    const plain = { name: 'plain', modules: [market, trade].filter((m) => m !== undefined) }
    const names = joinApps([{ ...plain, connectors: [] }, BULLION]).modules.map((m) => m.name)
    expect(names).toEqual(['nse', 'bullion', macro?.name, 'trade'])
  })

  it('stand in the order of the backend’s positions', () => {
    const places = LISTED.map((name) =>
      Number(/position=(\d+)/.exec(DECLARATION[name] ?? '')?.[1] ?? NaN),
    )
    expect(places).toEqual([...places].sort((a, b) => a - b))
    expect([...LISTED, 'full'].sort()).toEqual(Object.keys(DECLARATION).sort())
    expect(FULL_DECL).not.toMatch(/position=/)
  })
})
