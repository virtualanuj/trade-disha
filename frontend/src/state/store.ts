import { create } from 'zustand'

import type {
  BullionCandlesOut,
  BullionChainOut,
  BullionOut,
  FlowOut,
  BiasOut,
  BiasPoint,
  CandleOut,
  ChartBarFrame,
  FormingBarOut,
  ChartInterval,
  ChartOut,
  CandlesResponse,
  ChainOut,
  GateOut,
  HealthResponse,
  IndexPrices,
  IndexStatsOut,
  NewsOut,
  BankOut,
  OverlayOut,
  PaperTradeOut,
  ParametersOut,
  QuoteOut,
  ResolvedIndexOut,
  SignalBriefOut,
  SignalOut,
} from '../api/types'

const MAX_CANDLES = 400
/** MCX trades 09:00 to 23:30 */
const MAX_BULLION_CANDLES = 900
/** MCX's tabs, one per contract: each metal and its mini (E32, E29); the bullion markets of
 * `engine/paper.py` */
export const METAL_TABS: readonly string[] = ['GOLD', 'GOLDM', 'SILVER', 'SILVERM']

/** An MCX tab whose data the snapshot does not have: a metal not loaded. */
function bullionTabGone(selected: string, bullion: BullionOut): boolean {
  return METAL_TABS.includes(selected) && !bullion.metals.some((m) => m.metal === selected)
}

/** gates keyed by index, to merge over the ones held; a later entry for an index wins */
function gatesByIndex(gates: GateOut[]): Record<string, GateOut> {
  const out: Record<string, GateOut> = {}
  for (const g of gates) out[g.index] = g
  return out
}

/** a signal without its evidence, for the history (enhancement 46) */
function brief(sig: SignalOut): SignalBriefOut {
  const out: Partial<SignalOut> = { ...sig }
  delete out.breakdown
  return out as SignalBriefOut
}

/** `record` less one key */
function without<T>(record: Record<string, T>, key: string): Record<string, T> {
  return Object.fromEntries(Object.entries(record).filter(([k]) => k !== key))
}

/** a bar onto a series: one with the last bar's `t` replaces it; only the newest `max` are kept */
function pushCapped<T extends { t: number }>(list: T[], item: T, max = MAX_CANDLES): T[] {
  const last = list[list.length - 1]
  const next = last && last.t === item.t ? [...list.slice(0, -1), item] : [...list, item]
  return next.length > max ? next.slice(next.length - max) : next
}

/** 10 s bars over a full MCX day (09:00 to 23:30) */
const MAX_CHART_BARS = 5_400

/** a chart at one interval other than 1 m (E27): loaded on demand, then kept by frames */
export interface ChartSeries {
  candles: CandleOut[]
  overlays: OverlayOut[]
  vol: CandleOut[]
}

/** one chart at one interval: the key of `chartBars`, `chartLoading` and `forming` */
export const chartKey = (name: string, interval: ChartInterval): string => `${name}|${interval}`

/** a closed bar onto its series: a repeat of the last replaces it, an older one is dropped */
function appendBar<T extends { t: number }>(list: T[], item: T): T[] {
  const last = list[list.length - 1]
  if (last && item.t < last.t) return list
  return pushCapped(list, item, MAX_CHART_BARS)
}

type ChartBar = ChartBarFrame['payload']

/** a `chart_bar` frame onto its series */
function withBar(cur: ChartSeries, b: ChartBar): ChartSeries {
  return b.role === 'vol'
    ? { ...cur, vol: appendBar(cur.vol, b.candle) }
    : {
        ...cur,
        candles: appendBar(cur.candles, b.candle),
        overlays: b.overlay ? appendBar(cur.overlays, b.overlay) : cur.overlays,
      }
}

/** a chart's bars still open (E59): its own, and the volume bar under it */
export interface FormingBars {
  price?: CandleOut
  vol?: CandleOut
}

/** a chart being fetched: which fetch, and the frames that came meanwhile */
interface ChartLoad {
  token: number
  bars: ChartBar[]
}
/** more than a fetch ever waits for; only a safety cap */
const MAX_HELD_BARS = 100
let chartTokens = 0

export type WsState = 'connecting' | 'open' | 'closed'

interface MarketStore {
  ws: WsState
  health: HealthResponse | null
  instruments: ResolvedIndexOut[]
  prices: Record<string, IndexPrices>
  chains: Record<string, ChainOut>
  candles: Record<string, CandleOut[]>
  /** the near-month future's candles per index: their buy/sell split is the net volume */
  futCandles: Record<string, CandleOut[]>
  overlays: Record<string, OverlayOut[]>
  bias: Record<string, BiasOut>
  /** today's bias at each minute close, per index or metal: the 1-minute chart's hover (E63) */
  biasPoints: Record<string, BiasPoint[]>
  parameters: ParametersOut | null
  parametersEffectiveFrom: number | null
  /** active signal per index */
  signals: Record<string, SignalOut>
  /**
   * today's signals, newest first; the evidence is not kept here (enhancement 46): only the
   * signal card reads it, from `signals`
   */
  signalHistory: SignalBriefOut[]
  gates: Record<string, GateOut>
  /** latest order-flow reading per index */
  flow: Record<string, FlowOut>
  /** open trades plus today's, newest first */
  trades: PaperTradeOut[]
  /** day statistics per index, for the details view */
  stats: Record<string, IndexStatsOut>
  /** gold and silver for the BULLION tab; null until the first hello */
  bullion: BullionOut | null
  /** the rates strip's market-wide quotes (SENSEX) */
  quotes: QuoteOut[]
  bullionCandles: Record<string, CandleOut[]>
  bullionOverlays: Record<string, OverlayOut[]>
  /** each metal's MCX options (E53), GOLD and SILVER; a mini's tab reads its metal's */
  bullionChains: Record<string, BullionChainOut>
  /** headlines (spec §6.7); null until the first hello */
  news: NewsOut | null
  /** the paper bank (spec §10.5); null until the first hello */
  bank: BankOut | null
  /** an index (NSE) or a metal (MCX) */
  selectedIndex: string
  /** the trade whose chart drawer is open (E74); null: none */
  chartTradeId: string | null

  setWs: (s: WsState) => void
  applyHello: (
    h: HealthResponse,
    i: ResolvedIndexOut[],
    p: IndexPrices[],
    c: ChainOut[],
    candles: CandlesResponse[],
    bias: BiasOut[],
    parameters: ParametersOut,
    signalsActive: SignalOut[],
    signalsToday: SignalBriefOut[],
    gates: GateOut[],
    trades: PaperTradeOut[],
    stats: IndexStatsOut[],
    flow: FlowOut[],
  ) => void
  applyFlow: (f: FlowOut) => void
  applyStats: (s: IndexStatsOut) => void
  /** the snapshot; with candles (from hello) the chart series are replaced too */
  applyBullion: (b: BullionOut, candles?: BullionCandlesOut[]) => void
  applyQuotes: (quotes: QuoteOut[]) => void
  applyBullionChains: (chains: BullionChainOut[]) => void
  applyBullionCandle: (metal: string, c: CandleOut, o: OverlayOut) => void
  /** the chart at other intervals, by `chartKey`; only loaded series take frames */
  chartBars: Record<string, ChartSeries>
  /**
   * charts being fetched, by `chartKey`: a bar that closes meanwhile waits here, so one
   * the response was built before is not lost (it is merged in by `loadChart`)
   */
  chartLoading: Record<string, ChartLoad>
  /** counts the hellos: a chart fetched before one may be older, so it is fetched again */
  helloSeq: number
  /** a fetch starts: returns its token, for `loadChart` and `endChart` */
  beginChart: (key: string) => number
  /** a fetch given up (aborted, failed): its held bars go */
  endChart: (key: string, token: number) => void
  /** a fetched chart; with a token, only while that fetch is the chart's current one */
  loadChart: (c: ChartOut, token?: number) => void
  applyChartBar: (b: ChartBar) => void
  /** every chart's open bars, by `chartKey` (E59); each frame replaces the last */
  forming: Record<string, FormingBars>
  applyForming: (bars: FormingBarOut[]) => void
  applyNews: (news: NewsOut) => void
  applyBank: (bank: BankOut) => void
  applyTrades: (t: PaperTradeOut[]) => void
  applyTick: (p: IndexPrices) => void
  applyHealth: (h: HealthResponse) => void
  applyChain: (c: ChainOut) => void
  applyCandle: (index: string, role: 'spot' | 'fut', c: CandleOut) => void
  applyBias: (b: BiasOut, o: OverlayOut, gates?: GateOut[]) => void
  applySignal: (s: SignalOut, gates: GateOut[]) => void
  /** the per-second live levels of waiting signals; never revives one that has ended */
  applySignalLive: (signals: SignalOut[]) => void
  applyParameters: (p: ParametersOut, effectiveFrom: number | null) => void
  selectIndex: (index: string) => void
  showTradeChart: (tradeId: string | null) => void
}

export const useMarketStore = create<MarketStore>((set) => ({
  ws: 'connecting',
  health: null,
  instruments: [],
  prices: {},
  chains: {},
  candles: {},
  futCandles: {},
  overlays: {},
  bias: {},
  biasPoints: {},
  parameters: null,
  parametersEffectiveFrom: null,
  signals: {},
  signalHistory: [],
  gates: {},
  flow: {},
  trades: [],
  stats: {},
  bullion: null,
  quotes: [],
  bullionCandles: {},
  bullionOverlays: {},
  bullionChains: {},
  chartBars: {},
  chartLoading: {},
  forming: {},
  helloSeq: 0,
  news: null,
  bank: null,
  selectedIndex: 'NIFTY',
  chartTradeId: null,

  setWs: (ws) => {
    set({ ws })
  },
  applyNews: (news) => {
    set({ news })
  },
  applyBank: (bank) => {
    set({ bank })
  },
  applyHello: (
    health,
    instruments,
    prices,
    chains,
    candles,
    bias,
    parameters,
    signalsActive,
    signalsToday,
    gates,
    trades,
    stats,
    flow,
  ) => {
    const byIndex: Record<string, IndexPrices> = {}
    for (const p of prices) {
      byIndex[p.index] = p
    }
    const chainsByIndex: Record<string, ChainOut> = {}
    for (const c of chains) {
      chainsByIndex[c.index] = c
    }
    const candlesByIndex: Record<string, CandleOut[]> = {}
    const futCandlesByIndex: Record<string, CandleOut[]> = {}
    const overlaysByIndex: Record<string, OverlayOut[]> = {}
    const biasPointsByIndex: Record<string, BiasPoint[]> = {}
    for (const c of candles) {
      candlesByIndex[c.index] = c.candles
      futCandlesByIndex[c.index] = c.fut_candles
      overlaysByIndex[c.index] = c.overlays
      biasPointsByIndex[c.index] = c.bias
    }
    const biasByIndex: Record<string, BiasOut> = {}
    for (const b of bias) {
      biasByIndex[b.index] = b
    }
    const signalsByIndex: Record<string, SignalOut> = {}
    for (const s of signalsActive) {
      signalsByIndex[s.index] = s
    }
    set((s) => ({
      health,
      instruments,
      prices: byIndex,
      chains: chainsByIndex,
      candles: candlesByIndex,
      futCandles: futCandlesByIndex,
      overlays: overlaysByIndex,
      // a reconnect may have missed bars: the charts at other intervals load afresh
      chartBars: {},
      chartLoading: {},
      forming: {},
      helloSeq: s.helloSeq + 1,
      bias: biasByIndex,
      // the metals' points come with the bullion candles, just after
      biasPoints: { ...s.biasPoints, ...biasPointsByIndex },
      parameters,
      signals: signalsByIndex,
      signalHistory: signalsToday,
      gates: gatesByIndex(gates),
      flow: Object.fromEntries(flow.map((x) => [x.index, x])),
      trades,
      stats: Object.fromEntries(stats.map((x) => [x.index, x])),
      // the bullion tabs are judged when bullion arrives, just after
      selectedIndex:
        METAL_TABS.includes(s.selectedIndex) || instruments.some((i) => i.index === s.selectedIndex)
          ? s.selectedIndex
          : (instruments[0]?.index ?? s.selectedIndex),
    }))
  },
  applyBullion: (bullion, candles) => {
    set((s) => ({
      bullion,
      ...(candles
        ? {
            bullionCandles: Object.fromEntries(candles.map((c) => [c.metal, c.candles])),
            bullionOverlays: Object.fromEntries(candles.map((c) => [c.metal, c.overlays])),
            biasPoints: {
              ...s.biasPoints,
              ...Object.fromEntries(candles.map((c) => [c.metal, c.bias])),
            },
          }
        : {}),
      // no data for the tab (synthetic, replay, or the file failed): back to the first index
      selectedIndex: bullionTabGone(s.selectedIndex, bullion)
        ? (s.instruments[0]?.index ?? 'NIFTY')
        : s.selectedIndex,
    }))
  },
  applyQuotes: (quotes) => {
    set({ quotes })
  },
  applyBullionChains: (chains) => {
    set({ bullionChains: Object.fromEntries(chains.map((c) => [c.metal, c])) })
  },
  beginChart: (key) => {
    const token = ++chartTokens
    set((s) => ({ chartLoading: { ...s.chartLoading, [key]: { token, bars: [] } } }))
    return token
  },
  endChart: (key, token) => {
    set((s) => {
      if (s.chartLoading[key]?.token !== token) return {}
      return { chartLoading: without(s.chartLoading, key) }
    })
  },
  loadChart: (c, token) => {
    set((s) => {
      const key = chartKey(c.name, c.interval)
      const load = s.chartLoading[key]
      // overtaken: by a newer fetch, or by a hello (its bars may be from before it)
      if (token !== undefined && load?.token !== token) return {}
      let series: ChartSeries = {
        candles: c.candles.slice(-MAX_CHART_BARS),
        overlays: c.overlays.slice(-MAX_CHART_BARS),
        vol: c.vol_candles.slice(-MAX_CHART_BARS),
      }
      for (const b of load?.bars ?? []) series = withBar(series, b)
      return {
        chartBars: { ...s.chartBars, [key]: series },
        chartLoading: without(s.chartLoading, key),
      }
    })
  },
  applyChartBar: (b) => {
    set((s) => {
      const key = chartKey(b.name, b.interval)
      const cur = s.chartBars[key]
      if (cur) return { chartBars: { ...s.chartBars, [key]: withBar(cur, b) } }
      const load = s.chartLoading[key]
      if (!load) return {} // not on screen: fetched when it is
      const bars = [...load.bars, b].slice(-MAX_HELD_BARS)
      return { chartLoading: { ...s.chartLoading, [key]: { ...load, bars } } }
    })
  },
  applyForming: (bars) => {
    // Rebuilt, not merged: a chart missing from the frame has no bar open now (its
    // market shut, or its minute closed with no tick since), so its old one must go.
    const forming: Record<string, FormingBars> = {}
    for (const b of bars) {
      const key = chartKey(b.name, b.interval)
      forming[key] = { ...forming[key], [b.role]: b.candle }
    }
    set({ forming })
  },
  applyBullionCandle: (metal, c, o) => {
    set((s) => ({
      bullionCandles: {
        ...s.bullionCandles,
        [metal]: pushCapped(s.bullionCandles[metal] ?? [], c, MAX_BULLION_CANDLES),
      },
      bullionOverlays: {
        ...s.bullionOverlays,
        [metal]: pushCapped(s.bullionOverlays[metal] ?? [], o, MAX_BULLION_CANDLES),
      },
    }))
  },
  applyStats: (x) => {
    set((s) => ({ stats: { ...s.stats, [x.index]: x } }))
  },
  applyTrades: (incoming) => {
    set((s) => {
      const byId = new Map(s.trades.map((t) => [t.id, t]))
      for (const t of incoming) byId.set(t.id, t)
      return { trades: [...byId.values()].sort((a, b) => b.entry_ts - a.entry_ts) }
    })
  },
  applyTick: (p) => {
    set((s) => ({ prices: { ...s.prices, [p.index]: p } }))
  },
  applyHealth: (health) => {
    set({ health })
  },
  applyChain: (c) => {
    set((s) => ({ chains: { ...s.chains, [c.index]: c } }))
  },
  applyCandle: (index, role, c) => {
    if (role === 'fut') {
      set((s) => ({
        futCandles: { ...s.futCandles, [index]: pushCapped(s.futCandles[index] ?? [], c) },
      }))
      return
    }
    set((s) => ({ candles: { ...s.candles, [index]: pushCapped(s.candles[index] ?? [], c) } }))
  },
  applyBias: (b, o, gates) => {
    set((s) => ({
      bias: { ...s.bias, [b.index]: b },
      biasPoints: {
        ...s.biasPoints,
        [b.index]: pushCapped(
          s.biasPoints[b.index] ?? [],
          { t: b.minute_ts, bias: b.bias, label: b.label, strength: b.strength },
          MAX_BULLION_CANDLES,
        ),
      },
      overlays: { ...s.overlays, [b.index]: pushCapped(s.overlays[b.index] ?? [], o) },
      gates: gates ? { ...s.gates, ...gatesByIndex(gates) } : s.gates,
    }))
  },
  applySignal: (sig, gates) => {
    set((s) => {
      let signals = s.signals
      // a shadow signal is history only: it is never the one on offer
      if (sig.shadow) {
        /* leave the active signal alone */
      } else if (sig.status === 'active') signals = { ...signals, [sig.index]: sig }
      else if (signals[sig.index]?.id === sig.id) {
        signals = Object.fromEntries(Object.entries(signals).filter(([k]) => k !== sig.index))
      }
      const rest = s.signalHistory.filter((x) => x.id !== sig.id)
      return {
        signals,
        signalHistory: [brief(sig), ...rest].sort((a, b) => b.ts_fired - a.ts_fired),
        gates: { ...s.gates, ...gatesByIndex(gates) },
      }
    })
  },
  applySignalLive: (incoming) => {
    set((s) => {
      let signals = s.signals
      for (const sig of incoming) {
        if (signals[sig.index]?.id === sig.id) signals = { ...signals, [sig.index]: sig }
      }
      return signals === s.signals ? {} : { signals }
    })
  },
  applyFlow: (f) => {
    set((s) => ({ flow: { ...s.flow, [f.index]: f } }))
  },
  applyParameters: (parameters, parametersEffectiveFrom) => {
    set({ parameters, parametersEffectiveFrom })
  },
  selectIndex: (selectedIndex) => {
    set({ selectedIndex })
  },
  showTradeChart: (chartTradeId) => {
    set({ chartTradeId })
  },
}))
