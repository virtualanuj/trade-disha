import { act, fireEvent, render, screen, within } from '@testing-library/react'

import { stubFetch } from '../../../../core/test/fetch'
import { useSharesStore } from '../../store'
import { makeShares } from '../../test/fixtures'
import type { SharesOut } from '../../types'
import { TYPING_MS } from '../../useShareSearch'
import { Watchlists } from './Watchlists'

const withLists = (lists: SharesOut['lists']): SharesOut => ({ ...makeShares(), lists })
const BANKS = { id: 1, name: 'Banks', symbols: ['HDFCBANK'] }

describe('Watchlists', () => {
  beforeEach(() => {
    useSharesStore.getState().applyList(withLists([BANKS]))
  })

  it('opens a new watchlist at once for its shares', async () => {
    const asked = stubFetch(withLists([BANKS, { id: 2, name: 'Metals', symbols: [] }]))
    render(<Watchlists />)
    expect(screen.queryByRole('combobox')).not.toBeInTheDocument()
    fireEvent.change(screen.getByRole('textbox', { name: 'New watchlist' }), {
      target: { value: 'Metals' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Add' }))
    expect(await screen.findByRole('combobox', { name: 'Add a share to Metals' })).toBeVisible()
    expect(asked.at(-1)).toMatchObject({ path: '/api/share-lists', body: { name: 'Metals' } })
    expect(screen.getByText(/No shares yet/)).toBeInTheDocument()
  })

  it('shows a watchlist’s shares, adds the one picked from what matches and takes one off', async () => {
    vi.useFakeTimers()
    try {
      const found = [{ symbol: 'ICICIBANK', name: 'ICICI BANK LTD.', series: 'EQ', listed: true }]
      const after = withLists([{ ...BANKS, symbols: ['HDFCBANK', 'ICICIBANK'] }])
      const asked = stubFetch(after, 200, { '/search?q=icici': found })
      render(<Watchlists />)
      fireEvent.click(screen.getByRole('button', { name: 'Shares of Banks' }))
      const shares = screen.getByRole('list', { name: 'Shares on Banks' })
      expect(within(shares).getAllByRole('listitem')).toHaveLength(1)
      fireEvent.change(screen.getByRole('combobox', { name: 'Add a share to Banks' }), {
        target: { value: 'icici' },
      })
      await act(async () => {
        await vi.advanceTimersByTimeAsync(TYPING_MS)
      })
      fireEvent.mouseDown(screen.getByRole('option', { name: /ICICIBANK/ }))
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0)
      })
      expect(asked.at(-1)).toMatchObject({
        path: '/api/share-lists/1/shares/ICICIBANK',
        method: 'POST',
      })
      expect(
        within(shares)
          .getAllByRole('listitem')
          .map((x) => x.textContent),
      ).toEqual(['HDFCBANK✕', 'ICICIBANK✕'])
      fireEvent.click(screen.getByRole('button', { name: 'Take HDFCBANK off Banks' }))
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0)
      })
      expect(asked.at(-1)).toMatchObject({
        path: '/api/share-lists/1/shares/HDFCBANK',
        method: 'DELETE',
      })
    } finally {
      vi.useRealTimers()
    }
  })
})
