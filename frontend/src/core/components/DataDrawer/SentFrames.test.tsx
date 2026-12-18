import { act, fireEvent, render, screen, within } from '@testing-library/react'

import { APP } from '../../../apps/full'
import type { Frame, WireFrame } from '../../api/types'
import { FrameLog } from '../../lib/frameLog'
import { REDRAW_MS, SentFrames } from './SentFrames'

/** NSE's tick, as the socket receives it */
function tickFrame(spot: number): WireFrame {
  return {
    type: 'tick',
    ts: 0,
    t_src: 0,
    t_in: 1_000,
    t_out: 1_004,
    t_mkt: 0,
    payload: { index: 'NIFTY', spot_ltp: spot, spot_ts: 0, fut_ltp: null, fut_ts: null },
  }
}

function nth(rows: HTMLElement[], i: number): HTMLElement {
  const r = rows[i]
  if (!r) throw new Error(`no row ${String(i)}`)
  return r
}

const pong: Frame = {
  type: 'pong',
  ts: 0,
  t_src: null,
  t_in: null,
  t_out: 0,
  t_mkt: 0,
  payload: null,
}

describe('SentFrames', () => {
  beforeEach(() => {
    vi.useFakeTimers()
  })
  afterEach(() => {
    vi.useRealTimers()
  })

  it('lists the frames received before it opened, newest first, with JSON on click', () => {
    const log = new FrameLog()
    log.record(
      tickFrame(24500),
      120,
      1_794_800_000_000,
      'nse',
      APP.modules.find((m) => m.name === 'nse')?.lines?.tick,
    )
    log.record(pong, 60, 1_794_800_000_500)
    render(<SentFrames log={log} />)
    const rows = screen.getAllByRole('row', { expanded: false })
    expect(rows[0]).toHaveTextContent('pong')
    expect(rows[1]).toHaveTextContent('tick · nse') // the module that owns the frame (E77.9)
    expect(rows[0]).not.toHaveTextContent('·') // core's frames carry no owner
    expect(rows[1]).toHaveTextContent('NIFTY spot 24500 · fut —')
    expect(rows[1]).toHaveTextContent('120 B')
    expect(within(nth(rows, 1)).getAllByRole('cell')[3]).toHaveTextContent('4')
    fireEvent.click(nth(rows, 1))
    expect(screen.getByTestId('frame-detail')).toHaveTextContent('"spot_ltp": 24500')
  })

  it('redraws at most every REDRAW_MS, filters by type, pauses and clears', () => {
    const log = new FrameLog()
    render(<SentFrames log={log} />)
    act(() => {
      log.record(tickFrame(1), 100)
      log.record(pong, 50)
    })
    expect(screen.getByText('No frames yet.')).toBeInTheDocument()
    act(() => {
      vi.advanceTimersByTime(REDRAW_MS)
    })
    expect(screen.getByRole('status')).toHaveTextContent('showing 2')

    fireEvent.change(screen.getByLabelText('Type'), { target: { value: 'tick' } })
    expect(screen.getByRole('status')).toHaveTextContent('showing 1')
    fireEvent.change(screen.getByLabelText('Type'), { target: { value: '' } })

    fireEvent.click(screen.getByRole('button', { name: 'Pause' }))
    act(() => {
      log.record(pong, 50)
      vi.advanceTimersByTime(REDRAW_MS)
    })
    expect(screen.getByRole('status')).toHaveTextContent('showing 2')
    expect(screen.getByRole('status')).toHaveTextContent('paused · 1 new')
    fireEvent.click(screen.getByRole('button', { name: 'Resume' }))
    expect(screen.getByRole('status')).toHaveTextContent('showing 3')

    fireEvent.click(screen.getByRole('button', { name: 'Clear' }))
    expect(screen.getByRole('status')).toHaveTextContent('showing 0')
    act(() => {
      log.record(pong, 50)
      vi.advanceTimersByTime(REDRAW_MS)
    })
    expect(screen.getByRole('status')).toHaveTextContent('showing 1')
  })
})
