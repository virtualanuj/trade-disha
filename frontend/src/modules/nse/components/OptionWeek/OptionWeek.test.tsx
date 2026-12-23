import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { toTime } from '../../../../core/lib/chartTime'
import { SHOW_INDEX_KEY } from '../../optionWeek'
import { makeIndexLine, makeOptionChart, makeOptionLine } from '../../test/fixtures'
import type { OptionChartOut, OptionSide } from '../../types'
import type { DayBands } from './dayBands'
import { OptionWeek } from './OptionWeek'

/** the stub chart's series now drawn, by title, and its crosshair listener */
const drawn = vi.hoisted(() => ({
  series: new Map<
    string,
    {
      kind: string
      data: { value?: number; close?: number; color?: string }[]
      options: Record<string, unknown>
      marks: { price?: number }[]
    }
  >(),
  move: null as ((p: { time?: unknown }) => void) | null,
  bands: null as DayBands | null,
  click: null as ((p: { point?: { x: number } }) => void) | null,
  fits: 0,
  leftScale: false,
}))

// jsdom has no canvas: a stub with the calls OptionWeek makes
vi.mock('lightweight-charts', () => ({
  LineSeries: 'line',
  CandlestickSeries: 'candles',
  HistogramSeries: 'volume',
  ColorType: { Solid: 'solid' },
  CrosshairMode: { Normal: 0 },
  createSeriesMarkers: (s: { key: string }) => ({
    setMarkers: (m: { price?: number }[]) => {
      const drawnSeries = drawn.series.get(s.key)
      if (drawnSeries) drawnSeries.marks = m
    },
  }),
  createChart: () => ({
    addSeries: (kind: string, options: Record<string, unknown>) => {
      const key = typeof options.title === 'string' ? options.title : kind
      const entry = { kind, data: [], options, marks: [] }
      drawn.series.set(key, entry)
      return {
        key,
        setData: (d: never[]) => {
          entry.data = d
        },
        attachPrimitive: (p: DayBands) => {
          drawn.bands = p
        },
        applyOptions: (o: Record<string, unknown>) => {
          Object.assign(entry.options, o)
        },
        priceScale: () => ({ applyOptions: vi.fn() }),
      }
    },
    applyOptions: (o: { leftPriceScale?: { visible: boolean } }) => {
      drawn.leftScale = o.leftPriceScale?.visible ?? drawn.leftScale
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
    subscribeClick: (f: (p: { point?: { x: number } }) => void) => {
      drawn.click = f
    },
    unsubscribeClick: () => {
      drawn.click = null
    },
    remove: () => {
      drawn.series.clear()
    },
  }),
}))

/** put the days' bands on a chart a pixel a minute, from Thursday 09:15 */
function attachBands() {
  const chart = { timeScale: () => ({ timeToCoordinate: (t: number) => (t - T0) / 60 }) }
  drawn.bands?.attached({ chart, requestUpdate: vi.fn() } as never)
}

/** what the bands write on it, `width` wide */
function written(width = 5_000): string[] {
  const texts: string[] = []
  attachBands()
  const context = {
    save: vi.fn(),
    restore: vi.fn(),
    fillRect: vi.fn(),
    beginPath: vi.fn(),
    moveTo: vi.fn(),
    lineTo: vi.fn(),
    stroke: vi.fn(),
    measureText: (text: string) => ({ width: text.length * 6 }),
    fillText: (text: string) => texts.push(text),
  }
  drawn.bands?.renderer('words')?.draw({
    useMediaCoordinateSpace: (draw: (scope: unknown) => void) => {
      draw({ context, mediaSize: { width, height: 400 } })
    },
  } as never)
  return texts
}
const T0 = Number(toTime(Date.parse('2026-12-17T09:15+05:30')))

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

/** the table is up and the chart drawn: React draws it, and listens on it, just after the table */
const chartShown = () =>
  waitFor(() => {
    expect(screen.getByTestId('option-week-strikes')).toBeInTheDocument()
    expect(drawn.series.size).toBeGreaterThan(0)
  })
const strikes = () => within(screen.getByTestId('option-week-strikes')).getAllByRole('button')
const clickStrike = (n: number) => {
  const button = strikes()[n]
  if (!button) throw new Error(`no strike ${String(n)}`)
  fireEvent.click(button)
}

describe('OptionWeek', () => {
  beforeEach(() => {
    drawn.series.clear()
    drawn.fits = 0
    localStorage.setItem(SHOW_INDEX_KEY, 'false') // the strikes alone: the index’s has its own tests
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
    await chartShown()
    await waitFor(() => {
      expect(screen.getByRole('option', { name: '29/12/2026' })).toBeInTheDocument()
    })
    fireEvent.change(screen.getByRole('combobox', { name: 'Expiry' }), {
      target: { value: '2026-12-29' },
    })
    await chartShown()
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
    await chartShown()
    await act(async () => {
      late(makeOptionChart())
      await Promise.resolve()
    })
    expect([...drawn.series.keys()]).toEqual(['26000'])
  })

  it('shows one strike’s candles on a click, and all again on another, without moving', async () => {
    setup(() => Promise.resolve(makeOptionChart()))
    await chartShown()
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
    await chartShown()
    act(() => {
      drawn.move?.({ time: toTime(chart.lines[0]?.t[0] ?? 0) })
    })
    expect(strikes()[0]).toHaveTextContent('25000110.00+10.0%')
    expect(screen.getByTestId('option-week-readout')).toHaveTextContent(/^At \d\d\/\d\d\/\d{4}/)
  })

  describe('its days', () => {
    const at = (iso: string) => Date.parse(`${iso}+05:30`)
    /** a strike over Thursday and Friday, two candles a day */
    const twoDays = (strike: number) =>
      makeOptionLine(strike, [110, 90, 150, 140], {
        t: ['2026-12-17T09:15', '2026-12-17T15:44', '2026-12-18T09:15', '2026-12-18T15:44'].map(at),
      })
    const show = async () => {
      setup(() => Promise.resolve(makeOptionChart({ lines: [twoDays(25_000), twoDays(25_050)] })))
      await chartShown()
    }
    const values = (key: string) =>
      drawn.series.get(key)?.data.flatMap((d) => (d.value === undefined ? [] : [d.value]))

    it('breaks each line between days and marks each day’s open, high, low and close', async () => {
      await show()
      const line = drawn.series.get('25000')
      expect(line?.data.length).toBeGreaterThan(4) // empty minutes between the days
      const prices = line?.data.filter((d) => d.value !== undefined)
      expect(prices?.map((d) => d.color !== undefined)).toEqual([false, true, false, false])
      expect(line?.marks).toHaveLength(8)
      expect(line?.marks.slice(0, 2).map((m) => m.price)).toEqual([100, 110])
      expect(written()).toEqual(['Thu 17/12', 'Fri 18/12'])
    })

    it('writes the days of the strike pointed at under their dates', async () => {
      await show()
      fireEvent.mouseEnter(strikes()[0] as Element)
      expect(drawn.series.get('25000')?.options.lineWidth).toBe(4)
      expect(drawn.series.get('25050')?.options.lineWidth).toBe(2)
      expect(written().slice(0, 3)).toEqual(['Thu 17/12', 'O 100.00  C 90.00', 'H 110.00  L 90.00'])
      fireEvent.mouseLeave(strikes()[0] as Element)
      expect(written()).toEqual(['Thu 17/12', 'Fri 18/12'])
    })

    it('writes nothing on a day too narrow for it', async () => {
      await show()
      clickStrike(0)
      expect(written(80)).toEqual(['Thu 17/12'])
    })

    it('fills the chart with one day, its open, high, low and close in each box', async () => {
      await show()
      fireEvent.click(screen.getByRole('button', { name: 'Fri 18/12' }))
      expect(values('25000')).toEqual([150, 140])
      expect(drawn.fits).toBe(2) // the view moves to the day
      expect(strikes()[0]).toHaveTextContent('25000140.00+55.6%O 90.00H 150.00L 90.00C 140.00')
      clickStrike(1) // one strike of that day
      const closes = drawn.series.get('25050')?.data.map((d) => d.close)
      expect(closes?.filter((c) => c !== undefined)).toEqual([150, 140])
      expect(written()).toEqual(['Fri 18/12', 'O 90.00  C 140.00', 'H 150.00  L 90.00'])

      fireEvent.click(screen.getByRole('button', { name: 'Week' }))
      clickStrike(1)
      expect(values('25000')).toEqual([110, 90, 150, 140])
      expect(strikes()[0]).not.toHaveTextContent('O 90.00')
    })

    it.each([
      ['in its lines', 100, 'Thu 17/12'],
      ['left of the first', -5, 'Thu 17/12'],
      ['in the last', 1_500, 'Fri 18/12'],
      ['right of its lines', 4_000, 'Fri 18/12'],
    ])('opens the day clicked on the week’s chart: %s', async (_, x, label) => {
      await show()
      attachBands()
      act(() => drawn.click?.({ point: { x } }))
      expect(screen.getByRole('button', { name: label })).toHaveAttribute('aria-pressed', 'true')
      expect(values('25000')).toHaveLength(2)
      expect(drawn.fits).toBe(2)
      expect(drawn.click).toBeNull() // a day alone has none to choose
    })

    it('stays on the day when the side changes', async () => {
      setup((_, expiry, side) =>
        Promise.resolve(makeOptionChart({ expiry, side, lines: [twoDays(25_000)] })),
      )
      fireEvent.click(await screen.findByRole('button', { name: 'Thu 17/12' }))
      fireEvent.click(screen.getByRole('button', { name: 'Puts' }))
      expect(await screen.findByRole('button', { name: 'Thu 17/12' })).toHaveAttribute(
        'aria-pressed',
        'true',
      )
      await waitFor(() => {
        expect(values('25000')).toEqual([110, 90])
      })
    })
  })

  describe('the index’s line', () => {
    const at = (iso: string) => Date.parse(`${iso}+05:30`)
    const t = ['2026-12-17T09:15', '2026-12-17T15:29', '2026-12-18T09:15', '2026-12-18T15:29'].map(
      at,
    )
    const chart = () =>
      makeOptionChart({
        lines: [makeOptionLine(25_000, [110, 90, 150, 140], { t })],
        index_line: makeIndexLine([25_100, 25_050, 25_200, 25_250], { t }),
      })
    const values = () =>
      drawn.series.get('NIFTY')?.data.flatMap((d) => (d.value === undefined ? [] : [d.value]))
    const box = () => screen.getByRole('checkbox', { name: 'NIFTY line' })

    beforeEach(() => {
      localStorage.clear()
    })

    it('is drawn on a scale of its own, over the week and over one day', async () => {
      setup(() => Promise.resolve(chart()))
      await chartShown()
      expect(box()).toBeChecked()
      expect(drawn.series.get('NIFTY')?.options.priceScaleId).toBe('left')
      expect(drawn.leftScale).toBe(true)
      const { formatter } = drawn.series.get('NIFTY')?.options.priceFormat as {
        formatter: (price: number) => string
      }
      expect([25_100, 24_000, 26_000].map(formatter)).toEqual(['25100.00', '', '']) // its strip
      expect(values()).toEqual([25_100, 25_050, 25_200, 25_250])
      expect(screen.getByTestId('option-week-index')).toHaveTextContent('25,250.00 +1.0%')

      fireEvent.click(screen.getByRole('button', { name: 'Fri 18/12' }))
      expect(values()).toEqual([25_200, 25_250])
      expect(screen.getByTestId('option-week-index')).toHaveTextContent(
        '25,250.00 +0.8%O 25,050.00 H 25,250.00 L 25,050.00 C 25,250.00',
      )
      clickStrike(0) // with a strike's candles too
      expect(values()).toEqual([25_200, 25_250])
    })

    it('goes and comes with its switch, which is remembered, without moving the chart', async () => {
      setup(() => Promise.resolve(chart()))
      await chartShown()
      fireEvent.click(box())
      expect(drawn.series.has('NIFTY')).toBe(false)
      expect(drawn.leftScale).toBe(false)
      expect(localStorage.getItem(SHOW_INDEX_KEY)).toBe('false')
      fireEvent.click(box())
      expect(values()).toHaveLength(4)
      expect(drawn.fits).toBe(1)
    })

    it('is fetched once for a chart stored before it was', async () => {
      const { refresh } = setup(
        () => Promise.resolve({ ...chart(), index_line: null }),
        () => Promise.resolve(chart()),
      )
      await waitFor(() => {
        expect(values()).toHaveLength(4)
      })
      expect(refresh).toHaveBeenCalledTimes(1)
    })

    it('says why there is none when it cannot be fetched', async () => {
      const { refresh } = setup(() =>
        Promise.resolve({ ...chart(), index_line: null, refresh_block: 'Log in' }),
      )
      await chartShown()
      expect(box()).toBeDisabled()
      expect(box()).not.toBeChecked()
      expect(refresh).not.toHaveBeenCalled()
    })

    it('is named when the last fetch did not get it', async () => {
      setup(() =>
        Promise.resolve({ ...chart(), index_line: makeIndexLine([25_100], { behind: true }) }),
      )
      expect(await screen.findByText(/Not brought up to date the last time: NIFTY\./)).toBeVisible()
    })
  })

  it('names the strikes the last fetch did not get', async () => {
    const lines = [makeOptionLine(25_000, [110]), makeOptionLine(25_050, [90], { behind: true })]
    setup(() => Promise.resolve(makeOptionChart({ lines })))
    expect(await screen.findByText(/Not brought up to date the last time: 25050\./)).toBeVisible()
  })
})
