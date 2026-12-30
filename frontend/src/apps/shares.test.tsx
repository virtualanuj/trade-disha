import { act, fireEvent, render, screen, within } from '@testing-library/react'

import { useMarketStore } from '../core/state/store'
import { stubFetch } from '../core/test/fetch'
import { makeCandle, makeHealth, makeHello, makeOverlay, T0 } from '../core/test/fixtures'
import { PriceChart } from '../core/test/PriceChart'
import { FakeSocket, latest } from '../core/test/socket'
import {
  makeDetail,
  makeOwnShare,
  makeShare,
  makeShareLive,
  makeShares,
} from '../modules/shares/test/fixtures'
import { useSharesStore } from '../modules/shares/store'
import { useTradeStore } from '../modules/trade/store'
import { makeBook, makePosition } from '../modules/trade/test/fixtures'
import type { SharesHealth } from '../modules/shares/types'
import { APP } from './shares'
import { resetStores } from './test/modules'
import { adminEntries, logPackages } from './test/page'

/*
 * The shares-only app's page: one tab with every share, a list with a search, one share
 * open with its book and chart. No index, no metal, no signal.
 */

// the chart draws on a canvas: a stub
vi.mock('../core/components/PriceChart/PriceChart', () => import('../core/test/PriceChart'))
// no main socket in a test; the hello goes through the socket's own code
vi.mock('../core/api/ws', async (actual) =>
  (await import('../core/test/socket')).withoutSocket(await actual()),
)

const { default: App } = await import('../core/App')
const { applyHello } = await import('../core/api/ws')

const status = (s: 'live' | 'stale' | 'closed'): SharesHealth => ({
  shares: { status: s, since_ms: null, reason: null, session: null },
})

const LIST = makeShares([makeOwnShare(), makeShare()])

const opened = () => FakeSocket.made.map((s) => s.url.replace(/^wss?:\/\/[^/]+/, ''))
const lastChart = () => PriceChart.mock.calls.at(-1)?.[0]

describe('the shares app’s page', () => {
  beforeEach(() => {
    localStorage.clear()
    FakeSocket.made = []
    vi.stubGlobal('WebSocket', FakeSocket)
    PriceChart.mockClear()
    resetStores()
    useSharesStore.setState({ chosen: 'RELIANCE' })
    act(() => {
      applyHello(
        makeHello({
          health: {
            ...makeHealth({ app: 'shares', modules: ['shares', 'trade'] }),
            ...status('live'),
          },
          shares: LIST,
        }),
        APP.modules,
      )
      useMarketStore.setState({ ws: 'open' })
    })
  })
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('opens on its one tab, with no signal, view or trades panel', () => {
    render(<App app={APP} />)
    expect(screen.getByRole('tablist', { name: 'Market' })).toHaveTextContent(/^NSEEquity$/)
    for (const panel of ['tiles', 'chart', 'chain', 'news']) {
      expect(screen.getByTestId(`panel-${panel}`)).toBeInTheDocument()
    }
    for (const panel of ['signal', 'bias', 'history', 'trades']) {
      expect(screen.queryByTestId(`panel-${panel}`)).not.toBeInTheDocument()
    }
  })

  it('says why a replayed day has no shares, on a page with no tab', () => {
    const none: SharesHealth = {
      shares: { status: null, since_ms: null, reason: 'not kept', session: null },
    }
    resetStores() // the page's first hello: no tab was open before it
    act(() => {
      applyHello(
        makeHello({
          health: {
            ...makeHealth({
              app: 'shares',
              modules: ['shares', 'trade'],
              replay_day: '2026-12-24',
              banner: { code: 'no_instruments', level: 'error', since_ms: null },
            }),
            ...none,
          },
          shares: { ...makeShares([]), reason: 'not kept' },
        }),
        APP.modules,
      )
      useMarketStore.setState({ ws: 'open' })
    })
    render(<App app={APP} />)
    expect(screen.queryByRole('tab')).not.toBeInTheDocument()
    expect(screen.getByRole('alert')).toHaveTextContent(/its shares are not known/)
    expect(screen.getByRole('alert')).not.toHaveTextContent('NIFTY')
    for (const panel of ['signal', 'bias', 'history', 'trades']) {
      expect(screen.queryByTestId(`panel-${panel}`)).not.toBeInTheDocument()
    }
  })

  it('streams the share that is open on a socket of its own, and only that one', () => {
    render(<App app={APP} />)
    expect(opened()).toEqual(['/ws/share/RELIANCE'])
    const first = latest()
    fireEvent.click(screen.getByRole('button', { name: /^CDSL/ }))
    expect(first.closed).toBe(true)
    expect(opened()).toEqual(['/ws/share/RELIANCE', '/ws/share/CDSL'])
    expect(screen.getByTestId('share-CDSL')).toBeInTheDocument()
  })

  it('shows its price, circuit limits, five levels and minutes as they come', () => {
    render(<App app={APP} />)
    act(() => {
      latest().frame('share_day', { symbol: 'RELIANCE', candles: [makeCandle({ c: 1298 })] })
      latest().frame('share', makeDetail({ bars: [makeCandle({ t: T0 + 60_000, c: 1300 })] }))
    })
    const share = screen.getByTestId('share-RELIANCE')
    expect(share).toHaveTextContent('1,300.00')
    expect(share).toHaveTextContent('+12.87 (+1.00%)')
    expect(share).toHaveTextContent('Upper1,415.80+8.9%')
    expect(share).toHaveTextContent('Lower1,158.40−10.9%')
    const book = screen.getByTestId('share-depth')
    expect(within(book).getAllByRole('row')).toHaveLength(4) // the heading, two levels, all
    expect(book).toHaveTextContent('1201,299.901,300.0080')
    expect(lastChart()?.candles.map((c) => c.c)).toEqual([1298, 1300])
  })

  it('says when there is nobody to sell to it', () => {
    render(<App app={APP} />)
    act(() => {
      latest().frame(
        'share',
        makeDetail({
          live: makeShareLive({ ltp: 1415.8 }),
          depth: [{ bid: 1415.8, bid_qty: 9_000, ask: null, ask_qty: null }],
        }),
      )
    })
    expect(screen.getByTestId('share-depth')).toHaveTextContent('No sellers')
    expect(screen.getByText('At its upper circuit')).toBeInTheDocument()
  })

  it('draws a year of days, today as the last, when asked', async () => {
    const day = T0 - 40 * 3_600_000
    const average = makeOverlay({ t: day, ema_fast: 1280, ema_slow: 1250, vwap: null })
    const asked = stubFetch({ candles: [makeCandle({ t: day, c: 1287 })], lines: [average] }, 200, {
      '/news': [],
      '/events': [],
    })
    vi.stubGlobal('WebSocket', FakeSocket) // stubFetch puts the globals back at the end
    render(<App app={APP} />)
    act(() => {
      latest().frame('share', makeDetail())
    })
    fireEvent.click(screen.getByRole('radio', { name: 'Day' }))
    await vi.waitFor(() => {
      expect(lastChart()?.candles.map((c) => c.c)).toEqual([1287, 1300])
    })
    expect(asked.map((a) => a.path)).toContain('/api/shares/RELIANCE/days')
    // the daily chart's two averages, named; the day before's levels are the minute chart's
    expect(lastChart()).toMatchObject({
      barMs: 86_400_000,
      legend: true,
      overlays: [average],
      levels: [],
      lineNames: { fast: 'Short avg', slow: 'Long avg', vwap: null, supertrend: null },
    })
    fireEvent.click(screen.getByRole('checkbox', { name: 'Lines' }))
    expect(lastChart()).toMatchObject({ legend: false, overlays: [] })
    expect(localStorage.getItem('tradedisha.shareLines')).toBe('false')
  })

  it('draws the minute chart with its lines and the day before’s levels', () => {
    render(<App app={APP} />)
    const point = makeOverlay({ t: T0, vwap: 1296.4 })
    act(() => {
      latest().frame('share_day', { symbol: 'RELIANCE', candles: [makeCandle()], lines: [point] })
    })
    expect(lastChart()).toMatchObject({
      overlays: [point],
      lineNames: { fast: 'EMA fast', slow: 'EMA slow', vwap: 'VWAP', supertrend: null },
      levels: [
        { price: 1295, title: 'Prev high' },
        { price: 1287.13, title: 'Prev close' },
        { price: 1270, title: 'Prev low' },
      ],
    })
  })

  it('buys and sells the open share on paper, and opens the Trade page on the shares', async () => {
    act(() => {
      useTradeStore.setState({ shareBook: makeBook({ holdings: [makePosition()] }) })
    })
    render(<App app={APP} />)
    const actions = within(screen.getByTestId('share-actions'))
    expect(actions.getByTestId('share-held')).toHaveTextContent('10 held at 1,290.00')
    fireEvent.click(actions.getByRole('button', { name: 'Sell' }))
    expect(screen.getByRole('dialog', { name: 'Paper order RELIANCE' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Trade' }))
    expect(await screen.findByTestId('held-RELIANCE')).toBeInTheDocument()
    act(() => {
      location.hash = ''
      window.dispatchEvent(new HashChangeEvent('hashchange'))
    })
  })

  it('has the open share on the top bar, at the tab’s market', () => {
    render(<App app={APP} />)
    expect(screen.getByTestId('ticker-RELIANCE')).toHaveTextContent('1,300.00')
    expect(screen.getByTestId('market-pill')).toHaveTextContent('Shares LIVE')
  })

  it('offers Upstox in Admin, and no cTrader', () => {
    render(<App app={APP} />)
    expect(adminEntries()).toEqual([
      'Config',
      'Live Feeds',
      'Storage',
      'Logs',
      'Latency',
      'Ops',
      'App',
      'Upstox',
    ])
  })

  it('filters the Logs drawer by its own packages', async () => {
    render(<App app={APP} />)
    expect(await logPackages()).toEqual(['All packages', 'core', 'shares', 'trade', 'upstox'])
  })

  it('has an Equity menu: the watchlists, and the portfolio, which opens a share', async () => {
    stubFetch([])
    vi.stubGlobal('WebSocket', FakeSocket) // stubFetch puts the globals back at the end
    act(() => {
      useTradeStore.setState({
        shareBook: makeBook({ holdings: [makePosition({ symbol: 'CDSL', name: 'CDSL LTD' })] }),
      })
    })
    render(<App app={APP} />)
    fireEvent.click(screen.getByRole('button', { name: 'Equity' }))
    const items = screen.getAllByRole('menuitem').map((b) => b.textContent)
    expect(items).toEqual(['Watchlists', 'Portfolio', 'Performance', 'Tax report'])
    fireEvent.click(screen.getByRole('menuitem', { name: 'Portfolio' }))
    const pane = await screen.findByRole('dialog', { name: 'Portfolio' })
    await vi.waitFor(() => {
      expect(document.title).toBe('TradeDisha · Equity · Portfolio')
    })
    expect(screen.getByTestId('share-RELIANCE')).toBeInTheDocument()
    fireEvent.click(within(pane).getByRole('button', { name: 'CDSL' }))
    expect(screen.queryByRole('dialog', { name: 'Portfolio' })).not.toBeInTheDocument()
    expect(screen.getByTestId('share-CDSL')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Equity' }))
    fireEvent.click(screen.getByRole('menuitem', { name: 'Watchlists' }))
    const lists = await screen.findByRole('dialog', { name: 'Watchlists' })
    // no watchlist yet: the pane is on the tab that makes one
    expect(within(lists).getByRole('tab', { name: 'Manage lists', selected: true })).toBeVisible()
    expect(within(lists).getByTestId('watchlists')).toBeInTheDocument()
  })
})
