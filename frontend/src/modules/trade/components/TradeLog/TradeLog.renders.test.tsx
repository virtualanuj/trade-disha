import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import type { PaperTradeDetailOut, PaperTradeOut } from '../../types'
import { makeSignal } from '../../../../core/test/fixtures'
import { trade } from '../../test/fixtures'
import { TradeLog } from './TradeLog'

/** the evidence table sits inside an open row's detail: it renders when its row does */
const evidence = vi.hoisted(() => ({ renders: 0 }))
vi.mock('../../../../core/components/EvidenceTable/EvidenceTable', () => ({
  EvidenceTable: () => {
    evidence.renders++
    return null
  },
}))

const closed: PaperTradeOut = {
  ...trade,
  id: 'c1',
  status: 'closed',
  exit_price: 130,
  exit_ts: trade.entry_ts + 600_000,
  exit_reason: 'TARGET',
  exit_fill_quality: 'live',
  gross: 1885,
  net: 1825,
}
const signal = makeSignal({
  minute_ts: trade.entry_ts - 60_000,
  ts_fired: trade.entry_ts - 2_000,
  instrument_key: trade.instrument_key,
  trading_symbol: trade.trading_symbol,
  lot_size: 65,
  entry_price: 100,
  target_price: 130,
  stop_price: 85,
  expires_at: trade.entry_ts + 300_000,
  status: 'traded',
  status_ts: trade.entry_ts,
})

async function openRow(t: PaperTradeOut, now: number) {
  const load = vi.fn(() => Promise.resolve([t]))
  const loadDetail = vi.fn(() =>
    Promise.resolve<PaperTradeDetailOut>({ trade: t, signal, marks: [], levels: [], hints: [] }),
  )
  const page = (at: number) => (
    <TradeLog markets={['NIFTY']} revision={0} now={at} load={load} loadDetail={loadDetail} />
  )
  const view = render(page(now))
  fireEvent.click(await screen.findByTestId(`trade-toggle-${t.id}`))
  await screen.findByTestId(`trade-detail-${t.id}`)
  return (at: number) => {
    view.rerender(page(at))
  }
}

describe('TradeLog rows and the clock', () => {
  it('a closed trade does not re-render as the clock moves', async () => {
    const tick = await openRow(closed, 1_000)
    const before = evidence.renders
    for (let i = 1; i <= 10; i++) tick(1_000 + i * 500)
    expect(evidence.renders).toBe(before)
  })

  it('an open trade does: its time held moves', async () => {
    const tick = await openRow(trade, 1_000)
    const before = evidence.renders
    for (let i = 1; i <= 10; i++) tick(1_000 + i * 500)
    expect(evidence.renders).toBe(before + 10)
  })
})
