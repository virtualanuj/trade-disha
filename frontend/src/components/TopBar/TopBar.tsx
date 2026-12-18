import { Fragment, type ReactNode } from 'react'

import type { HealthResponse } from '../../api/types'
import { fmtDate, fmtIstTime, fmtTickAge, tickAgeColour } from '../../lib/format'
import type { PillView } from '../../lib/modules'
import { appPill } from '../../lib/pill'
import { toolClass } from '../../lib/toolbar'
import { VIEW_LABEL, VIEWS, type View } from '../../lib/view'
import { HoverCard } from '../HoverCard/HoverCard'
import { BankIcon, DashboardIcon, MoonIcon, SunIcon, TradesIcon } from '../Icons/Icons'

const VIEW_ICON: Record<View, () => ReactNode> = {
  dashboard: DashboardIcon,
  bank: BankIcon,
  trades: TradesIcon,
}
import type { WsState } from '../../state/store'
import type { Theme } from '../../theme/useTheme'

interface Props {
  health: HealthResponse | null
  ws: WsState
  now: number
  /** newest tick of the market on screen: the indices, or MCX bullion on its tab */
  lastTickTs: number | null
  /** the session of the market in focus (an MCX tab follows MCX hours); absent: the app's */
  pill?: PillView | undefined
  theme: Theme
  onToggleTheme: () => void
  /** the Tools menu: Config, Data and Latency (E56) */
  toolsMenu?: ReactNode
  /** which page is showing; with `onView`, draws the Dashboard · Bank · Trades buttons */
  view?: View
  onView?: (view: View) => void
  openTradeCount?: number
  /** the Trades tab's hover card (E27); it reads the trades itself, so it is passed in */
  tradesPeek?: ReactNode
  /** the names of the dashboard's panels minimised: a note on its tab (E71) */
  hiddenPanels?: readonly string[]
  /** the rightmost control: the exchange connector's login (`FrontendConnector.Account`) */
  account?: ReactNode
  /** the open tab's tickers (E70), beside the status; they read their own prices */
  tickers?: ReactNode
}

const MARKET_LABEL: Record<HealthResponse['market_status'], string> = {
  pre_open: 'PRE-OPEN',
  live: 'LIVE',
  closed: 'CLOSED',
  holiday: 'HOLIDAY',
}

/** the session of the market in focus, and the IST clock (`now` is market time) */
function MarketPill({ pill, now }: { pill: PillView; now: number }) {
  const { status } = pill
  const colour =
    status === 'live' ? 'text-bull' : status === 'pre_open' ? 'text-warn' : 'text-fg-muted'
  return (
    <span className={`flex items-center gap-1.5 ${colour}`} data-testid="market-pill">
      <span aria-hidden="true">●</span>
      <span className="font-medium">
        {pill.label}
        {status ? MARKET_LABEL[status] : '…'}
      </span>
      <span className="font-mono tabular-nums text-fg-muted">{fmtIstTime(now)} IST</span>
    </span>
  )
}

/**
 * Backend socket first (red while it is down), then the broker feed's state and the age of
 * the newest tick, coloured by age only while ticks are expected.
 */
function FeedPill({
  health,
  ws,
  now,
  lastTickTs,
  ticksExpected,
}: {
  health: HealthResponse | null
  ws: WsState
  now: number
  lastTickTs: number | null
  ticksExpected: boolean
}) {
  if (ws !== 'open') {
    return (
      <span className="flex items-center gap-1.5 text-bear" data-testid="feed-pill">
        <span aria-hidden="true">●</span>
        Backend: {ws === 'connecting' ? 'connecting…' : 'disconnected, retrying'}
      </span>
    )
  }
  const feed = health?.feed
  const age = lastTickTs == null ? null : Math.max(0, now - lastTickTs)
  const state = feed?.state ?? 'disconnected'
  // Silence from a closed market is expected: only a fresh tick is worth colouring then.
  const ageColour = tickAgeColour(age)
  const quietOk = !ticksExpected && ageColour !== 'text-bull'
  const colour = state !== 'connected' ? 'text-bear' : quietOk ? 'text-fg-muted' : ageColour
  return (
    <span
      className={`flex items-center gap-1.5 ${colour}`}
      data-testid="feed-pill"
      title={
        `${feed?.provider ?? 'no'} feed, ${state}, ${String(feed?.subscribed ?? 0)} instruments` +
        (feed?.limited
          ? `; ${feed.provider} refused the socket: its connection limit (too many open)`
          : '') +
        '; the number is the age of the newest tick'
      }
    >
      <span aria-hidden="true">●</span>
      {/* the dot's colour says connected; any other state is spelled out */}
      {state === 'connected' ? 'Feed' : `Feed: ${state}`}
      {/* fixed width and even digits, so a changing age never moves what follows */}
      <span className="inline-block w-[5ch] text-right font-mono tabular-nums">
        {fmtTickAge(age)}
      </span>
    </span>
  )
}

const NO_PANELS: readonly string[] = []

/** A thin rule between groups of the bar; a connector's account control starts with one. */
export function Rule() {
  return <span className="mx-0.5 h-5 w-px shrink-0 bg-border" aria-hidden="true" />
}

/** The pages as tabs: the one place in the bar that changes what the page shows. */
function PageTabs({
  view,
  onView,
  openTradeCount,
  tradesPeek,
  hiddenPanels,
}: {
  view: View
  onView: (view: View) => void
  openTradeCount: number
  tradesPeek: ReactNode
  hiddenPanels: readonly string[]
}) {
  return (
    <nav
      className="flex items-center gap-0.5 rounded-md border border-border bg-bg p-0.5"
      aria-label="Pages"
    >
      {VIEWS.map((v) => {
        const Icon = VIEW_ICON[v]
        const tab = (
          <button
            key={v}
            type="button"
            onClick={() => {
              onView(v)
            }}
            className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded px-2 py-0.5 ${
              view === v
                ? 'bg-accent/15 font-medium text-accent'
                : 'text-fg-muted hover:bg-bg-row hover:text-fg'
            }`}
            aria-pressed={view === v}
          >
            <Icon />
            {VIEW_LABEL[v]}
            {v === 'trades' && openTradeCount > 0 && view !== 'trades' ? (
              <span
                className="min-w-4 rounded-full bg-accent px-1 text-center text-[10px] leading-4 font-semibold text-bg"
                title={`${String(openTradeCount)} open paper trade${openTradeCount === 1 ? '' : 's'}`}
                aria-label={`${String(openTradeCount)} open`}
              >
                {openTradeCount}
              </span>
            ) : null}
            {v === 'dashboard' && hiddenPanels.length > 0 ? (
              <HiddenPanelsBadge names={hiddenPanels} />
            ) : null}
          </button>
        )
        // hovered, the open trades (E27); not on the Trades page, which lists them
        return v === 'trades' && tradesPeek != null ? (
          <HoverCard key={v} card={view === 'trades' ? null : tradesPeek} label="Open trades" wide>
            {tab}
          </HoverCard>
        ) : (
          <Fragment key={v}>{tab}</Fragment>
        )
      })}
    </nav>
  )
}

/**
 * How many of the dashboard's panels are minimised (E71): an amber outline, apart from the
 * Trades count's solid accent, naming them on hover. Each panel is expanded from its own
 * frame, or from the right-hand strip for the option chain and the headlines (E72).
 */
function HiddenPanelsBadge({ names }: { names: readonly string[] }) {
  const n = names.length
  return (
    <span
      className="min-w-4 rounded-full border border-warn px-1 text-center text-[10px] leading-3.5 font-semibold text-warn"
      title={`${String(n)} panel${n === 1 ? '' : 's'} minimised: ${names.join(', ')}`}
      aria-label={`${String(n)} hidden`}
      data-testid="hidden-panels"
    >
      {n}
    </span>
  )
}

/**
 * Left: the brand (a link home, to the dashboard), a status strip (read only, no
 * borders) and the open tab's tickers (E70). Right: the page tabs, the app's tools, then
 * Login or Logout on its own. The bar wraps onto a second line rather than scroll, so
 * nothing is ever hidden off the edge.
 */
export function TopBar(props: Props) {
  const { health, ws, now, lastTickTs, theme, onToggleTheme, toolsMenu } = props
  const { view, onView, openTradeCount = 0, tradesPeek } = props
  const pill = props.pill ?? appPill(health)
  const { hiddenPanels = NO_PANELS, account, tickers } = props
  return (
    <header className="flex min-h-11 flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-border bg-bg-elev px-4 py-1.5 text-xs">
      {/* a real link home: a plain click switches page in place, a new tab opens the app */}
      <a
        href="/"
        className="font-semibold tracking-wide whitespace-nowrap hover:text-accent"
        title="Go to the dashboard"
        onClick={(e) => {
          if (!onView || e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return
          e.preventDefault()
          onView('dashboard')
        }}
      >
        TradeDisha
      </a>
      <div
        className="flex items-center gap-2.5 rounded-md bg-bg px-2.5 py-1 whitespace-nowrap"
        role="group"
        aria-label="Status"
      >
        <MarketPill pill={pill} now={now} />
        <span className="h-3 w-px bg-border" aria-hidden="true" />
        <FeedPill
          health={health}
          ws={ws}
          now={now}
          lastTickTs={lastTickTs}
          ticksExpected={pill.ticksExpected}
        />
        {health?.replay_day ? (
          <>
            <span className="h-3 w-px bg-border" aria-hidden="true" />
            <span className="text-accent">Replay: {fmtDate(health.replay_day)}</span>
          </>
        ) : null}
      </div>
      {tickers}
      <div className="ml-auto flex flex-wrap items-center gap-x-1 gap-y-1.5">
        {view && onView ? (
          <>
            <PageTabs
              view={view}
              onView={onView}
              openTradeCount={openTradeCount}
              tradesPeek={tradesPeek}
              hiddenPanels={hiddenPanels}
            />
            <Rule />
          </>
        ) : null}
        {toolsMenu}
        <button
          type="button"
          onClick={onToggleTheme}
          className={toolClass()}
          aria-label={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`}
          title={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`}
        >
          {theme === 'dark' ? <SunIcon /> : <MoonIcon />}
        </button>
        {account}
      </div>
    </header>
  )
}
