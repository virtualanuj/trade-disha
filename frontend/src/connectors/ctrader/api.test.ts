import { stubFetch } from '../../core/test/fetch'
import { fetchCtrader, forgetCtrader, refreshCtrader, saveCtrader } from './api'

const STATUS = { state: 'connected' }

it('reads the status, saves, refreshes and forgets the credentials', async () => {
  const asked = stubFetch(STATUS)
  expect(await fetchCtrader()).toEqual(STATUS)
  expect(await saveCtrader({ client_id: 'id', access_token: 'token' })).toEqual(STATUS)
  expect(await refreshCtrader()).toEqual(STATUS)
  expect(await forgetCtrader()).toEqual(STATUS)
  expect(asked).toEqual([
    { method: 'GET', path: '/api/ctrader' },
    {
      method: 'PUT',
      path: '/api/ctrader/credentials',
      body: { client_id: 'id', access_token: 'token' },
    },
    { method: 'POST', path: '/api/ctrader/refresh' },
    { method: 'DELETE', path: '/api/ctrader/credentials' },
  ])
})

it.each([
  ["the server's reason", { detail: 'cTrader refused the refresh token' }, /^cTrader refused/],
  ['the path and status when it gives none', '<html>', /^\/api\/ctrader\/refresh 502$/],
  ['the path and status for field errors', { detail: [{ msg: 'bad' }] }, /refresh 502$/],
])('a refused change says why: %s', async (_, answer, message) => {
  stubFetch(answer, 502)
  await expect(refreshCtrader()).rejects.toThrow(message)
})
