import type { CandleFrame, ChainFrame, FlowFrame, NseHello, StatsFrame, TickFrame } from './types'
import {
  ChainPanel,
  IndexTilesPanel,
  LiveFlowLine,
  NseChartPanel,
  NseRates,
  NseTickers,
} from './components/NseLive/NseLive'
import { useNseStore } from './store'
import { useMarketStore } from '../../core/state/store'
import { num } from '../../core/lib/frameLog'
import { clientLatency } from '../../core/lib/latency'
import { helloPart, line, on, type FrontendModule } from '../../core/lib/modules'
import { appPill } from '../../core/lib/pill'
import { reader } from '../../core/lib/reader'
import { defaultPaperLots } from './ticket'
import { newestIndexTickTs } from './views'

/**
 * The NSE module (E77.9; the backend's `tradedisha.nse`): the indices' tabs, their prices,
 * chains, candles, order flow and day statistics, and what an index tab shows.
 */
export const NSE: FrontendModule = {
  name: 'nse',
  hello: (payload) => {
    const p = helloPart<NseHello>(payload)
    useNseStore.getState().applyHello(p)
    const candles = p.candles ?? []
    const core = useMarketStore.getState()
    core.applyDay(
      Object.fromEntries(candles.map((c) => [c.index, c.overlays])),
      Object.fromEntries(candles.map((c) => [c.index, c.bias])),
    )
    core.setTabs(
      'nse',
      (p.instruments ?? []).map((i) => i.index),
      false,
    )
  },
  frames: {
    tick: on((f: TickFrame, recvAt) => {
      clientLatency.recordFrame(f.t_out, recvAt)
      useNseStore.getState().applyTick(f.payload)
    }),
    chain: on((f: ChainFrame) => {
      useNseStore.getState().applyChain(f.payload)
    }),
    candle: on((f: CandleFrame) => {
      useNseStore.getState().applyCandle(f.payload.index, f.payload.role, f.payload.candle)
    }),
    flow: on((f: FlowFrame) => {
      useNseStore.getState().applyFlow(f.payload)
    }),
    stats: on((f: StatsFrame) => {
      useNseStore.getState().applyStats(f.payload)
    }),
  },
  lines: {
    tick: line(
      (f: TickFrame) =>
        `${f.payload.index} spot ${num(f.payload.spot_ltp)} · fut ${num(f.payload.fut_ltp)}`,
    ),
    chain: line(
      (f: ChainFrame) =>
        `${f.payload.index} ${String(f.payload.rows.length)} strikes · ATM ${String(f.payload.atm)}`,
    ),
    candle: line(
      (f: CandleFrame) =>
        `${f.payload.index} ${f.payload.role} close ${String(f.payload.candle.c)}`,
    ),
    flow: line((f: FlowFrame) => `${f.payload.index} score ${f.payload.score?.toFixed(2) ?? '—'}`),
    stats: line((f: StatsFrame) => f.payload.index),
  },
  market: {
    exchange: 'NSE',
    // NSE's indices are every name no other market claims, past ones too
    claims: () => false,
    rest: true,
    markets: [],
    tradeGroup: { key: 'overall', label: 'Index options' },
    factorScopes: [{ scope: 'NIFTY', path: ['nse', 'factors'], label: 'NIFTY' }],
    biasBand: ['nse', 'bias'],
    defaultLots: defaultPaperLots,
    live: (health) => health.feed_live,
    notLive: {
      open: 'Feed not live: no price to trade at',
      close: 'Feed not live: no price to close at',
    },
    pill: appPill,
    lastTickTs: reader(useNseStore, (s) => newestIndexTickTs(s.prices)),
    watchUnderlying: (index, name, onPrice) =>
      name === `${index} spot`
        ? useNseStore.subscribe((s) => {
            const p = s.prices[index]
            onPrice(p?.spot_ltp ?? null, p?.spot_ts ?? null)
          })
        : null,
    TilesPanel: IndexTilesPanel,
    ChartPanel: NseChartPanel,
    ChainPanel,
    chainName: 'option chain',
    BiasExtra: LiveFlowLine,
    Tickers: NseTickers,
    RatesPart: NseRates,
  },
}
