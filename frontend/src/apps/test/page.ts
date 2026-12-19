import { fireEvent, screen, within } from '@testing-library/react'

import { stubFetch } from '../../core/test/fetch'

/* What an app's page tests ask of the page they rendered (E77.9b). */

const names = (items: HTMLElement[]) => items.map((i) => i.textContent)

function openAdmin() {
  fireEvent.click(screen.getByRole('button', { name: 'Admin' }))
}

/** the Admin menu's entries, opened */
export function adminEntries() {
  openAdmin()
  return names(screen.getAllByRole('menuitem'))
}

/** what the Logs drawer's package filter offers (E77.9c), on a server whose log is empty */
export async function logPackages() {
  stubFetch({ path: '', entries: [], more: false })
  openAdmin()
  fireEvent.click(screen.getByRole('menuitem', { name: 'Logs' }))
  const select = await screen.findByRole('combobox', { name: 'Package' })
  return names(within(select).getAllByRole('option'))
}
