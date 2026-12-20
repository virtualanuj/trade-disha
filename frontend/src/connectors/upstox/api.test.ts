import { stubFetch } from '../../core/test/fetch'
import { fetchUpstox, forgetUpstoxToken, logout, saveUpstox, testUpstox } from './api'

it("ends the login on the server, and says the server's reason when it cannot", async () => {
  const asked = stubFetch({ auth: 'missing' })
  await logout()
  expect(asked).toEqual([{ method: 'POST', path: '/api/auth/logout' }])
  stubFetch({ detail: 'This feed needs no login.' }, 400)
  await expect(logout()).rejects.toThrow('This feed needs no login.')
})

it('asks for, saves, tests and forgets the Analytics Token (E85)', async () => {
  const asked = stubFetch({})
  await fetchUpstox()
  await saveUpstox({ method: 'analytics', token: 'tok' })
  await testUpstox({ token: 'tok' })
  await forgetUpstoxToken()
  expect(asked).toEqual([
    { method: 'GET', path: '/api/upstox' },
    { method: 'PUT', path: '/api/upstox/login', body: { method: 'analytics', token: 'tok' } },
    { method: 'POST', path: '/api/upstox/test', body: { token: 'tok' } },
    { method: 'DELETE', path: '/api/upstox/token' },
  ])
  stubFetch({ detail: 'Save an Analytics Token first, then switch to it.' }, 400)
  await expect(saveUpstox({ method: 'analytics' })).rejects.toThrow('Save an Analytics Token first')
})
