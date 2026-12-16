import { act, fireEvent, render, screen } from '@testing-library/react'

import type { SignalOut } from '../../api/types'
import { countdown } from '../../lib/format'
import { forgetLots, rememberLots, rememberedLots } from '../../lib/ticket'
import { makeSignal, trade } from '../../test/fixtures'
import { SignalCard } from './SignalCard'

const signal = makeSignal({
  id: 'abc',
  breakdown: {
    indicators: [
      {
        name: 'ema_cross',
        group: 'trend',
        score: 0.8,
        note: 'EMA9 above EMA21 by 0.10%',
        quality: 'ok',
        value: {},
        weight: 0.4,
        contribution: 0.32,
        enabled: true,
      },
    ],
  },
})

afterEach(forgetLots)

describe('SignalCard', () => {
  it('shows the fired levels and the live ones while the signal waits', () => {
    const waiting: SignalOut = { ...signal, live: { ltp: 160, target: 208, stop: 136 } }
    render(<SignalCard signal={waiting} gate={undefined} now={waiting.ts_fired} />)
    const fired = screen.getByTestId('levels-fired')
    const live = screen.getByTestId('levels-live')
    expect(fired).toHaveTextContent('Fired')
    expect(fired).toHaveTextContent('150.00')
    expect(fired).toHaveTextContent('195.00')
    expect(fired).toHaveTextContent('127.50')
    expect(live).toHaveTextContent('Live')
    expect(live).toHaveTextContent('160.00')
    expect(live).toHaveTextContent('208.00')
    expect(live).toHaveTextContent('136.00')
    expect(live).toHaveTextContent('+10.00') // entry has moved since it fired
    expect(screen.getByTestId('signal-card')).toHaveTextContent(
      'A paper trade opens at the live price with the live target and stop',
    )
  })

  it('shows only the fired levels until a live price arrives', () => {
    render(<SignalCard signal={signal} gate={undefined} now={signal.ts_fired} />)
    expect(screen.getByTestId('levels-fired')).toHaveTextContent('150.00')
    expect(screen.queryByTestId('levels-live')).toBeNull()
  })

  it('shows a short bullion future with its point value and gate text', () => {
    const short: SignalOut = {
      ...signal,
      index: 'SILVER',
      direction: 'SELL_FUT',
      strike: 0,
      trading_symbol: 'SILVER FUT 04 DEC 26',
      lot_size: 30,
      entry_price: 170000,
      target_price: 169320,
      stop_price: 170340,
      target_basis: 'pct',
      target_points: null,
      stop_points: null,
      delta_used: null,
    }
    render(<SignalCard signal={short} gate={undefined} now={short.ts_fired} />)
    const card = screen.getByTestId('signal-card')
    expect(card).toHaveTextContent('SELL SILVER FUT')
    expect(card).toHaveTextContent('₹30 per point per lot')
    expect(screen.getByText('SELL SILVER FUT')).toHaveClass('text-bear')
    expect(screen.queryByTestId('signal-trade')).not.toBeInTheDocument()
  })

  it('tags ATR levels on an option, in index points through delta (E55)', () => {
    const atr: SignalOut = {
      ...signal,
      target_basis: 'atr',
      target_points: 62.4,
      stop_points: 31.2,
      delta_used: 0.52,
    }
    render(<SignalCard signal={atr} gate={undefined} now={atr.ts_fired} />)
    const card = screen.getByTestId('signal-card')
    expect(card).toHaveTextContent('ATR levels')
    expect(card).not.toHaveTextContent('expiry day')
    expect(card).toHaveTextContent('Stop 31.2 pts, target 62.4 pts on the index, sized by its ATR.')
    expect(card).toHaveTextContent('delta 0.52 used for point conversion')
  })

  it('tags ATR levels on a future, in rupees from the entry (E55)', () => {
    const atr: SignalOut = {
      ...signal,
      index: 'SILVER',
      direction: 'SELL_FUT',
      strike: 0,
      trading_symbol: 'SILVER FUT 04 DEC 26',
      lot_size: 30,
      entry_price: 170000,
      target_price: 169040,
      stop_price: 170480,
      target_basis: 'atr',
      target_points: 960,
      stop_points: 480,
      delta_used: null,
    }
    render(<SignalCard signal={atr} gate={undefined} now={atr.ts_fired} />)
    const card = screen.getByTestId('signal-card')
    expect(card).toHaveTextContent('ATR levels')
    expect(card).toHaveTextContent(
      "Stop ₹480, target ₹960 from the entry, sized by the future's ATR.",
    )
    expect(card).not.toHaveTextContent('point conversion')
  })

  it('says which contract and how many lots a bullion signal trades (E28)', () => {
    const gold: SignalOut = {
      ...signal,
      index: 'GOLD',
      direction: 'BUY_FUT',
      strike: 0,
      trading_symbol: 'GOLD FUT 04 DEC 26',
      lot_size: 100,
      trade: { contract: 'GOLDM', trading_symbol: 'GOLDM FUT 04 DEC 26', lots: 3, qty: 30 },
    }
    render(<SignalCard signal={gold} gate={undefined} now={gold.ts_fired} />)
    expect(screen.getByTestId('signal-trade')).toHaveTextContent('trades GOLDM ×3')
  })

  it('says when bullion signals are switched off', () => {
    render(
      <SignalCard
        signal={undefined}
        gate={{ index: 'GOLD', minute_ts: 0, fired: false, reason: 'disabled' }}
        now={0}
      />,
    )
    expect(screen.getByTestId('signal-card')).toHaveTextContent('switched off')
  })

  it('says when bullion signals are paused for a US data release', () => {
    render(
      <SignalCard
        signal={undefined}
        gate={{ index: 'GOLD', minute_ts: 0, fired: false, reason: 'event_pause' }}
        now={0}
      />,
    )
    expect(screen.getByTestId('signal-card')).toHaveTextContent('paused around a US data release')
  })

  it('shows the option, levels, countdown and reasons', () => {
    render(<SignalCard signal={signal} gate={undefined} now={1_700_000_100_000} />)
    const card = screen.getByTestId('signal-card')
    expect(card).toHaveTextContent('BUY NIFTY 25000 CE')
    expect(card).toHaveTextContent('195.00')
    expect(card).toHaveTextContent('127.50')
    expect(card).toHaveTextContent('4:20')
    expect(card).toHaveTextContent('EMA9 above EMA21 by 0.10%')
    expect(screen.getByRole('button', { name: 'Paper trade' })).toBeDisabled()
  })

  it('opens a paper trade on click and shows the server reason when refused', async () => {
    const onPaperTrade = vi.fn().mockRejectedValue(new Error('market is not open'))
    render(
      <SignalCard
        signal={signal}
        gate={undefined}
        now={1_700_000_100_000}
        onPaperTrade={onPaperTrade}
      />,
    )
    fireEvent.click(screen.getByRole('button', { name: 'Paper trade' }))
    expect(onPaperTrade).toHaveBeenCalledWith(signal, undefined) // the default lots
    expect(await screen.findByRole('alert')).toHaveTextContent('Not opened: market is not open')
  })

  it('shows "Opening…" only on the signal being opened', () => {
    const onPaperTrade = vi.fn(() => new Promise(() => undefined)) // never answers
    const { rerender } = render(
      <SignalCard
        signal={signal}
        gate={undefined}
        now={1_700_000_100_000}
        onPaperTrade={onPaperTrade}
      />,
    )
    fireEvent.click(screen.getByRole('button', { name: 'Paper trade' }))
    expect(screen.getByRole('button', { name: 'Opening…' })).toBeDisabled()

    // the tab switches to another index: the same card now shows that index's signal
    const other = { ...signal, id: 'xyz', index: 'FINNIFTY' }
    rerender(
      <SignalCard
        signal={other}
        gate={undefined}
        now={1_700_000_100_000}
        onPaperTrade={onPaperTrade}
      />,
    )
    expect(screen.getByRole('button', { name: 'Paper trade' })).toBeEnabled()
  })

  it('disables the action with the reason while the feed is down', () => {
    render(
      <SignalCard
        signal={signal}
        gate={undefined}
        now={1_700_000_100_000}
        blocked="Feed not live: no price to trade at"
        onPaperTrade={vi.fn()}
      />,
    )
    expect(screen.getByRole('button', { name: 'Paper trade' })).toBeDisabled()
    expect(screen.getByTestId('signal-card')).toHaveTextContent('Feed not live')
  })

  it('highlights trades already open on the index, whichever side they are on', () => {
    render(
      <SignalCard
        signal={signal}
        gate={undefined}
        now={trade.entry_ts + 18 * 60_000}
        openTrades={[
          {
            ...trade,
            direction: 'BUY_PE',
            live_net: -812,
            hint: 'HOLD',
            hint_reason: 'Stop 85',
            hint_ts: 0,
          },
        ]}
        onPaperTrade={vi.fn()}
      />,
    )
    const block = screen.getByTestId('signal-open-trades')
    expect(block).toHaveTextContent('1 paper trade already open on NIFTY')
    expect(block).toHaveTextContent('25000 PE @ 101.00')
    expect(block).toHaveTextContent('−₹812')
    expect(block).toHaveTextContent('18m')
    expect(block).toHaveTextContent('opposite side')
    expect(screen.getByTestId('trade-hint-t1')).toHaveTextContent('Hold') // E64
  })

  it('explains why nothing fired', () => {
    render(
      <SignalCard
        signal={undefined}
        gate={{ index: 'NIFTY', minute_ts: 0, fired: false, reason: 'below_threshold' }}
        now={0}
      />,
    )
    expect(screen.getByTestId('signal-card')).toHaveTextContent('bias below the entry threshold')
  })

  it('formats the countdown', () => {
    expect(countdown(65_000, 0)).toBe('1:05')
    expect(countdown(0, 5_000)).toBe('0:00')
  })
})

describe('SignalCard with the order-flow trigger', () => {
  it('explains a setup that is waiting for order flow, or held back by the quote', () => {
    const gate = { index: 'NIFTY', minute_ts: 1_700_000_000_000, fired: false }
    const { rerender } = render(
      <SignalCard signal={undefined} gate={{ ...gate, reason: 'flow_not_confirmed' }} now={0} />,
    )
    expect(screen.getByTestId('signal-card')).toHaveTextContent(
      'setup in place, waiting for order flow to agree',
    )
    rerender(<SignalCard signal={undefined} gate={{ ...gate, reason: 'spread_wide' }} now={0} />)
    expect(screen.getByTestId('signal-card')).toHaveTextContent('bid-ask spread too wide')
    rerender(<SignalCard signal={undefined} gate={{ ...gate, reason: 'no_setup' }} now={0} />)
    expect(screen.getByTestId('signal-card')).toHaveTextContent('bias too weak for a setup')
  })

  it('says a trigger signal is priced at the ask, with the spread', () => {
    render(
      <SignalCard
        signal={{
          ...signal,
          entry_mode: 'trigger',
          entry_price: 150.1,
          entry_ask: 150.1,
          spread_pct: 0.133,
        }}
        gate={undefined}
        now={signal.ts_fired}
      />,
    )
    expect(screen.getByTestId('signal-card')).toHaveTextContent('at the ask · spread 0.13%')
  })
})

describe('SignalCard lots (E73)', () => {
  const lotsBox = () => screen.getByRole('spinbutton', { name: 'Lots' })
  const clickTrade = async () => {
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Paper trade' }))
      await Promise.resolve()
    })
  }

  it('starts at the default in Config and sends no lots when left there', async () => {
    const onPaperTrade = vi.fn().mockResolvedValue(trade)
    render(
      <SignalCard
        signal={signal}
        gate={undefined}
        now={signal.ts_fired}
        defaultLots={2}
        onPaperTrade={onPaperTrade}
      />,
    )
    expect(lotsBox()).toHaveValue(2)
    expect(screen.getByTestId('signal-lots')).toHaveTextContent(
      `qty ${String(2 * signal.lot_size)}`,
    )
    await clickTrade()
    expect(onPaperTrade).toHaveBeenCalledWith(signal, undefined)
    expect(rememberedLots('NIFTY')).toBeUndefined()
  })

  it('opens with the lots typed and remembers them for the index', async () => {
    const onPaperTrade = vi.fn().mockResolvedValue(trade)
    render(
      <SignalCard
        signal={signal}
        gate={undefined}
        now={signal.ts_fired}
        defaultLots={1}
        onPaperTrade={onPaperTrade}
      />,
    )
    fireEvent.change(lotsBox(), { target: { value: '3' } })
    expect(screen.getByTestId('signal-lots')).toHaveTextContent(
      `qty ${String(3 * signal.lot_size)}`,
    )
    await clickTrade()
    expect(onPaperTrade).toHaveBeenCalledWith(signal, 3)
    expect(rememberedLots('NIFTY')).toBe(3)
  })

  it('does not remember lots the server refused', async () => {
    const onPaperTrade = vi.fn().mockRejectedValue(new Error('not enough money in the paper bank'))
    render(
      <SignalCard
        signal={signal}
        gate={undefined}
        now={signal.ts_fired}
        onPaperTrade={onPaperTrade}
      />,
    )
    fireEvent.change(lotsBox(), { target: { value: '90' } })
    await clickTrade()
    expect(await screen.findByRole('alert')).toHaveTextContent('Not opened: not enough money')
    expect(rememberedLots('NIFTY')).toBeUndefined()
  })

  it('starts the next signal on the index at the lots it last opened with', async () => {
    rememberLots('NIFTY', 4)
    const onPaperTrade = vi.fn().mockResolvedValue(trade)
    render(
      <SignalCard
        signal={signal}
        gate={undefined}
        now={signal.ts_fired}
        defaultLots={1}
        onPaperTrade={onPaperTrade}
      />,
    )
    expect(lotsBox()).toHaveValue(4)
    await clickTrade()
    expect(onPaperTrade).toHaveBeenCalledWith(signal, 4)
  })

  it.each(['0', '101', '', '1.5'])('will not open with %j lots', (value) => {
    const onPaperTrade = vi.fn()
    render(
      <SignalCard
        signal={signal}
        gate={undefined}
        now={signal.ts_fired}
        defaultLots={1}
        onPaperTrade={onPaperTrade}
      />,
    )
    fireEvent.change(lotsBox(), { target: { value } })
    expect(screen.getByRole('button', { name: 'Paper trade' })).toBeDisabled()
    expect(screen.getByTestId('signal-lots')).toHaveTextContent(
      'lots must be a whole number from 1 to 100',
    )
  })

  it('shows a box with no number when the default is not known yet', () => {
    render(
      <SignalCard signal={signal} gate={undefined} now={signal.ts_fired} onPaperTrade={vi.fn()} />,
    )
    expect(lotsBox()).toHaveValue(null)
    expect(lotsBox()).toHaveAttribute('placeholder', 'default')
    expect(screen.getByRole('button', { name: 'Paper trade' })).toBeEnabled()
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
    const onPaperTrade = vi.fn().mockResolvedValue(trade)
    render(
      <SignalCard
        signal={goldm}
        gate={undefined}
        now={goldm.ts_fired}
        defaultLots={1} // the index default: not a metal's
        onPaperTrade={onPaperTrade}
      />,
    )
    expect(lotsBox()).toHaveValue(3)
    fireEvent.change(lotsBox(), { target: { value: '5' } })
    expect(screen.getByTestId('signal-trade')).toHaveTextContent('trades GOLDM ×5')
    await clickTrade()
    expect(onPaperTrade).toHaveBeenCalledWith(goldm, 5)
    expect(rememberedLots('GOLDM')).toBe(5)
  })

  it('keeps each signal its own box when the card switches tabs', () => {
    const { rerender } = render(
      <SignalCard signal={signal} gate={undefined} now={signal.ts_fired} onPaperTrade={vi.fn()} />,
    )
    fireEvent.change(lotsBox(), { target: { value: '7' } })
    const other = { ...signal, id: 'xyz', index: 'FINNIFTY' }
    rerender(
      <SignalCard
        signal={other}
        gate={undefined}
        now={signal.ts_fired}
        defaultLots={2}
        onPaperTrade={vi.fn()}
      />,
    )
    expect(lotsBox()).toHaveValue(2)
  })
})
