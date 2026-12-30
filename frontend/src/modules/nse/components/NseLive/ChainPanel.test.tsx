import { act, fireEvent, render, screen } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { fmtPrice } from '../../../../core/lib/format'
import { useNseStore } from '../../store'
import { useMarketStore } from '../../../../core/state/store'
import { makeHealth } from '../../../../core/test/fixtures'
import { socketFactory } from '../../../../core/test/socket'
import { stubFetch } from '../../../../core/test/fetch'
import { WithTrading } from '../../../../core/test/trading'
import { makeChain, makeLeg, makeOptionChart, makePastChain } from '../../test/fixtures'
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

describe('ChainPanel: the next expiry', () => {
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

  it('opens the app’s ticket on an LTP click, at the live price, until it is closed', () => {
    setup()
    fireEvent.click(screen.getByRole('button', { name: 'Paper trade 25000 PE' }))
    expect(screen.getByTestId('ticket')).toHaveTextContent('NIFTY BUY_PE 25000 at 101')
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(screen.queryByTestId('ticket')).toBeNull()
  })

  it('has prices but no trade buttons in an app without trades', () => {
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

  it('opens the shown expiry’s week as a chart, and closes it', async () => {
    const asked: string[] = []
    vi.stubGlobal('fetch', (path: string) => {
      if (path.startsWith('/api/past-chains')) return Promise.resolve(new Response('[]'))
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

describe('ChainPanel: a past expiry', () => {
  const LIST = '/api/past-chains/NIFTY'
  const DAY = `${LIST}/2026-12-08`
  const closed = (ltp: number) => makePastChain({ chain: chain('2026-12-08', null, ltp) })
  const listed = [
    { expiry: '2026-12-08', chart: false },
    { expiry: '2026-12-01', chart: true },
  ]

  beforeEach(() => {
    useNseStore.setState({ chains: {} })
    useMarketStore.setState({ health: null })
  })

  /** the panel with the past expiries listed, and 08/12 chosen */
  async function choose(provider?: string) {
    setup(provider)
    await screen.findByRole('option', { name: '08/12/2026' })
    pick('past:2026-12-08')
  }
  const pick = (value: string) => {
    fireEvent.change(screen.getByRole('combobox', { name: 'Expiry' }), { target: { value } })
  }

  it('shows how it closed, in the same table with no trade buttons, until switched back', async () => {
    const asked = stubFetch(closed(300), 200, { [LIST]: listed })
    await choose('replay') // what is stored shows in a replay too
    expect(await screen.findAllByText(fmtPrice(300))).not.toHaveLength(0)
    expect(screen.queryByRole('button', { name: /Paper trade/ })).not.toBeInTheDocument()
    expect(screen.getByRole('radio', { name: 'Greeks' })).toBeInTheDocument()
    expect(asked.map((a) => `${a.method} ${a.path}`)).toEqual([`GET ${LIST}`, `GET ${DAY}`])
    pick('current')
    expect(screen.getByRole('button', { name: 'Paper trade 25000 CE' })).toBeInTheDocument()
  })

  it('has one that is not stored fetched, once', async () => {
    const asked = stubFetch(closed(300), 200, {
      [LIST]: listed,
      [DAY]: { chain: null, blocked: null },
    })
    await choose()
    expect(screen.getByText('Loading how this expiry closed…')).toBeInTheDocument()
    expect(await screen.findAllByText(fmtPrice(300))).not.toHaveLength(0)
    expect(asked.filter((a) => a.method === 'POST').map((a) => a.path)).toEqual([`${DAY}/fetch`])
  })

  it('says why one cannot be fetched, and asks for nothing', async () => {
    const asked = stubFetch({}, 200, {
      [LIST]: listed,
      [DAY]: { chain: null, blocked: 'log in to fetch it' },
    })
    await choose()
    expect(await screen.findByText('log in to fetch it')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Try again' })).not.toBeInTheDocument()
    expect(asked.some((a) => a.method === 'POST')).toBe(false)
  })

  it('offers another try when the fetch fails', async () => {
    let fails = true
    vi.stubGlobal('fetch', (path: string, init: RequestInit = {}) => {
      const answer = (body: unknown, status = 200) =>
        Promise.resolve(new Response(JSON.stringify(body), { status }))
      if (path === LIST) return answer(listed)
      if (init.method !== 'POST') return answer({ chain: null, blocked: null })
      return fails ? answer({ detail: 'It could not be fetched' }, 502) : answer(closed(300))
    })
    await choose()
    expect(await screen.findByText('It could not be fetched')).toBeInTheDocument()
    fails = false
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findAllByText(fmtPrice(300))).not.toHaveLength(0)
    vi.unstubAllGlobals()
  })

  it('drops an answer that comes after another expiry was chosen', async () => {
    const late: ((r: Response) => void)[] = []
    vi.stubGlobal('fetch', (path: string) => {
      const body = path === LIST ? listed : closed(400)
      const answer = new Response(JSON.stringify(body))
      if (path !== DAY) return Promise.resolve(answer)
      return new Promise<Response>((resolve) => late.push(resolve))
    })
    await choose()
    pick('past:2026-12-01')
    expect(await screen.findAllByText(fmtPrice(400))).not.toHaveLength(0)
    await act(async () => {
      late[0]?.(new Response(JSON.stringify(closed(300))))
      await Promise.resolve()
    })
    expect(screen.queryByText(fmtPrice(300))).not.toBeInTheDocument()
    vi.unstubAllGlobals()
  })

  it('opens the week’s chart only of one that has it stored', async () => {
    stubFetch(closed(300), 200, { [LIST]: listed })
    await choose()
    const button = () => screen.getByRole('button', { name: 'Chart of the middle strikes' })
    expect(button()).toBeDisabled()
    pick('past:2026-12-01')
    expect(button()).toBeEnabled()
  })
})
