import type { SignalOut } from '../api/types'
import { biasSummary, chartSummary, historySummary, signalSummary } from './panelSummary'
import { makeBias, makeCandle, makeSignal } from '../test/fixtures'

const signal = (over: Partial<SignalOut> = {}): SignalOut =>
  makeSignal({ strike: 24800, entry_price: 112, expires_at: 130_000, ...over })

describe('panel summaries', () => {
  it('market view: strength and label', () => {
    expect(biasSummary(makeBias({ strength: 42, label: 'Bullish' }))).toBe('42 Bullish')
    expect(biasSummary(undefined)).toBe('—')
  })

  it('signal: what to buy, the entry and the time left', () => {
    expect(signalSummary(signal(), 0)).toBe('24800 CE · entry 112.00 · 2:10 left')
    expect(signalSummary(signal({ direction: 'BUY_PE' }), 0)).toContain('24800 PE')
    expect(signalSummary(undefined, 0)).toBe('No signal')
  })

  it('chart: the last close', () => {
    expect(chartSummary([makeCandle(), makeCandle({ c: 24801.5 })])).toBe('last 24,801.50')
    expect(chartSummary([])).toBe('—')
  })

  it('signal history: how many fired today on this index', () => {
    const all = [signal(), signal({ id: 's2' }), signal({ id: 's3', index: 'FINNIFTY' })]
    expect(historySummary(all, 'NIFTY')).toBe('2 today')
    const shadow = signal({ id: 's4', shadow: true })
    expect(historySummary([...all, shadow], 'NIFTY')).toBe('2 today · 1 shadow')
    // one the entry ceiling held back is counted on its own, not with the shadow rule's
    const over = signal({ id: 's5', shadow: true, above_ceiling: true })
    expect(historySummary([...all, shadow, over], 'NIFTY')).toBe(
      '2 today · 1 shadow · 1 over limit',
    )
    expect(historySummary([...all, over], 'NIFTY')).toBe('2 today · 1 over limit')
  })
})
