import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { toTime } from '../../../../core/lib/chartTime'
import { makeOptionChart, makeOptionLine } from '../../test/fixtures'
import type { OptionChartOut, OptionSide } from '../../types'
import { OptionWeek } from './OptionWeek'

/** the stub chart's series now drawn, by title, and its crosshair listener */
const drawn = vi.hoisted(() => ({
  series: new Map<string, { kind: string; data: unknown[]; options: Record<string, unknown> }>(),
  move: null as ((p: { time?: unknown }) => void) | null,
  fits: 0,
}))

// jsdom has no canvas: a stub with the calls OptionWeek makes
vi.mock('lightweight-charts', () => ({
  LineSeries: 'line',
  CandlestickSeries: 'candles',
  HistogramSeries: 'volume',
  ColorType: { Solid: 'solid' },
  CrosshairMode: { Normal: 0 },
  createChart: () => ({
    addSeries: (kind: string, options: Record<string, unknown>) => {
      const key = typeof options.title === 'string' ? options.title : kind
      const entry = { kind, data: [] as unknown[], options }
      drawn.series.set(key, entry)
      return {
        key,
        setData: (d: unknown[]) => {
          entry.data = d
        },
        applyOptions: (o: Record<string, unknown>) => {
          Object.assign(entry.options, o)
        },
        priceScale: () => ({ applyOptions: vi.fn() }),
      }
    },
    removeSeries: (s: { key: string }) => {
      drawn.series.delete(s.key)
    },
    timeScale: () => ({
      fitContent: () => {
        drawn.fits += 1
      },
    }),
    subscribeCrosshairMove: (f: (p: { time?: unknown }) => void) => {
      drawn.move = f
    },
    unsubscribeCrosshairMove: vi.fn(),
    remove: () => {
      drawn.series.clear()
    },
  }),
}))

type Read = (index: string, expiry: string, side: OptionSide) => Promise<OptionChartOut>

const NONE = { fetched: false, data_to: null, lines: [] }

function setup(read: Read, refresh: Read = () => Promise.reject(new Error('not expected'))) {
  const calls = { read: vi.fn(read), refresh: vi.fn(refresh) }
  render(
    <OptionWeek
      index="NIFTY"
      expiry="2026-12-22"
      theme="dark"
      onClose={() => undefined}
      read={calls.read}
      refresh={calls.refresh}
    />,
  )
  return calls
}

const strikes = () => within(screen.getByTestId('option-week-strikes')).getAllByRole('button')
const clickStrike = (n: number) => {
  const button = strikes()[n]
  if (!button) throw new Error(`no strike ${String(n)}`)
  fireEvent.click(button)
}

describe('OptionWeek (E89)', () => {
  beforeEach(() => {
    drawn.series.clear()
    drawn.fits = 0
  })

  it('shows what is stored, a line a strike, and fetches nothing', async () => {
    const { refresh } = setup(() => Promise.resolve(makeOptionChart()))
    await waitFor(() => {
      expect([...drawn.series.keys()]).toEqual(['25000', '25050'])
    })
    expect(screen.getByTestId('option-week-data-to')).toHaveTextContent(/Data to \d\d\/\d\d/)
    expect(strikes()[0]).toHaveTextContent('25000120.00+20.0%')
    expect(refresh).not.toHaveBeenCalled()
  })

  it('fetches by itself the first time an expiry is opened', async () => {
    const { refresh } = setup(
      () => Promise.resolve(makeOptionChart(NONE)),
      () => Promise.resolve(makeOptionChart()),
    )
    await waitFor(() => {
      expect(drawn.series.size).toBe(2)
    })
    expect(refresh).toHaveBeenCalledExactlyOnceWith('NIFTY', '2026-12-22', 'CE')
  })

  it('fetches again on Refresh alone, and keeps the chart when that fails', async () => {
    const answers = [
      () => Promise.resolve(makeOptionChart({ lines: [makeOptionLine(25_100, [130])] })),
      () => Promise.reject(new Error('The candles could not be fetched; try again')),
    ]
    const { refresh } = setup(
      () => Promise.resolve(makeOptionChart()),
      () => answers.shift()?.() ?? Promise.reject(new Error('one too many')),
    )
    const button = screen.getByRole('button', { name: 'Refresh' })
    await waitFor(() => {
      expect(button).toBeEnabled()
    })
    fireEvent.click(button)
    expect(button).toBeDisabled()
    await waitFor(() => {
      expect([...drawn.series.keys()]).toEqual(['25100'])
    })
    fireEvent.click(button)
    expect(await screen.findByRole('alert')).toHaveTextContent('could not be fetched')
    expect([...drawn.series.keys()]).toEqual(['25100'])
    expect(refresh).toHaveBeenCalledTimes(2)
  })

  it('says why it cannot fetch, and does not try', async () => {
    const { refresh } = setup(() =>
      Promise.resolve(makeOptionChart({ ...NONE, refresh_block: 'Log in to fetch the candles' })),
    )
    expect(await screen.findByText('Log in to fetch the candles')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Refresh' })).toBeDisabled()
    expect(refresh).not.toHaveBeenCalled()
  })

  it('reads the puts and another expiry as they are chosen', async () => {
    const { read } = setup((_, expiry, side) => Promise.resolve(makeOptionChart({ expiry, side })))
    fireEvent.click(await screen.findByRole('button', { name: 'Puts' }))
    await screen.findByTestId('option-week-strikes')
    await waitFor(() => {
      expect(screen.getByRole('option', { name: '29/12/2026' })).toBeInTheDocument()
    })
    fireEvent.change(screen.getByRole('combobox', { name: 'Expiry' }), {
      target: { value: '2026-12-29' },
    })
    await screen.findByTestId('option-week-strikes')
    expect(read.mock.calls.map((c) => c.slice(1, 3))).toEqual([
      ['2026-12-22', 'CE'],
      ['2026-12-22', 'PE'],
      ['2026-12-29', 'PE'],
    ])
  })

  it('drops a slow answer for a choice no longer shown', async () => {
    let late: (c: OptionChartOut) => void = () => undefined
    setup((_, expiry, side) =>
      side === 'CE'
        ? new Promise((resolve) => {
            late = resolve
          })
        : Promise.resolve(makeOptionChart({ expiry, side, lines: [makeOptionLine(26_000, [50])] })),
    )
    fireEvent.click(screen.getByRole('button', { name: 'Puts' }))
    await screen.findByTestId('option-week-strikes')
    await act(async () => {
      late(makeOptionChart())
      await Promise.resolve()
    })
    expect([...drawn.series.keys()]).toEqual(['26000'])
  })

  it('shows one strike’s candles on a click, and all again on another, without moving', async () => {
    setup(() => Promise.resolve(makeOptionChart()))
    await screen.findByTestId('option-week-strikes')
    clickStrike(1)
    expect(drawn.series.get('25050')?.kind).toBe('candles')
    expect([...drawn.series.keys()]).toEqual(['volume', '25050'])
    clickStrike(1)
    expect([...drawn.series.values()].map((s) => s.kind)).toEqual(['line', 'line'])
    expect(drawn.fits).toBe(1)
  })

  it('reads the prices where the chart is hovered', async () => {
    const chart = makeOptionChart()
    setup(() => Promise.resolve(chart))
    await screen.findByTestId('option-week-strikes')
    act(() => {
      drawn.move?.({ time: toTime(chart.lines[0]?.t[0] ?? 0) })
    })
    expect(strikes()[0]).toHaveTextContent('25000110.00+10.0%')
    expect(screen.getByTestId('option-week-readout')).toHaveTextContent(/^At \d\d\/\d\d\/\d{4}/)
  })

  it('names the strikes the last fetch did not get', async () => {
    const lines = [makeOptionLine(25_000, [110]), makeOptionLine(25_050, [90], { behind: true })]
    setup(() => Promise.resolve(makeOptionChart({ lines })))
    expect(await screen.findByText(/Not brought up to date the last time: 25050\./)).toBeVisible()
  })
})
