import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it } from 'vitest'

import { getJson } from '../../api/client'
import { page, recheckSession, useSession } from '../../lib/session'
import { stubFetch } from '../../test/fetch'
import { UserMenu } from '../UserMenu/UserMenu'
import { Gate } from './Gate'

const START = useSession.getState()
const show = () =>
  render(
    <Gate>
      <p>the app</p>
      <UserMenu />
    </Gate>,
  )
const nameBox = () => screen.getByLabelText('Name')
const codeBox = () => screen.getByLabelText('Code from your authenticator app')
const button = () => screen.getByRole('button', { name: 'Sign in' })

describe('the sign-in', () => {
  const restart = vi.fn()

  beforeEach(() => {
    useSession.setState(START, true)
    localStorage.clear()
    restart.mockReset()
    vi.spyOn(page, 'restart').mockImplementation(restart)
  })

  it('is not there where nobody signs in, and nothing is asked again', async () => {
    const asked = stubFetch({ sign_in: false, name: null })
    show()
    expect(screen.queryByText('the app')).not.toBeInTheDocument() // not before the answer
    expect(await screen.findByText('the app')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Sign out' })).not.toBeInTheDocument()
    recheckSession()
    expect(asked).toHaveLength(1)
  })

  it('shows the app, with its own word for the server, when there is no answer', async () => {
    stubFetch('', 502)
    show()
    expect(await screen.findByText('the app')).toBeInTheDocument()
    stubFetch({ sign_in: true, name: null })
    act(recheckSession) // the socket closed: ask again
    expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeInTheDocument()
  })

  it('takes a name and six digits, and starts the page afresh', async () => {
    stubFetch({ sign_in: true, name: null })
    const { unmount } = show()
    expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeInTheDocument()
    expect(screen.queryByText('the app')).not.toBeInTheDocument()
    expect(nameBox()).toHaveFocus()

    fireEvent.change(nameBox(), { target: { value: 'anuj' } })
    fireEvent.change(codeBox(), { target: { value: '12 34' } })
    expect(button()).toBeDisabled()
    fireEvent.change(codeBox(), { target: { value: '123 4567' } })
    expect(codeBox()).toHaveValue('123456')

    const asked = stubFetch('', 204)
    fireEvent.click(button())
    await waitFor(() => {
      expect(restart).toHaveBeenCalledOnce()
    })
    expect(asked).toEqual([
      { method: 'POST', path: '/api/session', body: { name: 'anuj', code: '123456' } },
    ])

    unmount()
    stubFetch({ sign_in: true, name: null })
    show() // the next day: only the code is left to type
    expect(nameBox()).toHaveValue('anuj')
    expect(codeBox()).toHaveFocus()
  })

  it('says why a code was not taken, and clears it', async () => {
    stubFetch({ sign_in: true, name: null })
    show()
    await screen.findByRole('heading', { name: 'Sign in' })
    fireEvent.change(nameBox(), { target: { value: 'anuj' } })
    fireEvent.change(codeBox(), { target: { value: '123456' } })
    stubFetch({ detail: 'Too many wrong codes.' }, 429)
    fireEvent.click(button())
    expect(await screen.findByRole('alert')).toHaveTextContent('Too many wrong codes.')
    expect(codeBox()).toHaveValue('')
    expect(restart).not.toHaveBeenCalled()
  })

  it('comes back when the server refuses a call, the day being over', async () => {
    stubFetch({ sign_in: true, name: 'anuj' })
    show()
    expect(await screen.findByText('the app')).toBeInTheDocument()
    expect(screen.getByText('anuj')).toBeInTheDocument()

    vi.stubGlobal('fetch', (path: string) =>
      Promise.resolve(
        path === '/api/session'
          ? Response.json({ sign_in: true, name: null })
          : Response.json({ detail: 'sign_in' }, { status: 401 }),
      ),
    )
    await act(async () => {
      await expect(getJson('/api/health')).rejects.toThrow('sign_in') // the server's reason
    })
    expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeInTheDocument()
    expect(screen.queryByText('the app')).not.toBeInTheDocument()
  })

  it('signs out, or says that it did not', async () => {
    stubFetch({ sign_in: true, name: 'anuj' })
    show()
    const out = await screen.findByRole('button', { name: 'Sign out' })
    stubFetch('', 500)
    fireEvent.click(out)
    expect(await screen.findByRole('alert')).toHaveTextContent('not signed out')
    expect(restart).not.toHaveBeenCalled()
    const asked = stubFetch('', 204)
    fireEvent.click(out)
    await waitFor(() => {
      expect(restart).toHaveBeenCalledOnce()
    })
    expect(asked).toEqual([{ method: 'DELETE', path: '/api/session' }])
  })
})
