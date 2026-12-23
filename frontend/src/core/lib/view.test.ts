import type { PageEntry } from './modules'
import { hashFor, viewFromHash } from './view'

const page = (id: string, also?: string[]): PageEntry => ({
  id,
  label: id,
  Icon: () => null,
  Page: () => null,
  ...(also ? { also } : {}),
})
const PAGES = [page('trades', ['bank']), page('other')]

describe('view hash', () => {
  it.each([
    ['', 'dashboard'],
    ['#', 'dashboard'],
    ['#trades', 'trades'],
    ['#bank', 'trades'], // a view of the page, with a hash of its own
    ['#other', 'other'],
    ['#dashboard', 'dashboard'],
    ['#bogus', 'dashboard'],
  ] as const)('%s is the %s', (hash, view) => {
    expect(viewFromHash(hash, PAGES)).toBe(view)
  })

  it('round-trips every page', () => {
    for (const v of ['dashboard', 'trades', 'other']) {
      expect(viewFromHash(`#${hashFor(v)}`, PAGES)).toBe(v)
    }
  })

  it('opens the dashboard for a page this app has not got', () => {
    expect(viewFromHash('#bank', [])).toBe('dashboard')
  })
})
