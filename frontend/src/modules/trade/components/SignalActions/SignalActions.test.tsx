import { act, fireEvent, render, screen } from '@testing-library/react'

import { WithModules } from '../../../../apps/test/WithModules'
import { resetStores } from '../../../../apps/test/modules'
import type { SignalOut } from '../../../../core/api/types'
import { useMarketStore } from '../../../../core/state/store'
import { makeHello, makeSignal } from '../../../../core/test/fixtures'
import { forgetLots, rememberLots, rememberedLots } from '../../lib/ticket'
import { useTradeStore } from '../../store'
import { trade } from '../../test/fixtures'
import type { PaperTradeOut, Product } from '../../types'
import { SignalActions } from './SignalActions'

const signal = makeSignal({ id: 'abc' })
const NOW = signal.ts_fired

type Open = (signalId: string, lots?: number, product?: Product) => Promise<PaperTradeOut>

/** the index's default lots in Config, as NSE's module reads them */
function setDefaultLots(lots: number) {
  const { parameters } = makeHello()
  useMarketStore.setState({ parameters: { ...parameters, params: { nse: { paper: { lots } } } } })
}

function show(over: Partial<Parameters<typeof SignalActions>[0]> = {}) {
  const page = (x: typeof over) => (
    <SignalActions signal={signal} now={NOW} blocked={undefined} {...over} {...x} />
  )
  const { rerender } = render(page({}), { wrapper: WithModules })
  return (x: typeof over) => {
    rerender(page(x))
  }
}

const button = () => screen.getByRole('button', { name: 'Paper trade' })
const lotsBox = () => screen.getByRole('spinbutton', { name: 'Lots' })
const clickTrade = async () => {
  await act(async () => {
    fireEvent.click(button())
    await Promise.resolve()
  })
}

beforeEach(resetStores)
afterEach(forgetLots)

describe('the signal card’s trades (E80)', () => {
  it('opens a paper trade on click and puts it in the store', async () => {
    const open = vi.fn<Open>().mockResolvedValue(trade)
    show({ open })
    await clickTrade()
    expect(open).toHaveBeenCalledWith('abc', undefined, 'INTRADAY') // the default lots
    expect(useTradeStore.getState().trades).toEqual([trade])
    expect(screen.getByTestId('signal-open-trades')).toHaveTextContent('1 paper trade already open')
  })

  it('carries the trade overnight when asked (E82)', async () => {
    const open = vi.fn<Open>().mockResolvedValue(trade)
    show({ open })
    fireEvent.click(screen.getByRole('radio', { name: 'Carry' }))
    await clickTrade()
    expect(open).toHaveBeenCalledWith('abc', undefined, 'CARRY')
  })

  it('shows the server’s reason when refused', async () => {
    show({ open: vi.fn<Open>().mockRejectedValue(new Error('market is not open')) })
    await clickTrade()
    expect(await screen.findByRole('alert')).toHaveTextContent('Not opened: market is not open')
  })

  it('shows "Opening…" only on the signal being opened, and still after a look elsewhere', () => {
    const rerender = show({ open: vi.fn<Open>(() => new Promise(() => undefined)) }) // no answer
    fireEvent.click(button())
    expect(screen.getByRole('button', { name: 'Opening…' })).toBeDisabled()
    // the tab switches to another index, then to one with no signal, then back
    rerender({ signal: { ...signal, id: 'xyz', index: 'FINNIFTY' } })
    expect(button()).toBeEnabled()
    rerender({ signal: undefined })
    expect(screen.queryByRole('button')).not.toBeInTheDocument()
    rerender({ signal })
    expect(screen.getByRole('button', { name: 'Opening…' })).toBeDisabled()
  })

  it('disables the action with the reason while the feed is down', () => {
    show({ blocked: 'Feed not live: no price to trade at' })
    expect(button()).toBeDisabled()
    expect(screen.getByText('Feed not live: no price to trade at')).toBeInTheDocument()
  })

  it('highlights trades already open on the index, whichever side they are on', () => {
    const put: PaperTradeOut = {
      ...trade,
      direction: 'BUY_PE',
      live_net: -812,
      hint: 'HOLD',
      hint_reason: 'Stop 85',
      hint_ts: 0,
    }
    useTradeStore.setState({
      trades: [put, { ...put, id: 'g', index: 'GOLD' }, { ...put, id: 'c', status: 'closed' }],
    })
    show({ now: trade.entry_ts + 18 * 60_000 })
    const block = screen.getByTestId('signal-open-trades')
    expect(block).toHaveTextContent('1 paper trade already open on NIFTY')
    expect(block).toHaveTextContent('25000 PE @ 101.00')
    expect(block).toHaveTextContent('−₹812')
    expect(block).toHaveTextContent('18m')
    expect(block).toHaveTextContent('opposite side')
    expect(screen.getByTestId('trade-hint-t1')).toHaveTextContent('Hold') // E64
  })
})

describe('the signal card’s lots (E73)', () => {
  it('starts at the default in Config and sends no lots when left there', async () => {
    const open = vi.fn<Open>().mockResolvedValue(trade)
    setDefaultLots(2)
    show({ open })
    expect(lotsBox()).toHaveValue(2)
    expect(screen.getByTestId('signal-lots')).toHaveTextContent(
      `qty ${String(2 * signal.lot_size)}`,
    )
    await clickTrade()
    expect(open).toHaveBeenCalledWith('abc', undefined, 'INTRADAY')
    expect(rememberedLots('NIFTY')).toBeUndefined()
  })

  it('opens with the lots typed and remembers them for the index', async () => {
    const open = vi.fn<Open>().mockResolvedValue(trade)
    setDefaultLots(1)
    show({ open })
    fireEvent.change(lotsBox(), { target: { value: '3' } })
    expect(screen.getByTestId('signal-lots')).toHaveTextContent(
      `qty ${String(3 * signal.lot_size)}`,
    )
    await clickTrade()
    expect(open).toHaveBeenCalledWith('abc', 3, 'INTRADAY')
    expect(rememberedLots('NIFTY')).toBe(3)
  })

  it('does not remember lots the server refused', async () => {
    show({ open: vi.fn<Open>().mockRejectedValue(new Error('not enough money')) })
    fireEvent.change(lotsBox(), { target: { value: '90' } })
    await clickTrade()
    expect(await screen.findByRole('alert')).toHaveTextContent('Not opened: not enough money')
    expect(rememberedLots('NIFTY')).toBeUndefined()
  })

  it('starts the next signal on the index at the lots it last opened with', async () => {
    rememberLots('NIFTY', 4)
    const open = vi.fn<Open>().mockResolvedValue(trade)
    setDefaultLots(1)
    show({ open })
    expect(lotsBox()).toHaveValue(4)
    await clickTrade()
    expect(open).toHaveBeenCalledWith('abc', 4, 'INTRADAY')
  })

  it.each(['0', '101', '', '1.5'])('will not open with %j lots', (value) => {
    setDefaultLots(1)
    show()
    fireEvent.change(lotsBox(), { target: { value } })
    expect(button()).toBeDisabled()
    expect(screen.getByTestId('signal-lots')).toHaveTextContent(
      'lots must be a whole number from 1 to 100',
    )
  })

  it('shows a box with no number when the default is not known yet', () => {
    show()
    expect(lotsBox()).toHaveValue(null)
    expect(lotsBox()).toHaveAttribute('placeholder', 'default')
    expect(button()).toBeEnabled()
  })

  it('a bullion signal starts at its contract default and remembers lots by contract', async () => {
    const goldm: SignalOut = {
      ...signal,
      index: 'GOLDM',
      direction: 'BUY_FUT',
      strike: 0,
      trading_symbol: 'GOLDM FUT 04 DEC 26',
      lot_size: 10,
      trade: { contract: 'GOLDM', trading_symbol: 'GOLDM FUT 04 DEC 26', lots: 3, qty: 30 },
    }
    const open = vi.fn<Open>().mockResolvedValue(trade)
    setDefaultLots(1) // the index default: not a metal's
    show({ signal: goldm, open })
    expect(lotsBox()).toHaveValue(3)
    expect(screen.getByTestId('signal-trade')).toHaveTextContent('trades GOLDM ×3') // E28
    fireEvent.change(lotsBox(), { target: { value: '5' } })
    expect(screen.getByTestId('signal-trade')).toHaveTextContent('trades GOLDM ×5')
    await clickTrade()
    expect(open).toHaveBeenCalledWith('abc', 5, 'INTRADAY')
    expect(rememberedLots('GOLDM')).toBe(5)
  })

  it('gives a metal’s signal without a contract of its own no index default', () => {
    setDefaultLots(2)
    show({ signal: { ...signal, index: 'GOLD', direction: 'BUY_FUT', strike: 0 } })
    expect(lotsBox()).toHaveValue(null)
  })

  it('keeps each signal its own box when the card switches tabs', () => {
    setDefaultLots(2)
    const rerender = show()
    fireEvent.change(lotsBox(), { target: { value: '7' } })
    rerender({ signal: { ...signal, id: 'xyz', index: 'FINNIFTY' } })
    expect(lotsBox()).toHaveValue(2)
  })
})
