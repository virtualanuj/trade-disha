import { act, fireEvent, render, screen, within } from '@testing-library/react'

import { stubFetch } from '../../../../core/test/fetch'
import { WithTrading } from '../../../../core/test/trading'
import { useSharesStore } from '../../store'
import { makeOwnShare, makeShare, makeShareLive, makeShares, makeYear } from '../../test/fixtures'
import type { SharesOut } from '../../types'
import { WatchlistTabs } from './WatchlistTabs'

const RELIANCE = makeShare({
  symbol: 'RELIANCE',
  name: 'RELIANCE INDUSTRIES LTD',
  live: makeShareLive({
    symbol: 'RELIANCE',
    ltp: 1310,
    prev_close: 1300,
    day_open: 1302,
    day_high: 1315,
    day_low: 1298,
    volume: 250000,
  }),
  year: makeYear({ high: 1400, low: 1100 }),
})
const CDSL = makeOwnShare()
const ENERGY = { id: 1, name: 'Energy', symbols: ['RELIANCE', 'GONE'] }
const OTHERS = { id: 2, name: 'Others', symbols: ['CDSL'] }

const listed = (lists: SharesOut['lists']): SharesOut => ({
  ...makeShares([RELIANCE, CDSL]),
  lists,
})
const tabs = () =>
  screen.getAllByRole('tab').map((t) => (t.ariaSelected === 'true' ? '>' : '') + t.textContent)
const rows = () => within(screen.getByRole('table')).getAllByRole('row').slice(1)

describe('WatchlistTabs', () => {
  beforeEach(() => {
    localStorage.clear()
    useSharesStore.getState().applyList(listed([ENERGY, OTHERS]))
  })

  it('has a tab for each watchlist, the first open, with its shares and their day', () => {
    render(<WatchlistTabs onOpen={() => undefined} />)
    expect(tabs()).toEqual(['>Energy', 'Others', 'Manage lists'])
    expect(screen.getByRole('table', { name: 'Shares on Energy' })).toBeInTheDocument()
    expect(rows().map((r) => r.textContent)).toEqual([
      'RELIANCERELIANCE INDUSTRIES LTD1,310.00+10.00 (+0.77%)1,302.001,315.001,298.001,300.002,50,0001,100.00 – 1,400.00✕',
      // a share the list no longer has: by its symbol, with nothing to trade
      'GONE no price————————✕',
    ])
  })

  it('draws a row again when its price moves', () => {
    render(<WatchlistTabs onOpen={() => undefined} />)
    act(() => {
      useSharesStore.getState().applyPrices([{ ...RELIANCE.live, ltp: 1290 }])
    })
    expect(rows()[0]).toHaveTextContent('1,290.00−10.00 (−0.77%)')
  })

  it('remembers the tab chosen, and goes to the first when its watchlist is gone', () => {
    const { unmount } = render(<WatchlistTabs onOpen={() => undefined} />)
    fireEvent.click(screen.getByRole('tab', { name: 'Others' }))
    expect(rows().map((r) => r.textContent)).toHaveLength(1)
    unmount()
    render(<WatchlistTabs onOpen={() => undefined} />)
    expect(tabs()).toEqual(['Energy', '>Others', 'Manage lists'])
    act(() => {
      useSharesStore.getState().applyList(listed([ENERGY]))
    })
    expect(tabs()).toEqual(['>Energy', 'Manage lists'])
  })

  it('offers Buy and Sell in each row where the app trades shares, and not where it does not', () => {
    const { unmount } = render(<WatchlistTabs onOpen={() => undefined} />)
    expect(screen.queryByTestId('share-actions')).not.toBeInTheDocument()
    unmount()
    render(
      <WithTrading>
        <WatchlistTabs onOpen={() => undefined} />
      </WithTrading>,
    )
    // not for the share without a price
    expect(screen.getAllByTestId('share-actions').map((x) => x.textContent)).toEqual([
      'RELIANCE at 1310 in a row',
    ])
  })

  it('opens a share by its name, and takes one off by its cross', async () => {
    const asked = stubFetch(listed([{ ...ENERGY, symbols: ['RELIANCE'] }, OTHERS]))
    const onOpen = vi.fn()
    render(<WatchlistTabs onOpen={onOpen} />)
    fireEvent.click(screen.getByRole('button', { name: /RELIANCE INDUSTRIES/ }))
    expect(onOpen).toHaveBeenCalledWith('RELIANCE')
    fireEvent.click(screen.getByRole('button', { name: 'Take GONE off Energy' }))
    await vi.waitFor(() => {
      expect(rows()).toHaveLength(1)
    })
    expect(asked.at(-1)).toMatchObject({ path: '/api/share-lists/1/shares/GONE', method: 'DELETE' })
  })

  it('says why when a change is refused', async () => {
    stubFetch({ detail: 'the list is full' }, 409)
    render(<WatchlistTabs onOpen={() => undefined} />)
    fireEvent.click(screen.getByRole('button', { name: 'Take GONE off Energy' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('the list is full')
  })

  it('manages the lists on a tab of its own, and goes to a new one’s tab', async () => {
    stubFetch(listed([ENERGY, OTHERS, { id: 3, name: 'Metals', symbols: [] }]))
    render(<WatchlistTabs onOpen={() => undefined} />)
    fireEvent.click(screen.getByRole('tab', { name: 'Manage lists' }))
    fireEvent.change(screen.getByRole('textbox', { name: 'New watchlist' }), {
      target: { value: 'Metals' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Add' }))
    await vi.waitFor(() => {
      expect(tabs()).toEqual(['Energy', 'Others', '>Metals', 'Manage lists'])
    })
    expect(screen.getByText(/Nothing on Metals yet/)).toBeInTheDocument()
    expect(screen.getByRole('combobox', { name: 'Add a share to Metals' })).toBeVisible()
  })

  it('with no watchlist is on the tab that makes one', () => {
    act(() => {
      useSharesStore.getState().applyList(listed([]))
    })
    render(<WatchlistTabs onOpen={() => undefined} />)
    expect(tabs()).toEqual(['>Manage lists'])
    expect(screen.getByTestId('watchlists')).toBeInTheDocument()
  })
})
