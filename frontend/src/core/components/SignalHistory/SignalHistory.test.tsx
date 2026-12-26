import { render, screen, within } from '@testing-library/react'

import type { OutcomeOut, SignalOut } from '../../api/types'
import { makeOutcome, makeSignal } from '../../test/fixtures'
import { SignalHistory } from './SignalHistory'

const FIRED = 1_700_000_060_000

function signal(id: string, outcome: Partial<OutcomeOut> | null, index = 'NIFTY'): SignalOut {
  return makeSignal({
    id,
    index,
    minute_ts: FIRED - 60_000,
    ts_fired: FIRED,
    expires_at: FIRED + 300_000,
    status: 'lapsed',
    status_ts: FIRED + 300_000,
    outcome: outcome === null ? null : makeOutcome(FIRED, 150, outcome),
  })
}

function outcomeCell(id: string): HTMLElement {
  return screen.getByTestId(`outcome-${id}`)
}

describe('SignalHistory outcomes', () => {
  it('shows what each signal went on to do, with its best and worst move', () => {
    render(
      <SignalHistory
        index="NIFTY"
        signals={[
          signal('t', {
            result: 'target',
            result_ts: FIRED + 180_000,
            best_pct: 31.2,
            worst_pct: -2,
          }),
          signal('s', {
            result: 'stop',
            result_ts: FIRED + 120_000,
            best_pct: 0.6,
            worst_pct: -21.4,
          }),
          signal('n', { result: 'neither', result_ts: FIRED + 1_800_000, final: true }),
          signal('o', {}),
          signal('old', null),
        ]}
      />,
    )

    expect(outcomeCell('t')).toHaveTextContent('target')
    expect(outcomeCell('t')).toHaveTextContent('+31.2% / −2.0%')
    expect(within(outcomeCell('t')).getByText('target')).toHaveClass('text-bull')
    expect(within(outcomeCell('s')).getByText('stop')).toHaveClass('text-bear')
    expect(outcomeCell('s')).toHaveTextContent('+0.6% / −21.4%')
    expect(outcomeCell('n')).toHaveTextContent('neither')
    expect(outcomeCell('o')).toHaveTextContent('following')
    expect(outcomeCell('old')).toHaveTextContent('—')
  })

  it('sums up the day for the selected index only', () => {
    render(
      <SignalHistory
        index="NIFTY"
        signals={[
          signal('t', { result: 'target' }),
          signal('s1', { result: 'stop' }),
          signal('s2', { result: 'stop' }),
          signal('o', {}),
          signal('other', { result: 'target' }, 'FINNIFTY'),
        ]}
      />,
    )

    expect(screen.getByTestId('signal-scorecard')).toHaveTextContent(
      '3 of 4 scored · 1 target · 2 stop · 0 neither',
    )
  })

  it('has no summary line before anything is scored', () => {
    render(<SignalHistory index="NIFTY" signals={[signal('o', {})]} />)

    expect(screen.queryByTestId('signal-scorecard')).toBeNull()
  })

  it('lists shadow signals greyed and tagged, and scores them on their own line', () => {
    const shadow: SignalOut = {
      ...signal('sh', { result: 'target' }),
      shadow: true,
      entry_mode: 'trigger',
    }
    render(<SignalHistory index="NIFTY" signals={[signal('live', { result: 'stop' }), shadow]} />)

    const row = screen.getByTestId('outcome-sh').closest('tr')
    expect(row).toHaveClass('opacity-60')
    expect(row).toHaveTextContent('shadow')
    expect(screen.getByTestId('outcome-live').closest('tr')).not.toHaveClass('opacity-60')
    expect(screen.getByTestId('signal-scorecard')).toHaveTextContent(
      '1 of 1 scored · 0 target · 1 stop · 0 neither',
    )
    expect(screen.getByTestId('shadow-scorecard')).toHaveTextContent(
      'shadow (trigger): 1 of 1 scored · 1 target · 0 stop · 0 neither',
    )
  })

  it('lists signals above the entry ceiling greyed, tagged and scored apart from both', () => {
    const shadow: SignalOut = { ...signal('sh', { result: 'target' }), shadow: true }
    const over: SignalOut = {
      ...signal('over', { result: 'stop' }),
      shadow: true,
      above_ceiling: true,
    }
    render(
      <SignalHistory
        index="NIFTY"
        signals={[signal('live', { result: 'target' }), shadow, over]}
      />,
    )

    const row = screen.getByTestId('outcome-over').closest('tr')
    expect(row).toHaveClass('opacity-60')
    expect(row).toHaveTextContent('over limit')
    expect(row).not.toHaveTextContent('shadow')
    expect(screen.getByTestId('signal-scorecard')).toHaveTextContent('1 of 1 scored · 1 target')
    expect(screen.getByTestId('shadow-scorecard')).toHaveTextContent('1 of 1 scored · 1 target')
    expect(screen.getByTestId('ceiling-scorecard')).toHaveTextContent(
      'over limit: 1 of 1 scored · 0 target · 1 stop · 0 neither',
    )
  })

  it('shows the config version a signal fired under, and nothing for older signals', () => {
    render(
      <SignalHistory
        index="NIFTY"
        signals={[
          { ...signal('new', null), config_version: 3 },
          { ...signal('old', null), config_version: null },
        ]}
      />,
    )
    expect(screen.getByRole('columnheader', { name: 'Config' })).toBeInTheDocument()
    expect(screen.getAllByRole('button', { name: /Config version/ })).toHaveLength(1)
    expect(screen.getByRole('button', { name: 'Config version 3' })).toHaveTextContent('v3')
  })
})

describe('the instrument column', () => {
  it('names an option on an index and a future on a metal', () => {
    const { unmount } = render(<SignalHistory index="NIFTY" signals={[signal('n', null)]} />)
    expect(screen.getByRole('columnheader', { name: 'Option' })).toBeInTheDocument()
    unmount()
    const gold = { ...signal('g', null, 'GOLD'), direction: 'BUY_FUT' as const }
    render(<SignalHistory index="GOLD" signals={[gold]} />)
    expect(screen.getByRole('columnheader', { name: 'Future' })).toBeInTheDocument()
    expect(screen.queryByRole('columnheader', { name: 'Option' })).not.toBeInTheDocument()
  })
})
