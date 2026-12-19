import type { PageEntry } from './modules'
import { hashFor, viewFromHash } from './view'

const page = (id: string, was?: string[]): PageEntry => ({
  id,
  label: id,
  Icon: () => null,
  Page: () => null,
  ...(was ? { was } : {}),
})
const PAGES = [page('bank', ['journal']), page('trades')]

describe('view hash', () => {
  it.each([
    ['', 'dashboard'],
    ['#', 'dashboard'],
    ['#bank', 'bank'],
    ['#journal', 'bank'], // the page's old name: old links and bookmarks still open it
    ['#trades', 'trades'],
    ['#dashboard', 'dashboard'],
    ['#bogus', 'dashboard'],
  ] as const)('%s is the %s', (hash, view) => {
    expect(viewFromHash(hash, PAGES)).toBe(view)
  })

  it('round-trips every page', () => {
    for (const v of ['dashboard', 'bank', 'trades']) {
      expect(viewFromHash(`#${hashFor(v)}`, PAGES)).toBe(v)
    }
  })

  it('opens the dashboard for a page this app has not got (E80)', () => {
    expect(viewFromHash('#bank', [])).toBe('dashboard')
    expect(viewFromHash('#journal', [])).toBe('dashboard')
  })
})
