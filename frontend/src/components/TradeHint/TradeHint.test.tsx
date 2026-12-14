import { render, screen } from '@testing-library/react'

import { trade } from '../OpenTrades/fixtures'
import { TradeHint } from './TradeHint'

describe('TradeHint (E64)', () => {
  it('shows nothing before a trade has a hint', () => {
    const { container } = render(<TradeHint trade={trade} />)
    expect(container).toBeEmptyDOMElement()
  })

  it.each([
    ['BOOK_PROFIT', 'Book profit', 'text-bull'],
    ['CUT_LOSS', 'Cut loss', 'text-bear'],
    ['HOLD', 'Hold', 'text-accent'],
  ] as const)('reads %s as “%s”, with the reason on hover', (hint, text, colour) => {
    render(
      <TradeHint
        trade={{ ...trade, hint, hint_reason: 'Past 80% of the way to target', hint_ts: 0 }}
      />,
    )
    const badge = screen.getByTestId('trade-hint-t1')
    expect(badge).toHaveTextContent(text)
    expect(badge).toHaveClass(colour)
    expect(badge.title).toContain('Past 80% of the way to target')
    expect(badge.title).toContain('nothing is closed for you')
  })

  it('can show the reason beside the badge', () => {
    render(
      <TradeHint
        trade={{ ...trade, hint: 'CUT_LOSS', hint_reason: 'Bias reversed to Bearish', hint_ts: 0 }}
        withReason
      />,
    )
    expect(screen.getByTestId('trade-hint-t1').parentElement).toHaveTextContent(
      'Cut loss Bias reversed to Bearish',
    )
  })

  it('says a closed trade’s hint is the one it closed under', () => {
    render(
      <TradeHint
        trade={{ ...trade, status: 'closed', hint: 'HOLD', hint_reason: 'In profit', hint_ts: 0 }}
      />,
    )
    expect(screen.getByTestId('trade-hint-t1').title).toMatch(/^When it closed: In profit/)
  })
})
