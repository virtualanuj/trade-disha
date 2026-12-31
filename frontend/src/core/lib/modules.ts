import { createContext, useContext, useMemo, type ComponentProps, type ComponentType } from 'react'
import type { ReactNode } from 'react'
import { useShallow } from 'zustand/react/shallow'

import type {
  ChartInterval,
  HealthResponse,
  HelloPayload,
  MarketStatus,
  ParamValues,
  SignalBriefOut,
  SignalOut,
  TicketTarget,
  WireFrame,
} from '../api/types'
import type { PanelFrame } from '../components/PanelFrame/PanelFrame'
import type { Banner } from '../components/StatusBanner/banner'
import { useMarketStore } from '../state/store'
import type { Theme } from '../theme/useTheme'
import type { FactorScope } from './factors'
import type { PanelId } from './panels'
import type { Reader } from './reader'

/*
 * The frontend's module seam (spec §10.4). A market module (nse,
 * bullion, macro), a feature module (trade) and a connector (upstox,
 * ctrader, coinbase) each declare
 * what they add to the page; core renders the contributions and imports no module. The
 * app's list is `src/apps/<app>.ts`.
 *
 * A contribution is a component (rendered by core, keyed by the module's name), a pure
 * function, or a `Reader` over the module's own store. Core never calls a module's hook in
 * a loop, so the hooks run in the same order whichever module is in focus.
 */

/** what `App` gives a panel: its minimise control and, in the left column, move buttons */
export type FrameProps = Pick<
  ComponentProps<typeof PanelFrame>,
  'id' | 'minimised' | 'onToggle' | 'move'
>

/** one frame type's handler: the frame as received, and when (wall clock, for latency) */
export type FrameHandler = (frame: WireFrame, recvAt: number) => void

/**
 * A handler for frames of one type, typed as the module declares them:
 * `on((f: TickFrame, recvAt) => …)`. The route gives it only frames of its own type.
 */
export function on(fn: (frame: never, recvAt: number) => void): FrameHandler {
  return fn as FrameHandler
}

/** one line on what a frame of the type carries, for the Live Feeds drawer's Sent to browser tab */
export type FrameLine = (frame: WireFrame) => string

/** a line for frames of one type, typed as the module declares them, as `on` is */
export function line(fn: (frame: never) => string): FrameLine {
  return fn as FrameLine
}

/** the module's part of `hello`, typed as it declares it (`NseHello`, `BullionHello`) */
export function helloPart<T>(p: HelloPayload): Partial<T> {
  return p as unknown as Partial<T>
}

/** the market pill in the top bar: the session of the market in focus */
export interface PillView {
  status: MarketStatus | undefined
  /** before the status: 'MCX ' on an MCX tab; '' for the app's own clock */
  label: string
  /** silence from the market would be a fault (it is open, or ticking) */
  ticksExpected: boolean
}

/** what a focus panel is given */
export interface FocusProps {
  frame: FrameProps
  /** the open tab: the index or metal */
  focus: string
}

/** what the option chain's panel is given: the theme too, for a chart it opens */
export interface ChainPanelProps extends FocusProps {
  theme: Theme
}

/** what the price chart panel is given; the module draws its chart, core the controls */
export interface ChartPanelProps extends FocusProps {
  theme: Theme
  height: number
  interval: ChartInterval
  /** run the bias bar along the top */
  biasBar: boolean
  /** the focus's signals, as arrows */
  markers: SignalBriefOut[]
  /** core's chart controls, for the chart's side column: the interval buttons, then the
   * bias bar switch; the module places its own around them */
  intervals: ReactNode
  biasToggle: ReactNode
}

/** what a module's part of the rates strip is given */
export interface RatesPartProps {
  /** every tab offered: an entry whose tab is not among them is not clickable */
  tabs: readonly string[]
  /** exchanges whose tabs are hidden: their rates leave the strip too */
  hidden: readonly string[]
  onOpen: (tab: string) => void
  /** the market clock, to judge whether a price is live */
  now: number
}

/** A market with tabs on the dashboard: what it shows when one of its tabs is open. */
export interface MarketContribution {
  /** the exchange its tabs are grouped under ('NSE', 'MCX'), with any other market's on it */
  exchange: string
  /** its tabs' names where they are not their ids */
  tabLabels?: Readonly<Record<string, string>>
  /** the left column's panels its tabs have not got (a market without signals); a constant */
  absent?: readonly PanelId[]
  /** whether a tab, signal or trade name is this market's (GOLD is bullion's) */
  claims: (name: string) => boolean
  /** every name no other market claims is this one's: NSE's indices, past ones too */
  rest?: boolean
  /** the Trade page's filters: its markets beyond its tabs (a metal not loaded) */
  markets: readonly string[]
  /** puts one of its own on show (a share, by its symbol) and gives the tab that shows it;
   * null: it has no such thing. Absent: its tabs are all there is to open */
  show?: (name: string) => string | null
  /** its group in the trade summary: 'Index options', 'Bullion'; absent: nothing on it is
   * traded, so the Trade page does not name it */
  tradeGroup?: { key: string; label: string }
  /** its factor switches in Config */
  factorScopes: readonly FactorScope[]
  /** where its `neutral_band` sits: [section, group]; absent: it has no bias */
  biasBand?: readonly [string, string]
  /** the lots Config gives its signals' paper trades, when the signal does not say its own
   * (a bullion signal's `trade` does); absent: it has no such setting */
  defaultLots?: (params: ParamValues | undefined) => number | undefined
  /** its prices are live (ticks arriving in its hours): what trading on its tabs needs */
  live: (health: HealthResponse) => boolean
  /** why a trade cannot be opened, or closed, while its prices are not live */
  notLive: { open: string; close: string }
  pill: (health: HealthResponse | null) => PillView
  /** its tabs' banner, given the server's; absent: the server's */
  banner?: (health: HealthResponse, server: Banner | null) => Banner | null
  /** its newest tick, for the top bar's feed age */
  lastTickTs: Reader<number | null>
  /** a trade chart's underlying `name` for a trade on `index`, if it is this market's own
   * price (NSE's index spot): calls `onPrice` as it moves, until the returned stop is
   * called. Null: not its own (a quote from the rates strip, read by core). */
  watchUnderlying?: (
    index: string,
    name: string,
    onPrice: (ltp: number | null, ts: number | null) => void,
  ) => (() => void) | null
  TilesPanel: ComponentType<FocusProps>
  ChartPanel: ComponentType<ChartPanelProps>
  ChainPanel: ComponentType<ChainPanelProps>
  /** the right column's panel name, for its minimised button: 'option chain' */
  chainName: string
  /** under the evidence: NSE's order-flow line */
  BiasExtra?: ComponentType<{ focus: string }>
  /** the open tab's tickers in the top bar */
  Tickers: ComponentType<{ focus: string }>
  /** its entries on the rates strip */
  RatesPart?: ComponentType<RatesPartProps>
}

/** what a page of its own is given */
export interface PageProps {
  /** the markets to filter by: every tab, and a market's own even before it loads */
  markets: string[]
  /** why nothing on this market (an index or metal) can be closed right now, or null */
  closeBlock: (name: string) => string | null
}

/** A page beside the dashboard, with its button in the top bar. */
export interface PageEntry {
  /** its place in the URL hash: 'trades' → `#trades` */
  id: string
  /** other hashes that open it: its other views (the page reads which with `useHash`) */
  also?: readonly string[]
  label: string
  /** what the browser's tab adds to `label` on one of those hashes: 'bank' → "Bank statement" */
  titles?: Readonly<Record<string, string>>
  Icon: ComponentType
  Page: ComponentType<PageProps>
  /** a count on its button, while another page is open */
  Badge?: ComponentType
  /** a card shown on hovering its button, while another page is open */
  peek?: { label: string; Card: ComponentType }
}

/** what the open trades panel is given */
export interface TradesPanelProps extends FocusProps {
  /** why nothing on the focus can be closed right now (a close needs a live price), or null */
  closeBlock: string | null
}

/** what the always-mounted part is given */
export interface OverlayProps {
  theme: Theme
  focus: string
  /** a trade has just opened on the focus: bring its panel back if minimised */
  onNewTrade: () => void
}

/** what the signal card's lower part is given */
export interface SignalActionsProps {
  /** the focus's active signal; it stays mounted without one, and shows nothing */
  signal: SignalOut | undefined
  /** market time */
  now: number
  /** why no trade can be opened on the focus right now, if none can */
  blocked: string | undefined
}

/** what a ticket for a trade by hand is given, by the market whose price was clicked */
export interface TicketProps {
  target: TicketTarget
  /** the instrument's price now, from the socket; the ticket's own until it has one */
  ltp: number | null
  /** the instrument has left the live feed (a strike gone from the chain's window) */
  ltpGone?: boolean
  onClose: () => void
}

/** what the open share's buttons are given, by the market that shows the share */
export interface ShareActionsProps {
  /** the share open on the tab, by its NSE symbol */
  symbol: string
  /** its price now, from the socket */
  ltp: number | null
  /** in a row of a list: the two buttons and the ticket they open, and no more */
  compact?: boolean
}

/**
 * What the module that keeps the trades adds to the page (spec §10.4): the `trade`
 * module's paper trades and bank. Core and the markets reach it only through `useTrading`,
 * so an app without it is whole: signals, and nothing to trade them with.
 */
export interface TradingContribution {
  /** its pages, in the top bar's order */
  pages: readonly PageEntry[]
  /** the dashboard's open trades panel (`trades` in `lib/panels.ts`) */
  Panel: ComponentType<TradesPanelProps>
  /** mounted on every page: its drawers, and what must outlive a change of page */
  Overlay: ComponentType<OverlayProps>
  /** under the signal: the trades it would add to, and the button that opens one */
  SignalActions: ComponentType<SignalActionsProps>
  /** a trade by hand */
  Ticket: ComponentType<TicketProps>
  /** under the open share: buying and selling it, and what is held of it */
  ShareActions: ComponentType<ShareActionsProps>
}

export interface FrontendModule {
  /** the backend package's name (`health.modules`) */
  name: string
  /** its part of `hello`; it also sets its tabs (`setTabs(name, …, false)`) */
  hello: (p: HelloPayload) => void
  /** its frames, by type */
  frames: Readonly<Record<string, FrameHandler>>
  /** a line per frame type, for the Live Feeds drawer; a type without one is described by keys */
  lines?: Readonly<Record<string, FrameLine>>
  /** a market with tabs; absent for one that only feeds others (macro) */
  market?: MarketContribution
  /** the trades and the bank; absent for every module but `trade` */
  trading?: TradingContribution
  /** its entries in the top bar's menus (spec §10.5) */
  menus?: readonly MenuEntry[]
}

/**
 * One entry of a menu on the top bar, and the drawer it opens (spec §10.5). The modules that
 * name the same `menu` share it, their entries in the app's order of modules.
 */
export interface MenuEntry {
  /** the menu's name on the top bar */
  menu: string
  id: string
  label: string
  Icon: ComponentType
  /** loaded when first opened: a `later` part or a `lazy` one */
  Drawer: ComponentType<{ onClose: () => void }>
  /** the module that must be running for the entry to show; absent: its own is enough */
  needs?: string
}

/** The menus' entries of the modules running, those whose `needs` is not among them left out. */
export function menuEntries(modules: readonly FrontendModule[]): MenuEntry[] {
  const running = new Set(modules.map((m) => m.name))
  return modules
    .flatMap((m) => m.menus ?? [])
    .filter((e) => e.needs === undefined || running.has(e.needs))
}

/** what the socket needs of a module: its part of hello and its frames */
export type FrameModule = Pick<FrontendModule, 'name' | 'hello' | 'frames' | 'lines'>

/** One Admin menu entry and its drawer (Config, Data and Logs are core's). */
export interface ToolEntry {
  id: string
  label: string
  Icon: ComponentType
  Drawer: ComponentType<{ onClose: () => void }>
  /** a chip beside the Admin button that opens the drawer (a lapsed token); null: none */
  chip?: (health: HealthResponse | null) => { text: string; title: string } | null
}

/** A connector's part of the page: its account control and its Admin entries. */
export interface FrontendConnector {
  name: string
  /** the top bar's rightmost control (the login), with its own rule before it */
  Account?: ComponentType<{ health: HealthResponse | null }>
  tools: readonly ToolEntry[]
}

/**
 * One app's page: its markets, then its features, and its connectors, in the
 * backend app's order
 * (`backend/apps/<app>`; `src/apps/<app>.ts`, chosen at build time by `@app/modules`).
 */
export interface AppDefinition {
  name: string
  modules: readonly FrontendModule[]
  connectors: readonly FrontendConnector[]
}

/** The modules the backend runs (`health.modules`); all of them before it says. */
export function loadedModules(
  all: readonly FrontendModule[],
  names: readonly string[] | undefined,
): readonly FrontendModule[] {
  if (!names || names.length === 0) return all
  return all.filter((m) => names.includes(m.name))
}

/**
 * the market a tab, signal or trade name belongs to: the one claiming it, else the rest. No
 * name (the page before its first hello names a tab) is no market's, so none draws for it.
 */
export function moduleFor(
  modules: readonly FrontendModule[],
  name: string,
): FrontendModule | undefined {
  if (name === '') return undefined
  return modules.find((m) => m.market?.claims(name)) ?? modules.find((m) => m.market?.rest === true)
}

/** the modules with markets, and their markets, in the app's order */
export function marketsOf(modules: readonly FrontendModule[]): MarketContribution[] {
  return modules.flatMap((m) => (m.market ? [m.market] : []))
}

/** what the modules' trading module adds to the page; none in an app without trades */
export function tradingOf(modules: readonly FrontendModule[]): TradingContribution | undefined {
  return modules.find((m) => m.trading)?.trading
}

/** The app's modules, for core's components below `App`; set by `App`. */
export const ModulesContext = createContext<readonly FrontendModule[]>([])

/** The app's modules the backend runs, in the app's order. */
export function useModules(): readonly FrontendModule[] {
  const all = useContext(ModulesContext)
  const names = useMarketStore(useShallow((s) => s.health?.modules ?? []))
  return useMemo(() => loadedModules(all, names), [all, names])
}

/** Every loaded market's factor switch scopes, in the app's order (Config's Factors tab). */
export function useFactorScopes(): FactorScope[] {
  const modules = useModules()
  return useMemo(() => marketsOf(modules).flatMap((m) => m.factorScopes), [modules])
}

/** The app's trading module, if it has one and the backend runs it: without it there are no
 * trade buttons, no ticket, and no Trade page. */
export function useTrading(): TradingContribution | undefined {
  return tradingOf(useModules())
}
