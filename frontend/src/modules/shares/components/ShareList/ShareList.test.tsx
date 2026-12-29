import { act, fireEvent, render, screen, within } from '@testing-library/react'

import { NEVER, stubFetch } from '../../../../core/test/fetch'
import { openSymbol, useSharesStore } from '../../store'
import { makeOwnShare, makeShare, makeShareLive, makeShares } from '../../test/fixtures'
import type { ShareFoundOut } from '../../types'
import { TYPING_MS } from '../../useShareSearch'
import { REORDER_MS, ShareList } from './ShareList'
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

  it('lists every share, those added by hand first, each with its price and move', () => {
    render(<ShareList />)
    const rows = section('All shares').getAllByRole('listitem')
    expect(rows.map((li) => /^[A-Z]+?(?=UC|LC|\d)/.exec(li.textContent)?.[0])).toEqual([
      'CDSL',
      'RELIANCE',
      'TCS',
    ])
    const reliance = rows[1]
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
    expect(section('All shares').getAllByRole('listitem')).toHaveLength(1)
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
    expect(section('All shares').getAllByRole('listitem')[1]).toHaveTextContent('1,310.00')
    expect(matching).not.toHaveBeenCalled() // the list was not worked out again
  })

  it('ranks the list by the day’s move, and takes the order again only every few seconds', () => {
    vi.useFakeTimers()
    try {
      const INFY = makeShare({
        symbol: 'INFY',
        live: makeShareLive({ symbol: 'INFY', ltp: 1350 }),
      })
      useSharesStore.getState().applyList(makeShares([makeShare(), INFY, TCS]))
      render(<ShareList />)
      const order = () =>
        section('All shares')
          .getAllByRole('listitem')
          .map((li) => /^[A-Z]+?(?=UC|LC|\d)/.exec(li.textContent)?.[0])
      expect(order()).toEqual(['RELIANCE', 'INFY', 'TCS'])
      fireEvent.change(screen.getByLabelText('Sort by'), { target: { value: 'change' } })
      expect(order()).toEqual(['INFY', 'RELIANCE', 'TCS'])
      act(() => {
        useSharesStore.getState().applyPrices([makeShareLive({ symbol: 'TCS', ltp: 1400 })])
      })
      expect(order()).toEqual(['INFY', 'RELIANCE', 'TCS']) // its row moved, not its place
      act(() => {
        vi.advanceTimersByTime(REORDER_MS)
      })
      expect(order()).toEqual(['TCS', 'INFY', 'RELIANCE'])
      fireEvent.click(screen.getByRole('button', { name: 'Turn the order round' }))
      expect(order()).toEqual(['RELIANCE', 'INFY', 'TCS'])
      expect(localStorage.getItem('tradedisha.shareSort')).toBe('"change"')
    } finally {
      vi.useRealTimers()
    }
  })

  it('shows the figure the list is ranked by', () => {
    render(<ShareList />)
    fireEvent.change(screen.getByLabelText('Sort by'), { target: { value: 'high' } })
    // 1,300 against a 52-week high of 1,420
    expect(section('All shares').getAllByRole('listitem')[0]).toHaveTextContent('−8.5%')
  })

  describe('watchlists (spec §32.8)', () => {
    const SWING = { id: 7, name: 'Swing', symbols: ['TCS'] }
    const LONG = { id: 9, name: 'Long term', symbols: [] }
    const listed = (lists = [SWING, LONG]) => ({
      ...makeShares([makeOwnShare(), makeShare(), TCS]),
      lists,
    })
    const show = (value: string) => {
      fireEvent.change(screen.getByLabelText('Show'), { target: { value } })
    }
    beforeEach(() => {
      useSharesStore.getState().applyList(listed())
    })

    it('shows the F&O stocks alone, or one watchlist in its own order', () => {
      render(<ShareList />)
      show('fno')
      expect(section('F&O stocks').getAllByRole('listitem')).toHaveLength(2)
      show('7')
      expect(section('Swing').getAllByRole('listitem')).toHaveLength(1)
      expect(section('Swing').getByRole('button', { name: /^TCS/ })).toBeInTheDocument()
      expect(localStorage.getItem('tradedisha.shareShown')).toBe('7')
      show('9')
      expect(screen.getByText(/Nothing on Long term yet/)).toBeInTheDocument()
    })

    it('goes back to every share when the watchlist shown is gone', () => {
      localStorage.setItem('tradedisha.shareShown', '7')
      render(<ShareList />)
      expect(section('Swing').getAllByRole('listitem')).toHaveLength(1)
      act(() => {
        useSharesStore.getState().applyList(listed([LONG]))
      })
      expect(section('All shares').getAllByRole('listitem')).toHaveLength(3)
      expect(screen.getByLabelText('Show')).toHaveValue('all')
    })

    it('adds what the search finds to the watchlist shown, a listed share too', async () => {
      stubFetch(FOUND)
      localStorage.setItem('tradedisha.shareShown', '9')
      render(<ShareList />)
      type('tata')
      // TCS is on the list already, and not on Long term
      const add = await screen.findByRole('button', { name: 'Add TCS' })
      expect(section('Other shares on NSE').getAllByRole('listitem')).toHaveLength(2)
      const posted = stubFetch(listed([SWING, { ...LONG, symbols: ['TCS'] }]))
      fireEvent.click(add)
      await vi.waitFor(() => {
        expect(section('Long term').getAllByRole('listitem')).toHaveLength(1)
      })
      expect(posted[0]).toEqual({ method: 'POST', path: '/api/share-lists/9/shares/TCS' })
    })

    it('takes a share off the watchlist shown, not off the others', async () => {
      localStorage.setItem('tradedisha.shareShown', '7')
      render(<ShareList />)
      const asked = stubFetch(listed([{ ...SWING, symbols: [] }, LONG]))
      fireEvent.click(screen.getByRole('button', { name: 'Take TCS off Swing' }))
      expect(await screen.findByText(/Nothing on Swing yet/)).toBeInTheDocument()
      expect(asked[0]).toEqual({ method: 'DELETE', path: '/api/share-lists/7/shares/TCS' })
    })

    it('puts the open share on another watchlist from its row', async () => {
      useSharesStore.getState().open('TCS')
      render(<ShareList />)
      // only the open share's row has the choice, and only of the lists it is not on
      const put = screen.getByLabelText('Put TCS on a watchlist')
      expect(
        within(put)
          .getAllByRole('option')
          .map((o) => o.textContent),
      ).toEqual(['+', 'Long term'])
      expect(screen.queryByLabelText('Put RELIANCE on a watchlist')).toBeNull()
      const asked = stubFetch(listed([SWING, { ...LONG, symbols: ['TCS'] }]))
      fireEvent.change(put, { target: { value: '9' } })
      await vi.waitFor(() => {
        expect(screen.queryByLabelText('Put TCS on a watchlist')).toBeNull() // on both now
      })
      expect(asked[0]).toEqual({ method: 'POST', path: '/api/share-lists/9/shares/TCS' })
    })

    it('opens the watchlists to make, rename, order and delete them', async () => {
      render(<ShareList />)
      fireEvent.click(screen.getByRole('button', { name: 'Lists' }))
      const manager = within(screen.getByTestId('watchlists'))
      expect(manager.getAllByRole('listitem').map((li) => li.getAttribute('aria-label'))).toEqual([
        'Swing',
        'Long term',
      ])
      expect(manager.getByRole('button', { name: 'Move Swing up' })).toBeDisabled()

      let asked = stubFetch(listed([SWING, LONG, { id: 11, name: 'Banks', symbols: [] }]))
      fireEvent.change(manager.getByLabelText('New watchlist'), { target: { value: 'Banks' } })
      fireEvent.click(manager.getByRole('button', { name: 'Add' }))
      expect(await manager.findByLabelText('Name of Banks')).toBeInTheDocument()
      expect(asked[0]).toEqual({
        method: 'POST',
        path: '/api/share-lists',
        body: { name: 'Banks' },
      })
      expect(manager.getByLabelText('New watchlist')).toHaveValue('')

      asked = stubFetch(listed([LONG, SWING]))
      fireEvent.click(manager.getByRole('button', { name: 'Move Long term up' }))
      await vi.waitFor(() => {
        expect(manager.getAllByRole('listitem')[0]).toHaveAttribute('aria-label', 'Long term')
      })
      expect(asked[0]).toEqual({
        method: 'POST',
        path: '/api/share-lists/9/move',
        body: { to: 0 },
      })

      asked = stubFetch({ detail: 'there is a watchlist named Swing already' }, 409)
      fireEvent.change(manager.getByLabelText('Name of Long term'), { target: { value: 'Swing' } })
      fireEvent.click(manager.getByRole('button', { name: 'Rename' }))
      expect(await manager.findByRole('alert')).toHaveTextContent('named Swing already')
      expect(asked[0]).toEqual({
        method: 'PUT',
        path: '/api/share-lists/9',
        body: { name: 'Swing' },
      })

      asked = stubFetch(listed([LONG]))
      fireEvent.click(manager.getByRole('button', { name: 'Delete Swing' }))
      expect(asked).toEqual([]) // it asks once more first
      fireEvent.click(manager.getByRole('button', { name: 'Delete Swing?' }))
      await vi.waitFor(() => {
        expect(manager.getAllByRole('listitem')).toHaveLength(1)
      })
      expect(asked[0]).toEqual({ method: 'DELETE', path: '/api/share-lists/7' })
    })
  })

  it('says so when nothing on NSE matches', async () => {
    stubFetch([])
    render(<ShareList />)
    type('zzzz')
    expect(await screen.findByText(/No share on NSE matches “zzzz”/)).toBeInTheDocument()
  })
})
