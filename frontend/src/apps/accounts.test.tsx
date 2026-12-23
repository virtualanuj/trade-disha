import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'

import { applyHello } from '../core/api/ws'
import type { SessionOut, UserOut, UsersOut } from '../core/api/types'
import { Gate } from '../core/components/Gate/Gate'
import { useAdminLock } from '../core/lib/adminLock'
import { page, useSession } from '../core/lib/session'
import { makeHello } from '../core/test/fixtures'
import { APP } from './full'
import { resetStores } from './test/modules'

/* The page of a server with accounts (E94): what each person is shown before and in the app. */

/** the page's tab for paper trades */
const TRADE_TAB = /^Trades?$/
const TERMS = { version: '3', date: '22/12/2026', text: 'THIS APP IS FOR EDUCATION ONLY.' }
const ANU: UserOut = {
  id: 1,
  name: 'Anu',
  phone: '+919800000001',
  role: 'admin',
  registered: true,
  last_signed_in: 1_700_000_000_000,
  phones: [{ id: 1, added_at: 1_700_000_000_000, last_used_at: null }],
  link_ends_at: null,
  terms_version: null,
  terms_accepted_at: null,
}
const ASHA: UserOut = {
  ...ANU,
  id: 2,
  name: 'Asha',
  phone: '+919800000002',
  role: 'viewer',
  phones: [{ id: 5, added_at: 1_700_000_000_000, last_used_at: null }],
  terms_version: '3',
  terms_accepted_at: 1_700_000_000_000,
}
const USERS: UsersOut = {
  users: [ANU, ASHA],
  max_users: 10,
  roles: ['viewer', 'trader'],
  sharing: {
    needed: false,
    closed_because: null,
    market_data: null,
    sebi: null,
    recorded_at: null,
  },
}

type Answers = Record<string, unknown>
interface Call {
  route: string
  body?: unknown
}

/** a server answering by "METHOD /path"; an Error is a 409 with its message */
function serve(answers: Answers): Call[] {
  const calls: Call[] = []
  vi.stubGlobal('fetch', (path: string, init: RequestInit = {}) => {
    const route = `${init.method ?? 'GET'} ${path}`
    const body = init.body as string | undefined
    calls.push({ route, ...(body ? { body: JSON.parse(body) as unknown } : {}) })
    const answer = answers[route]
    if (answer instanceof Error) {
      return Promise.resolve(Response.json({ detail: answer.message }, { status: 409 }))
    }
    if (answer === undefined) return Promise.resolve(new Response(null, { status: 204 }))
    return Promise.resolve(Response.json(answer))
  })
  return calls
}

const session = (role: UserOut['role'] | null, terms = false): SessionOut => ({
  accounts: true,
  user: role ? { name: role === 'admin' ? 'Anu' : 'Asha', role } : null,
  terms_needed: terms,
})
const OPEN_LOCK = { enabled: true, unlocked: true, expires_at: Date.now() + 900_000 }

let restart: ReturnType<typeof vi.spyOn>

beforeEach(() => {
  resetStores()
  useSession.setState(useSession.getInitialState(), true)
  useAdminLock.setState(useAdminLock.getInitialState(), true)
  restart = vi.spyOn(page, 'restart').mockImplementation(() => undefined)
  vi.stubGlobal(
    'WebSocket',
    class {
      close() {
        /* never opens */
      }
    },
  )
  location.hash = ''
})
afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  location.hash = ''
})

/** the app as a hello leaves it */
async function open(role: UserOut['role'], more: Answers = {}): Promise<Call[]> {
  const calls = serve({
    'GET /api/session': session(role),
    'GET /api/admin/lock': OPEN_LOCK,
    'GET /api/users': USERS,
    ...more,
  })
  render(<Gate app={APP} />)
  await screen.findByRole('note')
  act(() => {
    applyHello(makeHello({}), APP.modules)
  })
  return calls
}

async function openUsers(more: Answers = {}): Promise<Call[]> {
  const calls = await open('admin', more)
  fireEvent.click(screen.getByRole('button', { name: 'Admin' }))
  fireEvent.click(screen.getByRole('menuitem', { name: 'Users' }))
  await screen.findByText('Asha')
  return calls
}

it('without accounts the app opens as it always did', async () => {
  serve({
    'GET /api/session': {
      accounts: false,
      user: { name: 'Owner', role: 'admin' },
      terms_needed: false,
    },
  })
  render(<Gate app={APP} />)
  expect(await screen.findByRole('button', { name: 'Admin' })).toBeInTheDocument()
  expect(screen.queryByText(/For education only/)).toBeNull()
  expect(screen.queryByRole('button', { name: 'Sign out' })).toBeNull()
})

it('asks a stranger to sign in, and shows why it did not', async () => {
  const calls = serve({
    'GET /api/session': session(null),
    'POST /api/session': new Error('That number and code do not match.'),
  })
  render(<Gate app={APP} />)
  fireEvent.change(await screen.findByLabelText('Phone number'), {
    target: { value: '9800000002' },
  })
  const button = screen.getByRole('button', { name: 'Sign in' })
  expect(button).toBeDisabled()
  fireEvent.change(screen.getByLabelText(/6-digit code/), { target: { value: '12 34 56' } })
  fireEvent.click(button)
  expect(await screen.findByRole('alert')).toHaveTextContent('do not match')
  expect(calls.at(-1)?.body).toEqual({ phone: '9800000002', code: '123456' })
  expect(restart).not.toHaveBeenCalled()
  expect(screen.getByText('For education only. Not investment advice.')).toBeInTheDocument()

  serve({})
  fireEvent.change(screen.getByLabelText(/6-digit code/), { target: { value: '654321' } })
  fireEvent.click(button)
  await waitFor(() => {
    expect(restart).toHaveBeenCalledOnce()
  })
})

it('an invitation shows the terms first, and the QR code only once they are accepted', async () => {
  location.hash = '#join=tok_1'
  const calls = serve({
    'GET /api/session': session(null),
    'GET /api/terms': TERMS,
    'POST /api/register/open': { name: 'Asha', role: 'viewer', terms_needed: true },
    'POST /api/register/accept': { qr: 'data:image/png;base64,AA', secret: 'ABCDEFGH', uri: 'x:y' },
  })
  render(<Gate app={APP} />)
  expect(await screen.findByText('Welcome, Asha')).toBeInTheDocument()
  expect(await screen.findByText(TERMS.text)).toBeInTheDocument()
  const go = screen.getByRole('button', { name: 'Continue' })
  expect(go).toBeDisabled()
  expect(calls.some((c) => c.route.endsWith('/accept'))).toBe(false)

  fireEvent.click(screen.getByRole('checkbox'))
  fireEvent.click(go)
  expect(await screen.findByAltText(/QR code/)).toHaveAttribute('src', 'data:image/png;base64,AA')
  expect(screen.getByText('ABCD EFGH')).toBeInTheDocument()
  expect(calls.at(-1)?.body).toEqual({ token: 'tok_1', version: '3' })

  fireEvent.change(screen.getByLabelText(/6-digit code/), { target: { value: '123456' } })
  fireEvent.click(screen.getByRole('button', { name: 'Finish' }))
  await waitFor(() => {
    expect(restart).toHaveBeenCalledOnce()
  })
  expect(calls.at(-1)?.body).toEqual({ token: 'tok_1', code: '123456' })
})

it('an ended invitation says so', async () => {
  location.hash = '#join=old'
  serve({
    'GET /api/session': session(null),
    'POST /api/register/open': new Error('This link has ended or was already used.'),
  })
  render(<Gate app={APP} />)
  expect(await screen.findByRole('alert')).toHaveTextContent('has ended')
})

it('new terms come before the app', async () => {
  const calls = serve({ 'GET /api/session': session('viewer', true), 'GET /api/terms': TERMS })
  render(<Gate app={APP} />)
  expect(await screen.findByText('The disclaimer and terms have changed')).toBeInTheDocument()
  fireEvent.click(await screen.findByRole('checkbox'))
  fireEvent.click(screen.getByRole('button', { name: 'Continue' }))
  await waitFor(() => {
    expect(calls.map((c) => c.route)).toContain('POST /api/session/terms')
  })
  expect(calls.at(-1)?.route).toBe('GET /api/session')
})

it('a viewer has no trades, no Admin and no broker login', async () => {
  await open('viewer')
  expect(screen.queryByRole('button', { name: 'Admin' })).toBeNull()
  expect(screen.queryByRole('button', { name: TRADE_TAB })).toBeNull()
  expect(screen.queryByRole('link', { name: 'Login' })).toBeNull()
  expect(screen.getByText('Asha')).toBeInTheDocument()
  expect(screen.getByRole('note')).toHaveTextContent('For education only. Not investment advice.')
})

it('the terms can be read again from the notice', async () => {
  await open('viewer', { 'GET /api/terms': TERMS })
  fireEvent.click(screen.getByRole('button', { name: 'Disclaimer and terms' }))
  expect(await screen.findByText(TERMS.text)).toBeInTheDocument()
  expect(screen.getByText('Version 3, 22/12/2026')).toBeInTheDocument()
})

it('a trader has the trades, and no Admin', async () => {
  await open('trader')
  expect(screen.getByRole('button', { name: TRADE_TAB })).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Admin' })).toBeNull()
})

it('signing out ends it on the server', async () => {
  const calls = await open('viewer')
  fireEvent.click(screen.getByRole('button', { name: 'Sign out' }))
  await waitFor(() => {
    expect(restart).toHaveBeenCalledOnce()
  })
  expect(calls.at(-1)?.route).toBe('DELETE /api/session')
})

it('the owner invites a person and is given their link once', async () => {
  const calls = await openUsers({
    'POST /api/users': { user_id: 3, token: 'tok_9', ends_at: 1_700_000_000_000 },
  })
  const form = screen.getByRole('form', { name: 'Invite' })
  fireEvent.change(within(form).getByLabelText('Name'), { target: { value: ' Bina ' } })
  fireEvent.change(within(form).getByLabelText('Phone number'), { target: { value: '9800000003' } })
  fireEvent.click(within(form).getByRole('button', { name: 'Invite' }))
  expect(await screen.findByLabelText('Invitation link')).toHaveValue(
    'http://localhost:3000/#join=tok_9',
  )
  expect(calls.find((c) => c.route === 'POST /api/users')?.body).toEqual({
    name: 'Bina',
    phone: '9800000003',
    role: 'viewer',
  })
})

it('the owner invites a trader, and changes a person from one type to the other', async () => {
  const trader: UserOut = { ...ASHA, role: 'trader' }
  const calls = await openUsers({
    'POST /api/users': { user_id: 3, token: 'tok_9', ends_at: 1_700_000_000_000 },
    'PATCH /api/users/2': { ...USERS, users: [ANU, trader] },
  })
  const form = screen.getByRole('form', { name: 'Invite' })
  fireEvent.change(within(form).getByLabelText('Name'), { target: { value: 'Ravi' } })
  fireEvent.change(within(form).getByLabelText('Phone number'), { target: { value: '9800000003' } })
  fireEvent.change(within(form).getByLabelText('Type'), { target: { value: 'trader' } })
  fireEvent.click(within(form).getByRole('button', { name: 'Invite' }))
  await screen.findByLabelText('Invitation link')
  expect(calls.find((c) => c.route === 'POST /api/users')?.body).toMatchObject({ role: 'trader' })

  const type = screen.getByLabelText('Type of Asha')
  expect(type).toHaveValue('viewer')
  fireEvent.change(type, { target: { value: 'trader' } })
  await waitFor(() => {
    expect(screen.getByLabelText('Type of Asha')).toHaveValue('trader')
  })
  expect(calls.find((c) => c.route === 'PATCH /api/users/2')?.body).toEqual({ role: 'trader' })
  expect(screen.getByText(/nobody else sees, you included/)).toBeInTheDocument()
})

it('the owner removes a person after a second click, and cannot remove themselves', async () => {
  const calls = await openUsers({ 'DELETE /api/users/2': { ...USERS, users: [ANU] } })
  expect(screen.queryByRole('button', { name: 'Remove Anu' })).toBeNull()
  expect(screen.queryByRole('button', { name: /Remove the phone of Anu/ })).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Remove Asha' }))
  expect(calls.some((c) => c.route.startsWith('DELETE'))).toBe(false)
  fireEvent.click(screen.getByRole('button', { name: 'Confirm: Remove Asha' }))
  await waitFor(() => {
    expect(screen.queryByText('Asha')).toBeNull()
  })
})

it('on exchange data nobody is invited until the consents are recorded', async () => {
  const closed = {
    ...USERS,
    sharing: { ...USERS.sharing, needed: true, closed_because: 'No consent is recorded.' },
  }
  const held = { given_by: 'Someone', given_on: '2026-12-01', reference: 'letter 7' }
  const calls = await openUsers({
    'GET /api/users': closed,
    'PUT /api/sharing': {
      ...USERS,
      sharing: {
        needed: true,
        closed_because: null,
        market_data: held,
        sebi: held,
        recorded_at: 1,
      },
    },
  })
  expect(screen.getByText(/Only you can use this app for now/)).toBeInTheDocument()
  const invite = screen.getByRole('form', { name: 'Invite' })
  fireEvent.change(within(invite).getByLabelText('Name'), { target: { value: 'Bina' } })
  fireEvent.change(within(invite).getByLabelText('Phone number'), { target: { value: '98' } })
  expect(within(invite).getByRole('button', { name: 'Invite' })).toBeDisabled()

  const record = screen.getByRole('button', { name: /record them/ })
  expect(record).toBeDisabled()
  for (const input of screen.getAllByLabelText('Given by')) {
    fireEvent.change(input, { target: { value: 'Someone' } })
  }
  for (const input of screen.getAllByLabelText('Date')) {
    fireEvent.change(input, { target: { value: '2026-12-01' } })
  }
  for (const input of screen.getAllByLabelText('Reference')) {
    fireEvent.change(input, { target: { value: 'letter 7' } })
  }
  fireEvent.click(record)
  expect(await screen.findByText(/on the consents you recorded/)).toBeInTheDocument()
  expect(calls.at(-1)?.body).toEqual({ market_data: held, sebi: held })
  expect(screen.getByText('Market data: Someone, 01/12/2026, letter 7')).toBeInTheDocument()
  expect(within(invite).getByRole('button', { name: 'Invite' })).toBeEnabled()
})
