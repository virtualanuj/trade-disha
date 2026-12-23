import { act, fireEvent, render, screen } from '@testing-library/react'

import type { BiasOut, IndicatorOut } from '../../api/types'
import { OPEN_DELAY_MS } from '../HoverCard/HoverCard'
import { EvidenceTable } from './EvidenceTable'

const bias: BiasOut = {
  index: 'NIFTY',
  minute_ts: 0,
  bias: 0.3,
  label: 'Bullish',
  strength: 30,
  is_expiry_day: false,
  group_scores: { trend: 0.75, oi: 0, premium: 0 },
  group_weights: { trend: 0.4, oi: 0.35, premium: 0.25 },
  indicators: [
    {
      name: 'ema_cross',
      group: 'trend',
      score: 0.75,
      note: 'EMA9 above EMA21 by 0.12%',
      quality: 'ok',
      value: { sep_pct: 0.12 },
      weight: 0.4,
      contribution: 0.3,
      enabled: true,
    },
    {
      name: 'pcr',
      group: 'oi',
      score: 0,
      note: 'warming up (0/1 bars)',
      quality: 'warming',
      value: {},
      weight: 0,
      contribution: 0,
      enabled: true,
    },
  ],
}

describe('EvidenceTable', () => {
  it('lists indicators under their groups with notes and contributions', () => {
    render(<EvidenceTable bias={bias} />)
    const t = screen.getByTestId('evidence')
    expect(t).toHaveTextContent('Price trend')
    expect(t).toHaveTextContent('EMA crossover')
    expect(t).toHaveTextContent('EMA9 above EMA21 by 0.12%')
    expect(t).toHaveTextContent('+0.300')
    expect(t).toHaveTextContent('(warming)')
  })
  it('shows only the trend group for bullion, which has no option chain', () => {
    const gold: BiasOut = {
      ...bias,
      index: 'GOLD',
      group_scores: { trend: 0.75, oi: 0, premium: 0 },
      group_weights: { trend: 1, oi: 0, premium: 0 },
      indicators: [
        {
          name: 'ema_cross',
          group: 'trend',
          score: 0.75,
          note: 'EMA9 above EMA21 by 0.12%',
          quality: 'ok',
          value: {},
          weight: 1,
          contribution: 0.75,
          enabled: true,
        },
      ],
    }
    render(<EvidenceTable bias={gold} />)
    const t = screen.getByTestId('evidence')
    expect(t).toHaveTextContent('Price trend')
    expect(t).not.toHaveTextContent('Open interest')
    expect(t).not.toHaveTextContent('Premium behaviour')
  })

  it('keeps an index group with weight even before its indicators report', () => {
    render(<EvidenceTable bias={bias} />)
    expect(screen.getByTestId('evidence')).toHaveTextContent('Premium behaviour')
  })

  it('shows a placeholder before the first bias', () => {
    render(<EvidenceTable bias={undefined} />)
    expect(screen.getByText(/after the first minute/)).toBeInTheDocument()
  })

  it('shows the macro group with its readings, silver muted as not scored', () => {
    const withMacro: BiasOut = {
      ...bias,
      group_scores: { ...bias.group_scores, macro: -0.5 },
      group_weights: { trend: 0.36, oi: 0.315, premium: 0.225, macro: 0.1 },
      indicators: [
        ...bias.indicators,
        {
          name: 'crude',
          group: 'macro',
          score: -0.5,
          note: 'Crude +0.40% in 30 min',
          quality: 'ok',
          value: { change_pct: 0.4 },
          weight: 0.05,
          contribution: -0.025,
          enabled: true,
        },
        {
          name: 'gift_nifty',
          group: 'macro',
          score: 0.4,
          note: 'GIFT Nifty +0.30% overnight, follow, 67% weight left',
          quality: 'ok',
          value: { move_pct: 0.3, fade: 0.67 },
          weight: 0.05,
          contribution: 0.02,
          enabled: true,
        },
        {
          name: 'silver',
          group: 'macro',
          score: 0,
          note: 'Silver +1.00% in 30 min (shown, not scored)',
          quality: 'info',
          value: { change_pct: 1 },
          weight: 0,
          contribution: 0,
          enabled: true,
        },
      ],
    }
    render(<EvidenceTable bias={withMacro} />)
    expect(screen.getByText('Macro: dollar, crude, metals')).toBeInTheDocument()
    expect(screen.getByText('Crude oil')).toBeInTheDocument()
    expect(screen.getByText('Crude +0.40% in 30 min')).toBeInTheDocument()
    expect(screen.getByText('GIFT Nifty gap')).toBeInTheDocument()
    const silver = screen.getByText('Silver').closest('tr')
    expect(silver).toHaveClass('text-fg-muted/70')
    expect(silver).not.toHaveTextContent('(info)') // its note already says it is not scored
  })

  it('shows what FIIs and DIIs did while their votes are switched off', () => {
    const row = (name: string, score: number, note: string): BiasOut['indicators'][number] => ({
      name,
      group: 'macro',
      score,
      note,
      quality: 'ok',
      value: {},
      weight: 0,
      contribution: 0,
      enabled: false,
    })
    const fii = 'FIIs sold 4,581 index futures net (-2.3% of held), on 22/12/2026'
    const dii =
      'DIIs bought ₹3,331 cr of shares net (+12.1% of turnover, usually +7.0%), on 22/12/2026'
    const withInstitutions: BiasOut = {
      ...bias,
      indicators: [
        ...bias.indicators,
        row('fii_activity', -0.33, fii),
        row('dii_activity', 0.28, dii),
      ],
    }
    render(<EvidenceTable bias={withInstitutions} />)
    expect(screen.getByText('FII activity').closest('tr')).toHaveClass('text-fg-muted/70')
    expect(screen.getByText('DII activity').closest('tr')).toHaveClass('text-fg-muted/70')
    expect(screen.getByText(fii)).toBeInTheDocument()
    expect(screen.getByText(dii)).toBeInTheDocument()
  })

  it('shows bullion positioning, order flow and the other metal', () => {
    const row = (
      name: string,
      group: 'oi' | 'flow' | 'macro',
      note: string,
    ): BiasOut['indicators'][number] => ({
      name,
      group,
      score: 0.5,
      note,
      quality: 'ok',
      value: {},
      weight: 0.075,
      contribution: 0.0375,
      enabled: true,
    })
    const gold: BiasOut = {
      ...bias,
      index: 'GOLD',
      group_scores: { trend: 0.75, oi: 0.5, premium: 0, flow: 0.5, macro: 0.5 },
      group_weights: { trend: 0.6, oi: 0.15, premium: 0, flow: 0.15, macro: 0.1 },
      indicators: [
        ...bias.indicators.slice(0, 1),
        row('futures_oi', 'oi', 'long build-up: price +0.20%, OI +0.40% in 15 min'),
        row('net_volume', 'flow', 'net buying 25% of 1,200 traded in 15 min'),
        row('book_imbalance', 'flow', 'book lean +0.05 against -0.15 over 30 min'),
        row('peer_metal', 'macro', 'SILVER trend +0.50'),
      ],
    }
    render(<EvidenceTable bias={gold} />)
    const t = screen.getByTestId('evidence')
    for (const text of [
      'Open interest',
      'Futures OI build-up',
      'Order flow',
      'Net traded volume',
      'Order-book lean',
      'Other metal’s trend',
      'SILVER trend +0.50',
    ]) {
      expect(t).toHaveTextContent(text)
    }
    expect(t).not.toHaveTextContent('Premium behaviour')
  })

  it('shows the MCX options group for bullion (E53)', () => {
    const gold: BiasOut = {
      ...bias,
      index: 'GOLD',
      group_scores: { trend: 0.75, oi: 0, premium: 0, flow: 0, macro: 0, options: 0.5 },
      group_weights: { trend: 0.45, oi: 0.15, premium: 0, flow: 0.15, macro: 0.1, options: 0.15 },
      indicators: [
        ...bias.indicators.slice(0, 1),
        {
          name: 'option_walls',
          group: 'options',
          score: 0.5,
          note: 'support 2,38,000 (put OI 1,240), resistance 2,43,000 (call OI 980)',
          quality: 'ok',
          value: {},
          weight: 0.05,
          contribution: 0.025,
          enabled: true,
        },
      ],
    }
    render(<EvidenceTable bias={gold} />)
    const t = screen.getByTestId('evidence')
    expect(t).toHaveTextContent('Options (MCX)')
    expect(t).toHaveTextContent('OI walls')
    expect(t).toHaveTextContent('support 2,38,000')
  })

  it('leaves the options group out of an index bias', () => {
    render(<EvidenceTable bias={bias} />)
    expect(screen.queryByText('Options (MCX)')).not.toBeInTheDocument()
  })

  it('leaves the index without an order-flow group', () => {
    render(<EvidenceTable bias={bias} />)
    expect(screen.queryByText('Order flow')).not.toBeInTheDocument()
  })

  it('leaves the macro group out when it has no weight and no readings', () => {
    render(<EvidenceTable bias={bias} />)
    expect(screen.queryByText(/Macro/)).not.toBeInTheDocument()
  })

  describe('factor switches, read only (E16)', () => {
    const [ema, pcr] = bias.indicators as [IndicatorOut, IndicatorOut]
    const withEma = (on: boolean): BiasOut => ({
      ...bias,
      indicators: [{ ...ema, enabled: on, weight: on ? 0.4 : 0, contribution: on ? 0.3 : 0 }, pcr],
    })

    it('shows no switches without the config in force', () => {
      render(<EvidenceTable bias={bias} />)
      expect(screen.queryByRole('switch')).toBeNull()
    })

    it('shows each factor on or off as in force, and a switch cannot be flipped here', () => {
      render(<EvidenceTable bias={withEma(true)} switches={{ ema_cross: 'on', pcr: 'on' }} />)
      const sw = screen.getByRole('switch', { name: 'EMA crossover: on' })
      expect(sw).toHaveAttribute('aria-checked', 'true')
      expect(sw).toHaveAttribute('aria-readonly', 'true')
      expect(sw.tagName).not.toBe('BUTTON')
      expect(sw).toHaveTextContent('on') // a flat label, not the Config tab's track and knob
      expect(sw).toHaveAttribute('data-readonly', 'true')
      expect(sw).toHaveAttribute('title', 'On: change it in Config, Factors')
      fireEvent.click(sw)
      expect(sw).toHaveAttribute('aria-checked', 'true')
      expect(screen.queryByText(/switched off/)).toBeNull()
    })

    it('shows a factor that is off, dimmed, with no weight, and counts it', () => {
      render(<EvidenceTable bias={withEma(false)} switches={{ ema_cross: 'off', pcr: 'on' }} />)
      const sw = screen.getByRole('switch', { name: 'EMA crossover: off' })
      expect(sw).toHaveAttribute('aria-checked', 'false')
      expect(sw).toHaveTextContent('off')
      const row = screen.getByText('EMA crossover').closest('tr')
      expect(row).toHaveClass('text-fg-muted/70')
      expect(row).toHaveTextContent('(off)')
      expect(row).not.toHaveTextContent('next minute')
      expect(
        screen.getByText('1 factor switched off. Change in Config, Factors.'),
      ).toBeInTheDocument()
    })

    it('says a change applies from the next minute close until the bias catches up', () => {
      const { rerender } = render(
        <EvidenceTable bias={withEma(true)} switches={{ ema_cross: 'off' }} />,
      )
      expect(screen.getByText('EMA crossover').closest('tr')).toHaveTextContent(
        'off from the next minute close',
      )
      rerender(<EvidenceTable bias={withEma(false)} switches={{ ema_cross: 'on' }} />)
      expect(screen.getByText('EMA crossover').closest('tr')).toHaveTextContent(
        'on from the next minute close',
      )
    })
  })

  describe('where each row comes from (E48)', () => {
    // 10/12/2026 11:35 IST, the minute the bias is for
    const minute = Date.UTC(2026, 11, 10, 6, 5)
    const row = (i: number): IndicatorOut => {
      const r = bias.indicators[i]
      if (!r) throw new Error('no such row')
      return r
    }
    const withInfo: BiasOut = {
      ...bias,
      minute_ts: minute,
      indicators: [
        {
          ...row(0),
          info: {
            source: 'NIFTY spot, 1-minute candles · Upstox market feed',
            hours: '09:15 to 15:30 IST',
            data_from: minute - 140 * 60_000,
            data_to: minute,
            last_tick_ts: minute + 42_000,
          },
        },
        {
          ...row(1),
          name: 'world_metal',
          group: 'macro',
          info: {
            source: 'XAGUSD spot · cTrader (demo)',
            hours: 'about 23 hours a day, Monday to Friday',
            data_from: Date.UTC(2026, 11, 9, 14, 30),
            data_to: Date.UTC(2026, 11, 9, 20, 59),
            last_tick_ts: null,
          },
        },
      ],
    }

    beforeEach(() => {
      vi.useFakeTimers()
    })
    afterEach(() => {
      vi.useRealTimers()
    })

    const hover = (name: string) => {
      fireEvent.mouseEnter(screen.getByRole('button', { name }))
      act(() => {
        vi.advanceTimersByTime(OPEN_DELAY_MS)
      })
      return screen.getByRole('tooltip')
    }

    it('shows the source, hours, data span and last tick on hover', () => {
      render(<EvidenceTable bias={withInfo} />)
      const card = hover('About EMA crossover')
      expect(card).toHaveTextContent('NIFTY spot, 1-minute candles · Upstox market feed')
      expect(card).toHaveTextContent('09:15 to 15:30 IST')
      expect(card).toHaveTextContent('09:15 to 11:35 (141 min)')
      expect(card).toHaveTextContent('11:35:42')
    })

    it('dates data from another day and leaves out a tick it never had', () => {
      render(<EvidenceTable bias={withInfo} />)
      const card = hover('About Spot gold / silver (XAUUSD / XAGUSD)')
      expect(card).toHaveTextContent('09/12/2026 20:00 to 10/12/2026 02:29')
      expect(card).not.toHaveTextContent('Last tick')
    })

    it('has no icon on a row stored before the info existed', () => {
      render(<EvidenceTable bias={bias} />)
      expect(screen.queryByRole('button', { name: /^About / })).not.toBeInTheDocument()
    })
  })
})
