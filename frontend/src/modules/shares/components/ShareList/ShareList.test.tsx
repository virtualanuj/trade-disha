import { act, fireEvent, render, screen, within } from '@testing-library/react'

import { NEVER, stubFetch } from '../../../../core/test/fetch'
import { openSymbol, useSharesStore } from '../../store'
import { makeOwnShare, makeShare, makeShareLive, makeShares } from '../../test/fixtures'
import type { ShareFoundOut } from '../../types'
import { TYPING_MS } from '../../useShareSearch'
import { ShareList } from './ShareList'
import { matching } from '../../views'

vi.mock('../../views', async (original) => {
  const real = await original<typeof import('../../views')>()
  return { ...real, matching: vi.fn(real.matching) }
})

const INITIAL = useSharesStore.getState()
const TCS = makeShare({ symbol: 'TCS', name: 'TATA CONSULTANCY SERV LT' })
const FOUND: ShareFoundOut[] = [
  { symbol: 'TATATECH', name: 'TATA TECHNOLOGIES LTD', series: 'EQ', listed: false },
  { symbol: 'TCS', name: 'TATA CONSULTANCY SERV LT', series: 'EQ', listed: true },
]

const type = (text: string) => {
  fireEvent.change(screen.getByRole('searchbox', { name: 'Search shares' }), {
    target: { value: text },
  })
}
const section = (name: string) => within(screen.getByRole('region', { name }))

describe('ShareList', () => {
  beforeEach(() => {
    localStorage.clear()
    useSharesStore.setState(INITIAL, true)
    useSharesStore.getState().applyList(makeShares([makeOwnShare(), makeShare(), TCS]))
  })

  it('lists the shares added by hand first, each with its price and move', () => {
    render(<ShareList />)
    expect(section('Added by you').getAllByRole('listitem')).toHaveLength(1)
    const reliance = section('F&O stocks').getAllByRole('listitem')[0]
    expect(reliance).toHaveTextContent('RELIANCE1,300.00+1.00%')
    act(() => {
      useSharesStore.getState().applyPrices([makeShareLive({ ltp: 1415.8 })])
    })
    expect(reliance).toHaveTextContent('RELIANCEUC1,415.80+10.00%') // at its upper circuit
  })

  it('opens the share clicked', () => {
    render(<ShareList />)
    fireEvent.click(screen.getByRole('button', { name: /^TCS/ }))
    expect(openSymbol(useSharesStore.getState())).toBe('TCS')
    expect(screen.getByRole('button', { name: /^TCS/ })).toHaveAttribute('aria-current', 'true')
  })

  it('narrows the list as it is typed and finds the rest of NSE, to add and open', async () => {
    const asked = stubFetch(FOUND)
    render(<ShareList />)
    type('tata')
    expect(section('F&O stocks').getAllByRole('listitem')).toHaveLength(1)
    const add = await screen.findByRole('button', { name: 'Add TATATECH' })
    expect(asked).toEqual([{ method: 'GET', path: '/api/shares/search?q=tata' }])
    expect(section('Other shares on NSE').getAllByRole('listitem')).toHaveLength(1) // not TCS

    const own = makeOwnShare({ symbol: 'TATATECH', name: 'TATA TECHNOLOGIES LTD' })
    const posted = stubFetch(makeShares([own, makeShare(), TCS]))
    fireEvent.click(add)
    await vi.waitFor(() => {
      expect(openSymbol(useSharesStore.getState())).toBe('TATATECH')
    })
    expect(posted[0]).toEqual({ method: 'POST', path: '/api/shares/TATATECH' })
    expect(screen.getByRole('searchbox')).toHaveValue('')
  })

  it('waits for typing to stop, and asks nothing for one letter', () => {
    vi.useFakeTimers()
    const asked = stubFetch([])
    render(<ShareList />)
    type('t')
    vi.advanceTimersByTime(TYPING_MS * 2)
    type('ta')
    vi.advanceTimersByTime(TYPING_MS / 2)
    type('tat')
    vi.advanceTimersByTime(TYPING_MS)
    expect(asked.map((a) => a.path)).toEqual(['/api/shares/search?q=tat'])
    vi.useRealTimers()
  })

  it('takes off only a share added by hand, and says why the server would not', async () => {
    const asked = stubFetch({ detail: 'you hold CDSL' }, 409)
    render(<ShareList />)
    expect(screen.queryByRole('button', { name: 'Take TCS off the list' })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Take CDSL off the list' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('you hold CDSL')
    expect(asked[0]).toEqual({ method: 'DELETE', path: '/api/shares/CDSL' })
    expect(screen.getByRole('button', { name: /^CDSL/ })).toBeInTheDocument()
  })

  it('asks the server once however often Add or the cross is clicked meanwhile', async () => {
    stubFetch(FOUND)
    render(<ShareList />)
    type('tata')
    const add = await screen.findByRole('button', { name: 'Add TATATECH' })
    const asked = stubFetch(NEVER)
    fireEvent.click(add)
    fireEvent.click(add)
    expect(add).toBeDisabled()
    type('')
    const cross = screen.getByRole('button', { name: 'Take CDSL off the list' })
    fireEvent.click(cross)
    fireEvent.click(cross)
    expect(cross).toBeDisabled()
    expect(asked).toEqual([
      { method: 'POST', path: '/api/shares/TATATECH' },
      { method: 'DELETE', path: '/api/shares/CDSL' },
    ])
  })

  it('draws a share’s row again when its price moves, not the whole list', () => {
    render(<ShareList />)
    vi.mocked(matching).mockClear()
    act(() => {
      useSharesStore.getState().applyPrices([makeShareLive({ ltp: 1310 })])
    })
    expect(section('F&O stocks').getAllByRole('listitem')[0]).toHaveTextContent('1,310.00')
    expect(matching).not.toHaveBeenCalled() // the list was not worked out again
  })

  it('says so when nothing on NSE matches', async () => {
    stubFetch([])
    render(<ShareList />)
    type('zzzz')
    expect(await screen.findByText(/No share on NSE matches “zzzz”/)).toBeInTheDocument()
  })
})
