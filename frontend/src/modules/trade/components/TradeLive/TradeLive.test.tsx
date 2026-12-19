import { act, render, screen } from '@testing-library/react'

import { useTradeStore } from '../../store'
import { makeBank, trade } from '../../test/fixtures'
import { TradeOverlay, TradesBadge, TradesPanel, TradesPeek } from './TradeLive'

const held = (n: number) =>
  Array.from({ length: n }, (_, i) => ({ ...trade, id: `t${String(i + 1)}` }))

beforeEach(() => {
  useTradeStore.setState({ trades: [], bank: makeBank(), chartTradeId: null })
})

describe('the Trades button’s count and hover card (E27)', () => {
  it('counts the open trades of every market, and says nothing with none open', () => {
    const { container } = render(<TradesBadge />)
    expect(container).toBeEmptyDOMElement()
    act(() => {
      useTradeStore.setState({ trades: [...held(2), { ...trade, id: 'c', status: 'closed' }] })
    })
    expect(screen.getByTitle('2 open paper trades')).toHaveTextContent('2')
    act(() => {
      useTradeStore.setState({ trades: held(1) })
    })
    expect(screen.getByTitle('1 open paper trade')).toHaveTextContent('1')
  })

  it('lists them on hover', () => {
    useTradeStore.setState({ trades: held(2) })
    render(<TradesPeek />)
    expect(screen.getByTestId('trades-peek')).toHaveTextContent('Open paper trades (2)')
  })
})

describe('the open trades panel', () => {
  it('lists the focus’s own trades under the bank, whose P&L is every market’s', () => {
    const gold = { ...trade, id: 'g', index: 'GOLD', live_net: 10 }
    useTradeStore.setState({ trades: [{ ...trade, live_net: 590 }, gold] })
    render(
      <TradesPanel
        frame={{ id: 'trades', minimised: false, onToggle: () => undefined }}
        focus="NIFTY"
        canClose
      />,
    )
    expect(screen.getByTestId('bank-unrealised')).toHaveTextContent('+₹600')
    expect(screen.getAllByRole('button', { name: 'Close' })).toHaveLength(1)
  })
})

describe('what stays mounted on every page', () => {
  it('asks for the panel once for each trade newly open on the focus', () => {
    const onNewTrade = vi.fn()
    const at = (focus: string) => (
      <TradeOverlay theme="dark" focus={focus} onNewTrade={onNewTrade} />
    )
    useTradeStore.setState({ trades: held(1) })
    const { rerender } = render(at('NIFTY'))
    expect(onNewTrade).toHaveBeenCalledTimes(1)
    act(() => {
      useTradeStore.setState({ trades: [{ ...trade, ltp: 120 }] }) // the same trade, moving
    })
    rerender(at('GOLD'))
    rerender(at('NIFTY'))
    expect(onNewTrade).toHaveBeenCalledTimes(1)
    act(() => {
      useTradeStore.setState({ trades: held(2) })
    })
    expect(onNewTrade).toHaveBeenCalledTimes(2)
  })
})
