import { act, fireEvent, render, screen, within } from '@testing-library/react'

import type { RawTickOut } from '../../api/types'
import { BrokerTicks, MAX_ROWS, TEXT_DEBOUNCE_MS } from './BrokerTicks'

/** The raw socket, opened and fed by hand. */
class FakeRaw {
  onopen: (() => void) | null = null
  onmessage: ((ev: { data: string }) => void) | null = null
  onclose: (() => void) | null = null
  onerror: (() => void) | null = null
  sent: string[] = []
  closed = false
  constructor(readonly url: string) {}
  send(data: string) {
    this.sent.push(data)
  }
  close() {
    this.closed = true
  }
  frame(type: string, payload: object) {
    act(() => {
      this.onmessage?.({ data: JSON.stringify({ type, t_out: 0, t_mkt: 0, payload }) })
    })
  }
}

function tick(over: Partial<RawTickOut> = {}): RawTickOut {
  return {
    key: 'NSE_FO|1',
    name: 'NIFTY 24500 CE',
    group: 'NIFTY',
    ts: 1_794_800_000_000,
    t_in: 1_794_800_000_120,
    ltp: 142.35,
    ltq: 75,
    volume: 1200,
    oi: 5000,
    bid: 142.3,
    ask: 142.4,
    bid_qty: 150,
    ask_qty: 225,
    bid_qty5: null,
    ask_qty5: null,
    tbq: 9000,
    tsq: 8000,
    atp: 141.9,
    iv: 0.1234,
    delta: 0.512,
    close_prev: 130,
    day_open: null,
    day_high: null,
    day_low: null,
    ...over,
  }
}

function nth(rows: HTMLElement[], i: number): HTMLElement {
  const r = rows[i]
  if (!r) throw new Error(`no row ${String(i)}`)
  return r
}

const GROUPS = ['NIFTY', 'BANKNIFTY', 'MCX', 'ETF', 'Macro', 'US', 'Other']

function setup() {
  const made: FakeRaw[] = []
  const factory = (url: string) => {
    const s = new FakeRaw(url)
    made.push(s)
    return s as unknown as WebSocket
  }
  const view = render(<BrokerTicks socketFactory={factory} />)
  const sock = made[0]
  if (!sock) throw new Error('no socket')
  act(() => {
    sock.onopen?.()
  })
  return { sock, made, ...view }
}

const hello = (ticks: RawTickOut[], provider = 'upstox') => ({
  provider,
  rate: 184.2,
  skipped: 0,
  ticks,
  groups: GROUPS,
})

describe('BrokerTicks', () => {
  it('opens /ws/raw and shows each tick, newest first, with every field on click', () => {
    const { sock } = setup()
    expect(sock.url).toMatch(/\/ws\/raw$/)
    sock.frame('raw_hello', hello([tick({ ltp: 1 }), tick({ ltp: 2 })]))
    sock.frame('raw_ticks', {
      provider: 'upstox',
      rate: 190,
      skipped: 0,
      ticks: [tick({ ltp: 3 })],
    })

    const rows = screen.getAllByRole('row', { expanded: false })
    expect(rows.map((r) => within(r).getAllByRole('cell')[4]?.textContent)).toEqual([
      '3.00',
      '1.00',
      '2.00',
    ])
    const status = screen.getByTestId('broker-ticks-status')
    expect(status).toHaveTextContent('upstox')
    expect(status).toHaveTextContent('190 ticks/s')
    expect(status).toHaveTextContent('showing 3')
    expect(rows[0]).toHaveTextContent('120') // lag: arrival minus exchange time
    expect(rows[0]).toHaveTextContent('142.30 × 150')

    fireEvent.click(nth(rows, 0))
    const detail = screen.getByTestId('tick-detail')
    expect(detail).toHaveTextContent('tbq9000')
    expect(detail).toHaveTextContent('keyNSE_FO|1')
    expect(detail).toHaveTextContent('day_open—')
  })

  it('offers the groups the server names, and asks it to filter', () => {
    vi.useFakeTimers()
    try {
      const { sock } = setup()
      sock.frame('raw_hello', hello([]))
      fireEvent.click(screen.getByRole('button', { name: 'MCX' }))
      act(() => {
        vi.advanceTimersByTime(0)
      })
      expect(JSON.parse(sock.sent[sock.sent.length - 1] ?? '')).toEqual({
        type: 'filter',
        groups: ['MCX'],
        text: '',
      })
      fireEvent.change(screen.getByLabelText('Search name or key'), { target: { value: 'gold' } })
      const before = sock.sent.length
      act(() => {
        vi.advanceTimersByTime(TEXT_DEBOUNCE_MS)
      })
      expect(sock.sent).toHaveLength(before + 1)
      expect(JSON.parse(sock.sent[before] ?? '')).toMatchObject({ groups: ['MCX'], text: 'gold' })
      fireEvent.click(screen.getByRole('button', { name: 'All' }))
      act(() => {
        vi.advanceTimersByTime(TEXT_DEBOUNCE_MS)
      })
      expect(JSON.parse(sock.sent[sock.sent.length - 1] ?? '')).toMatchObject({ groups: [] })
    } finally {
      vi.useRealTimers()
    }
  })

  it('pauses the list and counts what arrives, then catches up', () => {
    const { sock } = setup()
    sock.frame('raw_hello', hello([tick()]))
    fireEvent.click(screen.getByRole('button', { name: 'Pause' }))
    sock.frame('raw_ticks', { provider: 'upstox', rate: 1, skipped: 0, ticks: [tick(), tick()] })
    const status = screen.getByTestId('broker-ticks-status')
    expect(status).toHaveTextContent('showing 1')
    expect(status).toHaveTextContent('paused · 2 new')
    fireEvent.click(screen.getByRole('button', { name: 'Resume' }))
    expect(status).toHaveTextContent('showing 3')
    fireEvent.click(screen.getByRole('button', { name: 'Clear' }))
    expect(status).toHaveTextContent('showing 0')
  })

  it('keeps at most MAX_ROWS and reports what the server skipped', () => {
    const { sock } = setup()
    sock.frame('raw_hello', hello([]))
    const many = Array.from({ length: 600 }, (_, i) => tick({ ltp: i }))
    sock.frame('raw_ticks', { provider: 'upstox', rate: 1, skipped: 40, ticks: many })
    sock.frame('raw_ticks', { provider: 'upstox', rate: 1, skipped: 0, ticks: many })
    const status = screen.getByTestId('broker-ticks-status')
    expect(status).toHaveTextContent(`showing ${MAX_ROWS.toLocaleString('en-IN')}`)
    expect(status).toHaveTextContent('40 skipped')
  })

  it('hides the lag in a replay, whose exchange times are the recorded day', () => {
    const { sock } = setup()
    sock.frame('raw_hello', hello([tick()], 'replay'))
    expect(screen.queryByRole('columnheader', { name: 'lag ms' })).not.toBeInTheDocument()
  })

  it('closes the socket when it goes', () => {
    const { sock, unmount } = setup()
    unmount()
    expect(sock.closed).toBe(true)
  })
})
