import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import type { HealthResponse } from '../core/api/types'
import type { IndexPrices } from '../modules/nse/types'
import { APP } from './full'
import { useBullionStore } from '../modules/bullion/store'
import { useNseStore } from '../modules/nse/store'
import { useTradeStore } from '../modules/trade/store'
import { useMarketStore } from '../core/state/store'
import { NEVER, stubFetch } from '../core/test/fetch'
import {
  makeCandle,
  makeDisclaimer,
  makeHealth,
  makeHello,
  makeLiveLevels,
  makeOverlay,
  makeSignal,
} from '../core/test/fixtures'
import { PriceChart } from '../core/test/PriceChart'
import { FakeSocket, latest } from '../core/test/socket'
import { makeBank, trade } from '../modules/trade/test/fixtures'
import { makeBullionChain, makeMetal, mcxStatus } from '../modules/bullion/test/fixtures'
import { makeChain, makeFlow, makeIndex } from '../modules/nse/test/fixtures'
import { makeShareLive, makeShares } from '../modules/shares/test/fixtures'
import { useSharesStore } from '../modules/shares/store'
import { resetStores } from './test/modules'

/* App renders the chart itself and the chart reads nothing from the store: so the chart
 * re-renders exactly when App does, which is what these tests count. */
const chartRenders = () => PriceChart.mock.calls.length
vi.mock('../core/components/PriceChart/PriceChart', () => import('../core/test/PriceChart'))
// the trade chart drawer loads over the network: a stub that shows which trade it is for
vi.mock('../modules/trade/components/TradeChart/TradeChart', () => ({
  TradeChart: ({ tradeId, onClose }: { tradeId: string; onClose: () => void }) => (
    <div data-testid="trade-chart-drawer">
      {tradeId}
      <button type="button" onClick={onClose}>
        Close chart
      </button>
    </div>
  ),
}))
// no socket in a test; the stores are fed by hand, a hello through the socket's own code
const stopped = vi.hoisted(() => vi.fn())
vi.mock('../core/api/ws', async (actual) =>
  (await import('../core/test/socket')).withoutSocket(await actual(), stopped),
)

const { default: App } = await import('../core/App')
const { applyHello } = await import('../core/api/ws')

/** a full app's hello, NIFTY loaded, as the socket applies it; a test adds its markets */
function load(over: Parameters<typeof makeHello>[0] = {}) {
  applyHello(makeHello({ instruments: [makeIndex()], ...over }), APP.modules)
}

const tick = (ts: number): IndexPrices => ({
  index: 'NIFTY',
  spot_ltp: 25_000 + ts,
  spot_ts: ts,
  fut_ltp: 25_050 + ts,
  fut_ts: ts,
})

describe('App', () => {
  beforeEach(() => {
    PriceChart.mockClear()
    resetStores()
    load()
    useMarketStore.setState({ ws: 'open' })
  })

  it('does not re-render the page for a tick, a chain or a flow reading', () => {
    render(<App app={APP} />)
    const before = chartRenders()
    act(() => {
      for (let i = 1; i <= 20; i++) useNseStore.getState().applyTick(tick(i))
      useNseStore.getState().applyChain(makeChain())
      useNseStore.getState().applyFlow(makeFlow())
    })
    expect(chartRenders()).toBe(before)
    expect(screen.getByTestId('atm-row')).toHaveTextContent('25000') // the panel has it
  })

  it('does not re-render the page for the shares’ prices, nor open one off their tab', () => {
    FakeSocket.made = []
    vi.stubGlobal('WebSocket', FakeSocket)
    load({ shares: makeShares() })
    render(<App app={APP} />)
    const before = chartRenders()
    act(() => {
      for (let i = 1; i <= 5; i++) {
        useSharesStore.getState().applyPrices([makeShareLive({ ltp: 1300 + i, ts: i })])
      }
    })
    expect(chartRenders()).toBe(before)
    expect(FakeSocket.made).toEqual([]) // NIFTY is open: no share has a socket

    fireEvent.click(screen.getByRole('tab', { name: 'NSE Equity' }))
    expect(screen.queryByTestId('panel-signal')).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('tab', { name: 'NSE NIFTY' }))
    expect(latest().closed).toBe(true) // the share's went with its tab
    expect(screen.getByTestId('panel-signal')).toBeInTheDocument()
    vi.unstubAllGlobals()
  })

  it('names the browser’s tab after the view: the tab, the Trade page’s view, an Admin drawer', async () => {
    load({
      parameters: { version: 1, tag: 'x', created_ts: 0, params: {}, sections: [] },
      bullion: { metals: [makeMetal({ metal: 'SILVER' })], ratio: null },
      shares: makeShares(),
    })
    render(<App app={APP} />)
    expect(document.title).toBe('TradeDisha · NIFTY')
    act(() => {
      useMarketStore.getState().selectIndex('SHARES')
    })
    expect(document.title).toBe('TradeDisha · Equity') // the tab's name, not its id
    act(() => {
      useMarketStore.getState().selectIndex('SILVER')
    })
    expect(document.title).toBe('TradeDisha · SILVER')

    const go = (hash: string) => {
      act(() => {
        location.hash = hash
        window.dispatchEvent(new HashChangeEvent('hashchange'))
      })
    }
    go('trades')
    expect(document.title).toBe('TradeDisha · Trade')
    go('analytics')
    expect(document.title).toBe('TradeDisha · Trade · Analytics')
    go('bank')
    expect(document.title).toBe('TradeDisha · Trade · Bank statement')

    fireEvent.click(screen.getByRole('button', { name: 'Admin' }))
    expect(document.title).toBe('TradeDisha · Trade · Bank statement') // the menu is no view
    fireEvent.click(screen.getByRole('menuitem', { name: 'Logs' }))
    await screen.findByRole('dialog', { name: 'Logs' }) // a drawer is loaded when first opened
    await waitFor(() => {
      expect(document.title).toBe('TradeDisha · Admin · Logs')
    })
    fireEvent.keyDown(window, { key: 'Escape' })
    expect(document.title).toBe('TradeDisha · Trade · Bank statement')
    go('')
    expect(document.title).toBe('TradeDisha · SILVER')
  })

  it('opens the trade chart drawer for the trade a row asks for, and closes it', async () => {
    render(<App app={APP} />)
    expect(screen.queryByTestId('trade-chart-drawer')).toBeNull()
    act(() => {
      useTradeStore.getState().showTradeChart('t9')
    })
    expect(await screen.findByTestId('trade-chart-drawer')).toHaveTextContent('t9')
    fireEvent.click(screen.getByRole('button', { name: 'Close chart' }))
    expect(screen.queryByTestId('trade-chart-drawer')).toBeNull()
    expect(useTradeStore.getState().chartTradeId).toBeNull()
  })

  it('does not re-render the page for a trade’s live price or the bank', () => {
    act(() => {
      load({ paper_trades: [trade], bank: makeBank() })
    })
    render(<App app={APP} />)
    expect(screen.getByTestId('open-trades')).toHaveTextContent('25000 CE')
    const before = chartRenders()
    act(() => {
      const s = useTradeStore.getState()
      for (let i = 1; i <= 5; i++) s.applyTrades([{ ...trade, ltp: 111 + i }])
      s.applyBank(makeBank({ blocked: 6_625 }))
    })
    expect(chartRenders()).toBe(before)
    expect(screen.getByTestId('open-trades')).toHaveTextContent('116.00')
  })

  it('is covered until the day’s disclaimer is accepted, and again on a new day', () => {
    load({ disclaimer: makeDisclaimer({ accepted: false }) })
    render(<App app={APP} />)
    const cover = () => screen.queryByRole('dialog', { name: 'Disclaimer' })
    expect(cover()).toBeInTheDocument()
    expect(screen.getByRole('main').closest('[inert]')).not.toBeNull()
    const before = chartRenders()
    act(() => {
      useMarketStore.getState().applyDisclaimer(makeDisclaimer())
    })
    expect(cover()).not.toBeInTheDocument()
    expect(screen.getByRole('main').closest('[inert]')).toBeNull()
    act(() => {
      useMarketStore
        .getState()
        .applyDisclaimer(makeDisclaimer({ day: '2026-12-26', accepted: false }))
    })
    expect(cover()).toBeInTheDocument()
    expect(chartRenders()).toBe(before) // the page behind is left as it is
  })

  it('closes when the disclaimer is not accepted: nothing of the app is left', () => {
    const close = vi.spyOn(window, 'close').mockImplementation(() => undefined)
    load({ disclaimer: makeDisclaimer({ accepted: false }) })
    render(<App app={APP} />)
    fireEvent.click(screen.getByRole('button', { name: 'I do not accept: close TradeDisha' }))
    expect(close).toHaveBeenCalledOnce()
    // a browser that keeps the tab shows this alone, its socket stopped
    expect(screen.getByRole('heading', { name: 'TradeDisha is closed' })).toBeInTheDocument()
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(screen.queryByRole('tablist', { name: 'Market' })).not.toBeInTheDocument()
    expect(stopped).toHaveBeenCalled()
    expect(document.title).toBe('TradeDisha · Closed')
    expect(screen.getByRole('button', { name: 'Open TradeDisha again' })).toBeInTheDocument()
    close.mockRestore()
  })

  it('credits the author at the foot of the dashboard and of a page', () => {
    load()
    render(<App app={APP} />)
    expect(screen.getByRole('contentinfo')).toHaveTextContent('Anuj Jain')
    const go = (hash: string) => {
      act(() => {
        location.hash = hash
        window.dispatchEvent(new HashChangeEvent('hashchange'))
      })
    }
    go('trades')
    expect(screen.getByRole('contentinfo')).toHaveTextContent('Anuj Jain')
    go('')
  })

  it.each(['feeds', 'data'])(
    'shows Live Feeds on a page of its own at #%s, with no button',
    (at) => {
      stubFetch(NEVER)
      vi.stubGlobal('WebSocket', FakeSocket)
      location.hash = at
      try {
        render(<App app={APP} />)
        const page = within(screen.getByTestId('live-feeds-page'))
        expect(page.getByTestId('broker-ticks')).toBeInTheDocument()
        expect(screen.queryByTestId('panel-signal')).not.toBeInTheDocument()
        expect(document.title).toBe('TradeDisha · Live Feeds')
        const pages = within(screen.getByRole('navigation', { name: 'Pages' }))
        expect(pages.queryByRole('button', { name: 'Live Feeds' })).toBeNull()
        fireEvent.click(pages.getByRole('button', { name: /Dashboard/ }))
        expect(location.hash).toBe('')
      } finally {
        location.hash = ''
        vi.unstubAllGlobals()
      }
    },
  )

  it('keeps the bank inside Trade: one button, and #bank opens its statement', async () => {
    stubFetch(NEVER)
    location.hash = 'bank'
    try {
      render(<App app={APP} />)
      const pages = within(screen.getByRole('navigation', { name: 'Pages' }))
      expect(pages.queryByRole('button', { name: 'Bank' })).toBeNull()
      expect(pages.getByRole('button', { name: 'Trade' })).toHaveAttribute('aria-pressed', 'true')
      expect(await screen.findByTestId('statement')).toBeInTheDocument()
      fireEvent.click(pages.getByRole('button', { name: 'Trade' }))
      expect(location.hash).toBe('#trades')
      expect(await screen.findByTestId('trade-log')).toBeInTheDocument()
    } finally {
      location.hash = ''
    }
  })

  it('has signals and nothing to trade them with when the backend has no trades', () => {
    act(() => {
      resetStores()
      load({
        health: makeHealth({ modules: ['nse', 'bullion', 'macro'] }),
        instruments: [makeIndex()],
        bullion: { metals: [makeMetal()], ratio: null },
        signals_active: [makeSignal({ live: makeLiveLevels() })],
      })
    })
    location.hash = 'bank' // a bookmark from the app with trades
    try {
      render(<App app={APP} />)
      const pages = within(screen.getByRole('navigation', { name: 'Pages' }))
      expect(pages.getAllByRole('button').map((b) => b.textContent)).toEqual(['Dashboard'])
      expect(screen.getByTestId('levels-live')).toHaveTextContent('160.00')
      expect(document.body).not.toHaveTextContent(/paper/i)
      expect(screen.queryByRole('button', { name: /paper trade/i })).not.toBeInTheDocument()
      fireEvent.click(screen.getByRole('tab', { name: 'MCX GOLD' }))
      expect(screen.getByTestId('bullion-GOLD')).toBeInTheDocument()
      expect(screen.queryByRole('group', { name: 'Paper trade' })).not.toBeInTheDocument()
    } finally {
      location.hash = ''
    }
  })

  it('does re-render it for a new candle, which the chart shows', () => {
    render(<App app={APP} />)
    const before = chartRenders()
    const candle = makeCandle({ t: 60_000, h: 2, c: 2 })
    act(() => {
      useNseStore.getState().applyCandle('NIFTY', 'spot', candle)
    })
    expect(chartRenders()).toBe(before + 1)
  })

  it('does not re-render an NSE tab for a metal’s candle, which it does not show', () => {
    render(<App app={APP} />)
    const before = chartRenders()
    const candle = makeCandle({ t: 60_000, h: 2, c: 2 })
    act(() => {
      useBullionStore.getState().applyBullionCandle('GOLD', candle, makeOverlay({ t: 60_000 }))
    })
    expect(chartRenders()).toBe(before)
  })

  it('still shows the tick: the tiles read it themselves', () => {
    render(<App app={APP} />)
    act(() => {
      useNseStore.getState().applyTick(tick(5))
    })
    expect(screen.getByTestId('panel-tiles')).toHaveTextContent('25,005.00')
  })

  it('minimised headlines wait in the right-hand strip and count on the Dashboard tab', () => {
    localStorage.clear()
    render(<App app={APP} />)
    expect(screen.queryByRole('button', { name: 'Headlines' })).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Minimise headlines' }))
    const strip = screen.getByRole('navigation', { name: 'Minimised panels' })
    expect(within(strip).getByRole('button', { name: 'Show headlines' })).toBeInTheDocument()
    expect(screen.getByTestId('hidden-panels')).toHaveAttribute(
      'title',
      '1 panel minimised: Headlines',
    )
    fireEvent.click(within(strip).getByRole('button', { name: 'Show headlines' }))
    expect(screen.queryByRole('navigation', { name: 'Minimised panels' })).toBeNull()
    expect(screen.queryByTestId('hidden-panels')).toBeNull()
  })

  it('shows the open tab’s tickers in the top bar, which read their own prices', () => {
    act(() => {
      load({
        bullion: {
          metals: [
            makeMetal({ metal: 'SILVER', ltp: 170_000, day_high: 171_000, day_low: 168_000 }),
          ],
          ratio: null,
        },
        quotes: [],
      })
    })
    render(<App app={APP} />)
    const before = chartRenders()
    act(() => {
      useNseStore.getState().applyTick(tick(5))
    })
    expect(chartRenders()).toBe(before) // the tickers re-render, not the page
    const tickers = screen.getByRole('group', { name: 'Tickers' })
    expect(within(tickers).getByTestId('ticker-NIFTY')).toHaveTextContent('25,005')
    expect(within(tickers).getByTestId('ticker-NIFTY FUT')).toHaveTextContent('25,055')

    fireEvent.click(screen.getByRole('tab', { name: 'MCX SILVER' }))
    const metal = screen.getByRole('group', { name: 'Tickers' })
    expect(within(metal).getByTestId('ticker-SILVER')).toHaveTextContent('1,70,000')
    expect(within(metal).queryByTestId('ticker-NIFTY')).not.toBeInTheDocument()
  })

  it('shows the rates strip, which reads its prices itself', () => {
    render(<App app={APP} />)
    const before = chartRenders()
    act(() => {
      useNseStore.getState().applyTick(tick(5))
      useMarketStore.getState().applyQuotes([
        {
          name: 'SENSEX',
          ltp: 80_911.05,
          prev_close: 80_605.95,
          change: 305.1,
          change_pct: 0.38,
          updated_ts: 5,
          day_high: null,
          day_low: null,
          ago_5m: null,
        },
      ])
    })
    expect(chartRenders()).toBe(before)
    expect(screen.getByTestId('rate-NIFTY')).toHaveTextContent('25,005.00')
    expect(screen.getByTestId('rate-SENSEX')).toHaveTextContent('80,911.05+0.38%')
  })

  it('groups the tabs by exchange; MCX GOLD shows its metal', () => {
    const gold = makeMetal()
    act(() => {
      load({
        bullion: { metals: [gold], ratio: null },
      })
    })
    render(<App app={APP} />)
    expect(screen.getByRole('tablist', { name: 'Market' })).toHaveTextContent('NSE ▾NIFTYMCX ▾GOLD')
    expect(screen.queryByRole('tab', { name: 'NSE BULLION' })).not.toBeInTheDocument()

    fireEvent.click(screen.getByRole('tab', { name: 'MCX GOLD' }))
    expect(screen.getByTestId('bullion-GOLD')).toBeInTheDocument()
    expect(screen.getByTestId('price-chart')).toBeInTheDocument()
    expect(screen.queryByRole('group', { name: 'Metal' })).not.toBeInTheDocument() // no switch
  })

  it('offers the session bands on an MCX chart only, and remembers the choice', () => {
    localStorage.removeItem('tradedisha.chartSessions')
    const gold = makeMetal()
    act(() => {
      load({
        bullion: { metals: [gold], ratio: null },
      })
    })
    const { unmount } = render(<App app={APP} />)
    expect(screen.queryByRole('checkbox', { name: 'Sessions' })).not.toBeInTheDocument()

    fireEvent.click(screen.getByRole('tab', { name: 'MCX GOLD' }))
    const box = screen.getByRole('checkbox', { name: 'Sessions' })
    expect(box).toBeChecked() // on by default
    fireEvent.click(box)
    expect(localStorage.getItem('tradedisha.chartSessions')).toBe('false')
    unmount()

    render(<App app={APP} />)
    expect(screen.getByRole('checkbox', { name: 'Sessions' })).not.toBeChecked()
    localStorage.removeItem('tradedisha.chartSessions')
  })

  it('offers the bias bar on every chart, on by default and remembered', () => {
    localStorage.removeItem('tradedisha.chartBias')
    act(() => {
      load({
        bullion: { metals: [makeMetal()], ratio: null },
      })
    })
    const { unmount } = render(<App app={APP} />)
    const box = screen.getByRole('checkbox', { name: 'Bias' })
    expect(box).toBeChecked()
    expect(screen.getByTestId('price-chart')).toHaveAttribute('data-bias-bar', 'true')
    fireEvent.click(box)
    expect(screen.getByTestId('price-chart')).toHaveAttribute('data-bias-bar', 'false')
    expect(localStorage.getItem('tradedisha.chartBias')).toBe('false')
    unmount()

    render(<App app={APP} />)
    fireEvent.click(screen.getByRole('tab', { name: 'MCX GOLD' }))
    expect(screen.getByRole('checkbox', { name: 'Bias' })).not.toBeChecked() // one choice
    expect(screen.getByTestId('price-chart')).toHaveAttribute('data-bias-bar', 'false')
    localStorage.removeItem('tradedisha.chartBias')
  })

  it('marks gold and silver live, stopped or shut, on the strip and the top bar', () => {
    const at = (status: 'live' | 'closed') => {
      load({
        health: { ...makeHealth(), bullion: mcxStatus(status) } as HealthResponse,
        bullion: {
          metals: [
            makeMetal({ metal: 'GOLD', updated_ts: Date.now() }),
            makeMetal({ metal: 'SILVER', updated_ts: Date.now() - 60_000 }),
          ],
          ratio: null,
        },
      })
    }
    const dot = (id: string) => within(screen.getByTestId(id)).getByRole('img')
    act(() => {
      at('live')
    })
    render(<App app={APP} />)
    expect(dot('rate-GOLD')).toHaveAccessibleName('live')
    expect(dot('rate-SILVER')).toHaveAccessibleName('not updating')
    fireEvent.click(screen.getByRole('tab', { name: 'MCX SILVER' }))
    expect(dot('ticker-SILVER')).toHaveAccessibleName('not updating')
    act(() => {
      at('closed')
    })
    expect(dot('rate-GOLD')).toHaveAccessibleName('closed')
    expect(dot('ticker-SILVER')).toHaveAccessibleName('closed')
  })

  it('switches an MCX chart to cTrader’s spot price, for every metal tab', () => {
    localStorage.removeItem('tradedisha.chartSource')
    const metals = ['GOLD', 'GOLDM'].map((m) => makeMetal({ metal: m }))
    const quote = (ltp: number | null) => ({
      name: 'XAUUSD',
      ltp,
      prev_close: 2_590,
      change: null,
      change_pct: null,
      updated_ts: 1,
      day_high: null,
      day_low: null,
      ago_5m: null,
    })
    act(() => {
      load({
        bullion: { metals, ratio: null },
        quotes: [],
      })
      // loaded already, so the spot chart draws without a fetch
      useMarketStore.getState().loadChart({
        name: 'XAUUSD',
        interval: '1m',
        candles: [],
        overlays: [],
        vol_candles: [],
      })
    })
    const { unmount } = render(<App app={APP} />)
    expect(screen.queryByRole('combobox', { name: 'Chart source' })).not.toBeInTheDocument()

    fireEvent.click(screen.getByRole('tab', { name: 'MCX GOLDM' }))
    const source = screen.getByRole('combobox', { name: 'Chart source' })
    expect(screen.getByRole('option', { name: 'Spot XAUUSD · cTrader' })).toBeDisabled()
    act(() => {
      useMarketStore.getState().applyQuotes([quote(2_600)])
    })
    expect(screen.getByRole('option', { name: 'Spot XAUUSD · cTrader' })).toBeEnabled()
    fireEvent.change(source, { target: { value: 'spot' } })
    expect(source).toHaveValue('spot')
    expect(localStorage.getItem('tradedisha.chartSource')).toBe('"spot"')
    expect(screen.queryByTestId('interval-chart-loading')).not.toBeInTheDocument()

    const before = chartRenders()
    act(() => {
      useMarketStore.getState().applyQuotes([quote(2_601)]) // a new price: the page stays
    })
    expect(chartRenders()).toBe(before)
    unmount()

    render(<App app={APP} />)
    fireEvent.click(screen.getByRole('tab', { name: 'MCX GOLD' }))
    expect(screen.getByRole('combobox', { name: 'Chart source' })).toHaveValue('spot')
    act(() => {
      useMarketStore.getState().applyQuotes([]) // no spot price: the MCX chart
    })
    expect(screen.getByRole('combobox', { name: 'Chart source' })).toHaveValue('mcx')
    localStorage.removeItem('tradedisha.chartSource')
  })

  it('hides the NSE tabs from their label, moves to MCX, and remembers it', () => {
    localStorage.removeItem('tradedisha.hiddenExchanges')
    const gold = makeMetal()
    act(() => {
      load({
        bullion: { metals: [gold], ratio: null },
      })
    })
    const { unmount } = render(<App app={APP} />)
    fireEvent.click(screen.getByRole('button', { name: 'Hide the NSE tabs' }))
    expect(screen.queryByRole('tab', { name: 'NSE NIFTY' })).not.toBeInTheDocument()
    expect(useMarketStore.getState().selectedIndex).toBe('GOLD')
    expect(screen.queryByTestId('rate-NIFTY')).not.toBeInTheDocument() // the strip as well
    expect(screen.getByTestId('rate-GOLD')).toBeInTheDocument()
    expect(JSON.parse(localStorage.getItem('tradedisha.hiddenExchanges') ?? '[]')).toEqual(['NSE'])
    unmount()

    render(<App app={APP} />)
    expect(screen.queryByRole('tab', { name: 'NSE NIFTY' })).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Show the NSE tabs (1)' }))
    expect(screen.getByRole('tab', { name: 'NSE NIFTY' })).toBeInTheDocument()
    expect(screen.getByTestId('rate-NIFTY')).toBeInTheDocument()
    localStorage.removeItem('tradedisha.hiddenExchanges')
  })

  it('hides the shares with the NSE tabs, and moves off them to MCX', () => {
    localStorage.removeItem('tradedisha.hiddenExchanges')
    load({ shares: makeShares(), bullion: { metals: [makeMetal()], ratio: null } })
    render(<App app={APP} />)
    fireEvent.click(screen.getByRole('tab', { name: 'NSE Equity' }))
    fireEvent.click(screen.getByRole('button', { name: 'Hide the NSE tabs' }))
    expect(screen.queryByRole('tab', { name: 'NSE Equity' })).not.toBeInTheDocument()
    expect(useMarketStore.getState().selectedIndex).toBe('GOLD')
    fireEvent.click(screen.getByRole('button', { name: 'Show the NSE tabs (2)' }))
    expect(screen.getByRole('tab', { name: 'NSE Equity' })).toBeInTheDocument()
    localStorage.removeItem('tradedisha.hiddenExchanges')
  })

  it('switches the chart interval, remembers it, and a closed bar redraws only the chart', () => {
    const bar = { t: 10_000, o: 1, h: 2, l: 1, c: 2, v: 0, synthetic: false, bv: null, sv: null }
    act(() => {
      useMarketStore.getState().loadChart({
        name: 'NIFTY',
        interval: '10s',
        candles: [],
        overlays: [],
        vol_candles: [],
      })
    })
    render(<App app={APP} />)
    expect(screen.getByRole('radio', { name: '1m' })).toHaveAttribute('aria-checked', 'true')
    fireEvent.click(screen.getByRole('radio', { name: '10s' }))
    expect(screen.getByRole('radio', { name: '10s' })).toHaveAttribute('aria-checked', 'true')
    expect(localStorage.getItem('tradedisha.chartInterval')).toBe('"10s"')
    expect(screen.getByTestId('price-chart')).toBeInTheDocument()

    const before = chartRenders()
    act(() => {
      useNseStore.getState().applyTick(tick(7))
      useMarketStore.getState().applyChartBar({
        name: 'NIFTY',
        interval: '10s',
        role: 'price',
        candle: bar,
        overlay: null,
      })
    })
    expect(chartRenders()).toBe(before + 1) // the chart, not the page
  })

  it('asks for no chart before the hello names a tab, then for that tab’s', () => {
    localStorage.setItem('tradedisha.chartInterval', '"10s"') // a chart that is fetched
    const asked = stubFetch(NEVER)
    const charts = () => asked.map((a) => a.path).filter((p) => p.startsWith('/api/chart/'))
    act(() => {
      resetStores() // the page before its first hello: no tab, so no focus
    })
    render(<App app={APP} />)
    expect(charts()).toEqual([])
    act(() => {
      load()
    })
    expect(charts()).toEqual(['/api/chart/NIFTY?interval=10s'])
  })

  it('an MCX tab shows its metal’s options in the right column, a mini its metal’s', () => {
    const metal = (name: string) => makeMetal({ metal: name, ltp: 1 })
    act(() => {
      load({
        bullion: { metals: ['GOLD', 'GOLDM', 'SILVER'].map(metal), ratio: null },
        bullion_chains: [makeBullionChain()],
      })
    })
    render(<App app={APP} />)
    fireEvent.click(screen.getByRole('tab', { name: 'MCX GOLDM' }))
    expect(screen.getByTestId('bullion-options')).toHaveTextContent('GOLD options')
    fireEvent.click(screen.getByRole('tab', { name: 'MCX SILVER' }))
    expect(screen.getByText('No option data for SILVER')).toBeInTheDocument()
  })

  it('says on an MCX tab that it is MCX’s prices that are not live, on a trade’s buttons', () => {
    act(() => {
      load({
        health: { ...makeHealth(), bullion: mcxStatus('stale') } as HealthResponse,
        bullion: { metals: [makeMetal()], ratio: null },
        paper_trades: [{ ...trade, index: 'GOLD', direction: 'BUY_FUT', strike: null }],
      })
    })
    render(<App app={APP} />)
    fireEvent.click(screen.getByRole('tab', { name: 'MCX GOLD' }))
    for (const name of ['Levels', 'Close']) {
      expect(screen.getByRole('button', { name })).toHaveAttribute(
        'title',
        'Bullion prices not live: no price to close at',
      )
    }
  })

  it('gives each mini its own MCX tab, with its own card and chart', () => {
    const metal = (name: string) => makeMetal({ metal: name, ltp: 1 })
    act(() => {
      load({
        bullion: {
          metals: ['GOLD', 'GOLDM', 'SILVER', 'SILVERM'].map(metal),
          ratio: null,
        },
      })
    })
    render(<App app={APP} />)
    expect(screen.getByRole('tablist', { name: 'Market' })).toHaveTextContent(
      'NSE ▾NIFTYMCX ▾GOLDGOLDMSILVERSILVERM',
    )
    fireEvent.click(screen.getByRole('tab', { name: 'MCX GOLDM' }))
    expect(useMarketStore.getState().selectedIndex).toBe('GOLDM')
    expect(screen.getByTestId('bullion-GOLDM')).toBeInTheDocument()
    expect(screen.queryByTestId('bullion-GOLD')).not.toBeInTheDocument()
    expect(screen.getByTestId('price-chart')).toBeInTheDocument()
  })

  it('opens a bullion-only app on its first metal, with no NSE tab, rate or chain', () => {
    act(() => {
      resetStores()
      applyHello(
        makeHello({
          health: makeHealth({ modules: ['bullion', 'macro', 'trade'] }),
          bullion: { metals: [makeMetal()], ratio: null },
          quotes: [
            {
              name: 'SENSEX',
              ltp: 80_911.05,
              prev_close: 80_605.95,
              change: 305.1,
              change_pct: 0.38,
              updated_ts: 5,
              day_high: null,
              day_low: null,
              ago_5m: null,
            },
          ],
        }),
        APP.modules,
      )
    })
    render(<App app={APP} />)
    expect(useMarketStore.getState().selectedIndex).toBe('GOLD')
    expect(screen.getByRole('tablist', { name: 'Market' })).toHaveTextContent('MCXGOLD') // one exchange: no hide toggle
    expect(screen.queryByRole('tab', { name: 'NSE NIFTY' })).not.toBeInTheDocument()
    expect(screen.queryByTestId('rate-NIFTY')).not.toBeInTheDocument()
    expect(screen.queryByTestId('rate-SENSEX')).not.toBeInTheDocument()
    expect(screen.getByTestId('rate-GOLD')).toBeInTheDocument()
    expect(screen.getByTestId('bullion-GOLD')).toBeInTheDocument()
    expect(screen.getByText('No option data for GOLD')).toBeInTheDocument() // MCX options, not NIFTY's chain
  })
})
