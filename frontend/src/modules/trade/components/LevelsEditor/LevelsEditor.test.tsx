import { act, fireEvent, render, screen } from '@testing-library/react'

import { trade } from '../../test/fixtures'
import { LevelsEditor } from './LevelsEditor'

const box = (name: string) => screen.getByRole('spinbutton', { name })

describe('LevelsEditor', () => {
  it('starts from the trade levels and saves the new ones', async () => {
    const save = vi.fn().mockResolvedValue(trade)
    const onDone = vi.fn()
    render(<LevelsEditor trade={trade} onDone={onDone} save={save} />)
    expect(box('Target')).toHaveValue(130)
    expect(box('Stop')).toHaveValue(85)
    fireEvent.change(box('Target'), { target: { value: '140' } })
    fireEvent.change(box('Stop'), { target: { value: '95.45' } })
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Save' }))
      await Promise.resolve()
    })
    expect(save).toHaveBeenCalledWith('t1', 140, 95.45)
    expect(onDone).toHaveBeenCalled()
  })

  it('shows the net P&L at the levels as they are typed, from the fill (E58)', () => {
    render(<LevelsEditor trade={trade} onDone={vi.fn()} save={vi.fn()} />)
    const pnl = screen.getByTestId('level-pnl') // entry 101, 65 units, ₹60 cost
    expect(pnl).toHaveTextContent('At target +₹1,825')
    expect(pnl).toHaveTextContent('At stop −₹1,100')
    fireEvent.change(box('Stop'), { target: { value: '95' } })
    expect(pnl).toHaveTextContent('At stop −₹450')
    fireEvent.change(box('Stop'), { target: { value: '95.4' } }) // 5.60 x 65 + 60
    expect(pnl).toHaveTextContent('At stop −₹424')
  })

  it('shows the refusal and stays open', async () => {
    const save = vi.fn().mockRejectedValue(new Error('the stop 120 must be below the price 111'))
    const onDone = vi.fn()
    render(<LevelsEditor trade={trade} onDone={onDone} save={save} />)
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Save' }))
      await Promise.resolve()
    })
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Not changed: the stop 120 must be below the price 111',
    )
    expect(onDone).not.toHaveBeenCalled()
  })

  it('needs both numbers', () => {
    const save = vi.fn()
    render(<LevelsEditor trade={trade} onDone={vi.fn()} save={save} />)
    fireEvent.change(box('Stop'), { target: { value: '' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    expect(screen.getByRole('alert')).toHaveTextContent('enter a number for both')
    expect(save).not.toHaveBeenCalled()
  })

  it('cancels without saving', () => {
    const save = vi.fn()
    const onDone = vi.fn()
    render(<LevelsEditor trade={trade} onDone={onDone} save={save} />)
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(onDone).toHaveBeenCalled()
    expect(save).not.toHaveBeenCalled()
  })
})

it.each([
  ['an option', 0.05, '0.05'],
  ['an MCX future', 1, '1'],
  ['a market not loaded', null, 'any'],
])('steps the boxes by the exchange’s tick: %s (E92)', (_, tick, step) => {
  render(<LevelsEditor trade={{ ...trade, tick }} onDone={vi.fn()} save={vi.fn()} />)
  expect(box('Target')).toHaveAttribute('step', step)
  expect(box('Stop')).toHaveAttribute('step', step)
})
