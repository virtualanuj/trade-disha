import { act, fireEvent, render, screen, within } from '@testing-library/react'

import { stubFetch } from '../../../../core/test/fetch'
import type { ShareFoundOut } from '../../types'
import { TYPING_MS } from '../../useShareSearch'
import { SharePicker } from './SharePicker'

const FOUND: ShareFoundOut[] = [
  { symbol: 'TATAMOTORS', name: 'TATA MOTORS LIMITED', series: 'EQ', listed: true },
  { symbol: 'TATASTEEL', name: 'TATA STEEL LIMITED', series: 'EQ', listed: true },
  { symbol: 'TCS', name: 'TATA CONSULTANCY SERV LT', series: 'EQ', listed: false },
]

/** type into the field and let the search answer */
async function type(text: string): Promise<HTMLElement> {
  const field = screen.getByRole('combobox', { name: 'Add a share' })
  fireEvent.change(field, { target: { value: text } })
  await act(async () => {
    await vi.advanceTimersByTimeAsync(TYPING_MS)
  })
  return field
}

describe('SharePicker', () => {
  beforeEach(() => {
    vi.useFakeTimers()
  })
  afterEach(() => {
    vi.useRealTimers()
  })

  it('lists the shares that match what is typed, symbol and company, and picks on a press', async () => {
    const asked = stubFetch(FOUND)
    const onPick = vi.fn()
    render(<SharePicker label="Add a share" has={[]} busy={false} onPick={onPick} />)
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument()
    const field = await type('tata')
    expect(asked.at(-1)?.path).toBe('/api/shares/search?q=tata')
    const options = within(screen.getByRole('listbox')).getAllByRole('option')
    expect(options.map((o) => o.textContent)).toEqual([
      'TATAMOTORSTATA MOTORS LIMITED',
      'TATASTEELTATA STEEL LIMITED',
      'TCSTATA CONSULTANCY SERV LT',
    ])
    fireEvent.mouseDown(screen.getByRole('option', { name: /TCS/ }))
    expect(onPick).toHaveBeenCalledWith('TCS')
    expect(field).toHaveValue('')
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument()
  })

  it('picks with the arrows and Enter, the first when no arrow was pressed', async () => {
    stubFetch(FOUND)
    const onPick = vi.fn()
    render(<SharePicker label="Add a share" has={[]} busy={false} onPick={onPick} />)
    let field = await type('tata')
    fireEvent.keyDown(field, { key: 'Enter' })
    expect(onPick).toHaveBeenLastCalledWith('TATAMOTORS')
    field = await type('tata')
    fireEvent.keyDown(field, { key: 'ArrowDown' })
    expect(screen.getByRole('option', { selected: true })).toHaveTextContent('TATASTEEL')
    // two presses before the page is drawn again move two steps
    act(() => {
      fireEvent.keyDown(field, { key: 'ArrowUp' })
      fireEvent.keyDown(field, { key: 'ArrowUp' })
    })
    expect(screen.getByRole('option', { selected: true })).toHaveTextContent('TCS')
    fireEvent.keyDown(field, { key: 'Enter' })
    expect(onPick).toHaveBeenLastCalledWith('TCS')
  })

  it('does not pick a share that is on the list already, and says so', async () => {
    stubFetch(FOUND)
    const onPick = vi.fn()
    render(<SharePicker label="Add a share" has={['TATAMOTORS']} busy={false} onPick={onPick} />)
    const field = await type('tata')
    expect(screen.getByRole('option', { name: /TATAMOTORS/ })).toHaveTextContent('on it')
    fireEvent.keyDown(field, { key: 'Enter' })
    expect(onPick).not.toHaveBeenCalled()
    expect(field).toHaveValue('tata')
  })

  it('says when nothing matches, and Escape empties the field', async () => {
    stubFetch([])
    const onPick = vi.fn()
    render(<SharePicker label="Add a share" has={[]} busy={false} onPick={onPick} />)
    const field = await type('zzzz')
    expect(screen.getByRole('listbox')).toHaveTextContent('No share on NSE matches “zzzz”.')
    fireEvent.keyDown(field, { key: 'Enter' })
    expect(onPick).not.toHaveBeenCalled()
    fireEvent.keyDown(field, { key: 'Escape' })
    expect(field).toHaveValue('')
  })
})
