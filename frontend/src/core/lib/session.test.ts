import { stubFetch } from '../test/fetch'
import { adminFetch } from './adminLock'
import {
  canTrade,
  isOwner,
  joinLink,
  joinToken,
  page,
  recheckSession,
  refreshSession,
  signIn,
  signOut,
  useSession,
} from './session'

const NOBODY = { accounts: true, user: null, terms_needed: false }

beforeEach(() => {
  useSession.setState(useSession.getInitialState(), true)
})

it('whoever opens an app without accounts is the owner', () => {
  const s = useSession.getState()
  expect(isOwner(s)).toBe(true)
  expect(canTrade(s)).toBe(true)
})

it.each([
  ['viewer', false, false],
  ['trader', false, true],
  ['admin', true, true],
] as const)('a %s: owner %s, trades %s', (role, owner, trades) => {
  const s = { accounts: true, user: { name: 'A', role } }
  expect(isOwner(s)).toBe(owner)
  expect(canTrade(s)).toBe(trades)
  expect(canTrade({ accounts: true, user: null })).toBe(false)
})

it('a server out of reach leaves what is known, and is asked again', async () => {
  stubFetch(NOBODY)
  await refreshSession()
  stubFetch({}, 500)
  await refreshSession()
  expect(useSession.getState()).toMatchObject({ asked: true, failed: true, accounts: true })
})

it('a closed socket asks again only where people sign in', () => {
  const asked = stubFetch(NOBODY)
  recheckSession()
  expect(asked).toEqual([])
  useSession.setState({ accounts: true })
  recheckSession()
  expect(asked.map((a) => a.path)).toEqual(['/api/session'])
})

it('an API call refused for want of a sign-in brings up the sign-in', async () => {
  useSession.setState({ accounts: true, user: { name: 'A', role: 'viewer' } })
  const asked = stubFetch({ detail: 'sign_in' }, 401)
  expect((await adminFetch('/api/quotes')).status).toBe(401)
  expect(asked.map((a) => a.path)).toEqual(['/api/quotes', '/api/session'])
})

it('signing in sends the number and code, and says why not', async () => {
  const asked = stubFetch(undefined, 204)
  expect(await signIn('98000 00001', '123456')).toEqual({ ok: null })
  expect(asked).toEqual([
    { method: 'POST', path: '/api/session', body: { phone: '98000 00001', code: '123456' } },
  ])
  stubFetch({ detail: 'Too many wrong codes.' }, 429)
  expect(await signIn('1', '1')).toEqual({ error: 'Too many wrong codes.' })
})

it('signing out starts the page again', async () => {
  const restart = vi.spyOn(page, 'restart').mockImplementation(() => undefined)
  const asked = stubFetch(undefined, 204)
  await signOut()
  expect(asked).toEqual([{ method: 'DELETE', path: '/api/session' }])
  expect(restart).toHaveBeenCalledOnce()
})

it('reads an invitation from the hash and nothing else', () => {
  const link = joinLink('ab_C-1')
  expect(link).toBe('http://localhost:3000/#join=ab_C-1')
  expect(joinToken(new URL(link).hash.slice(1))).toBe('ab_C-1')
  expect(joinToken('trades')).toBeNull()
  expect(joinToken('join=')).toBeNull()
})
