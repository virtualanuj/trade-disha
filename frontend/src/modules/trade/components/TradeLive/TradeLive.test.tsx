import { act, render, screen } from '@testing-library/react'

import { useTradeStore } from '../../store'
import { makeBank, makeBook, makePosition, trade } from '../../test/fixtures'
import { LiveShareActions, TradeOverlay, TradesBadge, TradesPanel, TradesPeek } from './TradeLive'

const held = (n: number) =>
  Array.from({ length: n }, (_, i) => ({ ...trade, id: `t${String(i + 1)}` }))

beforeEach(() => {
  useTradeStore.setState({ trades: [], bank: makeBank(), shareBook: null, chartTradeId: null })
})

describe('the Trade button’s count and hover card', () => {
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
    expect(screen.queryByTestId('shares-peek')).toBeNull()
  })

  it('says what the shares held would make, under them', () => {
    useTradeStore.setState({
      shareBook: makeBook({ holdings: [makePosition()], positions: [makePosition({ net: 90 })] }),
    })
    render(<TradesPeek />)
    expect(screen.getByTestId('shares-peek')).toHaveTextContent('Shares held (2) +₹94')
  })
})

describe('buying and selling under the open share', () => {
  it('is there only while the app has a share book', () => {
    const { container } = render(<LiveShareActions symbol="RELIANCE" ltp={1300} />)
    expect(container).toBeEmptyDOMElement()
    act(() => {
      useTradeStore.setState({ shareBook: makeBook({ reason: 'shares are not loaded' }) })
    })
    expect(container).toBeEmptyDOMElement()
    act(() => {
      useTradeStore.setState({ shareBook: makeBook() })
    })
    expect(screen.getByRole('button', { name: 'Buy' })).toBeEnabled()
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
        closeBlock={null}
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
