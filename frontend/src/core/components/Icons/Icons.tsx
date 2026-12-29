import type { ReactNode } from 'react'

/** 14px line icons for the top bar; decorative, so screen readers skip them. */
function Svg({ children }: { children: ReactNode }) {
  return (
    <svg
      viewBox="0 0 16 16"
      width={14}
      height={14}
      fill="none"
      stroke="currentColor"
      strokeWidth={1.5}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      className="shrink-0"
    >
      {children}
    </svg>
  )
}

/** "where this comes from", beside an evidence row */
export function InfoIcon() {
  return (
    <Svg>
      <circle cx="8" cy="8" r="6" />
      <path d="M8 7.25v3.75" />
      <path d="M8 5h.01" />
    </Svg>
  )
}

/** the Admin menu's Live Feeds drawer: a pulse */
export function LiveFeedsIcon() {
  return (
    <Svg>
      <path d="M1.5 8.5h3l2-5.5 3 10 2-4.5h3" />
    </Svg>
  )
}

/** the Admin menu's Storage drawer: a database */
export function StorageIcon() {
  return (
    <Svg>
      <ellipse cx="8" cy="3.5" rx="5" ry="2" />
      <path d="M3 3.5v9c0 1.1 2.2 2 5 2s5-.9 5-2v-9" />
      <path d="M3 8c0 1.1 2.2 2 5 2s5-.9 5-2" />
    </Svg>
  )
}

/** the Admin menu's cTrader drawer: a key */
export function KeyIcon() {
  return (
    <Svg>
      <circle cx="5" cy="8" r="2.75" />
      <path d="M7.75 8H14M11.5 8v2.5M13.5 8v2" />
    </Svg>
  )
}

/** the Admin menu's Logs drawer: a page of lines */
export function LogsIcon() {
  return (
    <Svg>
      <path d="M3.5 1.5h9v13h-9z" />
      <path d="M5.5 5h5M5.5 8h5M5.5 11h3" />
    </Svg>
  )
}

/** the Admin menu's Ops pane: a bell */
export function OpsIcon() {
  return (
    <Svg>
      <path d="M8 2a3.75 3.75 0 0 0-3.75 3.75V9L3 11.5h10L11.75 9V5.75A3.75 3.75 0 0 0 8 2z" />
      <path d="M6.75 13.75h2.5" />
    </Svg>
  )
}

/** the Admin menu's App pane: a box with an arrow up, the app and its updates */
export function AppIcon() {
  return (
    <Svg>
      <path d="M3 8.5v4.25h10V8.5" />
      <path d="M8 10V2.75M5.25 5.5 8 2.75l2.75 2.75" />
    </Svg>
  )
}

/** the Admin menu's Config drawer: sliders */
export function ConfigIcon() {
  return (
    <Svg>
      <path d="M2 4h7M13 4h1M2 12h1M7 12h7M2 8h3M9 8h5" />
      <circle cx="11" cy="4" r="1.6" />
      <circle cx="5" cy="12" r="1.6" />
      <circle cx="7" cy="8" r="1.6" />
    </Svg>
  )
}

/** the Admin menu: a wrench */
export function AdminIcon() {
  return (
    <Svg>
      <path d="M10.5 2.2a3.2 3.2 0 0 0-3.9 4.2L2.4 10.6a1.4 1.4 0 0 0 2 2l4.2-4.2a3.2 3.2 0 0 0 4.2-3.9l-2 2-1.8-.5-.5-1.8z" />
    </Svg>
  )
}

/** the Admin menu's latency overlay: a pulse trace */
export function LatencyIcon() {
  return (
    <Svg>
      <path d="M1.5 8.5h3l2-5 3 9 2-4h3" />
    </Svg>
  )
}

/** the theme toggle in the dark theme: switch to light */
export function SunIcon() {
  return (
    <Svg>
      <circle cx="8" cy="8" r="3" />
      <path d="M8 1v1.5M8 13.5V15M1 8h1.5M13.5 8H15M3 3l1 1M12 12l1 1M3 13l1-1M12 4l1-1" />
    </Svg>
  )
}

/** the theme toggle in the light theme: switch to dark */
export function MoonIcon() {
  return (
    <Svg>
      <path d="M13.5 9.5A5.5 5.5 0 1 1 6.5 2.5a4.5 4.5 0 0 0 7 7z" />
    </Svg>
  )
}

/** ends the Upstox login: an arrow out of a frame */
export function LogoutIcon() {
  return (
    <Svg>
      <path d="M6 2.5H3.5a1 1 0 0 0-1 1v9a1 1 0 0 0 1 1H6M10.5 11 14 8l-3.5-3M14 8H6" />
    </Svg>
  )
}

/** starts the Upstox login: an arrow into a frame */
export function LoginIcon() {
  return (
    <Svg>
      <path d="M10 2.5h2.5a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1H10M6.5 11 10 8 6.5 5M10 8H2" />
    </Svg>
  )
}

/** the Dashboard view: tiles */
export function DashboardIcon() {
  return (
    <Svg>
      <rect x="2" y="2" width="5" height="6" rx="1" />
      <rect x="9" y="2" width="5" height="3.5" rx="1" />
      <rect x="2" y="10" width="5" height="4" rx="1" />
      <rect x="9" y="7.5" width="5" height="6.5" rx="1" />
    </Svg>
  )
}

/** the Bank view: a pillared building */
export function BankIcon() {
  return (
    <Svg>
      <path d="M2 6 8 2.5 14 6z" />
      <path d="M4 7.5v4.5M8 7.5v4.5M12 7.5v4.5M2 13.5h12" />
    </Svg>
  )
}

/** the Trades view: a rising line */
export function TradesIcon() {
  return (
    <Svg>
      <path d="M2 11.5 6 7.5l2.5 2.5L14 4.5" />
      <path d="M10.5 4.5H14V8" />
    </Svg>
  )
}

/** the trades' analytics: bars of three heights */
export function AnalyticsIcon() {
  return (
    <Svg>
      <path d="M2 13.5h12" />
      <path d="M4 11V8M8 11V3M12 11V6" />
    </Svg>
  )
}

/** a trade's chart: a price line on axes */
export function ChartIcon() {
  return (
    <Svg>
      <path d="M2 2.5v11h12" />
      <path d="M4.5 10.5 7 7.5l2 2 4-5" />
    </Svg>
  )
}

/** what is held: a pie with a slice out */
export function PortfolioIcon() {
  return (
    <Svg>
      <path d="M8 2.5a5.5 5.5 0 1 0 5.5 5.5H8z" />
      <path d="M10.5 2.2A5.5 5.5 0 0 1 13.8 5.5h-3.3z" />
    </Svg>
  )
}

/** a list to watch: three lines, each with its mark */
export function ListIcon() {
  return (
    <Svg>
      <path d="M5.5 4h8M5.5 8h8M5.5 12h8" />
      <path d="M2.5 4h.5M2.5 8h.5M2.5 12h.5" />
    </Svg>
  )
}

/** how something has done over time: a rising line over a base */
export function PerformanceIcon() {
  return (
    <Svg>
      <path d="M2 13.5h12" />
      <path d="M2.5 10.5 6 7l2.5 2 5-5.5" />
    </Svg>
  )
}

/** a report: a sheet with lines on it */
export function ReportIcon() {
  return (
    <Svg>
      <path d="M4 2h6l3 3v9H4z" />
      <path d="M6.5 7.5h4M6.5 10h4M6.5 12.5h2.5" />
    </Svg>
  )
}
