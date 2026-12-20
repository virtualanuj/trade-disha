import { fireEvent, render, screen } from '@testing-library/react'

import { useTradeStore } from '../../store'
import { trade } from '../../test/fixtures'
import type { PaperTradeOut } from '../../types'
import { CarryBadge, ProductChoice, ProductSwitch } from './Product'

const carried: PaperTradeOut = { ...trade, product: 'CARRY', last_day: '2026-11-17' }

describe('ProductChoice', () => {
  it('offers intraday and carry, and says how long a trade may be carried', () => {
    const onChange = vi.fn()
    const { rerender } = render(
      <ProductChoice value="INTRADAY" onChange={onChange} until="2026-11-17" />,
    )
    expect(screen.getByRole('radio', { name: 'Intraday' })).toBeChecked()
    expect(screen.queryByTestId('carry-note')).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('radio', { name: 'Carry' }))
    expect(onChange).toHaveBeenCalledWith('CARRY')
    rerender(<ProductChoice value="CARRY" onChange={onChange} until="2026-11-17" />)
    expect(screen.getByTestId('carry-note')).toHaveTextContent('until 17/11/2026 at the latest')
  })

  it('does not offer a carry the server would refuse, and says why', () => {
    render(<ProductChoice value="INTRADAY" onChange={vi.fn()} refusal="too near its delivery" />)
    expect(screen.getByRole('radio', { name: 'Carry' })).toBeDisabled()
    expect(screen.getByTestId('carry-note')).toHaveTextContent('too near its delivery')
  })
})

describe('CarryBadge', () => {
  it('marks a trade held overnight, and nothing else', () => {
    const { rerender } = render(<CarryBadge trade={trade} />)
    expect(screen.queryByText('carry')).not.toBeInTheDocument()
    rerender(<CarryBadge trade={carried} />)
    expect(screen.getByText('carry').title).toContain('17/11/2026')
  })

  it('warns of a margin call, and when it closes the trade', () => {
    const due = Date.UTC(2026, 10, 17, 4, 0) // 09:30 IST
    render(<CarryBadge trade={{ ...carried, call_due: due }} />)
    expect(screen.getByText('margin call').title).toContain('17/11/2026 09:30')
  })
})

describe('ProductSwitch', () => {
  it('carries an intraday trade, and takes the server’s copy of it', async () => {
    const save = vi.fn().mockResolvedValue(carried)
    useTradeStore.setState({ trades: [trade] })
    render(<ProductSwitch trade={trade} save={save} />)
    fireEvent.click(screen.getByRole('button', { name: 'Carry' }))
    expect(save).toHaveBeenCalledWith('t1', 'CARRY')
    await vi.waitFor(() => {
      expect(useTradeStore.getState().trades).toEqual([carried])
    })
  })

  it('makes a carried trade intraday again, and shows a refusal', async () => {
    const save = vi.fn().mockRejectedValue(new Error('past the square-off time of its last day'))
    render(<ProductSwitch trade={carried} save={save} />)
    fireEvent.click(screen.getByRole('button', { name: 'Intraday' }))
    expect(save).toHaveBeenCalledWith('t1', 'INTRADAY')
    expect(await screen.findByRole('alert')).toHaveTextContent('Not changed: past the square-off')
  })
})
