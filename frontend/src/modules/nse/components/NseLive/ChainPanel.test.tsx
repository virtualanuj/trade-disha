import { act, fireEvent, render, screen } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { fmtPrice } from '../../../../core/lib/format'
import { useNseStore } from '../../store'
import { useMarketStore } from '../../../../core/state/store'
import { makeHealth } from '../../../../core/test/fixtures'
import { socketFactory } from '../../../../core/test/socket'
import { WithTrading } from '../../../../core/test/trading'
import { makeChain, makeLeg, makeOptionChart } from '../../test/fixtures'
import { ChainPanel } from './NseLive'

/** NIFTY's chain for an expiry, its ATM call at `ltp` and its put a point above. */
const chain = (expiry: string, next: string | null, ltp: number) =>
  makeChain({
    expiry,
    next_expiry: next,
    rows: [{ strike: 25_000, ce: makeLeg({ ltp }), pe: makeLeg({ ltp: ltp + 1 }) }],
  })

const frame = { id: 'chain' as const, minimised: false, onToggle: () => undefined }

function setup(provider = 'upstox', trades = true) {
  useNseStore.setState({ chains: { NIFTY: chain('2026-12-15', '2026-12-22', 100) } })
  useMarketStore.setState({
    health: makeHealth({ feed: { ...makeHealth().feed, provider } }),
  })
  const { made, factory } = socketFactory()
  render(
    <ChainPanel frame={frame} focus="NIFTY" theme="dark" socketFactory={factory} />,
    trades ? { wrapper: WithTrading } : {},
  )
  const select = screen.getByRole('combobox', { name: 'Expiry' })
  /** a message on the next chain's socket */
  const send = (body: object) => {
    act(() => {
      made[0]?.message(body)
    })
  }
  return { made, select, send }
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
    const { made, select, send } = setup()
    fireEvent.change(select, { target: { value: 'next' } })
    expect(made).toHaveLength(1)
    expect(made[0]?.url).toMatch(/\/ws\/next-chain\/NIFTY$/)
    expect(screen.getByText('Loading the next expiry…')).toBeInTheDocument()
    send({ type: 'chain', payload: chain('2026-12-22', null, 200), t_out: 1 })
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
    const { select, send } = setup()
    fireEvent.change(select, { target: { value: 'next' } })
    send({ type: 'unavailable', reason: 'Feed not started' })
    expect(screen.getByText('Feed not started')).toBeInTheDocument()
  })

  it('opens the shown expiry’s week as a chart, and closes it (E89)', async () => {
    const asked: string[] = []
    vi.stubGlobal('fetch', (path: string) => {
      asked.push(path)
      const body = makeOptionChart({
        ...{ fetched: false, lines: [], data_to: null },
        expiry: '2026-12-15',
        refresh_block: 'Log in to fetch the candles',
      })
      return Promise.resolve(new Response(JSON.stringify(body)))
    })
    setup()
    fireEvent.click(screen.getByRole('button', { name: 'Chart of the middle strikes' }))
    expect(await screen.findByText('Log in to fetch the candles')).toBeInTheDocument()
    expect(asked).toEqual(['/api/option-chart/NIFTY?expiry=2026-12-15&side=CE'])
    fireEvent.click(screen.getByRole('button', { name: 'Close strikes' }))
    expect(screen.queryByRole('dialog', { name: 'Strikes' })).toBeNull()
    vi.unstubAllGlobals()
  })

  it('keeps the next date off in a replay', () => {
    setup('replay')
    expect(screen.getByRole('option', { name: '22/12/2026' })).toBeDisabled()
  })
})
