import { act, fireEvent, render, screen } from '@testing-library/react'
import { beforeEach, describe, expect, it } from 'vitest'

import type { ChainOut, LegOut } from '../../types'
import type { HealthResponse } from '../../../../core/api/types'
import { fmtPrice } from '../../../../core/lib/format'
import { useNseStore } from '../../store'
import { useMarketStore } from '../../../../core/state/store'
import { WithTrading } from '../../../../core/test/trading'
import { ChainPanel } from './NseLive'

/** A next-chain socket, opened and fed by hand. */
class FakeWs {
  onopen: (() => void) | null = null
  onmessage: ((ev: { data: string }) => void) | null = null
  onclose: (() => void) | null = null
  onerror: (() => void) | null = null
  closed = false
  constructor(readonly url: string) {}
  close() {
    this.closed = true
  }
  send(body: object) {
    act(() => {
      this.onmessage?.({ data: JSON.stringify(body) })
    })
  }
}

const leg = (ltp: number): LegOut => ({
  ltp,
  chg_pct: null,
  oi: 1_000,
  oi_chg_open: null,
  oi_chg_min: null,
  iv: null,
  buildup: 'none',
})

function chain(expiry: string, next: string | null, ltp: number): ChainOut {
  return {
    index: 'NIFTY',
    expiry,
    next_expiry: next,
    step: 50,
    atm: 25_000,
    spot: 25_010,
    pcr: 1.1,
    max_pain: 25_000,
    total_ce_oi: 1_000,
    total_pe_oi: 1_100,
    oi_baseline: 'session_open',
    max_abs_oi_chg: 0,
    updated_ts: 1,
    rows: [{ strike: 25_000, ce: leg(ltp), pe: leg(ltp + 1) }],
  }
}

const frame = { id: 'chain' as const, minimised: false, onToggle: () => undefined }

function setup(provider = 'upstox', trades = true) {
  useNseStore.setState({ chains: { NIFTY: chain('2026-12-15', '2026-12-22', 100) } })
  useMarketStore.setState({ health: { feed: { provider } } as unknown as HealthResponse })
  const made: FakeWs[] = []
  const factory = (url: string) => {
    const ws = new FakeWs(url)
    made.push(ws)
    return ws as unknown as WebSocket
  }
  render(
    <ChainPanel frame={frame} focus="NIFTY" socketFactory={factory} />,
    trades ? { wrapper: WithTrading } : {},
  )
  const select = screen.getByRole('combobox', { name: 'Expiry' })
  return { made, select }
}

describe('ChainPanel: the next expiry (E68)', () => {
  beforeEach(() => {
    useNseStore.setState({ chains: {} })
    useMarketStore.setState({ health: null })
  })

  it('opens on the current expiry, with no socket and its trade buttons', () => {
    const { made, select } = setup()
    expect(select).toHaveValue('current')
    expect(made).toHaveLength(0)
    expect(screen.getByRole('button', { name: 'Paper trade 25000 CE' })).toBeInTheDocument()
  })

  it('shows the next chain from its own socket, with no trade buttons, until switched back', () => {
    const { made, select } = setup()
    fireEvent.change(select, { target: { value: 'next' } })
    expect(made).toHaveLength(1)
    expect(made[0]?.url).toMatch(/\/ws\/next-chain\/NIFTY$/)
    expect(screen.getByText('Loading the next expiry…')).toBeInTheDocument()
    made[0]?.send({ type: 'chain', payload: chain('2026-12-22', null, 200), t_out: 1 })
    expect(screen.getAllByText(fmtPrice(200))).not.toHaveLength(0)
    expect(screen.queryByRole('button', { name: /Paper trade/ })).not.toBeInTheDocument()
    expect(screen.getByRole('combobox', { name: 'Expiry' })).toHaveValue('next')

    fireEvent.change(screen.getByRole('combobox', { name: 'Expiry' }), {
      target: { value: 'current' },
    })
    expect(made[0]?.closed).toBe(true)
    expect(screen.getByRole('button', { name: 'Paper trade 25000 CE' })).toBeInTheDocument()
  })

  it('keeps one socket however quickly it is switched (review focus 5)', () => {
    const { made, select } = setup()
    for (const v of ['next', 'current', 'next', 'current', 'next']) {
      fireEvent.change(select, { target: { value: v } })
    }
    expect(made.filter((w) => !w.closed)).toHaveLength(1)
  })

  it('opens the app’s ticket on an LTP click, at the live price, until it is closed (E23)', () => {
    setup()
    fireEvent.click(screen.getByRole('button', { name: 'Paper trade 25000 PE' }))
    expect(screen.getByTestId('ticket')).toHaveTextContent('NIFTY BUY_PE 25000 at 101')
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(screen.queryByTestId('ticket')).toBeNull()
  })

  it('has prices but no trade buttons in an app without trades (E80)', () => {
    setup('upstox', false)
    expect(screen.getAllByText(fmtPrice(100))).not.toHaveLength(0)
    expect(screen.queryByRole('button', { name: /Paper trade/ })).not.toBeInTheDocument()
  })

  it('says why the next expiry cannot be shown', () => {
    const { made, select } = setup()
    fireEvent.change(select, { target: { value: 'next' } })
    made[0]?.send({ type: 'unavailable', reason: 'Feed not started' })
    expect(screen.getByText('Feed not started')).toBeInTheDocument()
  })

  it('keeps the next date off in a replay', () => {
    setup('replay')
    expect(screen.getByRole('option', { name: '22/12/2026' })).toBeDisabled()
  })
})
