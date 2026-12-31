import { act, fireEvent, render, screen } from '@testing-library/react'

import type { PaperTradeOut } from '../../types'
import { useTradeStore } from '../../store'
import { trade } from '../../test/fixtures'
import { OpenTrades, OpenTradesPeek } from './OpenTrades'

const BLOCKED = 'Bullion prices not live: no price to close at'

describe('OpenTrades', () => {
  it('says so when no trade is open, rather than disappearing', () => {
    render(<OpenTrades trades={[]} now={0} closeBlock={null} />)
    expect(screen.getByTestId('open-trades')).toHaveTextContent('No open paper trades.')
    expect(screen.queryByRole('table')).not.toBeInTheDocument()
  })

  it('shows live net P&L, time open and the hint, which folds in the bias reversal', () => {
    render(
      <OpenTrades
        trades={[
          {
            ...trade,
            warning: 'bias_reversed',
            hint: 'CUT_LOSS',
            hint_reason: 'Bias reversed to Bearish',
            hint_ts: trade.entry_ts,
          },
        ]}
        now={trade.entry_ts + 18 * 60_000}
        closeBlock={null}
      />,
    )
    const panel = screen.getByTestId('open-trades')
    expect(panel).toHaveTextContent('25000 CE')
    expect(panel).toHaveTextContent('+₹590')
    expect(panel).toHaveTextContent('18m')
    expect(screen.getByTestId('trade-hint-t1')).toHaveTextContent('Cut loss')
    expect(screen.getByTestId('trade-hint-t1').title).toContain('Bias reversed to Bearish')
    expect(panel).not.toHaveTextContent('bias reversed') // one badge, not two
  })

  it('shows the net P&L each trade would make at its target and at its stop', () => {
    render(<OpenTrades trades={[trade]} now={trade.entry_ts} closeBlock={null} />)
    expect(screen.getByRole('columnheader', { name: 'At target' })).toBeInTheDocument()
    expect(screen.getByTestId('at-target-t1')).toHaveTextContent('+₹1,825')
    expect(screen.getByTestId('at-stop-t1')).toHaveTextContent('−₹1,100')
  })

  it('shows the money in each trade: an option’s premium, a future’s margin', () => {
    const future = { ...trade, id: 'g', direction: 'SELL_FUT', blocked: 612_000 } as const
    render(<OpenTrades trades={[trade, future]} now={trade.entry_ts} closeBlock={null} />)
    expect(screen.getByRole('columnheader', { name: 'Money in' })).toBeInTheDocument()
    expect(screen.getByTestId('money-in-t1')).toHaveTextContent('₹6,565')
    expect(screen.getByTestId('money-in-g')).toHaveTextContent('₹6,12,000')
  })

  it('marks a carried trade and offers to switch either way, even with the feed down', () => {
    const carried: PaperTradeOut = { ...trade, id: 't2', product: 'CARRY' }
    render(<OpenTrades trades={[trade, carried]} now={trade.entry_ts} closeBlock={BLOCKED} />)
    expect(screen.getAllByText('carry')).toHaveLength(1)
    expect(screen.getByRole('button', { name: 'Carry' })).toBeEnabled()
    expect(screen.getByRole('button', { name: 'Intraday' })).toBeEnabled()
  })

  it('closes on click and reports a refusal', async () => {
    const onClose = vi.fn().mockRejectedValue(new Error('feed is not live'))
    render(<OpenTrades trades={[trade]} now={trade.entry_ts} closeBlock={null} onClose={onClose} />)
    fireEvent.click(screen.getByRole('button', { name: 'Close' }))
    expect(onClose).toHaveBeenCalledWith('t1')
    expect(await screen.findByRole('alert')).toHaveTextContent('Not closed: feed is not live')
  })

  it('opens a trade’s chart from its chart icon', () => {
    useTradeStore.setState({ chartTradeId: null })
    render(<OpenTrades trades={[trade]} now={trade.entry_ts} closeBlock={BLOCKED} />)
    fireEvent.click(screen.getByRole('button', { name: 'Chart of NIFTY 25000 CE' }))
    expect(useTradeStore.getState().chartTradeId).toBe('t1') // even with the feed down
  })

  it('cannot close while the prices are not live, and says so in the market’s own words', () => {
    render(<OpenTrades trades={[trade]} now={trade.entry_ts} closeBlock={BLOCKED} />)
    for (const name of ['Levels', 'Close']) {
      const button = screen.getByRole('button', { name })
      expect(button).toBeDisabled()
      expect(button).toHaveAttribute('title', BLOCKED)
    }
  })

  it('keeps each row busy until its own request ends, and says which trade was refused', async () => {
    const b: PaperTradeOut = { ...trade, id: 't2', strike: 25100, trading_symbol: 'B' }
    const answers: Record<string, { ok: (v: unknown) => void; no: (e: Error) => void }> = {}
    const onClose = vi.fn(
      (id: string) =>
        new Promise((ok, no) => {
          answers[id] = { ok, no }
        }),
    )
    render(
      <OpenTrades trades={[trade, b]} now={trade.entry_ts} closeBlock={null} onClose={onClose} />,
    )
    const [closeA, closeB] = screen.getAllByRole('button', { name: 'Close' })
    if (!closeA || !closeB) throw new Error('two rows expected')
    fireEvent.click(closeA)
    fireEvent.click(closeB)
    expect(closeA).toBeDisabled()
    expect(closeB).toBeDisabled()

    await act(async () => {
      answers.t2?.no(new Error('feed is not live')) // B is refused first
      await Promise.resolve()
    })
    expect(closeA).toBeDisabled() // A is still in flight: no second close can be sent
    expect(closeA).toHaveTextContent('Closing…')
    expect(closeB).toBeEnabled()
    expect(screen.getByRole('alert')).toHaveTextContent('Not closed: feed is not live')
    expect(screen.getByRole('alert')).toHaveTextContent('25100 CE')

    await act(async () => {
      answers.t1?.ok({})
      await Promise.resolve()
    })
    expect(closeA).toBeEnabled()
    expect(screen.getAllByRole('alert')).toHaveLength(1) // A's success does not clear B's refusal
  })
})

describe('OpenTrades levels and trades opened by hand', () => {
  it('marks a trade opened by hand and levels changed since it opened', () => {
    render(
      <OpenTrades
        trades={[{ ...trade, manual: true, levels_edited: true }]}
        now={0}
        closeBlock={null}
      />,
    )
    const panel = screen.getByTestId('open-trades')
    expect(panel).toHaveTextContent('manual')
    expect(panel).toHaveTextContent('130.00*')
  })

  it('opens the levels editor for a row and saves through it', async () => {
    const saveLevels = vi.fn().mockResolvedValue(trade)
    render(<OpenTrades trades={[trade]} now={0} closeBlock={null} saveLevels={saveLevels} />)
    fireEvent.click(screen.getByRole('button', { name: 'Levels' }))
    fireEvent.change(screen.getByRole('spinbutton', { name: 'Target' }), {
      target: { value: '150' },
    })
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Save' }))
      await Promise.resolve()
    })
    expect(saveLevels).toHaveBeenCalledWith('t1', 150, 85)
    expect(screen.queryByRole('button', { name: 'Save' })).not.toBeInTheDocument()
  })

  it('cannot change levels while the feed is down', () => {
    render(<OpenTrades trades={[trade]} now={0} closeBlock={BLOCKED} />)
    expect(screen.getByRole('button', { name: 'Levels' })).toBeDisabled()
  })
})

describe('OpenTradesPeek', () => {
  it('lists every open trade, all markets, with live net P&L and the total', () => {
    const gold: PaperTradeOut = {
      ...trade,
      id: 't2',
      index: 'GOLD',
      trading_symbol: 'GOLD FUT 04 DEC 26',
      direction: 'SELL_FUT',
      qty: 1,
      entry_price: 134_914,
      ltp: 134_700,
      live_net: -669,
    }
    const closed: PaperTradeOut = { ...trade, id: 't3', status: 'closed' }
    render(<OpenTradesPeek trades={[trade, gold, closed]} />)
    const peek = screen.getByTestId('trades-peek')
    expect(peek).toHaveTextContent('Open paper trades (2)')
    expect(peek).toHaveTextContent('NIFTY 25000 CE×65101.00 → 111.00+₹590')
    expect(peek).toHaveTextContent('GOLD FUT short×11,34,914.00 → 1,34,700.00−₹669')
    expect(peek).toHaveTextContent('Total net P&L−₹79')
    expect(screen.getAllByRole('row')).toHaveLength(3) // two trades and the total
  })

  it('shows each trade’s hint with its reason', () => {
    render(
      <OpenTradesPeek
        trades={[
          {
            ...trade,
            hint: 'BOOK_PROFIT',
            hint_reason: 'Past 80% of the way to target',
            hint_ts: 0,
          },
        ]}
      />,
    )
    expect(screen.getByTestId('trades-peek')).toHaveTextContent(
      'Book profit Past 80% of the way to target',
    )
  })

  it('says so when none is open', () => {
    render(<OpenTradesPeek trades={[{ ...trade, status: 'closed' }]} />)
    expect(screen.getByTestId('trades-peek')).toHaveTextContent('No open paper trades.')
  })

  it('has no total while one of them has no price yet', () => {
    render(<OpenTradesPeek trades={[trade, { ...trade, id: 't2', live_net: null, ltp: null }]} />)
    expect(screen.getByTestId('trades-peek')).toHaveTextContent('Total net P&L—')
  })

  it('has no total before any live P&L is known', () => {
    render(<OpenTradesPeek trades={[{ ...trade, live_net: null, ltp: null }]} />)
    expect(screen.getByTestId('trades-peek')).toHaveTextContent('Total net P&L—')
  })
})
