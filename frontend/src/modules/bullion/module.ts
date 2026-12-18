import type { BullionCandleFrame, BullionChainFrame, BullionFrame, BullionHello } from './types'
import {
  BullionChartPanel,
  BullionOptionsPanel,
  BullionRates,
  BullionTickers,
  BullionTilesPanel,
} from './components/BullionLive/BullionLive'
import { METAL_TABS, useBullionStore } from './store'
import { useMarketStore } from '../../core/state/store'
import { clientLatency } from '../../core/lib/latency'
import { helloPart, on, type FrontendModule } from '../../core/lib/modules'
import { reader } from '../../core/lib/reader'
import { bullionBanner, bullionStatus } from './banner'
import { newestBullionTs } from './views'

/** the contracts with data: each one's MCX tab (E32, E29) */
function setMetalTabs(metals: { metal: string }[], settle: boolean) {
  useMarketStore.getState().setTabs(
    'bullion',
    metals.map((m) => m.metal),
    settle,
  )
}

/** a contract's factor switches, under its own key in bullion's `factors` */
const scope = (contract: string) => ({
  scope: contract,
  path: ['bullion', 'factors', contract.toLowerCase()],
  label: contract,
})

/**
 * The bullion module (E77.9; the backend's `tradedisha.bullion`): one MCX tab per contract
 * with data, its future's book and candles, the metals' MCX options, and what an MCX tab
 * shows, on MCX's hours.
 */
export const BULLION: FrontendModule = {
  name: 'bullion',
  hello: (payload) => {
    const p = helloPart<BullionHello>(payload)
    useBullionStore.getState().applyHello(p)
    useMarketStore
      .getState()
      .applyDay({}, Object.fromEntries((p.bullion_candles ?? []).map((c) => [c.metal, c.bias])))
    setMetalTabs(p.bullion?.metals ?? [], false)
  },
  frames: {
    bullion: on((f: BullionFrame, recvAt) => {
      if (f.lat) clientLatency.recordFrame(f.t_out, recvAt, f.lat) // MCX (enh. 43)
      useBullionStore.getState().applyBullion(f.payload)
      // no data for a tab any more (the file failed): it goes, and the open tab with it
      setMetalTabs(f.payload.metals, true)
    }),
    bullion_candle: on((f: BullionCandleFrame) => {
      const { metal, candle, overlay } = f.payload
      useBullionStore.getState().applyBullionCandle(metal, candle, overlay)
    }),
    bullion_chain: on((f: BullionChainFrame) => {
      useBullionStore.getState().applyBullionChains(f.payload)
    }),
  },
  market: {
    exchange: 'MCX',
    claims: (name) => METAL_TABS.includes(name),
    markets: METAL_TABS,
    tradeGroup: { key: 'bullion', label: 'Bullion' },
    factorScopes: METAL_TABS.map(scope),
    biasBand: ['bullion', 'bullion'],
    live: (health) => bullionStatus(health)?.status === 'live',
    notLive: {
      open: 'Bullion prices not live: no price to trade at',
      close: 'Bullion prices not live: no price to close at',
    },
    // MCX's session on its tabs; a stale feed is still an open market
    pill: (health) => {
      const b = bullionStatus(health)?.status
      const status = b === 'stale' ? 'live' : b
      return { status, label: 'MCX ', ticksExpected: status === 'live' }
    },
    banner: bullionBanner,
    lastTickTs: reader(useBullionStore, (s) => newestBullionTs(s.bullion)),
    TilesPanel: BullionTilesPanel,
    ChartPanel: BullionChartPanel,
    ChainPanel: BullionOptionsPanel,
    chainName: 'MCX options',
    Tickers: BullionTickers,
    RatesPart: BullionRates,
  },
}
