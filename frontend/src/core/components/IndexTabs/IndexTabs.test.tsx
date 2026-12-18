import { fireEvent, render, screen } from '@testing-library/react'

import { shownGroups, tabGroups } from '../../lib/tabs'
import { IndexTabs } from './IndexTabs'

describe('IndexTabs (E32)', () => {
  const groups = tabGroups([
    { exchange: 'NSE', tabs: ['NIFTY', 'FINNIFTY'] },
    { exchange: 'MCX', tabs: ['GOLD', 'SILVER'] },
  ])

  it('labels each exchange and names each tab by its exchange', () => {
    render(<IndexTabs groups={groups} selected="GOLD" onSelect={vi.fn()} />)
    expect(screen.getByRole('tablist')).toHaveTextContent('NSENIFTYFINNIFTYMCXGOLDSILVER')
    expect(screen.getByRole('tab', { name: 'MCX GOLD' })).toHaveAttribute('aria-selected', 'true')
    expect(screen.getByRole('tab', { name: 'NSE NIFTY' })).toHaveAttribute('aria-selected', 'false')
    expect(screen.queryByRole('tab', { name: 'NSE BULLION' })).toBeNull() // removed (E62)
  })

  it('selects a tab by its id', () => {
    const onSelect = vi.fn()
    render(<IndexTabs groups={groups} selected="NIFTY" onSelect={onSelect} />)
    fireEvent.click(screen.getByRole('tab', { name: 'NSE FINNIFTY' }))
    fireEvent.click(screen.getByRole('tab', { name: 'MCX SILVER' }))
    expect(onSelect.mock.calls).toEqual([['FINNIFTY'], ['SILVER']])
  })
})

describe('IndexTabs: showing and hiding an exchange', () => {
  const groups = tabGroups([
    { exchange: 'NSE', tabs: ['NIFTY', 'FINNIFTY'] },
    { exchange: 'MCX', tabs: ['GOLD', 'SILVER'] },
  ])

  it('collapses a hidden exchange to its label with its tab count', () => {
    render(
      <IndexTabs
        groups={shownGroups(groups, ['NSE'])}
        selected="GOLD"
        onSelect={vi.fn()}
        onToggle={vi.fn()}
      />,
    )
    expect(screen.queryByRole('tab', { name: 'NSE NIFTY' })).not.toBeInTheDocument()
    const nse = screen.getByRole('button', { name: 'Show the NSE tabs (2)' })
    expect(nse).toHaveAttribute('aria-expanded', 'false')
    expect(nse).toHaveTextContent('NSE ▸ 2')
    expect(screen.getByRole('tab', { name: 'MCX GOLD' })).toBeInTheDocument()
  })

  it('toggles an exchange from its label', () => {
    const onToggle = vi.fn()
    render(
      <IndexTabs
        groups={shownGroups(groups, [])}
        selected="NIFTY"
        onSelect={vi.fn()}
        onToggle={onToggle}
      />,
    )
    const nse = screen.getByRole('button', { name: 'Hide the NSE tabs' })
    expect(nse).toHaveAttribute('aria-expanded', 'true')
    fireEvent.click(nse)
    expect(onToggle).toHaveBeenCalledWith('NSE')
  })

  it('cannot hide the only open exchange', () => {
    render(
      <IndexTabs
        groups={shownGroups(tabGroups([{ exchange: 'NSE', tabs: ['NIFTY'] }]), [])}
        selected="NIFTY"
        onSelect={vi.fn()}
        onToggle={vi.fn()}
      />,
    )
    expect(screen.queryByRole('button', { name: /NSE tabs/ })).not.toBeInTheDocument()
    expect(screen.getByRole('tablist')).toHaveTextContent('NSENIFTY')
  })
})
