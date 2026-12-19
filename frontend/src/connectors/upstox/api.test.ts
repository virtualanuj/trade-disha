import { stubFetch } from '../../core/test/fetch'
import { logout } from './api'

it("ends the login on the server, and says the server's reason when it cannot", async () => {
  const asked = stubFetch({ auth: 'missing' })
  await logout()
  expect(asked).toEqual([{ method: 'POST', path: '/api/auth/logout' }])
  stubFetch({ detail: 'This feed needs no login.' }, 400)
  await expect(logout()).rejects.toThrow('This feed needs no login.')
})
