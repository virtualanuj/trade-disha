import type { BiasOut, CandleOut, SignalOut } from '../api/types'
import { biasSummary, chartSummary, historySummary, signalSummary } from './panelSummary'
import { makeSignal } from '../test/fixtures'

const signal = (over: Partial<SignalOut> = {}): SignalOut =>
  makeSignal({ strike: 24800, entry_price: 112, expires_at: 130_000, ...over })

describe('panel summaries', () => {
  it('market view: strength and label', () => {
    expect(biasSummary({ strength: 42, label: 'Bullish' } as BiasOut)).toBe('42 Bullish')
    expect(biasSummary(undefined)).toBe('—')
  })

  it('signal: what to buy, the entry and the time left', () => {
    expect(signalSummary(signal(), 0)).toBe('24800 CE · entry 112.00 · 2:10 left')
    expect(signalSummary(signal({ direction: 'BUY_PE' }), 0)).toContain('24800 PE')
    expect(signalSummary(undefined, 0)).toBe('No signal')
  })

  it('chart: the last close', () => {
    expect(chartSummary([{ c: 1 }, { c: 24801.5 }] as CandleOut[])).toBe('last 24,801.50')
    expect(chartSummary([])).toBe('—')
  })

  it('signal history: how many fired today on this index', () => {
    const all = [signal(), signal({ id: 's2' }), signal({ id: 's3', index: 'FINNIFTY' })]
    expect(historySummary(all, 'NIFTY')).toBe('2 today')
    expect(historySummary([...all, signal({ id: 's4', shadow: true })], 'NIFTY')).toBe(
      '2 today · 1 shadow',
    )
  })
})
