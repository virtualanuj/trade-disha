import { create } from 'zustand'

import type {
  BiasOut,
  BiasPoint,
  CandleOut,
  ChartBarFrame,
  FormingBarOut,
  ChartInterval,
  ChartOut,
  GateOut,
  HealthResponse,
  HelloPayload,
  NewsOut,
  BankOut,
  OverlayOut,
  PaperTradeOut,
  ParametersOut,
  QuoteOut,
  SignalBriefOut,
  SignalOut,
} from '../api/types'

/** an index's minutes kept (NSE trades 09:15 to 15:30) */
export const MAX_CANDLES = 400
/** a day's minutes kept, for the longest market (MCX trades 09:00 to 23:30) */
export const MAX_DAY_MINUTES = 900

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
export function pushCapped<T extends { t: number }>(list: T[], item: T, max = MAX_CANDLES): T[] {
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
  /** open trades plus today's, newest first */
  trades: PaperTradeOut[]
  /** the market-wide quotes: SENSEX for the rates strip, cTrader's spot prices (E65) */
  quotes: QuoteOut[]
  /** headlines (spec §6.7); null until the first hello */
  news: NewsOut | null
  /** the paper bank (spec §10.5); null until the first hello */
  bank: BankOut | null
  /** each loaded module's tabs (E77.9), in the order the modules first set them */
  tabs: Record<string, string[]>
  /** the open tab: an index (NSE) or a metal (MCX); '' until a module has tabs */
  selectedIndex: string
  /** the trade whose chart drawer is open (E74); null: none */
  chartTradeId: string | null

  setWs: (s: WsState) => void
  /** core's part of a hello; each module applies its own (`lib/modules.ts`) */
  applyHello: (p: HelloPayload) => void
  /** a market's day so far from its hello: the lines at each minute, and the bias at each
   * close (E63), by index or metal; the names not given keep theirs */
  applyDay: (
    overlays: Record<string, OverlayOut[]>,
    biasPoints: Record<string, BiasPoint[]>,
  ) => void
  applyQuotes: (quotes: QuoteOut[]) => void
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
  applyHealth: (h: HealthResponse) => void
  applyBias: (b: BiasOut, o: OverlayOut, gates?: GateOut[]) => void
  applySignal: (s: SignalOut, gates: GateOut[]) => void
  /** the per-second live levels of waiting signals; never revives one that has ended */
  applySignalLive: (signals: SignalOut[]) => void
  applyParameters: (p: ParametersOut, effectiveFrom: number | null) => void
  /** a module's tabs; unless `settle` is false, a tab no longer offered gives way (`settleTab`) */
  setTabs: (module: string, tabs: string[], settle?: boolean) => void
  /** the open tab, when no module offers it any more: the first tab offered (none: kept) */
  settleTab: () => void
  selectIndex: (index: string) => void
  showTradeChart: (tradeId: string | null) => void
}

export const useMarketStore = create<MarketStore>((set, get) => ({
  ws: 'connecting',
  health: null,
  overlays: {},
  bias: {},
  biasPoints: {},
  parameters: null,
  parametersEffectiveFrom: null,
  signals: {},
  signalHistory: [],
  gates: {},
  trades: [],
  quotes: [],
  chartBars: {},
  chartLoading: {},
  forming: {},
  helloSeq: 0,
  news: null,
  bank: null,
  tabs: {},
  selectedIndex: '',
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
  applyHello: (p) => {
    set((s) => ({
      health: p.health,
      // a reconnect may have missed bars: the charts at other intervals load afresh
      chartBars: {},
      chartLoading: {},
      forming: {},
      helloSeq: s.helloSeq + 1,
      bias: Object.fromEntries(p.bias.map((b) => [b.index, b])),
      parameters: p.parameters,
      signals: Object.fromEntries(p.signals_active.map((x) => [x.index, x])),
      signalHistory: p.signals_today,
      gates: gatesByIndex(p.gates),
      trades: p.paper_trades,
      bank: p.bank,
      news: p.news,
      quotes: p.quotes,
    }))
  },
  applyDay: (overlays, biasPoints) => {
    set((s) => ({
      overlays: { ...s.overlays, ...overlays },
      biasPoints: { ...s.biasPoints, ...biasPoints },
    }))
  },
  applyQuotes: (quotes) => {
    set({ quotes })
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
  applyTrades: (incoming) => {
    set((s) => {
      const byId = new Map(s.trades.map((t) => [t.id, t]))
      for (const t of incoming) byId.set(t.id, t)
      return { trades: [...byId.values()].sort((a, b) => b.entry_ts - a.entry_ts) }
    })
  },
  applyHealth: (health) => {
    set({ health })
  },
  applyBias: (b, o, gates) => {
    set((s) => ({
      bias: { ...s.bias, [b.index]: b },
      biasPoints: {
        ...s.biasPoints,
        [b.index]: pushCapped(
          s.biasPoints[b.index] ?? [],
          { t: b.minute_ts, bias: b.bias, label: b.label, strength: b.strength },
          MAX_DAY_MINUTES,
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
  applyParameters: (parameters, parametersEffectiveFrom) => {
    set({ parameters, parametersEffectiveFrom })
  },
  setTabs: (module, tabs, settle = true) => {
    set((s) => {
      const held = s.tabs[module]
      const same = held?.length === tabs.length && held.every((t, i) => t === tabs[i])
      return same ? {} : { tabs: { ...s.tabs, [module]: tabs } }
    })
    if (settle) get().settleTab()
  },
  settleTab: () => {
    set((s) => {
      const offered = Object.values(s.tabs).flat()
      const first = offered[0]
      if (first === undefined || offered.includes(s.selectedIndex)) return {}
      return { selectedIndex: first }
    })
  },
  selectIndex: (selectedIndex) => {
    set({ selectedIndex })
  },
  showTradeChart: (chartTradeId) => {
    set({ chartTradeId })
  },
}))
