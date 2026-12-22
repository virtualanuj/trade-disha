import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'

import { useAdminLock } from '../../lib/adminLock'
import type { AdminLockOut, ParametersOut } from '../../api/types'
import { AdminMenu } from './AdminMenu'

const T0 = 1_800_000_000_000
const params: ParametersOut = {
  version: 7,
  tag: 'wider stop',
  created_ts: 0,
  params: {},
  sections: [],
}
const KEYS = [
  { id: 1, name: 'Old phone', created_at: T0, last_used_at: null },
  { id: 2, name: 'New phone', created_at: T0, last_used_at: T0 },
]

/** a small server: Admin's lock, its keys, and the saves it took */
class Server {
  enabled = true
  unlocked = false
  expiresAt = 0
  keys = [...KEYS]
  asked: string[] = []

  status(): AdminLockOut {
    const unlocked = !this.enabled || this.unlocked
    return {
      enabled: this.enabled,
      unlocked,
      expires_at: this.enabled && unlocked ? this.expiresAt : null,
    }
  }

  fetch = (path: string, init: RequestInit = {}): Promise<Response> => {
    const method = init.method ?? 'GET'
    this.asked.push(`${method} ${path}`)
    const json = (body: unknown, status = 200) =>
      Promise.resolve(new Response(JSON.stringify(body), { status }))
    if (path === '/api/admin/lock' || path === '/api/admin/touch') {
      if (method === 'POST' && path.endsWith('lock')) this.unlocked = false
      return json(this.status())
    }
    if (path === '/api/admin/unlock') {
      if ((JSON.parse(init.body as string) as { code: string }).code !== '123456')
        return json({ detail: 'Wrong code.' }, 401)
      this.unlocked = true
      this.expiresAt = Date.now() + 900_000
      return json(this.status())
    }
    if (this.enabled && !this.unlocked) return json({ detail: 'admin_locked' }, 401)
    if (path === '/api/admin/keys') return json(this.keys)
    if (path === '/api/admin/switch') {
      this.enabled = (JSON.parse(init.body as string) as { on: boolean }).on
      this.unlocked = false
      return json(this.status())
    }
    if (path.startsWith('/api/admin/keys/')) {
      if (this.keys.length === 1) return json({ detail: 'This is the last key' }, 409)
      this.keys = this.keys.filter((k) => !path.endsWith(`/${String(k.id)}`))
      return json(this.keys)
    }
    return json([])
  }
}

let server: Server
const FRESH = useAdminLock.getState()

async function show() {
  vi.stubGlobal('fetch', server.fetch)
  render(
    <AdminMenu
      parameters={params}
      effectiveFrom={null}
      onSaved={vi.fn()}
      latency={false}
      onToggleLatency={vi.fn()}
    />,
  )
  await waitFor(() => {
    expect(useAdminLock.getState().enabled).toBe(server.enabled)
  })
  return screen.getByRole('button', { name: 'Admin' })
}

const box = () => screen.queryByRole('dialog', { name: 'Unlock Admin' })

function enter(code: string) {
  fireEvent.change(screen.getByLabelText(/6-digit code/), { target: { value: code } })
  fireEvent.click(screen.getByRole('button', { name: 'Unlock' }))
}

async function openAccess() {
  fireEvent.click(await show())
  enter('123456')
  fireEvent.click(await screen.findByRole('menuitem', { name: 'Access' }))
  return screen.findByRole('cell', { name: 'Old phone' })
}

describe('Admin’s lock', () => {
  beforeEach(() => {
    server = new Server()
    useAdminLock.setState(FRESH, true)
  })
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('asks for a code, says a wrong one is wrong, and opens the menu on the right one', async () => {
    fireEvent.click(await show())
    expect(screen.queryByRole('menu')).not.toBeInTheDocument()
    enter('999 999')
    expect(await screen.findByRole('alert')).toHaveTextContent('Wrong code.')
    enter('123456')
    expect(await screen.findByRole('menu')).toBeInTheDocument()
    expect(box()).not.toBeInTheDocument()
  })

  it('takes only six digits, and Cancel opens nothing', async () => {
    fireEvent.click(await show())
    const input = screen.getByLabelText(/6-digit code/)
    fireEvent.change(input, { target: { value: '12a34' } })
    expect(input).toHaveValue('1234')
    expect(screen.getByRole('button', { name: 'Unlock' })).toBeDisabled()
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(box()).not.toBeInTheDocument()
    expect(screen.queryByRole('menu')).not.toBeInTheDocument()
  })

  it('without a key opens at once, with no Lock', async () => {
    server.enabled = false
    fireEvent.click(await show())
    expect(screen.getByRole('menu')).toBeInTheDocument()
    expect(screen.queryByRole('menuitem', { name: 'Lock' })).not.toBeInTheDocument()
  })

  it('Lock in the menu locks it again', async () => {
    const button = await show()
    fireEvent.click(button)
    enter('123456')
    fireEvent.click(await screen.findByRole('menuitem', { name: 'Lock' }))
    await waitFor(() => {
      expect(useAdminLock.getState().locked).toBe(true)
    })
    fireEvent.click(button)
    expect(box()).toBeInTheDocument()
  })

  it('hides an open drawer when it locks, and brings back the same one after a code', async () => {
    const row = await openAccess()
    fireEvent.click(screen.getByRole('button', { name: 'Remove Old phone' })) // a half-done edit
    const panel = screen.getByTestId('access-panel')
    server.unlocked = false
    act(() => {
      useAdminLock.setState({ locked: true })
    })
    expect(panel).toHaveClass('invisible')
    enter('123456')
    await waitFor(() => {
      expect(panel).not.toHaveClass('invisible')
    })
    expect(row).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Confirm remove? Old phone' })).toBeInTheDocument()
  })

  it('closes the hidden drawer when the code is not given', async () => {
    await openAccess()
    act(() => {
      useAdminLock.setState({ locked: true })
    })
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(screen.queryByTestId('access-panel')).not.toBeInTheDocument()
  })

  it('sends a refused change again after the code', async () => {
    await openAccess()
    server.unlocked = false // it lapsed, and the page has not noticed
    fireEvent.click(screen.getByRole('button', { name: 'Remove Old phone' }))
    fireEvent.click(screen.getByRole('button', { name: 'Confirm remove? Old phone' }))
    await waitFor(() => {
      expect(box()).toBeInTheDocument()
    })
    enter('123456')
    await waitFor(() => {
      expect(screen.queryByRole('cell', { name: 'Old phone' })).not.toBeInTheDocument()
    })
    expect(server.asked.filter((a) => a === 'DELETE /api/admin/keys/1')).toHaveLength(2)
  })

  it('turns the lock off after a second click, and on again, which asks for a code', async () => {
    await openAccess()
    fireEvent.click(screen.getByRole('button', { name: 'Turn off' }))
    expect(server.enabled).toBe(true)
    fireEvent.click(screen.getByRole('button', { name: 'Confirm turn off?' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Turn on' }))
    await waitFor(() => {
      expect(box()).toBeInTheDocument()
    })
    enter('123456')
    expect(await screen.findByRole('button', { name: 'Turn off' })).toBeVisible()
  })

  it('lists the keys and says why the last one stays', async () => {
    await openAccess()
    expect(screen.getByText('never')).toBeInTheDocument()
    server.keys = KEYS.slice(0, 1)
    fireEvent.click(screen.getByRole('button', { name: 'Remove Old phone' }))
    fireEvent.click(screen.getByRole('button', { name: 'Confirm remove? Old phone' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('This is the last key')
  })
})
