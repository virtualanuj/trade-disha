import { render, screen } from '@testing-library/react'

import type { SignalOut } from '../../api/types'
import { countdown } from '../../lib/format'
import { makeLiveLevels, makeSignal } from '../../test/fixtures'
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

describe('SignalCard', () => {
  it('shows the fired levels and the live ones while the signal waits', () => {
    const waiting: SignalOut = { ...signal, live: makeLiveLevels() }
    const { rerender } = render(
      <SignalCard signal={waiting} gate={undefined} now={waiting.ts_fired} actions={<i>open</i>} />,
    )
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
    expect(screen.getByText('open')).toBeInTheDocument() // the trading module's part
    // an app without trades says nothing of them
    rerender(<SignalCard signal={waiting} gate={undefined} now={waiting.ts_fired} />)
    expect(screen.getByTestId('levels-live')).toHaveTextContent('160.00')
    expect(screen.getByTestId('signal-card')).not.toHaveTextContent('paper trade')
  })

  it("shows the option's delta and what a day costs it, for one unit and for the lot", () => {
    const live = makeLiveLevels({ delta: -0.48, theta: -11.34 })
    render(
      <SignalCard
        signal={{ ...signal, lot_size: 65, live }}
        gate={undefined}
        now={signal.ts_fired}
      />,
    )
    expect(screen.getByTestId('greeks')).toHaveTextContent(
      'Delta -0.48 · time decay ₹11.34 a day (₹737 a lot)',
    )
  })

  it('has no such line until the feed sends the greeks, nor on a future', () => {
    render(
      <SignalCard
        signal={{ ...signal, live: makeLiveLevels() }}
        gate={undefined}
        now={signal.ts_fired}
      />,
    )
    expect(screen.getByTestId('levels-live')).toBeInTheDocument()
    expect(screen.queryByTestId('greeks')).toBeNull()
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
  })

  it('tags ATR levels on an option, in index points through delta', () => {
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
    expect(card).not.toHaveTextContent('gamma')
  })

  it('says when gamma and time decay are in the target and stop too', () => {
    const all: SignalOut = {
      ...signal,
      target_basis: 'atr',
      target_points: 62.4,
      stop_points: 31.2,
      delta_used: 0.52,
      gamma_used: 0.0011,
      decay_used: 0.314,
    }
    render(<SignalCard signal={all} gate={undefined} now={all.ts_fired} />)
    expect(screen.getByTestId('signal-card')).toHaveTextContent(
      'delta 0.52, gamma 0.0011 and ₹0.31 of time decay used for point conversion',
    )
  })

  it('tags ATR levels on a future, in rupees from the entry', () => {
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
    expect(screen.queryByRole('button', { name: 'Paper trade' })).toBeNull() // no trading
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
    rerender(<SignalCard signal={undefined} gate={{ ...gate, reason: 'decay_fast' }} now={0} />)
    expect(screen.getByTestId('signal-card')).toHaveTextContent(
      'the option would lose too much of its price to time',
    )
    rerender(<SignalCard signal={undefined} gate={{ ...gate, reason: 'expired' }} now={0} />)
    expect(screen.getByTestId('signal-card')).toHaveTextContent('options on the chain have expired')
    rerender(<SignalCard signal={undefined} gate={{ ...gate, reason: 'above_ceiling' }} now={0} />)
    expect(screen.getByTestId('signal-card')).toHaveTextContent('bias above the entry ceiling')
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
