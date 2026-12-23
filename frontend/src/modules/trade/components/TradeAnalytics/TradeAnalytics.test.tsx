import { fireEvent, render, screen, within } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { resetStores } from '../../../../apps/test/modules'
import { WithModules } from '../../../../apps/test/WithModules'
import type { PaperTradeOut } from '../../types'
import type { LoadTrades } from '../../lib/useTradeRows'
import { useTradeStore } from '../../store'
import { closedTrade, trade } from '../../test/fixtures'
import { TradeAnalytics } from './TradeAnalytics'

const ist = (text: string) => Date.parse(`${text}+05:30`)

const friday = closedTrade('f', -300, { entry_ts: ist('2026-12-11T10:00:00') })
const monday = closedTrade('m', 600, {
  entry_ts: ist('2026-12-14T09:20:00'),
  expiry_when: 'day_before',
})
const gold = closedTrade('g', 150, {
  entry_ts: ist('2026-12-14T21:00:00'),
  index: 'GOLD',
  direction: 'SELL_FUT',
  trading_symbol: 'GOLD FUT 05 FEB 27',
})
const opened: PaperTradeOut = { ...trade, id: 'o' }

function setup(trades: PaperTradeOut[]) {
  const load = vi.fn<LoadTrades>(() => Promise.resolve(trades))
  render(<TradeAnalytics markets={['NIFTY', 'GOLD']} revision={0} load={load} />, {
    wrapper: WithModules,
  })
  return load
}

const row = (id: string) => screen.getByTestId(`pattern-${id}`)

beforeEach(resetStores)

describe('the Analytics tab (enhancement 87)', () => {
  it('has the headline figures, open trades counted apart, and the by-market table', async () => {
    setup([friday, monday, gold, opened])
    expect(await screen.findByTestId('summary-net')).toHaveTextContent('+₹450')
    expect(screen.getByTestId('summary-open')).toHaveTextContent('1 open')
    expect(screen.getByTestId('summary-row-bullion')).toHaveTextContent('+₹150')
  })

  it('lists the top gainers and losers, each opening its chart', async () => {
    setup([friday, monday, gold])
    const gainers = within(await screen.findByTestId('top-gainers'))
    expect(gainers.getAllByTestId(/^top-trade-/).map((r) => r.dataset.testid)).toEqual([
      'top-trade-m',
      'top-trade-g',
    ])
    const loser = within(screen.getByTestId('top-losers')).getByTestId('top-trade-f')
    expect(loser).toHaveTextContent('11/12/2026')
    expect(loser).toHaveTextContent('−₹300')
    fireEvent.click(within(loser).getByRole('button', { name: /Chart of NIFTY/ }))
    expect(useTradeStore.getState().chartTradeId).toBe('f')
  })

  it('shows the patterns by weekday, expiry, entry time and time held', async () => {
    setup([friday, monday, gold])
    expect(await screen.findByTestId('pattern-weekday-1')).toHaveTextContent('Monday12100%')
    expect(row('weekday-1')).toHaveTextContent('+₹750')
    expect(row('weekday-5')).toHaveTextContent('−₹300')
    expect(row('expiry-day_before')).toHaveTextContent('+₹600')
    expect(row('hour-21')).toHaveTextContent('21:00–22:00')
    expect(row('held-15m')).toHaveTextContent('5–15 min')
    expect(row('weekday-1')).toHaveAttribute('title', 'One day: 14/12/2026 +₹750')
  })

  it('suggests one market for the expiries only while several are shown', async () => {
    setup([monday, gold])
    expect(await screen.findByTestId('pattern-expiry')).toHaveTextContent('Pick one market')
  })

  it('needs no such note for one market', async () => {
    setup([friday, monday])
    expect(await screen.findByTestId('pattern-expiry')).not.toHaveTextContent('Pick one market')
  })

  it('follows every filter', async () => {
    const load = setup([friday, monday, gold])
    await screen.findByTestId('summary-net')
    fireEvent.change(screen.getByLabelText('Exit'), { target: { value: 'STOP' } })
    expect(screen.getByTestId('summary-net')).toHaveTextContent('−₹300')
    expect(screen.queryByTestId('pattern-weekday-1')).toBeNull()
    expect(screen.getByTestId('top-gainers')).toHaveTextContent('No winning trades.')
    fireEvent.change(screen.getByLabelText('Market'), { target: { value: 'NIFTY' } })
    expect(load.mock.lastCall?.[0]).toEqual({ index: 'NIFTY', from: '', to: '' })
  })

  it('has no patterns while only open trades match', async () => {
    setup([opened])
    expect(await screen.findByTestId('summary-open')).toHaveTextContent('1 open')
    expect(screen.queryByTestId('pattern-weekday')).toBeNull()
  })

  it('has today first, above the filters, even when no trade matches them', async () => {
    const load = vi.fn<LoadTrades>(() => Promise.resolve([]))
    render(<TradeAnalytics markets={[]} revision={0} load={load} today={<p>the day</p>} />, {
      wrapper: WithModules,
    })
    await screen.findByText('No paper trades match.')
    expect(screen.getByTestId('trade-analytics').firstElementChild).toHaveTextContent('the day')
  })

  it('says when nothing matches', async () => {
    setup([])
    expect(await screen.findByText('No paper trades match.')).toBeInTheDocument()
  })

  it('says why the trades could not be loaded', async () => {
    const load = vi.fn<LoadTrades>(() => Promise.reject(new Error('no network')))
    render(<TradeAnalytics markets={[]} revision={0} load={load} />, { wrapper: WithModules })
    expect(await screen.findByRole('alert')).toHaveTextContent('no network')
  })
})
