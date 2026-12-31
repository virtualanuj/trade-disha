# TradeDisha — Architecture and Design Specification

Requirements: [intent.md](intent.md). The implementation plan: [plan.md](plan.md). A walkthrough
of how a signal is worked out, with examples: [signal.md](signal.md). Terms and tables:
[dd.md](dd.md). This document describes how the application is built; the order to build it in
is the plan's. Values marked *(default)* live in configuration and can be changed without code
changes.

The document is in nine parts, one per layer of the suite: **I. The suite** (§1–4: what
it is, its packages and apps, configuration, time), **II. Core** (§5–12: what every app
runs), **III. Connectors** (§13–14: Upstox, cTrader; Coinbase is in §23.4), **IV. Macro**
(§15), **V. NSE** (§16–21), **VI. Bullion** (§22–26), **VII. Shares** (§27),
**VIII. Paper trading** (§28–30: the trades, the bank and the shares' orders) and
**IX. Quality** (§31–34).
Each section opens with the package that owns it. Code and the other documents cite the
section numbers (`spec §28.1`), and a test checks that every citation names a heading here.

---

# Part I. The suite

## 1. Overview and principles

*Package:* every one; the drawing is the full app's, without the shares (§27), whose ticks go from
the same bus to a tracker and a table of their own.

```
 Upstox REST ──► Auth, instruments, quotes, candles (backfill)   (capabilities, §6.1)
 Upstox WS ────► exchange_feed ─┐   connection hub      (or one Replay / Synthetic stand-in)
 cTrader WS ───► spot_metals ───┤   (roles, counted keys)
 Coinbase WS ──► metal_futures ─┤
                                ▼
                           Tick bus (synchronous fan-out)
          ┌───────────────┬────┴──────────┬───────────────┬──────────────────┐
          ▼               ▼               ▼               ▼                  ▼
     Tick store      Candle builder   Chain state    Order flow       Bullion tracker
   (ticks; bullion        │          (NSE options)  (futures, ATM)   (MCX GOLD/SILVER,
    to bullion_ticks)     ▼ minute close   │              │           own candles)
                      Bias engine ◄────────┘              │                 │ +10 s
                          │                               │                 ▼
                          ▼                               │           Bullion desk:
                      Signal engine (live + shadow) ◄─────┘           bias → signals →
                          │                                           paper trades
                          ▼                                                 │
                      Paper trade manager, outcome tracker                  │
                          │                                                 │
                          ▼                                                 ▼
   listener lists on Session and its market parts (candle, bias, signal, trade) ──► WS hub
          EventBus (low-rate state: feed health, auth, window, parameters, news)► WS hub
                                                                                 │
                                                       HTTP + WS (localhost)     ▼
              Frontend (React, single page): top bar, NSE and MCX tabs,
              panels, option chain, Trade page
```

Single process, for one trader's own use, on the trader's Mac or a machine of their own
(§2.4). All state is in memory during the session and persisted to one SQLite database, in
two files (§8.1); the market data of finished days is moved to day files beside it (§8.4). The
frontend never talks to a broker directly.

The process runs one **app** (`TRADEDISHA_APP`): `full` (NIFTY, NSE's shares and MCX), `nse`,
`shares` or `bullion`, or several as one (`nse,bullion`). An app names its markets, its features
and its connectors (§2.2); the drawing above is the full app. The NSE part (chain, candle
builder, bias and signal engines, flow, outcomes) and the bullion part (tracker, desk) are each
one market's part of the session, as are the shares (§27); macro, read by both biases, is a
market of its own in every app but `shares`.

### 1.1 Principles

- **One way in for market data.** Every tick enters through a `MarketDataProvider`
  stream that the connection hub opens (§6.1). Live (Upstox, with cTrader for spot
  metals and Coinbase for the world's metal futures), replay (recorded ticks), and test
  (synthetic) streams are interchangeable, and
  the markets reach a broker's REST only through core's capability protocols: no market
  imports a connector.
- **Pure computation.** Indicators, aggregation, and signal rules are pure functions of
  their inputs. Side effects (persistence, push) happen in thin orchestrators.
- **Event-driven push.** Per-tick and per-minute data (candles, bias, signals, trades,
  bullion) reaches the WebSocket hub through callback lists on the `Session` and its
  market parts; low-rate
  state changes (feed health, auth, strike window, parameters, headlines) go through the
  in-process `EventBus`. The frontend never polls for live data.
- **Explainability is data.** Every bias and signal carries its full indicator breakdown
  as a structured object, persisted alongside it.
- **No real-order code path.** There is no module, flag, or endpoint that can place an
  order with the broker.

## 2. Packages, apps and bundles

*Package:* `core` (`core:apps.py`, `core:modules.py`, `core:updates.py`); the apps in
`backend/apps/`; `scripts/build.sh`.

### 2.1 Repository layout

```
TradeDisha/
├── backend/                     # a uv workspace; backend paths are cited `<package>:<path>`
│   ├── pyproject.toml           # the virtual root: members, the dev group, ruff/mypy/pytest
│   ├── uv.lock                  # every library's version, for the tests and the bundles
│   ├── packages/                # each: pyproject.toml, src/tradedisha/<package>/, tests/
│   │   ├── core/                # clock, config (CoreSettings), appsettings (an app's
│   │   │                        # settings), events, logs, app_state and main (build_state,
│   │   │                        # create_app), apps (AppDeclaration), modules (the seam:
│   │   │                        # AppModule, MarketPart), disclaimer, users and codes (the
│   │   │                        # sign-in), updates, ops_alerts; connections/ (the
│   │   │                        # connector registry, the capability protocols, the hub,
│   │   │                        # the stand-in); feed/ (provider interface, tick bus,
│   │   │                        # reconnect, replay, synthetic, the history interface);
│   │   │                        # instruments/ (models, months, synthetic: the generated
│   │   │                        # contracts' calendar and keys); market/ (Session, candles,
│   │   │                        # chart bars, gap backfill, gap watch, days, institutions,
│   │   │                        # news, quotes); engine/ (bias_common, signal_common,
│   │   │                        # aggregator, evidence; trading, share_book and
│   │   │                        # share_sessions: the seam to the paper trades);
│   │   │                        # indicators/ (series maths, trend, levels, chart, greeks);
│   │   │                        # parameters/ (model, service, schema, guide); metrics/
│   │   │                        # (latency); store/ (the connection and the schemas, ticks,
│   │   │                        # owners, day files and their move, backup, disk use, feed
│   │   │                        # events, config versions, users, migrations/); api/ (REST
│   │   │                        # routers, the WS hub, frames, the raw feed, a page's own
│   │   │                        # socket, the sign-in, the disclaimer, the app pane, the
│   │   │                        # page, schemas); tools/ (compact, split, backup,
│   │   │                        # move_market_data, copy_books, env_example, app_name,
│   │   │                        # config_files, accept_disclaimer, users)
│   │   ├── upstox/              # the Upstox connector: connection and connector (the
│   │   │                        # registry entry), auth (OAuth, the Analytics Token, the
│   │   │                        # choice of login), rest, api/ (auth, admin), feed/ (socket
│   │   │                        # client, protobuf, history), instruments/ (master,
│   │   │                        # margins), market/ (backfill, holidays, institutions,
│   │   │                        # company events), store/migrations/ (its tables)
│   │   ├── ctrader/             # the cTrader connector: connection, connector, auth,
│   │   │                        # feed/stream, api/routes, store/migrations/ (credentials)
│   │   ├── coinbase/            # the Coinbase connector: connection, connector, rest,
│   │   │                        # feed/stream (public futures quotes; no login or tables)
│   │   ├── macro/               # module (MacroModule); market/ (part: MacroMarket, the MCX
│   │   │                        # clock; tracker: MacroTracker), indicators/votes,
│   │   │                        # instruments/synthetic_master (USD/INR, crude, gold,
│   │   │                        # silver), parameters (the macro group's model)
│   │   ├── nse/                 # module (NseModule); instruments/ (resolution, expiry
│   │   │                        # rules, synthetic master); market/ (part: NseMarket; chain,
│   │   │                        # chain manager, next expiry, past chain, option chart,
│   │   │                        # flow, stats, the pre-open, GIFT Nifty, institutions);
│   │   │                        # engine/ (bias, signals, outcomes, evidence, trade rules);
│   │   │                        # indicators/ (oi, premium, gift, institutions); store/
│   │   │                        # (chain, option chart, past chain, GIFT, institutions,
│   │   │                        # migrations/); research/ (the bias research, the signal
│   │   │                        # report); tools/ (score.py, research.py); api/
│   │   │                        # (instruments, chain, candles, next chain, past chain,
│   │   │                        # option chart, stats, signals, frames)
│   │   ├── bullion/             # module (BullionModule); instruments/synthetic_master (the
│   │   │                        # minis, the options); market/ (part: BullionMarket;
│   │   │                        # tracker, chain, world, us_events); engine/ (bias,
│   │   │                        # signals, desk, evidence, trade rules); indicators/
│   │   │                        # (futures, options, metals, parity); api/ (snapshot,
│   │   │                        # chain, signals, frames)
│   │   ├── shares/              # module (SharesModule); instruments/ (universe: every share
│   │   │                        # on NSE, the F&O stocks, the search; synthetic master);
│   │   │                        # market/ (part: SharesMarket; tracker, a share's year);
│   │   │                        # indicators/lines (the chart's lines); store/ (the daily
│   │   │                        # candles, the watchlists, migrations/); api/ (the list,
│   │   │                        # one share's socket, schemas, frames)
│   │   ├── trade/               # module (TradeModule, a feature: no market); desk (opens
│   │   │                        # each market's book), trades (the manager), paper_trade (a
│   │   │                        # trade), trade_store, trade_stats, charges, payments,
│   │   │                        # settlement, bank, statement, hints, parameters; shares/
│   │   │                        # (the share book: orders, refusals, positions, fills,
│   │   │                        # lots, the ledger, charges, money, company events,
│   │   │                        # auctions, funding and loans, the portfolio, performance,
│   │   │                        # the tax report); store/migrations/ (its tables); api/
│   │   │                        # (trades, share book, trade path, frames)
│   │   └── testsupport/         # test helpers and fixtures (a pytest plugin), the choice
│   │                            # of tests a change needs, the app gate and the benchmark;
│   │                            # development only
│   └── apps/                    # full, nse, shares, bullion: each a declaration (markets in
│                                # the order the session drives them, features, connectors,
│                                # role bindings) as a `tradedisha.apps` entry point, and
│                                # tests/ (the tests that start the app; full's hold those
│                                # that need two markets at once or every package, §32.2)
├── frontend/
│   ├── package.json
│   ├── vite.config.ts           # the app alias (@app/modules), appGuard, the tests' setup
│   ├── eslint.config.js         # the boundary rule (boundaries/folders)
│   └── src/
│       ├── main.tsx             # the entry: renders the chosen app's page
│       ├── core/                # the page's frame, test beside each file:
│       │   ├── App.tsx
│       │   ├── api/             # REST client, WS client, a page's own socket, the raw
│       │   │                    # feed's socket, core's types
│       │   ├── state/           # core's Zustand store
│       │   ├── lib/             # formatting, panels, prefs, latency, direction, summaries,
│       │   │                    # config form helpers, factor names and help, news, tabs,
│       │   │                    # rates, market clock, the frame batch, the routing
│       │   │                    # (view.ts), later parts; modules.ts (the module seam)
│       │   ├── theme/           # dark/light theme
│       │   ├── test/            # core's fixtures, the fake socket and fetch, the
│       │   │                    # trading stub
│       │   └── components/      # one folder per shared component: TopBar, IndexTabs,
│       │                        # BiasMeter, PriceChart, SignalCard, EvidenceTable,
│       │                        # SignalHistory, AdminMenu, ModuleMenus, UserMenu, Drawer,
│       │                        # ConfigDrawer, LiveFeeds, StorageDrawer, LogsDrawer,
│       │                        # OpsDrawer, AppDrawer, LatencyDrawer, StatusBanner,
│       │                        # Disclaimer, SignIn, PanelFrame, SidePanel, RightColumn,
│       │                        # Headlines, Divider, DebugOverlay, FactorSwitch,
│       │                        # ConfigVersionChip, Facts, RatesStrip, HoverCard, Live, …
│       ├── modules/
│       │   ├── nse/             # module.ts, store, types, api.ts, rates, tickers,
│       │   │                    # summaries, the next and past chains; components: NseLive,
│       │   │                    # IndexTiles, OptionChain, OptionWeek, FlowLine,
│       │   │                    # ExpirySelect, PreOpenNote; test fixtures
│       │   ├── bullion/         # module.ts, store, types, banner, rates, tickers, summaries,
│       │   │                    # chart source, world price; components: BullionLive,
│       │   │                    # BullionView, BullionOptions, ChartSessions, ChartSource;
│       │   │                    # test fixtures
│       │   ├── macro/           # module.ts
│       │   ├── shares/          # module.ts, store, types, api.ts, views, status, the open
│       │   │                    # share's feed; components: SharesLive, ShareView,
│       │   │                    # ShareList, ShareDepth, ShareNews, SharePicker,
│       │   │                    # Watchlists, WatchlistsDrawer, WatchlistTabs; test fixtures
│       │   └── trade/           # a feature: module.ts, store, types, api.ts, lib/ (P&L,
│       │                        # ticket, stats, trade path, portfolio, performance, tax);
│       │                        # components: TradeLive, Bank, TradePage, BankStatement,
│       │                        # TradeLog, TradeAnalytics, TradeDay, TradeFilters,
│       │                        # TradeSummary, OpenTrades, TradeChart, ShareTicket,
│       │                        # ShareActions, ShareBook, ShareOrders, ShareAnalytics,
│       │                        # SharePortfolio, SharePerformance, ShareTax, ShareEvents,
│       │                        # SignalActions, TradeTicket, LevelsEditor, …; fixtures
│       ├── connectors/
│       │   ├── upstox/          # index.ts, api.ts, types.ts, UpstoxAccount (Login/Logout),
│       │   │                    # UpstoxDrawer (the choice of login, the token)
│       │   ├── ctrader/         # index.ts, api.ts, types.ts, CtraderDrawer
│       │   └── coinbase/        # index.ts (nothing in Admin)
│       └── apps/                # full.ts, nse.ts, shares.ts, bullion.ts (each app's
│                                # markets, features and connectors), choose.ts and join.ts
│                                # (a list of apps as one); tests across markets; test/
├── config/
│   ├── core/params.toml         # each section's starting parameters for a database
│   ├── nse/params.toml          #   without them (§3.2): core's, NIFTY's, the shares', the
│   ├── shares/params.toml       #   metals' and the trades'
│   ├── bullion/params.toml
│   ├── trade/params.toml
│   ├── nse/nse-holidays.txt     # NSE trading holidays (§4.1)
│   ├── macro/mcx-holidays.txt   # MCX holidays and part days (§4.1)
│   ├── bullion/us-events.txt    # US data releases that pause bullion signals (§25)
│   └── core/news-stocks.txt     # stocks whose news fills the Headlines panel (§11)
├── data/                        # SQLite files, day files, instrument caches, logs,
│                                #   backups (gitignored)
├── dist/<app>/                  # an app's bundle, `make build APP=…` (gitignored): wheels/,
│                                #   web/, config/, .env.example, pyproject.toml pinned to
│                                #   uv.lock, run.sh, MANIFEST, README.md
├── scripts/check.sh             # every gate, every test included, run by `make check`
├── scripts/app-gate.sh          # one app's gate (§32), run by `make check` and `make gate`
├── scripts/build.sh             # an app's bundle (`--run` runs it: `make start`)
├── scripts/try.sh               # the app from source in a throwaway home (`make try`)
├── scripts/bench.Dockerfile     # the server `make bench-docker` measures an app on (§12.6)
├── deploy/mac/                  # one deployment's own files (§2.4): the owner's Mac
│                                #   (deploy.md, Part 5)
├── Makefile                     # the commands (below)
├── .pre-commit-config.yaml      # the gates a commit runs (§31)
├── .env.example                 # every settings key with its help, generated (§3.1)
├── CHANGELOG.md                 # what each release changed (§2.6)
└── docs/
```

The commands are the `Makefile`'s, run from the repository's root. `APP=` picks the app wherever
one is run or built.

| Commands | For |
|---|---|
| `make setup` | the libraries of both sides and the git hook |
| `make dev`, `make backend`, `make frontend` | the app from source, reloading, with the repository as its home |
| `make try` | the app from source in a throwaway home (`scripts/try.sh`): on the synthetic feed, replaying a recorded day (`DAY=`), or beside the live app on its prices (`LIVE=1`; §6.3). `APP=` is an app or a list (§2.2); the recorded MCX ticks play too, for bullion and for the other-markets group of NIFTY's view; not in the shares app alone |
| `make test`, `make check`, `make gate` | the tests a change needs, every gate, one app's gate (§32) |
| `make build`, `make start` | a bundle, and the bundle run (§2.3) |
| `make release`, `make live-app`, `make rollback`, `make releases`, `make live-status` and its like | the owner's live app (§2.5; [deploy.md](deploy.md), Part 5) |
| `make accept`, `make user-new` and its like | the day's disclaimer (§9.5) and those who sign in (§9.6), without the page |
| `make backup`, `make move-market-data`, `make compact`, `make split` | the database's files by hand (§8) |
| `make bench` and its like | what an app costs to run (§12.6) |
| `make env-example` | `.env.example` from the settings models (§3.1) |

### 2.2 Apps and markets

Core knows the markets only through this seam, `core:modules.py`.

- Each market package (`macro`, `nse`, `shares`, `bullion`) and each feature (`trade`)
  publishes an `AppModule` in the `tradedisha.modules` entry-point group: its name, the
  markets it `requires` (nse and bullion require macro), its settings model (§3.1), its REST
  and socket routers, its clock, its runtime part (`MarketPart`), its signals (`SignalPart`,
  §7.3), its WebSocket frames (`FrameSource`, §9.2), its quotes on the rates strip, its
  section of the parameters (`params`, a `ParamSection`, §3.2), the kinds of feed event it
  writes (§12.1), its tick stores (§8.2), the latency hops it records (§12.5), and, for the
  research tool, the contracts it scores on their own future. Every hook does nothing by
  default.
- An app (`core:apps.py:AppDeclaration`, published in the `tradedisha.apps` entry-point
  group by its package in `backend/apps/`) lists its markets in order, its features, its
  connectors and the connector that serves each role: `full` is nse, shares, bullion, macro;
  `nse` is nse, macro; `shares` is shares alone; `bullion` is bullion, macro. The full and
  bullion apps carry Upstox, cTrader and Coinbase; the NSE and shares apps Upstox alone. On the
  live feed the settings named after the roles choose among the connectors the app carries
  (§3.1, §6.1), and a role whose connector it does not carry is unbound.
  `TRADEDISHA_APP` picks the app (`core:modules.py:select_app`), `full` by default. An unknown
  app refuses to start and names the installed apps; so does one whose markets or features are
  not installed, or whose market misses one it requires, naming what is missing.
- **Apps in a list.** `TRADEDISHA_APP` may name several with commas (`nse,bullion`), which run as
  one app: one process, one page, one connection per connector, one database.
  `core:apps.py:find_app` joins their declarations in the order of their `position`, whatever
  the order typed: each app's own market (its first), then the markets they read (macro), then
  features, connectors and role bindings, each once. The settings hold the name in that order,
  so `bullion,nse` is `nse,bullion` in the health response, the log and the events. In file and
  folder names its commas are dashes (`app_file_name`): `.env.nse-bullion`,
  `tradedisha-nse-bullion.log`. A list reads `.env` and its own file, not its apps' ones.
  `full` has no `position`: it holds every app, so a list with it is refused, as are two apps
  that bind a role to different connectors.
- **The page** has a file per app too, `frontend/src/apps/<app>.ts`, listing the same markets,
  features and connectors in the same order (a test compares them). `TRADEDISHA_APP` picks it when
  the page is built or served by Vite (`frontend/vite.config.ts`), and a list is joined as the
  backend joins it (§10.4).
- A **feature** is a module that is no market: it has no clock, part or hours. An app lists
  its features apart from its markets (`AppDeclaration.features`), and they come after the
  markets in the app's modules, so their frames follow the markets'. `trade`, the paper
  trades (§28), is the one feature, and every app above has it. It gives the session its
  `Trading` (`AppModule.trading`); an app without it has `NoTrades`, so its signals fire and
  nothing is traded.
- The **first market** is the app's: its clock is the app's clock (NSE's hours, or MCX's in the
  bullion app; the shares app's are the shares'), its liveness is `feed_live` and its state the
  status banner (§4).
- `core:market/session.py:Session` builds each market's part with the session and drives them in
  the app's order: `load(today)` in `start` (the first market's raises, so the start is taken
  back; any other market's that raises is taken back alone: what it put on the tick bus, the bias
  listeners and the chart is taken off, its `undo` is called, the error is logged with its
  traceback, and the app starts without it), the keys each wants
  and on which role, the tick path (index liveness, which table each key goes to, which are not
  recorded), the synthetic walks, gap repairs, subscription changes and the half-second
  housekeeping in three phases: every market's quiet minutes close, then every market's timers
  run (signal lapses, square-off, the bullion desk), then every market tracks its gaps. A failed
  start calls each part's `undo`; the parts are built once per session, so listeners already on
  them (the WebSocket hub's) stay.
- A market reaches another only through macro: `MacroMarket.of(session)` gives the macro
  view both biases vote on. nse, shares and bullion never import each other
  (`core:tests/test_boundaries.py`).
- Paper trades, the trade path (§28), the Live Feeds drawer's names and groups (§9.3) and the
  health response ask each part for its own: the part that owns a trade's index places it,
  says which tick table its chart reads and names its underlying.

### 2.3 Bundles and the home folder

- **A bundle is code only.** `scripts/build.sh <app>` writes `dist/<app>/`: the app's
  wheels and those of the packages it depends on, its page (`dist/<app>/web/`), the
  default files it reads from `config/` (`core:tools/config_files.py`: its parameter
  sections' seeds and its settings' files), its `.env.example`, a `pyproject.toml` that
  pins every library to the repository's `uv.lock`, `MANIFEST` (the app, its version, the
  commit, when it was built, its packages) and a README. The app is the argument, else
  `TRADEDISHA_APP`, else the repository `.env`'s, else `full`. It is built beside its place
  and put there whole at the end, so a build that fails, or a second one of the same app,
  leaves the bundle that is there, which an app may be running from. `TRADEDISHA_DIST` names
  another folder than `dist/`, as a release does (§2.5). A list of apps (§2.2) is one bundle with
  all their packages, in `dist/nse-bullion/` for `nse,bullion`.
- **The home folder holds the machine's state**: its `.env` files, `config/` and `data/`
  (the database, the day files, instrument files, logs, backups). The bundle's
  `dist/<app>/run.sh` takes `TRADEDISHA_HOME`, else `~/tradedisha`, copies each default
  config file the home lacks (never one already there), installs with `uv sync`, and runs
  the app serving its own page, with `TRADEDISHA_APP` set to the bundle's, `reload` off and
  `build` set (§2.5). `dist/<app>/run.sh accept` accepts the day's disclaimer without the page (§9.5),
  and `dist/<app>/run.sh user …` adds, lists, resets and removes those who may sign in (§9.6).
  Upgrading is replacing the bundle folder: the home keeps the data and config edits.
  `make start APP=…` builds the bundle and runs it with the repository as its home
  (`TRADEDISHA_HOME`, when set, instead).
- **One app per host at a time.** Every app on a machine uses its home's one database,
  one after another. Nothing stops two at once, but they would record the shared macro
  ticks in `bullion_ticks` twice, let one app's parameter save undo the other's (a
  version carries every section as the saving app loaded it), split the Upstox login
  and sockets, and race the bank's funds check. Machines never share a database.

### 2.4 The app and where it runs

*Package:* `core` (`core:main.py:market_clocks`, `core:api/session.py`).

The app is the same on the trader's computer, on a cloud server or behind a tunnel, and is never told
which ([deploy.md](deploy.md) has the types). A deployment does three things: it sets the app's
settings (§3.1), it may put a proxy or a tunnel in front, and it starts, stops or replaces the
bundle (§2.3).

- **The app names none of them.** Its code, the page's and `scripts/build.sh`, which writes the bundle's
  `dist/<app>/run.sh`, hold no name of a cloud, proxy or tunnel (`core:tests/test_boundaries.py`). What is a
  deployment's own goes in a deploy folder at the repository's root, or a script of its own.
- **Any address.** The page calls the API and opens its sockets at the address it was opened from. With
  the sign-in on, the app takes its own page to be the one at the `Host` it was asked by (§9.7), and a
  proxy on the same machine tells it the browser's address and scheme (`X-Forwarded-For`,
  `X-Forwarded-Proto`; uvicorn trusts them from `127.0.0.1` alone). So a proxy passes on those two and
  the `Host`. `apps/nse/tests/test_reached_through.py` opens the app directly, by a domain and by a
  tunnel's name and port.
- **Whether it may be stopped** is asked of the app, so that a deployment keeps no market hours of its
  own: `/up` (§9.1) lists every open market in `open_markets`, one in its session or its pre-open by
  its own clock (§4). NSE's ends at 15:30, before its options (15:45) and the shares' closing session (16:00).

### 2.5 Releases

*Package:* `core` (`core:config.py`, `core:store/db.py`, the page's `core/api/ws.ts`); the commands are
a deployment's own ([deploy.md](deploy.md), Part 5).

A release is a bundle (§2.3) put in place of the one that runs, with one restart. The app gives a
deployment three things to do it safely, and names none:

- **Backend and page are one build.** A bundle is built from one commit and holds both. Its `dist/<app>/run.sh`
  sets `build` (the commit and when it was built), which `/health` and `hello` carry. A page whose
  first `hello` named another build reloads itself when the new app answers, so no open tab runs the
  old page against the new backend. Run from source `build` is empty and nothing reloads.
- **The database follows the code, forwards only.** Each package's pending migrations are applied
  when the app opens the database (§8.1). A database whose schema is newer than the build's own
  migrations is refused (`SchemaError`), so an earlier build put back after an upgrade does not run
  on tables it does not know. There is no migration backwards: a deployment goes back past one by
  putting back the data as it was before (below).
- **Whether it may restart** is the app's answer (`/up`, §2.4). A restart loses the ticks of its
  20 seconds or so; the candles come back from the backfill (§5.3), the open trades from the database, and
  the stored login is kept. A signal still waiting is not taken up again: it has lapsed (§20.1).

The home's `.env` and config files are never part of a release: `dist/<app>/run.sh` copies a default config
file only where the home lacks it.

**A release that does not start changes nothing.** A new build migrates the data as it opens it,
so putting the earlier build back is only half of going back. The Mac's deployment
(`deploy/mac/live.sh`, `switch`) does it in this order:

1. The app is stopped, and every process of it has ended, so nothing has the data open.
2. The data is set aside: the books, the recorded file, what each still holds in its `-wal`, and the
   day files (§8.1, §8.4), all three because a migration may change any of them. The copy is taken
   after the stop, so nothing is traded or recorded between it and the switch, and as clones of the
   files (`cp -c`), which take no time and no space until one side changes.
3. The new release is started, and migrates the data.
4. If it does not answer `/up` in two minutes, it is stopped, the data set aside is put back, and
   the earlier release is started on it. This does not depend on what the release did: a table
   added, rows changed or a migration half done are all undone. A release that cannot be stopped is
   left alone, with nothing put back under it.
5. If it answers and the schema is as it was, the copy is deleted. If the schema changed, the copy
   is kept until the next release that starts, as the only way back past the change: the owner may
   go back to it by hand, which gives up everything done since.

### 2.6 Updates from the page

*Package:* `core` (`core:updates.py`, `core:api/app_info.py`, the page's `AppDrawer`); the updater is
a deployment's own ([deploy.md](deploy.md), Part 5).

The app shows which app it is, its version and its updates, and takes the request for an upgrade or
a rollback. It replaces nothing itself and runs no command (§2.4): the app and its deployment meet
in two places in the home folder, and either side works without the other.

| In the home | Written by | Read by | Holds |
|---|---|---|---|
| updates.json (`updates_file`) | the deployment's updater | the app | when it last looked (`checked_ms`) and an `error` if the source was not reached; `running` (the release, its commit, when it went live, and `version`: the last release's name and the commits past it); `available` (the commits of the source's main that the running one lacks, 50 at most: commit, title, author, time) and `target`, the commit an upgrade installs; `ahead`, the commits that run and the source lacks; `migrates`, the update changes a migration; `history`, the last five releases that ran with the commit titles each brought; `changelog`, the Unreleased section and the last release's of the running commit's `CHANGELOG.md`; `rollback`, the release that ran before, while the database is as it left it; `action`, the last request's state (`running`, or `failed` with why) |
| upgrade.json and rollback.json in the requests folder (`requests_dir`) | the app | the updater | what is asked for (the `commit`, or the `release`), when (`at_ms`) and by whom |

- **Reading** (`read_updates`): a file that is missing, half written or of another shape is "nothing
  known", never an error: the pane then shows the app and its build alone, with no button. Both
  sides write a file beside its place and rename it.
- **The state** in `/health` and the `health` frame (`update`): `upgrading` while a request waits or
  runs, else `failed` when the last one failed, else `available` when there are commits to
  install, `target` is set and `ahead` is zero, else `none`. `core:main.py:watch_updates` looks
  at the times of the file and of the two requests every 30 seconds and publishes
  `UpdatesChanged` when one changed, so the frame follows.
- **The routes.** `GET /app` gives the app's name, markets, features and connectors, its
  version and build, the open markets (§2.4), what the file says, the request that waits, and
  why an upgrade or a rollback cannot be asked for (`upgrade_refusal`, `rollback_refusal`).
  `POST /app/upgrade` (with the `commit`) and `POST /app/rollback` (with the `release`) leave
  a request and answer 202.
- **A request is refused** (409, with the reason): where nothing tells of updates; when the
  last look is older than 15 minutes (the updater is not running); while a request waits or
  runs; an upgrade with nothing to install, or with commits running that the source lacks; a
  rollback with no earlier release to go back to; and when the body names another
  commit or release than the file's (what there is to install changed after the pane was
  read).
- **Forwards only.** With `ahead` above zero there is no `target`: an upgrade to the source's main
  would take the running commits away.
- **The updater's part**, which the app relies on and does not check: a request older than 10
  minutes is discarded; an upgrade installs exactly the commit asked for, and only while the
  source's main holds it; a release that does not start is taken back, with `action` failed, and the
  one before runs again on the data as it was (§2.5). A rollback goes to the app the earlier release last
  ran, which need not be the one that runs now.
- The pane shows "Upgrading…" or "Rolling back…" until the new build answers, when the page reloads
  itself (§2.5); a request not taken up within 2 minutes is said to be so.

## 3. Configuration

*Package:* `core` (`core:config.py`, `core:appsettings.py`, `core:parameters/`); each
package its settings model and each market module its parameter section.

Two kinds of configuration, deliberately separated:

- **Static settings** (pydantic-settings, from the environment and the home folder's
  `.env` files): things that need a restart and are not about the algorithm. Credentials,
  paths, which indices, market hours, bind address.
- **Tunable parameters** (`ParameterSet`, stored as numbered versions in the database):
  everything that shapes a recommendation. Edited in the app; each save is a new version
  in force at once, which the bias and the signals read at the next minute close. See §3.2.

### 3.1 Static settings

Each package declares the keys it reads as a model built on `core:config.py:CoreSettings`:
`nse:config.py:NseSettings`, `macro:config.py:MacroSettings`,
`shares:config.py:SharesSettings`,
`bullion:config.py:BullionSettings` (on macro's, for MCX's hours),
`upstox:config.py:UpstoxSettings`, `ctrader:config.py:CtraderSettings`; a market module or
connector names its model (`settings_model`; one without keys of its own, such as Coinbase
or the trades, names core's). The app's settings are one object of a class
composed from the models of the packages it loads (`core:appsettings.py:settings_class`),
so the bullion app has no NSE key. A package's code takes its settings as its own model
(`settings_as`), and core's as `CoreSettings`.

- **Where they come from.** Each key is `TRADEDISHA_<NAME>`. `load_settings` reads the home
  folder's `.env`, then `.env.<app>` over it (one app's own values, a different port say),
  then the real environment over both. The **home folder** is `TRADEDISHA_HOME`, set in the
  real environment only (the `.env` files are in it), and the repository by default;
  relative paths (`data/live.sqlite`) are the home folder's. The app itself is
  `TRADEDISHA_APP` from the real environment or the `.env`, never from `.env.<app>`.
- **Unread keys.** A key set that the app does not read is ignored. At start the log names
  them once: as a warning when no installed package reads it (a typo), as a note when only
  another app does (an NSE key in the bullion app). It never refuses to start.
- **`.env.example`** is generated from the models, each field's docstring as its comment
  (`make env-example`, `core:tools/env_example.py`); a test fails when the committed copy is
  not current.
- **Tools that replay one market** (`nse:tools/score.py`, and `nse:research/rebuild.py`
  through it) run as that market's app, with the same values (`core:appsettings.py:as_app`).

| Setting | Package | Default | Notes |
|---|---|---|---|
| `app` | core | `full` | the app this process runs, of those installed (§2.2) |
| `feed_provider` | core | `synthetic` | `synthetic`, `replay` or `upstox` |
| `exchange_feed`, `spot_metals`, `metal_futures` | core | `upstox`, `ctrader`, `coinbase` | the connector each role is bound to on the live feed (§6.1); empty or not installed leaves the role unbound (without `spot_metals` only the `world_metal` vote is missing; without `metal_futures` only the world futures, §23.4) |
| `db_path`, `data_dir` | core | `data/tradedisha.sqlite`, `data/` | live recordings usually use `data/live.sqlite`; the recorded file is beside the database (§8.1) |
| `backup_dir`, `backup_keep_days`, `backup_minutes` | core | `data/backups/`, 14, 60 | the books' daily backup (§8.3); 0 days takes none |
| `move_market_data`, `move_market_data_time`, `day_files_memory_mb` | core | on, 08:00, 256 | finished days moved to day files, when in the day (IST; the `storage.move_time` parameter wins when set), and DuckDB's memory to read them (§8.4) |
| `log_dir` | core | `data/logs/` | the app's rotating log file, `tradedisha-<app>.log` (§12.1) |
| `log_level`, `log_levels` | core | `INFO`, none | the least severe level logged, and a level per package over it as JSON (`{"upstox":"DEBUG"}`; a key that is not a package names a library's logger, `httpx`, and one naming neither is a warning at start; §12.1) |
| `news_stocks_file` | core | `config/core/news-stocks.txt` | headlines (§11); how often is the `news.poll_seconds` parameter (§3.2) |
| `enforce_signal_hours` | core | unset | unset = enforce unless the feed is synthetic |
| `risk_free_rate` | core | 0.065 | the yearly rate for the Greeks the app works out itself, where the feed has none (§18.2) |
| `sign_in` | core | false | people sign in (§9.6), for a server; on with no user, the app does not start |
| `users` | core | none | users to add to the database at the start, name to authenticator key as JSON; `make user-new` writes it (§9.6) |
| `replay_date`, `replay_speed`, `replay_from`, `replay_follow`, `replay_drop`, `replay_bullion` | core | latest, 1.0, none, none, none, false | the day played, its speed (0: flat out), the IST time from which the speed holds, another app's database to follow as it records, IST ranges to withhold, and whether `bullion_ticks` play too (§6.3, §22.2); the replay reads `replay_bullion` to choose its tables, so it is core's |
| `synthetic_ticks_per_second`, `synthetic_seed`, `synthetic_trend_per_tick` | core | 2.0, none, 0.0 | synthetic feed |
| `synthetic_mcx` | core | true | the synthetic feed has MCX bullion and the macro contracts too (§6.2); the tests turn it off |
| `ws_tick_hz`, `ws_chain_hz` | core | 20, 2 | WebSocket throttles (§9.2) |
| `bind_host`, `bind_port` | core | 127.0.0.1, 8000 | |
| `open_bind` | core | false | start on an address other machines can reach with `sign_in` off, which is otherwise refused (§9.7); for a container whose port only its own machine reaches (the benchmark's, §12.6) |
| `serve_frontend`, `frontend_dist`, `frontend_url`, `reload`, `cors_origins` | core | false, `frontend/dist`, `http://localhost:5173`, true, Vite's origins | how the app is served (`make start` vs `make backend`) |
| `build` | core | empty | the bundle's build, set by its `dist/<app>/run.sh` (§2.5) |
| `updates_file`, `requests_dir` | core | updates.json, requests | in the home: what a deployment says of the app's updates, and where the app leaves its requests (§2.6) |
| `indices` | nse | `NIFTY` | NSE covers NIFTY only |
| `sector_indices` | nse | NIFTY: Auto, FMCG, IT, Pharma, Metal, Energy, Realty, Media, Fin Service, PSU Bank | Upstox `NSE_INDEX` names (`"Nifty Auto"`) per index; JSON in the environment; subscribed at start, so a change needs a restart (§18.3) |
| `market_open`, `market_close`, `pre_open_start` | nse | 09:15, 15:30, 09:00 | NSE, IST |
| `derivatives_close` | nse | 15:45 | when index options stop trading, IST; on their own expiry day they stop at `market_close` (§28.1). The index's candles, bias and signals end at `market_close` |
| `holidays_file` | nse | `config/nse/nse-holidays.txt` | NSE's days off by hand; a line wins over the fetched list (§4.1) |
| `feed_live_max_tick_age_ms` | nse | 5000 | index liveness (§4) |
| `shares_open`, `shares_close`, `shares_pre_open` | shares | 09:15, 15:30, 09:00 | the cash market's hours, IST |
| `shares_holidays_file` | shares | `config/nse/nse-holidays.txt` | the shares' days off by hand: NSE's own file (§4.1) |
| `shares_live_max_tick_age_ms` | shares | 5000 | the shares' liveness (§27.2) |
| `shares_benchmark` | shares | `NSE_INDEX\|Nifty 50` | the index the shares kept are measured against, by its instrument key (§30.7); empty: none |
| `synthetic_shares` | shares | 20 | how many F&O stocks the synthetic feed walks; 0 leaves shares out of it |
| `replay_shares` | shares | false | a replay also plays the day's `share_ticks`; the shares app always does (§6.3) |
| `mcx_open`, `mcx_close` | macro | 09:00, 23:30 | MCX; set the close to 23:55 while the US is on standard time |
| `mcx_holidays_file` | macro | `config/macro/mcx-holidays.txt` | the same for MCX; the forms of a line are in §4.1 |
| `currency_holidays_file` | macro | `config/nse/nse-holidays.txt` | the USD/INR future's trading days (it trades on NSE) |
| `us_events_file` | bullion | `config/bullion/us-events.txt` | `YYYY-MM-DD HH:MM label`, IST: US data releases that pause bullion signals (§25) |
| `bullion_live_max_tick_age_ms` | bullion | 15000 | bullion liveness (§22.2) |
| `ctrader_symbols` | bullion | gold XAUUSD, silver XAGUSD | the metal the `world_metal` vote reads → its spot symbol on the spot connection (§14.2); JSON in the environment; a change needs a restart |
| `coinbase_codes` | bullion | gold GOL, silver SLR | the metal → the code of the contracts its world future is chosen from (§23.4); JSON in the environment; a change needs a restart |
| `upstox_api_key`, `upstox_api_secret`, `upstox_redirect_uri` | upstox | —, —, `http://127.0.0.1:8000/api/auth/callback` | Upstox's application, for the daily login (§13.1); the Analytics Token is saved in the app (§13.4) |
| `ctrader_client_id`, `ctrader_client_secret` | ctrader | —, — | cTrader's application (§14.1); defaults for what is entered in the app, which wins; prices only |
| `ctrader_host` | ctrader | `demo` | `demo` or `live`: which cTrader server the spot prices come from (§14.2) |

All times are IST. The backend runs with `Asia/Kolkata` as its working timezone and stores
UTC epoch milliseconds.

### 3.2 Tunable parameters (`ParameterSet`)

The parameters come in **sections**: core's (`core:parameters/model.py:CoreParams`: what every
app has, the headlines) and one per module that has tunables, which the module declares
(`AppModule.params`, a `ParamSection`): NIFTY's (`nse:parameters.py:NseParams`) and the metals'
(`bullion:parameters.py:BullionParams`), the shares' (`shares:parameters.py:SharesParams`, their
orders' times and default quantity, the auctions' times and the lines on a share's chart), and
the trades' (`trade:parameters.py:TradeParams`: the hints, settlement, the charges and the
bank, which every market shares). Macro has no section of
its own: its votes' settings are a `macro` group in each market's section
(`macro:parameters.py`), so NIFTY and the metals tune them apart. An app reads core's section and
its modules' (`ParameterSet`, which a component reads only through its own section,
`params.section(NseParams)`).

Each section is a pydantic model with validation (weights sum to 1, thresholds in range,
fast EMA < slow EMA, …). Names below are paths in the section (`weights.trend`,
`bullion.gold_lots`, …); the editor and the API prefix the section (`nse.weights.trend`).
Each field carries a one-line description, which the editor shows as help text. Each
section's guide (`core:parameters/guide.py` for core and the shared trend group, the
module's `parameters.py` for its own) adds, per field, what raising and lowering it does
and the signal.md or spec.md section that explains it; the schema endpoint sends these with
each field's default (its value in the section's seed file, none if the file is missing)
and its group's heading ("NIFTY · bias").

| Section · group | Parameter | Default |
|---|---|---|
| nse · weights | `trend`, `oi`, `premium` | 0.50, 0.30, 0.20 |
| nse · weights | `expiry_oi_weight_factor` | 0.5 |
| nse · weights | `macro` | 0.10 (share of the bias for the macro group; the three above keep their proportions in the rest, so 0.45 / 0.27 / 0.18 / 0.10; §15.2) |
| nse · macro, bullion · macro | `window_minutes`, `max_age_seconds` | 30, 180 |
| nse · macro, bullion · macro | `usdinr_full_pct` | 0.10 (% move over the window that counts as full strength) |
| nse · macro | `crude_full_pct`, `gold_full_pct` | 0.80, 0.40 (likewise; NIFTY only: the metals' macro group reads USD/INR alone, §24) |
| nse · macro | `gift_full_pct`, `gift_fade_minutes`, `gift_direction` | 0.50, 30, `follow` (or `fade`; §19.4) |
| nse · macro | `fii_full_pct`, `fii_direction`, `dii_full_pct`, `dii_direction` | 7.0, `follow`, 18.0, `follow` (or `fade`; §19.5) |
| bullion · bullion | `world_window_minutes` | 15 (the window of the spot vote, §24) |
| bullion · bullion | `world_metal_full_pct` | 0.25 (% move of spot XAUUSD or XAGUSD, from cTrader, that counts as full strength) |
| bullion · bullion | `world_price` | `spot` (what `world_metal` reads: `spot`, cTrader's, or `future`, Coinbase's, §23.4) |
| bullion · bullion | `import_duty_pct` | 15 (India's duty on gold and silver, %, in the world price in rupees; shown only, §23.3) |
| nse · bias | `entry_threshold` | 0.65 |
| nse · bias | `entry_ceiling` | 1.0 (no upper limit; see §7.4) |
| nse · bias | `neutral_band` | 0.20 |
| nse · bias | `setup_threshold` | 0.35 (trigger rule; see §20.4) |
| nse · bias | `rearm_hysteresis` | 0 (off; see §20.1) |
| nse · flow | `window_seconds`, `trigger_score`, `hold_seconds` | 15, 0.25, 5 (see §18.4, §20.4) |
| nse · flow | `w_fut_book`, `w_fut_trades`, `w_options` | 0.4, 0.3, 0.3 |
| nse · trend, bullion · trend | `ema_fast`, `ema_slow`, `ema_k` | 9, 21, 8 |
| nse · trend, bullion · trend | `vwap_full_pct` | 0.3 |
| nse · trend, bullion · trend | `supertrend_period`, `supertrend_mult`, `supertrend_ramp_bars` | 20, 3.0, 3 |
| nse · oi | `pcr_strike_range`, `pcr_centre`, `pcr_full_dev` | 5, 1.0, 0.5 |
| nse · oi | `oi_change_strike_range` | 2 |
| nse · oi | `maxpain_drift_minutes`, `maxpain_full_steps` | 15, 2 |
| nse · premium | `premium_roc_minutes`, `premium_roc_full_spread` | 5, 20 |
| nse · premium | `iv_change_minutes`, `iv_full_change` | 15, 2.0 |
| nse · premium | `confirmation_minutes`, `confirmation_full_rise`, `divergence_score` | 5, 10, −0.5 |
| nse · signal | `signal_ttl_seconds` | 300 |
| nse · signal | `levels` | `atr` (or `pct`; see §20.2) |
| nse · signal | `atr_period`, `atr_stop_mult`, `reward_risk` | 25, 3, 1.5 |
| nse · signal | `atr_min_stop_pct`, `atr_max_stop_pct` | 8, 25 (% of the premium) |
| nse · signal | `target_pct`, `stop_pct` | +20, −15 (with `levels = pct`, or while the ATR warms up) |
| nse · signal | `expiry_points` (per index: target/stop) | NIFTY 40/20 |
| nse · signal | `outcome_horizon_minutes` | 30 (see §20.3) |
| nse · signal | `entry_mode` | `minute_close` (or `trigger`; see §20.4) |
| nse · signal | `max_spread_pct` | 1.0 (trigger rule) |
| nse · signal | `level_greeks` | delta (`all`: gamma and time decay too, §20.5) |
| nse · signal | `max_decay_pct`, `decay_minutes` | 0 (off), 30 (§20.5) |
| nse · signal | `last_signal_time`, `last_signal_time_expiry` | 15:30, 15:30 |
| nse · chain | `strike_window`, `recenter_strikes` | 8, 2 (the option chain's strikes either side of its centre, and how far spot moves before it re-centres; §17.1) |
| nse · paper | `square_off_time`, `square_off_before_close` | 15:25, 5 (the intraday day ends at the first, at the latest the second's minutes before the option stops trading, so 15:25 on an expiry day too; §28.1) |
| nse · paper | `lots` | 1 (the default; the signal card and a ticket can change it) |
| trade · hints | `target_share`, `stop_share` | 0.8, 0.6 (Book profit past this share of the way to the target; Cut loss past this share of the way to the stop; §28.5) |
| trade · hints | `giveback_share`, `giveback_min_share` | 0.5, 0.4 (Book profit after giving back this share of a best move that reached the second share of the way to the target) |
| trade · hints | `square_off_minutes` | 10 (in the last minutes before the square-off: book a profit, cut a loss the bias no longer backs) |
| trade · settlement | `margin_call_minutes` | 60 (after the next open, how long a margin call waits before carried futures are closed; §28.7) |
| trade · charges | `brokerage_per_order`, `sebi_per_crore`, `gst_pct`, `square_off_fee` | ₹20, ₹10, 18 %, ₹50 (every paper trade; §29.2) |
| trade · charges | `option_sale_tax_pct`, `option_exchange_pct`, `option_stamp_pct` | 0.15, 0.03553, 0.003 (% of the premium) |
| trade · charges | `exercise_tax_pct` | 0.15 (% of what an option held to its expiry pays; §28.7) |
| trade · charges | `future_sale_tax_pct`, `future_exchange_pct`, `future_stamp_pct` | 0.01, 0.0021, 0.002 (% of the future's value) |
| trade · share_charges | `delivery_brokerage`, `intraday_brokerage_pct`, `intraday_brokerage_max` | ₹20, 0.1 %, ₹20 (an order for shares; §30.1) |
| trade · share_charges | `delivery_tax_pct`, `intraday_sale_tax_pct`, `exchange_pct` | 0.1, 0.025, 0.00307 (% of the order's value) |
| trade · share_charges | `delivery_stamp_pct`, `intraday_stamp_pct`, `dp_charge` | 0.015, 0.003 (% of a purchase), ₹20 (each share sold from the account on a day) |
| trade · share_charges | `auction_penalty_pct` | 0.05 (% of what the auction costs; §30.3) |
| trade · share_charges | `pledge_fee` | ₹20 (each share bought with borrowed money on a day, and again when freed; §30.4) |
| trade · share_funding | `interest_per_day`, `interest_slab` | ₹20 a day for every ₹40,000 borrowed or a part of it (§30.4) |
| trade · share_funding | `loss_limit_pct`, `call_days` | 70 (% of the margin a loss may reach), 5 (trading days to meet a margin call; §30.4) |
| trade · share_auction | `over_close_pct` | 20 (% above the auction day's close; §30.3) |
| trade · share_events | `dividend_days`, `dividend_tax_pct`, `dividend_tax_above` | 30, 10 %, ₹10,000 (when a dividend arrives, and the tax held back; §30.2) |
| shares · orders | `default_quantity` | 1 (how many shares a ticket starts with; a share's lot, if that is more) |
| shares · orders | `last_intraday_entry`, `square_off_time` | 15:15, 15:20 (§30.1) |
| shares · sessions | `opening_market`, `opening_entry` | 5, 8 minutes from the start of the pre-open (§30.5) |
| shares · sessions | `closing_from`, `closing_market`, `closing_entry`, `closing_matched`, `post_close_from`, `post_close_until` | 1, 6, 8, 15, 20, 30 minutes from the close (§30.5) |
| shares · sessions | `closing_band_pct` | 3 % either side of the reference price |
| shares · chart | `ema_fast`, `ema_slow`, `day_fast`, `day_slow` | 9, 21 (minutes in the two averages on the minute chart), 20, 50 (days in the two on the daily chart; §27.7) |
| trade · bank | `opening_balance` | ₹25,00,000 (raising it deposits the difference, lowering it withdraws, §29.1) |
| bullion · bullion | `signals` | `on` (`off` = no bullion signals) |
| bullion · bullion | `entry_threshold`, `neutral_band`, `rearm_hysteresis` | 0.60, 0.20, 0 |
| bullion · bullion | `entry_ceiling` | 1.0 (no upper limit; see §7.4) |
| bullion · bullion | `signal_ttl_seconds`, `eval_offset_seconds` | 120, 10 |
| bullion · bullion | `first_signal_time`, `last_signal_time`, `square_off_time`, `square_off_before_close` | 09:00, 23:55, 23:58, 30 (the intraday day ends half an hour before MCX closes, so 23:25, or 23:00 while it closes at 23:30; §28.1) |
| bullion · bullion | `levels` | `atr` (or `pct`; see §25) |
| bullion · bullion | `atr_period`, `atr_stop_mult`, `reward_risk` | 25, 10, 2 |
| bullion · bullion | `atr_min_stop_pct`, `atr_max_stop_pct` | 0.4, 1.2 (% of the future's price) |
| bullion · bullion | `target_pct`, `stop_pct` | 1.00, 1.00 (% of the future's price; with `levels = pct`, or while the ATR warms up) |
| bullion · bullion | `gold_lots`, `goldm_lots`, `silver_lots`, `silverm_lots` | 1 each (default lots per contract; the signal card and a ticket can change them) |
| bullion · bullion | `event_pause_before_minutes`, `event_pause_after_minutes` | 15, 15 (the pause around each US data release, §25; both 0 = no pause) |
| bullion · bullion | `event_end_waiting`, `event_block_trades` | `off`, `off` (`on` ends a signal still waiting when a pause starts; `on` refuses opening a bullion paper trade during one, by hand or from a signal) |
| bullion · bullion | `gold_margin_pct`, `silver_margin_pct` | 10, 12 (% of value the paper bank holds as a future's margin, §29.3) |
| bullion · bullion | `delivery_days` | 3 (a contract's last trading days; a carried trade is closed on the trading day before them, §28.7) |
| bullion · bullion | `macro_weight` | 0.10 (other markets' share: USD/INR, the other metal and the metal's spot price) |
| bullion · bullion | `oi_weight`, `flow_weight`, `options_weight` | 0.15, 0.15, 0.15 (trend has what OI, flow, macro and the MCX options leave) |
| bullion · bullion | `option_roll_days`, `option_strike_window`, `option_recenter_strikes`, `option_pcr_strikes`, `option_window_minutes` | 2, 10, 3, 5, 30 (the MCX options read, §23.1, §24) |
| bullion · bullion | `option_pcr_full_change`, `option_wall_full_strikes`, `option_skew_full_pts` | 0.15, 2, 1.5 (the options votes' full strength) |
| bullion · bullion | `oi_window_minutes`, `oi_full_pct`, `oi_price_flat_pct`, `oi_unwind_factor` | 15, 0.50 %, 0.02 %, 0.5 |
| bullion · bullion | `flow_window_minutes`, `flow_trades_full`, `flow_book_minutes`, `flow_book_full`, `restore_max_gap_minutes` | 15, 0.50, 30, 0.20, 5 |
| core · news | `poll_seconds` | 900 (30–3600; display only, §11; applies at once, not at a minute close) |
| core · storage | `move_time` | empty (IST; when the days before today are moved to day files, §8.4; empty, the `move_market_data_time` setting applies, and nothing is stored; a change applies within five minutes, to a day not yet moved) |
| nse · factors | one value per factor of NIFTY's bias | `on`, except `iv_change`, `fii_activity` and `dii_activity`, which start `off` (§7.2; flipped in Config → Factors, not in the typed form) |
| bullion · factors | `gold`, `goldm`, `silver`, `silverm`: one value per factor of each contract's bias | `on` (flipped the same way) |

**Versions.** The database is the source of truth. Table
`config_versions` holds every saved set: `version` (1, 2, 3, …), `tag` (typed by the
trader, required, at most 60 characters), `created_ts`, `source` (`seed`, `edit` or
`revert`), `reverted_from` and `params_json` (every section, by name:
`{"core": …, "nse": …, "shares": …, "bullion": …, "trade": …}`). Versions are never changed or deleted, and the
highest one is in force. One history serves every app on the database: an app validates
its own sections and keeps the others as stored (`ParameterSet.others`), writing them back
unchanged on each save, so a save in the bullion app never touches NIFTY's values.

- **Start.** `ParameterService.load()` reads the highest version. A database with none
  takes version 1 from the app's seed files, `config/<section>/params.toml` in the home
  folder (tag "initial"); if one is needed and missing or invalid the app refuses to
  start. With a version stored, a file is read only for a section the version lacks (an
  app's first start on a database another app made: a version tagged `seed <section>`) or
  whose stored values the section's model refuses (a version from another build: the log
  says which fields, and the file's values are saved as a version tagged
  `file defaults: vN <section> no longer valid`). Editing a file otherwise changes nothing.
- **A version stored as one flat set.** A stored version without a `core` section holds its
  groups in one flat set. It is read through every installed module's `from_flat`: core
  takes `news`; the trades `hints` and `bank`; NIFTY its groups, the `macro` fields it reads
  and `factors.nifty`; the metals `bullion` with the spot vote's two `macro` fields, a copy
  of `trend` and of the `macro` fields they read, and their contracts' switches; the shares
  nothing, so their section takes its model's defaults. The first load saves the result as a
  version tagged `split per market`, with every installed module's section, so no value
  changes. The version list and a revert show such a version converted.
- **The trades' groups in core's section.** A stored version may hold `hints` and `bank` in
  its `core` section (`core:parameters/model.py:MOVED_FROM_CORE`). It is read with them in
  `trade`, and the first app to load it saves it so, as a version tagged `trade split out`.
  That holds for an app without trades too, which keeps them for the others. No value
  changes, and the version list shows none. A version that holds them in both keeps
  `trade`'s. A home's `config/core/params.toml` may hold the two groups as well: they seed
  the trades' section when `config/trade/params.toml` is missing, and are left out otherwise.
- **Names the models do not have.** A stored version may name values that no model has. The ones
  the models know of are dropped when it is read, so it loads: macro fields of a flat set and
  factor switches of any version (`RETIRED_MACRO`, `RETIRED_FACTORS` in
  `core:parameters/model.py`: a dollar index and US ETF votes), a flat cost per trade, BANKNIFTY's
  expiry points, one contract picked per metal, and a square-off margin shared by every market.
  One `lots` for all bullion becomes each contract's. A section with any other unknown name is
  refused, and comes from its file (above).
- **Edit.** `PUT /api/parameters` takes the values by section, validates each of the app's
  sections and saves them as the next version; a section left out keeps its values, and a
  section without `factors` keeps the switches in force. On failure it returns 422 with
  the field errors (named from the section, `nse.bias`) and nothing changes. A save with
  no change or without a tag is refused the same way.
- **A factor switch.** `PUT /api/parameters/factors/{scope}/{name}` (the scope an index or
  a contract, `NIFTY`, `GOLDM`) flips one switch as a version of its own, tagged
  `Factor NIFTY.pcr: off`; nothing is saved when it is already so (§7.2).
- **Revert.** `POST /api/parameters/versions/{n}/revert` saves version n's values as a new
  version (tag "Revert to vN" unless one is given), so history is only ever added to. It restores
  the sections of the app's own markets; the shared ones (`ParamSection.shared`: core's, with
  `news` and `storage`, and the trades', with `hints`, `settlement`, `charges`,
  `share_charges`, `share_auction`, `share_funding`, `share_events` and `bank`) only when the
  body's `shared` is set ("also restore shared settings", off by default). The sections of a
  market the app does not load, and a
  section version n lacks, keep their current values. A revert that would change nothing is
  refused like a save.
- **What a version changed.** Each version lists the sections whose values differ from
  the version before it (`ParameterService.changes`; the first version: every section it
  holds). A version stored as one flat set is compared as converted, so the split itself
  changes nothing.
- Each change publishes `ParametersChanged`, which sends the `parameters` frame.
- **Per database.** Live and synthetic data use separate database files (§3.1), so each has
  its own version history. The offline scoring tool replays into a fresh scratch
  database, seeded from the home folder's files with NIFTY's section from the file given
  with `--params` (`config/nse/params.toml` by default).
- **Signals.** `signals.config_version` references `config_versions(version)`: the
  version in force when the signal fired, for live and shadow signals alike. It is null
  for a signal stored without one.

**Application.** Each component takes its section as a callable (the market part's `params()`;
the trades' settings through `params().section(TradeParams)`), and the bias and signal
engines read it at the start of each minute-close evaluation, so a save takes effect at
the next minute, never mid-computation. The paper trades read theirs at every action, tick and
half-second pass, and the order flow once a second, so there a save applies at once. Open paper trades
keep the target/stop they were opened with until the trader changes them (§28.1). The chain-window parameters (`strike_window`,
`recenter_strikes`) are read at each tick of the index, so a save applies at the next one
(§17.1). `news.poll_seconds` applies as soon as it is saved: the poller re-reads it and the next
fetch falls due that long after the last one (at once, if that is past); a save never fetches
early. `storage.move_time` is read each time the app looks for finished days to move, every
five minutes (§8.4).

**Seed files.** The repository ships one file per section, `config/core/params.toml`,
`config/nse/params.toml`, `config/shares/params.toml`, `config/bullion/params.toml` and
`config/trade/params.toml`, with the defaults above, commented (a test checks each matches its
model). They supply a new database's first version and are what the tests and the scoring tool
start from.

## 4. Time, calendars and operating modes

*Package:* `core` (`core:clock.py`); MCX's clock is macro's (`macro:market/part.py`).

- `MarketClock` provides `now()` and `status()` ∈ `pre_open | live | closed | holiday` from IST
  time, a market's hours and its exchange's calendar (§4.1). The app's is its first market's
  (§2.2). The shares have one of their own (§27.2), and so does MCX, the markets' `mcx_clock`, with
  its own calendar and evening-only days (§22.2), all on the same time source.
- **Clock source.** `MarketClock` is injected everywhere market time is read (engine, paper
  manager, square-off timer, signal TTL). In live mode it reads the wall clock. In replay
  mode it is driven by the replayed tick timestamps (`DrivenClock`), so a session replayed at
  21:00 still sees "09:15–15:30" and the engine, cut-offs, and square-off behave exactly as they
  did live.
- **The wall clock** is read only through `core:clock.py:epoch_ms_now`, for what is this machine's
  own and no market's: when a tick arrived and the latency sums, the stamps of feed events and
  saved versions, how old a fetch is, the day of the disclaimer and of a sign-in, the backups, the
  move of finished days and the updates. `core:main.py` alone asks Python for the time, to start a
  replay's clock. No lint rule keeps market code to the injected clock; review does.
- **Whether the hours count.** Off its hours a market fires no signal and opens no paper trade (an
  order for shares waits for its day, §30.5), and the page says it is closed. The synthetic feed
  ticks around the clock, so there the hours are not enforced unless `enforce_signal_hours` says so
  (`core:config.py:hours_enforced`).
- Modes:
  - The app's first market (§2.2) gives these modes, the status pill and the banner: NSE in
    the full and NSE apps, the shares in the shares app, MCX in the bullion app (with the times
    below read as MCX's).
  - **live**: auth valid, market live → feed connected, engine running. The settings'
    connections are bound to their roles (§6.1); replay and synthetic stand in for the
    exchange feed alone.
  - **standby**: NSE closed, on holiday or in its pre-open → no index ticks expected; the UI
    shows the last known state under an amber "NSE market closed" (or holiday, or pre-open)
    banner, and a quiet index feed is not an outage. No index candles, chart bars or bias are
    made outside the session (§5.2); the bias meter keeps its last reading of the day. On the
    live feed the socket stays up around the clock, for MCX into the evening and with little to
    say after it. A replay is another start of the app, with `feed_provider=replay`.
  - **degraded**: market live but auth missing/expired or feed disconnected → banner with
    the reason; last-known data shown with greyed timestamps; bias still computed from
    whatever candles exist but shown greyed; no new signals; paper-trade entry and manual
    close refused (409); target/stop not evaluated until the first tick after resume
    (then marked `after_gap`); the square-off timer still fires and closes at the last
    known LTP marked `stale`. Entering and leaving degraded mode are recorded in
    `feed_events` with the gap duration. On the live feed, leaving it queues the repair
    of the minutes the gap carried forward (§5.3).
  - **not started**: the feed's start failed, or waits for a login → a banner says so and the app
    stays up. The next login tries again (§13.1); on the Analytics Token the app does, by itself
    (§13.4).
  - "Feed live" means connected and an **index-side** tick within
    `feed_live_max_tick_age_ms`: the indices and their chains, the market-wide keys of §18.3
    (SENSEX among them). MCX bullion, the currency futures and the shares on the same
    socket do not count (§22.2, §15.1, §27.2).
- **A new trading day starts a new session**: the login of a later day, or on the Analytics Token
  the app itself from 08:45, replaces the one before it (`core:app_state.py:AppState.start_session`,
  §13.1, §13.4), so that the day opens on its own instruments, expiries and candles.

### 4.1 Holidays and special sessions

A `MarketCalendar` (`core:clock.py`) holds the days an exchange differs from its usual ones:
shut all day, or trading from or to another time (MCX's evening alone on most NSE holidays, its
morning alone on 1 January). A weekend day with times of its own is a special session, such as
Diwali's. Each clock reads its calendar every time it is asked, so a change in the
broker's list counts at once, and a file changed by hand within half a minute
(`MarketDays.look_again`, from `core:main.py:watch_new_day`). One that cannot be read by then, such as
a line half typed, is an error in the log and leaves the calendar as it was.

A calendar is made of two lists (`core:market/days.py:MarketDays`):

- **The broker's list**, in `market_days`. On the live feed the exchange feed's connection serves
  it (`MarketDaySource`; Upstox's `/v2/market/holidays`, `upstox:market/holidays.py`), with no
  login. `AppState.refresh_market_days` asks for it before the feed starts (for 5 seconds at
  most), then hourly, or after 10 minutes when it failed. Upstox gives the current year alone, so
  a new list replaces the stored days of its own years only. The days it lists as bank holidays,
  on which NSE and MCX trade as usual, are kept under the exchange `BANKS`: nothing settles on
  them (§30.1).
- **The home's files**, `config/nse/nse-holidays.txt` and `config/macro/mcx-holidays.txt`, one
  day a line: `YYYY-MM-DD` (shut), `YYYY-MM-DD HH:MM` (opens then) or `YYYY-MM-DD HH:MM-HH:MM`.
  A line wins for its day, so it corrects the broker; one that disagrees on whether the exchange
  trades that day, from when or until when, is a warning in the log. The files serve alone where nothing was
  fetched.

`MarketClock.next_trading_day` is the first day after another that the exchange trades at all.
`settlement_day` is stricter, for shares: a weekday with the exchange's usual morning and the banks
open.

On a day with its own close, everything that follows the market's close follows that one: the
candles, the status, and the end of a paper trade's contract (§28.1), so its square-off. NIFTY
options then stop with the index, a few minutes early on a special session. The settings
`MCX_CLOSE` and `MARKET_CLOSE` are the usual ones. The tools read the same two lists; the NSE
currency futures' synthetic walk reads NSE's file alone.

### 4.2 One watch for each market's outages

Each market judges its feed on its own ticks against its own hours (the indices here, MCX in
§22.2, the shares in §27.2), with one rule: `core:market/gap_watch.py:GapWatch`. A market gives
its watch the clock, the age past which a tick is old, whether the connection is up, whether it is
in its hours, the `feed_events` kinds it declares (§12.1), and what to do when an outage starts and
when it ends. The watch names no market.

- **Fresh** is connected and a tick of the market within its age. The hours are not read: a market
  that ticks is fresh at any hour.
- **By the timer.** Every half second, in the market's hours: once ticks have flowed, a feed that
  is no longer fresh starts an outage, from its last tick (`…_gap_start`), and the next pass that
  finds it fresh ends it (`…_gap_end`, with its length).
- **By the next tick.** A silence no timer pass fell inside (a fast replay, a loop that stalled) is
  seen when the tick that ends it arrives more than the age after the one before: start and end at
  once, logged as one row (`feed_gap`, `bullion_gap`, `share_gap`). Both ticks are in the market's
  hours: the price a broker sends when a contract is subscribed, before the open, and the day's
  first trade have no silence between them.
- **At its start** the market marks its open trades, so each one's next fill is `after_gap`; on
  the tick path this is done before anything can fill on that tick. **At its end** the minutes
  between are put back (§5.3; the shares ask again for the open share's minutes).
- **Out of hours** silence is no outage. One in progress ends with the hours (`market_closed`),
  with nothing to put back, and the next hours start over: quiet before their first tick is no
  outage either.

---

# Part II. Core

## 5. Session, tick bus and candles

*Package:* `core` (`core:market/session.py`, `core:feed/bus.py`, `core:store/ticks.py`,
`core:market/candles.py`, `core:market/chart_bars.py`, `core:market/gap_backfill.py`).

A `Session` is one day's run of the app: its connections, its markets' parts and its background
tasks. How it loads the parts, and what becomes of one that does not load, is in §2.2.

- **Its start** loads the parts, puts the chart's bars on the tick bus and begins reading the day's
  back (§12.3), opens the connections and then starts the tasks, so no tick comes before
  everything that reads it is in place. Within a day a second `start` does nothing. One that
  fails is taken back whole (tasks, sockets, and what it put on the bus and the listener lists), so
  it can simply be tried again.
- **Its housekeeping** runs every half second: the tick stores are written, every market's quiet
  minutes and the chart's bars are closed, the markets' timers and gap watches run (§4.2), the
  connections get their upkeep (§6.1), the health is published when something the banner shows
  has changed, and once a minute the latency is stored (§12.5). Each step stands alone: one that
  fails is logged and the others run.
- **Its stop** cancels the tasks, closes the sockets and writes what is still buffered.
- **A new day** gets a session of its own (`Session.fresh`), on the first login of that day (§13.1)
  or, with a token that lasts, by itself (§13.4). The old one is stopped, and the pages follow the
  new one (`SessionReplaced`, §9.2).

### 5.1 Tick bus and store

- `TickBus` is a synchronous fan-out: each `StampedTick` (the tick, its ingest time and the name of
  the connection it came on) is handed to every subscriber in turn. The session is the first
  (prices, recording, latency); the others are the WebSocket hub, the raw tap (§9.3), what each
  market's part puts on it (the option chains, a watched next expiry's among them, candles, the
  pre-open, order flow, the outcome tracker, paper trades, the macro, share, bullion and world
  trackers) and the chart's bars. Subscribers must not block; one that raises is logged and the
  others still get the tick.
- A tick store (`core:store/ticks.py:TickStore`) buffers inserts and writes them in one transaction,
  when 500 are waiting and at each half-second housekeeping pass. There is one per table: `ticks`,
  `bullion_ticks` (§22.2) and `share_ticks` (§27.4), chosen by the key's segment (`table_for`). What
  the feed repeats on every tick is stored only when it changes for a key: the previous close, an
  option's gamma, theta, vega and rho (the four together; its delta is on every tick), and for a
  share the feed's day candle. Nothing is recorded in replay, nor a tick a market keeps for the page
  alone (`MarketPart.unrecorded`).

### 5.2 Candle builder

- Per instrument, aggregates ticks into 1-minute OHLCV candles keyed by
  `floor(ts / 60_000)`. Volume per candle is the delta of cumulative day volume.
- On minute boundary (driven by the exchange timestamp, not wall clock, with a 2 s
  wall-clock fallback when ticks are sparse), the candle is closed, persisted to
  `candles_1m`, and handed to the builder's close listeners (the bias engine and the
  session's candle listeners).
- Gaps (no ticks in a minute) produce a carry-forward candle (O=H=L=C=prev close, V=0)
  flagged `synthetic=True`, so indicator windows stay aligned. They are made when the next
  tick arrives, whether the minute before the gap was closed by a tick or by the fallback,
  so a live day and its replay close the same minutes. They are made only within one IST
  day and never from backfilled candles. A tick for a minute that is already closed is
  dropped.
- After a feed gap, `fill(key, candles)` puts fetched minutes in (§5.3): a fetched candle
  replaces a closed carried-forward one of its minute, or is added after the last closed
  candle when the gap's minutes were never made. It never touches a live candle, the
  candle in progress or anything from its minute on, or a minute outside the session. Its
  volume goes into the VWAP, the newest filled candle is the one a later gap is carried
  from, and no listener fires.
- **The NSE session.** The index builder is given NSE hours (`MarketClock.in_session`,
  where hours are enforced: live and replay, not the synthetic feed). For a minute outside
  `[open, close)` on a trading day, including the pre-open, it opens no candle, fills no
  gap and seeds no backfilled candle.
  - A tick outside the session still closes the candle in progress and still moves the
    volume and quote state. It also carries the last candle over any quiet minutes left
    before the close, as an in-session tick would have, so a feed silent from 15:25 has
    no hole when the next tick is the snapshot after 15:30. It never carries past the
    close.
  - The session's last minute (15:29) closes as usual, on the next tick or the 2 s
    fallback.
  - So the snapshot of every key that Upstox sends when the app subscribes again after
    the close (a restart, a reconnect) makes no evening candles. Nor, with no spot
    closes, does it make NSE bias rows (§7.2). Signals were already held by their time
    gates.
  - The chart's 10 s and 30 s bars keep the same hours for index keys (`ChartBars`
    `session`). A metal's builders keep MCX's own rules.
- On each tick the candle builder runs after the chain manager (§18.1), so on a tick that
  opens a new minute the chain has closed its minute before the bias reads it.
- VWAP is maintained on the futures stream from session open, over its closed and
  backfilled candles: `Σ(close × volume) / Σ volume`.
- **Chart intervals.** The chart can also be drawn at 10 s, 30 s and 5 m
  (`core:market/chart_bars.py:ChartBars`). Display only: the bias, signals and paper trades read the
  1-minute candles alone. Each chart is a name with a price key and a volume key: an index's spot
  and its near future, a metal's near future for both, or a spot symbol's quote for both (`XAUUSD`;
  it has no volume). 10 s and 30 s bars come from a `CandleBuilder` of that bar size (`bar_ms`),
  with gaps, flush and sides as above, but per bar. The session feeds them from the tick bus,
  whichever markets the app has, for those keys only (never the index builder). They keep a full MCX
  day (5,400 and 1,800 bars) and are flushed with the others. At start (not in replay) today's
  stored ticks from `ticks` and `bullion_ticks` go through them without sending frames, so a restart
  keeps the day's bars; they are read in beside the app, which does not wait for them (§12.3). 5 m
  bars are the 1-minute candles grouped (`core:indicators/chart.py:aggregate`; a bar is synthetic
  only if every minute was, sides summed where all minutes have them), whole blocks only. One is
  sent when the fifth minute closes. The lines are worked out over each interval's bars with the
  same functions and parameters (`overlay_series`; periods count bars, so a 9-bar EMA is 90 s at 10
  s). An index's VWAP comes from its future's bars, a metal's from its own, at the latest volume bar
  at or before each price bar. The bars still open are shown too (`ChartBars.forming`): at 10 s and
  30 s each builder's bar in progress, at 1 m the minute in progress (from the index or the metal's
  own 1-minute builder), at 5 m its block's closed minutes plus that minute; price and volume both.
  The hub sends them every 5 s, when any has moved (`chart_forming`). Their lines are not worked
  out: the lines stop at the last closed bar.
- **Net volume.** Upstox does not say which side started a trade, so each
  tick's volume change is signed (`trade_side`): at or above the ask as it stood before the
  tick is a buy; at or below the bid, a sell; in between, the **tick rule** (up from the
  last trade is a buy, down a sell, unchanged keeps the last side). Each candle keeps
  `buy_volume` and `sell_volume`; `None` where there is no side information (an index has no
  volume; backfilled minutes come from the candle API without trades). On a recorded day
  the quote rule alone classified 85 % of NIFTY futures volume; the
  tick rule covers the rest. A volume jump after more than 30 s with no tick
  (`SIDE_GAP_MS`) is every trade the gap hid, not one trade, so it is counted in the
  volume but not signed. For the indices it is display only; the bullion bias reads it
  (`net_volume`, §24). The order-flow score (§18.4) signs trades its own way, over
  seconds.

### 5.3 Late start and backfill

At every start on the live feed with a login, before or after the open, NIFTY's part asks the
broker for the day so far (`NseMarket._backfill`): the four requests of an index go together.

1. **Candles.** Today's 1-minute candles of the spot and the near future, from the intraday candle
   API, are stored and seed the candle builder, so the EMAs, VWAP and supertrend have history. A
   fetch that fails falls back to the day's stored `candles_1m`.
2. **Opening OI.** The option chain's REST snapshot gives each contract its OI as it stands and
   the previous close's (`OptionSnapshot.prev_oi`), which is the opening OI the day's changes are
   measured from (`nse:market/chain.py:apply_baseline`). A contract the snapshot gives none for
   takes the first OI the feed sends as its opening one, and the chain's `oi_baseline` reads
   `partial` until every contract in the window has the close's, then `session_open` (§18.1).
   Strikes that enter on a re-centre, and a next expiry's chain when it opens (§17.3), get theirs
   the same way at that moment. When that read fails, or there is no login to ask with, the chain
   reads `partial` and the poll below reads it.
3. **The year's range.** One year of daily candles of the index
   (`GET /v3/historical-candle/{key}/days/1/{to_date}/{from_date}`, from 365 days ago to
   yesterday) gives the highest high and lowest low before today (§18.3). When it fails the
   52-week fields stay empty; nothing else depends on them.

What came of each is one `backfill` row in `feed_events`: the candles, the contracts with an
opening OI, and the range.

**The opening OI is read again at the open** (`nse:market/part.py:NseMarket._opening_oi_poll`).
Upstox's previous OI is the exchange's settled one, and rolls on to the last close only shortly
before the open (seen between 09:08 and 09:12). A start before that reads the close before last's,
which would count a whole session's change as today's. So on a trading day, once the market has
opened, every chain's opening OI is read afresh, a watched next expiry's too; a read that fails is
tried again every 5 s. A start after the open has read the right one already and asks again
only if that read failed. So it goes for the rest of the day: strikes that enter and miss their
opening OI make it due again (`_baseline_new_strikes`), even while the poll is reading, and every
chain's is then read once more. Without a login nothing is asked until there is one.

**After a feed gap** (`core:market/gap_backfill.py`, the live feed only). While the socket is down,
each quiet minute becomes a carried-forward candle (§5.2), or, for a key that has not
ticked since, no candle yet. When a gap ends, the `Session` queues a repair on its
`GapQueue`, and each market says what the gap repairs (`MarketPart.gap_builders`): an NSE
gap (`feed_gap_end`, or a silence seen on the next tick, §4.2) repairs the index spot and
future, an MCX gap (`bullion_gap_end`, or one seen on a tick) the four bullion contracts' near
months, and either repairs macro's contracts (the currency, crude and its own copy of the
metals' near futures, §15.1), which share the socket. A gap in the shares queues no repair: the
minutes fetched for a share are marked out of date and asked for again (§27.2). The world prices'
connections fetch the minutes they missed themselves on reconnecting (§14.2, §23.4).
- The repair waits 5 s (so the candle API has the gap's last minute), then, for each key
  with a carried-forward or missing minute in the gap, fetches today's 1-minute candles
  (the intraday call of step 1) and puts those minutes in with `CandleBuilder.fill`. A
  minute Upstox has no candle for (nothing traded) stays carried forward. Keys still
  missing a minute are tried once more 60 s later.
- One repair per exchange at a time; a gap that ends while one is queued widens it, and
  one that ends while a repair runs is repaired after it. A gap shorter than a minute
  carried nothing forward and queues nothing.
- The repaired index and bullion minutes replace their `candles_1m` rows (macro's candles are
  not stored). The index chart's EMA and Supertrend points are redrawn from the gap's first
  minute on, each keeping its VWAP (`BiasEngine.redraw`).
- Each repair writes a `gap_backfill` row to `feed_events` (`nse:` or `mcx:`, minutes put
  in per group, keys that failed or are still missing) and publishes `CandlesRepaired`, on
  which every open page gets a fresh `hello` (§9.2).
- **The minutes a gap left fire nothing.** The first tick after an outage closes every
  minute missed, one after another, and each gets its bias, stored as any other. None of
  them fires, reverses or sets up a signal (§20.1 for NIFTY, §25 for bullion): the feed was
  silent through them, and their prices are the last one seen before the outage.
- What was stored at the time stays: the biases of the gap's minutes, the 10 s
  and 30 s chart bars and the raw ticks (nothing below a minute can be fetched, so a replay
  of the day shows the carried-forward minutes). Option OI is a running total, so only the
  per-minute change across the gap is missing; nothing is fetched for it.
- Replay and the synthetic feed have no candle API and repair nothing.

## 6. Connections and stand-in feeds

*Package:* `core` (`core:connections/`, `core:feed/`); each connector implements a
connection (§13, §14).

### 6.1 Provider interface and connections

```python
class MarketDataProvider(Protocol):
    async def connect(self) -> None
    async def subscribe(self, keys: list[str]) -> None
    async def unsubscribe(self, keys: list[str]) -> None
    def ticks(self) -> AsyncIterator[Tick]
    async def close(self) -> None
    def health(self) -> FeedHealth
```

```python
@dataclass(frozen=True)
class Tick:
    key: str              # instrument_key
    ts: int               # exchange timestamp, epoch ms
    ltp: float
    volume: int | None    # cumulative day volume
    oi: int | None
    bid: float | None
    ask: float | None
    iv: float | None      # if the feed provides it; a fraction (0.22 is 22 %), as Upstox sends it
    delta: float | None   # if the feed provides it
    close_prev: float | None
    # order flow (§18.4)
    bid_qty, ask_qty, bid_qty5, ask_qty5, tbq, tsq: int | None
    atp: float | None; ltq: int | None
    # an option's other greeks (§18.2)
    gamma, theta, vega, rho: float | None
    # the feed's day candle, sent for MCX futures (§22.1)
    day_open, day_high, day_low: float | None
    # the book's five levels, best first: (bid, quantity, ask, quantity); shares only (§27.2)
    depth: tuple[Level, ...] | None
    # a share's opening or closing auction, sent while one is on (§30.5): the price it would
    # trade at, how many shares, and what its price limits are reckoned from
    iep: float | None; ieq: int | None; ref_price: float | None
```

A field that is None was not sent: its value is unchanged. The auction's three are the
exception: None there means no auction is on.

`FeedHealth` holds `state` (`connecting`, `connected` or `disconnected`), `last_tick_ts`,
`reconnects`, `subscribed`, `provider` and `limited` (the broker refused the socket: too
many open, its connection limit). Each provider also has a `name`.

**Connections** (`core:connections/`: `sources.py` what a market may ask for, `connector.py` what a
connector declares, `hub.py`, `stand_in.py`). A connection is infrastructure that markets
share; a market owns the keys it asks for, never the connection.

- A connector package implements `Connection`: a `name` and a `label` (how the evidence and the page
  name its prices' source), `auth_state()` (`missing`, `valid`, `expired`, `refused`,
  `not_required` or `not_configured`), `login_kind()` (`daily`, or `token` for one that lasts, §13.4), `open_stream()`
  (a `MarketDataProvider`, or None while it cannot open, such as without credentials),
  `housekeeping(now_ms)` (periodic upkeep such as a token refresh; its result says whether the
  stream must open again) and `close()`. It also serves capabilities, each a protocol in core's
  types (no broker JSON, URL or token crosses): `InstrumentSource` (the day's instruments by
  `InstrumentRequest`, segment and names; the kept files for replay and research), `CandleSource`
  (today's minutes, a past day's or days', the one-year range), `DailyCandleSource` (a span of days,
  a candle each), `QuoteSource` (`ltp`, full `Quote`), `OptionChainSource` (`OptionSnapshot` per
  leg), `ExpiredOptionSource` (an expired expiry's contracts, and their minutes with open interest,
  §17.5), `NewsSource`, `InstitutionSource` (FII and DII figures, §18.6) and `LoginState`.
  `MarketDaySource` (the exchanges' holidays and special sessions, §4.1) and `ShareMargins` (the
  margin of an intraday order in each share, and of a purchase with borrowed money, §27.5) need no
  login; `CompanyEventSource` (a share's dividends, bonuses and splits, §30.2) does. `ExchangeRest`
  is all of these but `MarketDaySource`, which is asked for by itself. A spot connection may also be
  a `SpotHistory`: its first connect's minutes and previous close, and a reconnect's missing
  minutes, as core `Candle`s. A `FuturesSource` finds the contract to read for each metal
  (`front_contracts`, §23.4).
- Connectors declare themselves in the `tradedisha.connectors` entry-point group
  (`ConnectorDeclaration`: how to open one, its settings model (§3.1), its routers and which
  of their paths need no sign-in (`open_paths`, §9.6), the latency hops and the kinds of feed
  event it writes (§12), the names of the files it downloads into the data folder
  (`data_files`, §8.5), and offline history and instrument sources for the tools).
  `build_state` opens the connection of each connector the app names, which uses no network:
  a connection logs in, fetches or streams only when it is asked to.
- Markets ask for a **role**: `exchange_feed` (NSE, MCX and NCD keys, the shares' `NSE_EQ` among
  them), `spot_metals` (XAUUSD, XAGUSD; optional) or `metal_futures` (the world's gold and silver
  futures; optional). The settings bind each role to a connector (`exchange_feed = "upstox"`,
  `spot_metals = "ctrader"`, `metal_futures = "coinbase"`, §3.1).
- `ConnectionHub` is the session's view of them. Each market's starting keys are wanted under
  an owner's name (`nse`, and `nse_next` for the next expiry's watch; `shares`; `bullion`,
  `bullion_options`, `world`, `world_futures`; `macro`; and `nse_held` / `bullion_held` for
  the contracts of open trades, so a chain that re-centres away from one keeps its prices),
  counted per connection, so a key two markets want (the gold near future, in bullion and macro)
  is subscribed once and dropped only when neither wants it; later changes (a re-centre, the next
  expiry's watch) go through `change(owner, role, add, remove)`. `open()` opens each bound
  connection something is wanted on (its upkeep first), subscribes, and pumps its ticks onto the
  one tick bus; a stream that ends (a replay's) is reported, and only the exchange feed's end
  sets `feed_ended`. `restart(name)` opens a stream again on the same keys. One connection's
  restarts and its stop go one after the other, so two saves in quick succession leave one stream
  open, and once the hub is closed a restart still waiting opens nothing. The half-second
  housekeeping runs each bound connection's upkeep in the background, and a refreshed token
  reopens that stream. `health()` is per connection: its stream's state (`idle` while none is
  open), subscribed keys, reconnects, `limited` and its login.
- Replay and synthetic are one `StandIn` stream bound to `exchange_feed` alone: it plays
  once and needs no login (`not_required`). A replay plays the recorded spot and world
  futures ticks (`CT|`, `CB|`, in `bullion_ticks`) on that one stream; the synthetic feed
  walks neither.

### 6.2 Synthetic provider

`core:feed/synthetic.py`: a seeded random walk for development and tests; nothing in it
models the market. Each underlying is a `SyntheticUniverse`. An index has a spot that walks,
a future at a small basis and every listed option of its expiry and of the one after it (so
a re-centre and the next expiry's chain can subscribe), priced from intrinsic value plus a
time value that shrinks with moneyness; its IV is a fraction, as the live feed sends it, and
its greeks (§18.2) are Black-76's at that IV with five days left, whatever the expiry. A
market with no spot (an MCX metal, a currency, crude) walks on its near future; its other
futures (the next month, the mini) follow at a carry of 0.5 % a month, and for bullion the
futures carry open interest and the options are attached. With `synthetic_mcx` the contracts
are generated, not read from the MCX file: GOLD, SILVER, CRUDEOIL and USD/INR
(`macro:instruments/synthetic_master.py`), GOLDM, SILVERM and the GOLD and SILVER options
(`bullion:instruments/synthetic_master.py`), three months of each future, on MCX's expiry rules
(GOLD, SILVER and GOLDM on the 5th of their listed months, GOLDM's being every month; crude on the
19th; SILVERM, USD/INR and the options on the month's last business day) with the same key shapes
as the live file. A key held by two markets has one
walk: each market adds its walks in the app's order and skips keys already walked, so the
metals' near futures are bullion's walk in the full app and macro's in the nse app. A share walks
alone, on its own price step, with five levels of book and its day so far (§27.1 says which), and
acts out its opening and closing auctions where its sessions are given (§30.5). Where
hours are enforced the MCX keys tick only while MCX is open and USD/INR only 09:00–17:00 on
NSE days; otherwise everything ticks at any hour. Synthetic bullion has no start quote and
no one-year range, so those read "—".

### 6.3 Replay provider

- `core:feed/replay.py` reads a day's recorded ticks and emits them in timestamp order at `speed` ×
  real-time (or as fast as possible when `speed = 0`), setting the driven market clock from each
  tick. Used by tests, after-hours demos, and fault injection: it can be told to drop (withhold)
  time ranges (`replay_drop`); the clock still moves through one, so it reads as a silent feed. Once
  keys are subscribed, only theirs are played. With `replay_from` (HH:MM, IST) the hours before that
  time are played flat out and the rest at the replay's speed: every tick is played, so the bias,
  the signals and the trades stand as they did by then. With `replay_follow`, the path of a database
  another app on the machine is recording into, the replay is of today and goes on: what is recorded
  is played flat out up to a mark in each table, then the rows after it are read four times a second
  (`TickStore.read_new`) and played as they come, until the day is over. The clock is then the wall
  clock's, 1.5 s behind, so that a minute is not closed before its last ticks are read. The
  session's tick stores are that database's, on a read-only connection (`Session.recorded_ticks`);
  nothing is written there, and nothing recorded here. A column that database's table lacks reads as
  None. Before the day's first index tick, the last price of an earlier day picks the strikes. What
  the other app put back over REST after an outage is candles, not ticks, so a replay of such a day
  has its gaps.
- A replay plays the tables of the app's markets, merged by time: NSE's `ticks`, and the
  side markets' `bullion_ticks` (MCX, currency, crude and the recorded `CT|` and `CB|` world prices)
  with `replay_bullion`, which the bullion app, having no market on `ticks`, always does
  (`MarketPart.table`, `Session.replays_side_markets`), and the shares' `share_ticks` with
  `replay_shares`, which the shares app always does. The bullion desk runs on them
  (§25). Without `replay_date` the day is the latest recorded in the first market's table:
  `ticks` in the full and NSE apps, `share_ticks` in the shares app, `bullion_ticks` in the bullion
  app.
- The contracts are the recorded day's, from the instrument file kept for it (§16.1). Without one:
  - **a recording of the synthetic feed** has the options, futures and shares that feed made up on
    that day, worked out again for it. It is told by its keys: one of them ticked that day;
  - **any other recording** has contracts nobody can name, as a tick carries a key alone. NIFTY's
    index is replayed and its chain and future are the made-up ones, which get no price, so there are
    no signals. No share is replayed (`SharesMarket.unlisted`; `GET /shares` has the reason).
    The log warns, and the banner's code is `no_instruments` (§10.2): in the full and NSE apps
    NIFTY's (`NseMarket.contracts_unknown`), before the market's hours and after an outage; in the
    shares app theirs, before anything else;
  - **the metals**, whose file is MCX's, are not replayed, and the log says so. In the bullion app the
    banner does too (`BullionMarket.contracts_unknown`), before anything else.

  NIFTY's first strikes are picked by the day's first index tick, else the last price of an earlier
  day, else the synthetic feed's; the contracts are the day's own in each case.

### 6.4 Between two connections

A connector's stream keeps its own loop, as each has its own handshake. What it does between two
connections is the same for all (`core:feed/reconnect.py`): it closes the socket it is leaving,
whatever became of it (`close_quietly`), and waits before the next attempt (`Backoff`). The wait
doubles from 1 s up to the stream's cap (30 s for the exchange feed, 60 s for the spot and world
prices) and starts again at 1 s once a price arrives. A frame without a price is no reason to
start again: a server that greets every socket and then drops it would be asked every second.

## 7. Bias and signal foundations

*Package:* `core` (`core:engine/evidence.py`, `core:engine/aggregator.py`,
`core:engine/bias_common.py`, `core:engine/signal_common.py`); each market's engines build
on them (§19–21, §24–26).

### 7.1 Indicator results and evidence

All indicators are pure functions `f(inputs) -> IndicatorResult`:

```python
@dataclass(frozen=True)
class IndicatorResult:
    name: str
    group: Literal["trend", "oi", "premium", "flow", "macro", "options"]
    score: float            # clamped to [-1, +1] on construction; +bullish / −bearish
    note: str               # one-line human reason, e.g. "EMA9 above EMA21 by 0.12%"
    quality: Literal["ok", "warming", "partial", "info"] = "ok"
    value: dict[str, float] # raw numbers shown in the evidence table
    info: EvidenceInfo | None  # where the data comes from; filled in by the engines

@dataclass(frozen=True)
class EvidenceInfo:
    source: str             # instrument and feed, e.g. "USDINR FUT 29 DEC 26 · Upstox market feed"
    hours: str              # when that market trades, e.g. "09:00 to 17:00 IST"
    data_from: int | None   # first and last minute of data the reading had (epoch ms)
    data_to: int | None
    last_tick_ts: int | None
```

**Evidence info.** The engines attach an `EvidenceInfo` to each result that did not bring its own
(`core:engine/evidence.py:with_info`): the index engine from its spot and future candles and the
option chain (its snapshot minutes and last update), the bullion engine from the metal's candles and
per-minute book, and the other metal's candles for `peer_metal`. The macro and spot rows bring
theirs from the session (`macro:market/tracker.py:build_info`, `WorldTracker.info`), which knows
those contracts; GIFT Nifty's names its two readings, the FII and DII rows the session their figures
are of, and the MCX options' the series, the strikes and the minutes read. Hours come from
`MarketClock.hours_text()` (NSE, MCX), 09:00 to 17:00 IST for the currency futures, spot's "about 23
hours a day" and the world futures' "around the clock" (`bullion:market/world.py:WORLD_HOURS`,
`FUTURES_HOURS`). The info is stored in the breakdown and sent as `IndicatorOut.info`; a stored row
without one shows none.

`quality != ok` indicators are shown greyed and contribute 0 until they have enough data.
`info` is shown for context and never scored (silver in the index macro group; GIFT Nifty
outside its window). `flow` and `options` (the MCX options) are weighted only in the bullion
bias (§24); `macro` in both.

### 7.2 Aggregation and factor switches

```
group_score = mean(score of indicators with quality == ok in group)   # 0 if none
bias        = Σ weight_g · group_score_g                               # ∈ [-1, 1]
strength    = round(|bias| · 100)
label       = Bullish if bias ≥ neutral_band, Bearish if bias ≤ −neutral_band, else Neutral
```

Groups: trend, OI, premium and macro (§15.2), and `flow`, which only the bullion bias weighs
(§24; the index reads order flow at the trigger, §18.4) and the index gives 0. `weights.macro`
is carved out first and the other three keep their proportions in the rest
(`nse:parameters.py:effective_group_weights`): 0.45 / 0.27 / 0.18 / 0.10 by default. On expiry
day the OI cut is spread over trend, premium and macro in proportion. **If no macro indicator is
`ok`** (no live feed, the currency market shut after 17:00, a window still filling), the macro
share goes back to the other groups in proportion, so the bias is exactly the three-group one.
An `info` reading (silver) is shown with weight 0. The groups that give their share back when
idle are an argument of `aggregate()`: macro for the indices (`INDEX_IDLE`), OI, flow, macro and
the MCX options for bullion (`BULLION_IDLE`). So are the group weights and the neutral band:
`aggregate()` (core) knows no market's parameters, and each bias engine passes its own.

**Factor switches.** Each factor of each index's and metal's bias can be switched off. All are on
by default but NIFTY's `iv_change` (§19.3), `fii_activity` and `dii_activity` (§19.5). The switches
are parameters in each market's section: `nse.factors`, and `bullion.factors.gold`, `.goldm`,
`.silver` and `.silverm` (each bullion contract its own), one `"on"`/`"off"` value per factor
(`NiftyFactors`, from `IndexFactors` with `gift_nifty`, `fii_activity` and `dii_activity`;
`BullionFactors` in `MetalFactors`; a test keeps the names equal to what the engines emit). A
section declares where each scope's switches sit (`ParamSection.factor_scopes`: NIFTY → `factors`,
GOLD → `factors.gold`). They are flipped only in the Config drawer's **Factors** tab (§10.2), and
each flip is saved at once as its own version tagged `Factor NIFTY.pcr: off`
(`ParameterService.set_factor`, `PUT /api/parameters/factors/{scope}/{name}` `{enabled}`; no
version when already so). The typed editor does not list them (`describe()` skips each section's
`factors`) and a typed save keeps the switches in force. The Evidence panel shows each factor's
switch read only. Each engine reads its switches at its evaluation (`switched_off(p.factors)` for
NIFTY, `p.factors.off_for(metal)` for a metal) and passes them to `aggregate()` as `off`, with its
market's group weights and neutral band: such a factor is still worked out and shown, but has
weight and contribution 0 and is left out of its group's score, so the group's other live members
share its weight. A group whose every member is off gives its share back to the others in
proportion, whatever `idle_groups` says. Each contribution carries `enabled`, stored in every
breakdown. Like any parameter, a flip applies from the next evaluation, never mid-minute; signals
record it through `config_version`, Revert brings switches back, and `nse:tools/score.py --params`
replays with a trial NIFTY file's switches.

At every minute close each engine hands a `BiasComputed(index, minute_ts, bias, overlays)` to the
session's bias listeners (`Session.on_bias`: the hub, and NIFTY's signal engines and paper trades;
`BullionDesk` runs bullion's own engines on it, §25) and stores it in
`bias_minutes` (`core:engine/bias_common.py:BiasStore`; a minute worked out again replaces its
row). `bias` is the aggregate (`Bias`: the value, label, strength, the group scores and effective
weights and each indicator's `Contribution`); `overlays` are the chart's lines at that minute.
The stored `breakdown_json` holds the group scores, the effective group weights, `is_expiry_day`
and each `IndicatorResult` with its weight, contribution and `enabled`.

### 7.3 Signal content

```python
class Signal:                       # core:engine/signal_common.py; table `signals`
    id, index                       # NIFTY, or GOLD / GOLDM / SILVER / SILVERM (§25)
    minute_ts, ts_fired             # the minute evaluated; the moment it fired
    direction: BUY_CE | BUY_PE | BUY_FUT | SELL_FUT
    instrument_key, trading_symbol, strike, expiry
    lot_size                        # bullion: rupees per point per lot
    entry_price                     # option LTP (or ask, trigger rule); future's LTP (bullion)
    target_price, stop_price        # as fired; never changed
    target_basis                    # "pct" | "atr" | "points"
    target_points, stop_points, delta_used   # atr and expiry day: index points and delta,
                                             # or a future's rupees (no delta)
    bias, strength, breakdown_json
    expires_at                      # ts_fired + signal_ttl_seconds
    status: active | traded | lapsed | reversed; status_ts
    entry_ask, spread_pct           # at firing: the ask, or the bid for SELL_FUT; the spread
    entry_mode: minute_close | trigger; shadow: bool; flow_score
    config_version                  # parameters in force when it fired
    gamma_used, decay_used          # counted in target and stop beside delta (§20.5), else None
    above_ceiling: bool             # fired above the entry ceiling (§7.4); `shadow` is set too
```

The API adds `outcome` (§20.3), `trade` (§26.1) and, while the signal is active, `live` = {ltp,
target, stop, and an option's delta and theta} (§20.2).

### 7.4 The entry range

*Package:* each market's engine (`nse:engine/signals.py`, `bullion:engine/signals.py`), on its
own parameters.

A signal fires only with |bias| inside a range: from the market's `entry_threshold` up to its
`entry_ceiling`, both ends included. The ceiling is 1 by default, which a bias never exceeds, so
there is no upper limit until one is set. NIFTY's is `bias.entry_ceiling` and the metals'
`bullion.entry_ceiling`, one for all four contracts. A ceiling below its threshold is refused.

- **Why a ceiling.** The strongest reading is not always the best entry: every trend vote is at
  its limit when the price has already run. Whether that helps or hurts differs by market
  ([research.md](research.md), Part 2), so each has its own.
- **Above the ceiling nothing is offered.** The gate reads `above_ceiling`. NIFTY's trigger rule
  sets no side up either. A signal already active is not ended by the bias climbing past the
  ceiling: only a lapse, a reversal or a trade ends it.
- **What the ceiling holds back is still recorded.** Beside each market's engine runs another of
  the same class, on the same bias (and, for NIFTY, the same order flow and the live entry
  rule), which fires only above the ceiling: `NseMarket.ceiling_signals`,
  `BullionDesk.ceiling_signals`. Its signals have the real levels, lapse and reversal, and are
  stored with `above_ceiling = 1` and `shadow = 1`. So NIFTY's are scored
  (§20.3), and all are listed greyed and
  tagged "over limit" in "Signals today", never the active signal, and cannot be paper-traded
  (409). With the ceiling at 1 that engine never fires.

## 8. Persistence

*Package:* `core` (`core:store/`); each package owns its tables.

### 8.1 SQLite and the schemas

One shared `sqlite3` connection in autocommit mode with WAL; tick inserts are batched. All
timestamps epoch ms UTC.

**Two files** (`core:store/db.py`). The database is the books and, beside them, what was
recorded:

- **The books** are the file `db_path` names: what was decided and traded (signals and their
  outcomes, trades, orders, lots, the bank), the parameters, the users, the logins and
  `schema_versions`. They are small, cannot be made again, and are what is backed up (§8.3).
- **The recorded file** is `<name>.recorded.sqlite` beside it (`live.recorded.sqlite` for
  `live.sqlite`), attached to the same connection as `recorded`: what came off the feed and what was
  worked out from it minute by minute or fetched. It is nearly all of the database's size, and a day
  of it can be pruned (§8.2) or fetched again. Each package names its recorded tables
  (`Schema.recorded`): core's `bullion_ticks`, `candles_1m`, `bias_minutes`, `tick_owners`,
  `prune_marks`, `market_days`, `feed_events`, `latency_samples`; nse's `ticks`, `chain_minutes`,
  `gift_nifty`, `institution_days`, `option_contracts`, `option_candles`, `option_charts`,
  `expiry_closes`; shares' `share_ticks` and `share_days`. No login and no key is in it, so a copy
  made for a replay or for research carries none.

Every statement names a table plainly and SQLite finds the file, so no query says which file a
table is in; only a PRAGMA that is a file's own does (`schema_of`: the free pages a prune gives
back are the recorded file's). A shipped migration creates its tables in the books, and each
recorded one is moved to the recorded file, with its indexes, while it is empty. No transaction
writes to both files: each commits alone, so one that did could be half kept after a crash. A
reader's own connection (`read_only`: the Storage pane's count, the tools) attaches the recorded
file read-only where there is one. Whatever makes a database afresh, or lists a folder of them,
goes by `database_files` and `is_books`.

**A database in one file** holds every table in the books' file. The app opens it as it is: its
recorded tables stay where they have rows (an empty one goes to a recorded file made beside it), the
statements find them there, a warning is logged at each start and no backup is taken. `make split`
(`tradedisha.core.tools.split`, the app stopped) divides it once: the books are copied into a new
file that takes the database's name (their rows counted against the original before anything is
renamed), the file that was there becomes the recorded one, and the books are then dropped from it
with their pages overwritten (`secure_delete`), so the logins are in one place. The ticks are never
rewritten: it takes seconds and needs disk space for the books only. It refuses a database holding
the tables of a package that is not installed (they would be taken for the books'), does nothing to
one already divided, and run again after an interruption carries on from where it stopped.

**Schema per package** (`core:store/db.py`). Each package that has tables ships them as
numbered SQL files, `<package>:store/migrations/NNN_*.sql`, and registers them in the
`tradedisha.schemas` entry points (core's are always applied, first). At startup each
package's files above its recorded number are applied in order, each in one transaction
with its number, and recorded in `schema_versions`. The app opens the file with its own
packages' schemas (`core:main.py:build_state`): a database the bullion app made has no NSE
tables until the full or nse app opens it. Tools and tests open it with every installed
package's. A shipped file is never edited; a change is a new file in the owning package.

Each package's `001_baseline.sql` creates its tables only where missing. A file with no
`schema_versions` table must be empty, or stand at `PRAGMA user_version` 18 with the baselines'
tables already in it: that one is adopted (nothing is created and the versions are recorded).
Any other is refused before anything is written, and the app does not start. So is a database
a later build made: a package's recorded version above the newest file this build has.
`PRAGMA user_version` is set to 18 on every database and stays there, so a build that goes by
it alone takes the file as current and changes nothing.

The owner below is the package whose migrations make the table. The paper trades' first tables
are made by core's and are read and written by `trade` alone (§28).

| Table | Owner | Key columns | Purpose |
|---|---|---|---|
| `schema_versions` | core | module, version | each package's applied migration number |
| `sessions` | upstox | id, token, obtained_at, expires_at | daily auth |
| `upstox_login` | upstox | id (always 1), method, token, saved_at, expires_at, refused | the login chosen in Admin → Upstox and the Analytics Token saved there (§13.4); one row changed in place, so a forgotten token is gone; no row means the Analytics Token, with none saved yet |
| `ctrader_credentials` | ctrader | id, client_id, client_secret, access_token, refresh_token, expires_at, saved_at, source | cTrader's credentials as entered in the app (§14.1); each save, refresh or forget a new row, the latest in force and the only one that keeps its secret and tokens; a blank client id or secret means `.env`'s |
| `ticks` | nse | key, ts, ltp, volume, oi, bid, ask, iv, delta, close_prev, bid_qty, ask_qty, bid_qty5, ask_qty5, tbq, tsq, atp, ltq, gamma, theta, vega, rho | raw NSE feed, replay source |
| `bullion_ticks` | core | the `ticks` columns plus day_open, day_high, day_low | raw MCX bullion feed, kept apart so evening ticks never stretch an NSE replay |
| `share_ticks` | shares | key, ts, ltp, volume, ltq, atp, tbq, tsq, depth, close_prev, day_open, day_high, day_low, iep, ieq, ref_price | raw feed of every share on the list, replay source (§27.4) |
| `share_picks` | shares | key, symbol, added_ts | a list of shares the app does not read: the migration that makes the watchlists (§27.8) puts its shares in the first of them, "My list" |
| `share_watchlists` | shares | id, name, position | one of the trader's watchlists (§27.8) |
| `share_watchlist_shares` | shares | list_id, symbol, key, position | one share on one watchlist |
| `share_days` | shares | key, day, o, h, l, c, v | a year of each listed share's daily candles, as the broker gave them (§27.6); in the recorded file |
| `candles_1m` | core | key, minute_ts, o, h, l, c, v, synthetic, bv, sv | index, share and bullion candles, keyed by instrument; bv/sv = buyer-/seller-initiated volume, NULL with no side information |
| `chain_minutes` | nse | idx, minute_ts, strike, ce_* / pe_* (ltp, oi, oi_chg_open, iv as a fraction, buildup, delta, gamma, theta, vega, rho), atm, pcr, max_pain | per-strike per-minute chain snapshot |
| `bias_minutes` | core | idx, minute_ts, bias, label, strength, breakdown_json | evidence history (NIFTY and each bullion contract) |
| `signals` | core | the `Signal` fields (§7.3), with `index` stored as `idx` | every signal, live, shadow and above the entry ceiling (§7.4), index and bullion |
| `market_days` | core | exchange, day, opens, closes, note, fetched_at | the broker's list of holidays and special sessions (§4.1); both times empty = shut; `BANKS` rows are days only the banks are shut |
| `signal_outcomes` | nse | signal_id, end_ts, result, result_ts, best/worst price and ts, px_1m/5m/15m, spot_at_fire, spot_pre_move, spot_best_move, final, iv, delta, gamma, theta, vega, rho | what each index signal's option did next (§20.3) |
| `disclaimer_acceptances` | core | id, day, accepted_ts, app, via, text, user_id | each day the disclaimer was accepted, with its wording (§9.5); `user_id` is who accepted, NULL where nobody signs in |
| `users` | core | id, name, secret, created_ts, last_used_ts, last_step, removed_ts | who may sign in (§9.6): the authenticator key, and the time step of the last code taken. A removed user's row stays, without its key; a name is unique among the others, in any case |
| `users_seeded` | core | fingerprint, seeded_ts | the keys already taken from the settings, by hash (§9.6) |
| `user_sessions` | core | token_hash, user_id, created_ts, expires_ts | the browsers signed in, by the hash of their cookie (§9.6) |
| `config_versions` | core | version, tag, created_ts, source, reverted_from, params_json | every saved parameter set (§3.2) |
| `paper_trades` | core | id, signal_id, idx, instrument_key, trading_symbol, direction, strike, expiry, lots, qty, signal_entry, entry_price, entry_ts, slippage, target_price, stop_price, cost, status, exit_price, exit_ts, exit_reason, exit_fill_quality, exit_price_age_ms, gross, net, warning, blocked, banked, levels_edited, hint, hint_reason, hint_ts, best_price, first_exit_hint, first_exit_hint_ts, first_exit_hint_price, rates, opening_cash, closing_cash, arriving, arrives_on, product, square_off_day, call_due | index and bullion paper trades; `blocked` and `banked` are the paper bank's (§29.1); `signal_id` is `manual` for a trade opened by hand, and `levels_edited` marks a target or stop changed after the fill (§28.1); the hint fields and `best_price` are §28.5's; `rates` is what its orders are charged (§29.2), NULL on a trade stored without them; the next four are what it moved in the bank and when (§29.3), NULL on a trade stored without them; `product` is `INTRADAY` or `CARRY`, `square_off_day` the day one made intraday again is squared off, and `call_due` when a margin call closes it (§28.7) |
| `paper_trade_marks` | trade | trade_id, day, ts, price, gross, cash, arriving, arrives_on, held | one evening's settlement of a future held overnight, one row per trade and day: the closing price, the whole P&L there, what was paid, what arrives and when, and the change in its margin (§28.7) |
| `paper_orders` | trade | id, symbol, key, side, product, qty, limit_price, reason, day, placed_ts, state, done_ts, quality, filled, value, netted, charged, dp, reserved, estimate, margin_pct, target, stop, rates, short, pledge, note, entered | one paper order for shares (§30.1): what was asked, what has filled and its charges so far, the money kept for the rest, and the rates it is charged at; `short` when it opens or closes a short sale (§30.3); `pledge` when it carries the day's fee for pledging the share, or freeing it (§30.4); `entered` 0 while it waits for its day's opening auction, and `note` why it lapsed (§30.5) |
| `paper_fills` | trade | id, order_id, ts, price, qty | what filled an order, a row a price |
| `share_lots` | trade | id, symbol, key, product, order_id, day, settles_on, ts, qty, price, charges, margin, sale_id, sold_day, sold_ts, sold_price, sale_charges, reason, event_id, short, borrowed, interest, marked, call_due, tax_price | shares bought at one price by one order; the sale's columns are NULL while they are held, and a sale of part splits the row; `event_id` is the bonus that gave them (§30.2); in a `short` one the sale opens the row and the purchase closes it (§30.3); the four after `short` are of one with a loan: the broker's part, the interest so far, the evening its margin was last worked out, and the day a margin call must be met by (§30.4); `tax_price` is what a tax return counts each share as having cost, where a bonus makes it another sum than `price` (§30.8) |
| `share_levels` | trade | symbol, product, target, stop, target_day, stop_day | the target and the stop on shares held, and the market day each was last set (§30.2), NULL where none is stored |
| `bank_moves` | trade | id, ts, kind, order_id, symbol, qty, cash, held, due, usable, due_on, charges | what each fill did to the bank: cash at once, margin, what arrives and when, and the part of it that can be spent before; and, under order ids of their own, what a company event brought (`event-<id>`, §30.2), a day's interest (`interest-<day>`), an evening's change of margin and a loan paid off (§30.4) |
| `share_events` | trade | id, symbol, kind, ex_day, label, note, amount, gives, per, state, seen_ts, qty, added, gross, tax, cost, pays_on | one company event on a share held, or a correction by hand (§30.2): what the company does, whether it is coming, done or waits for the trader, and what it did |
| `share_portfolio_days` | trade | day, worth, cost, borrowed, bought, sold, dividends, realised, benchmark | one evening of the share portfolio, a row a trading day (§30.6) |
| `paper_trade_levels` | core | id, trade_id, ts, target, stop, ltp, source | every set of levels a paper trade has had: `entry`, then each `edit`, with the time and the price then (§28.1) |
| `paper_trade_hints` | core | id, trade_id, ts, hint, reason, price | every change of a paper trade's hint, with the time and the price then (§28.5) |
| `bank_ledger` | core | id, ts, kind, amount, opening_balance, config_version | one cash move in the paper bank: the opening deposit, then a deposit or withdrawal per change of the opening balance (§29.1) |
| `gift_nifty` | nse | day, ref_ts, ref_close, preopen_ts, preopen_price, fetched_at | GIFT Nifty's previous-close and pre-open prices per NSE day (§18.5); read by replay and `nse:tools/score.py` |
| `institution_days` | nse | day, investor, segment, bought, sold, long, short, fetched_at | what FIIs and DIIs bought and sold on a day (§18.6): contracts for `index_futures`, with those held at its end, ₹ crore for `cash`; read by replay and `nse:tools/score.py` |
| `option_contracts` | nse | id, idx, expiry, strike, side, key, done_to, fetched_at | the contracts of the expiry week's charts (§17.4), a row per chart for the index itself (side `IDX`), and the day each is stored whole to |
| `option_candles` | nse | contract_id, minute_ts, o, h, l, c, v | their 1-minute candles, from the broker's history |
| `option_charts` | nse | idx, expiry, start_day, strikes, fetched_at | what each expiry's chart shows since it was last fetched |
| `expiry_closes` | nse | idx, expiry, strike, side, ltp, open_ltp, oi, oi_open, buildup, atm, closed_ts, fetched_at | the closing chain of an expiry day the app did not record to the end, fetched once (§17.5) |
| `tick_owners` | core | day, key, market | the markets that need a side-market key's ticks on an IST day (`bullion_ticks` only; §8.2) |
| `prune_marks` | core | store, until_day | how far each tick store's prune has let go (§8.2) |
| `feed_events` | core | ts, kind, detail, source, app | session starts and stops, each market's gaps, re-centres, backfills, tick prunes, days moved to day files, logouts; `source` is the package that wrote the event (its kind declared there, §12.1), `app` the app (NULL on a row stored without one) |
| `latency_samples` | core | ts, hop, p50, p95, p99, n, app | one row per hop per minute, with the app that measured it (NULL on a row stored without one) |

Each tick table has an index on `(key, ts)` and one on `ts`. Candles are keyed by
`(key, minute_ts)`, bias minutes by `(idx, minute_ts)` and chain minutes by
`(idx, minute_ts, strike)`.

The database grows by hundreds of megabytes a trading day, almost all of it ticks; the README
gives each app's measured figure (§12.6). Each finished day's ticks and bias minutes are moved
out of it into day files a tenth of the size (§8.4). Nothing is pruned automatically; the
trader prunes ticks up to a chosen date from the Storage pane (§8.2). The database uses
`auto_vacuum = INCREMENTAL` so pruned space is reclaimable without a full rewrite; it is set
before `journal_mode = WAL`, since a file takes it only before its header is first written.

### 8.2 Tick pruning

Raw ticks are held in **stores**: one market's share of a tick table, declared by its
package (`AppModule.tick_stores`, `core:store/owners.py`). nse has "NSE ticks" (all of
`ticks`); bullion has "MCX bullion ticks" (the `MCX_FO|` keys of `bullion_ticks`) and
"Spot ticks" (`CT|`, and `US|`, the US ETF keys a recorded day may hold) and "World
futures ticks" (`CB|`, §23.4); macro has "Macro ticks" (the `NCD_FO|` and `MCX_FO|` keys it reads);
shares has "Share ticks" (all of `share_ticks`). An app lists and prunes only its
own markets' stores, so on a database that several apps share, each cleans what is its own.

A key in `bullion_ticks` may be needed by more than one market (the near gold and silver futures
are read by macro and by bullion), so a row goes only when its **last owner lets go**. As a
side-market tick is written, the markets whose hub owners want its key (each part's `owners`:
`nse`, `nse_next`; `bullion`, `bullion_options`, `world`, `world_futures`; `macro`; and each
market's `_held` owner, §6.1) are recorded once per key and IST day in `tick_owners`. The
migration that makes `tick_owners` gives the ticks already in the table owners by segment
alone, erring toward keeping: a currency future is macro's, a spot price bullion's, and every
MCX key both macro's and bullion's. Rows in `ticks` and `share_ticks` have no owner rows: they
are nse's and shares' alone. A store's prune records how far that store has let go in
`prune_marks` (one mark per store, so pruning the spot prices does not let go of the MCX ones).
A key's day of ticks is deleted once every owner's store has a mark at or past that day; an
owner whose package is not installed never lets go. A day with no owner rows is deleted when a
pruned store holds its key.

`GET /data/usage?until_date=&stores=` reads every key's ticks per IST day, in SQLite and in
the day files (§8.4), on a read-only connection of its own in a worker thread, so the feed's
writes on the shared connection never wait for the count. It answers with each of the app's
stores: rows, days, oldest and newest day, and, for the stores chosen (all by default), the
rows and days a prune up to and including `until_date` would delete and the rows it would keep
and for whom ("12,340 rows kept: still needed by macro"). The top-level figures are the app's
stores together, a row two stores share counted once; the byte estimate is the used size of
the file the ticks are in times the share of all tick rows that would go, the day files' size
counted with it (`day_files_bytes` is theirs alone); what is on disk is another route's
(§8.5). `POST /data/prune-ticks {until_date, stores}` prunes the named
stores (all of the app's when none are named; a store the app does not load is refused
with 422): it flushes the buffered ticks, deletes day by day in time order through the
`ts` index (a day whose keys all go whole; otherwise only its going keys, a cursor passing
the kept rows once), since one key's rows are spread over the whole day and deleting key
by key would rewrite each page once per key (about nine times slower on live data). It
deletes in batches of 5,000 rows, then moves the stores' marks (never back), then gives the
freed pages back to the disk: `PRAGMA incremental_vacuum` 100 pages at a time with a passive
checkpoint of the WAL after each, and the WAL emptied at the end. After each batch of either it
leaves the event loop to everything else for as long as the batch took (`core:store/ticks.py:breathe`),
so the feed, the sockets and the API have half the loop: one turn of the loop would give each of
them a single step, and a request needs a dozen. On a 3 GB file a prune of 11.6 million rows takes
about two minutes, the page's frames at most 0.4 s apart and the API answering within 30 ms.
In the full app with every store chosen, a prune deletes every tick up to the date. The chosen
date is included. Pruning the current day while the feed is live is allowed; the tick store
simply continues appending. A moved day's keys are taken out of its day file (§8.4). A
`feed_events` row (`ticks_pruned`, with the date, the stores, the row count and the number of
files removed) is written. Trades from pruned days keep their rows but lose their chart
(§28.6).

Nothing else in the database is deleted: `candles_1m`, `chain_minutes`, `option_candles`,
`bias_minutes`, `signals`, `signal_outcomes`, `paper_trades`, the bank ledger, the hints,
`feed_events` and latency are history and are never pruned, so replay from candles remains
possible. The day's **instrument files** (`data/instruments-<day>.json.gz`,
`data/mcx-instruments-<day>.json.gz`) are the upstox connector's: after a prune, each day the
prune emptied of an exchange's ticks loses that exchange's file (`InstrumentSource.forget`): the
NSE file once none of the index's, the currency futures' or the shares' ticks are left that day,
the MCX file once no MCX tick is. Today's files are never deleted, and the synthetic feed deletes
none: its database shares `data/` with the live one, whose days' files are not its own.

A file whose `auto_vacuum` is off (WAL was switched on before it was set, §8.1) only reuses
pruned space and never shrinks: `make compact` (`tradedisha.core.tools.compact`) rewrites
such a file once with `VACUUM` and turns incremental vacuum on, the books' file and the
recorded one. It refuses while the app answers on its port.

### 8.3 The books' backup

`core:store/backup.py`. The app copies the books' file into `backup_dir` (`data/backups/` in the
home folder) as `<name>-YYYY-MM-DD.sqlite`, the IST day of the wall clock (in a replay too: it
is the machine's safeguard, not the market's). It is taken when the app starts and again every
`backup_minutes` (60) while it runs, each in place of the day's earlier one, so a day's file
holds the books as they last stood that day and a lost disk costs an hour at most. The newest
`backup_keep_days` (14) days of that database are kept and its older ones removed; no other
file in the folder is touched; 0 takes no backup.

The copy is made with SQLite's backup on a reader's connection of its own, in a worker thread:
the app keeps writing, the event loop is not held, and the copy is the books as they stood at
one moment. It is written under another name, checked (`quick_check`) and only then given the
day's name, as one file with no log beside it, so a backup that fails leaves the one before.
A failure is logged and tried again at the next turn. The recorded file is not backed up. A
database in one file (§8.1) is not backed up either, which the log says once: its
copy would be every tick, every hour.

Until a backup is good again the failure is an **alert** in the Ops pane (§10.2) too
(`core:ops_alerts.py:BackupFailed`, `AppState.backup_failed`, `/health`'s `backup_failed`), apart from
the move's (§8.4), which are replaced at every move. It holds the error, the folder with what is free
on its disk, when the newest backup there was made, and when the next try is. Its reason decides what
the admin is asked to do:

| Reason | From | What the admin is asked to do |
|---|---|---|
| `disk_full` | no space or quota left, from the system or SQLite | Free space on the disk that holds the backups |
| `not_writable` | permission denied, or a read-only disk | Let the app write to the folder, or connect its disk |
| `damaged` | the copy did not check out, or SQLite cannot read the books as a database | Keep the backups there are, then the log: the books themselves may be damaged |
| `one_file` | a database not yet divided | Stop the app and run `make split` |
| `other` | anything else | The log |

`make backup` (`tradedisha.core.tools.backup`) takes the day's backup now, the app running or not,
and with `backup_keep_days` 0 too (the newest one is then kept). To go back to one: stop the app and
copy the backup over the books' file; the recorded file stays as it is. Where that file is lost too,
`connect` makes its tables again, empty and as they were at the books' versions, before any later
migration, and logs a warning: the app starts with the books whole. The backup is on the same
machine unless `backup_dir` names another disk; a copy off the machine is the deployment's to make
(deploy.md, Part 3).

`tradedisha.core.tools.copy_books` copies the books for a trial run (`make try BOOKS=1`), with every
table emptied that can hold a login (the users' and all a connector owns) and the names of who
accepted the disclaimer cleared, and brings the copy up to this build's tables. For a replay of a day
they are the newest backup from before that day, as later books hold trades the replay has not
come to; with none from before it, it says from which day on there is one.

### 8.4 Earlier days in day files

`core:store/day_files.py`, `core:store/move.py`. SQLite holds the day being recorded. A
finished day of a **moved table** (`ticks`, `bullion_ticks`, `share_ticks` and `bias_minutes`)
is **moved** out of the recorded file into a **day file**: one Parquet file per table and IST
day, in a folder beside the database, `<name>.days/<table>/<YYYY-MM-DD>.parquet`
(`live.days/ticks/2026-12-24.parquet` for `live.sqlite`). A moved day is about a tenth of its
size in SQLite, is read every day like any other, and is not in SQLite any more. Nothing is stored
in a DuckDB database: DuckDB is the engine that writes and reads the files. The small recorded
tables (candles, chain minutes, feed events, latency) stay in SQLite. The folder is the
database's own, as the recorded file is: a synthetic and a live database, which use the same
keys, never share one. The day files are not backed up (§8.3).

**A day file** holds the table's columns by name, and for ticks `seq`, the row's rowid in
SQLite, so "in the order they came" still means `ts, seq`. Its rows are ordered by key and
time (bias minutes by market and minute) and compressed with zstd. It is written whole under
another name, checked, and only then given the day's name, so a file that exists is complete.
Its metadata carries the version it was written at.

**Reading.** `TickStore` and `BiasStore` keep their readers, and each answers from where the
day is: a reader of one day from the day's file when there is one, else from SQLite; a reader
of a span from each day's own place, joined; `last_tick_before` from SQLite, then from the
moved days, the latest first, until one has the instrument; the recorded days and the count
from both. Their callers (a trade's chart, a replay, the score and research tools, the
benchmark's fixture, the Storage pane) do not know. A column added to the table after a file
was written is empty in that file's rows, as it is in SQLite's rows of that time. DuckDB reads
on one thread within `day_files_memory_mb` (256), spilling a larger sort to the temporary
folder. A bias minute of a moved day that is written again (a replay of that day stores its
bias) is in SQLite until the next move and is the one read.

**The move** is in two halves, so that only the app writes its database while it runs:

1. **The copy** only reads SQLite. Each pending day (every IST day before today that a moved
   table still has in SQLite, the oldest first) is written to its file and compared with
   SQLite row by row, every column; a file that differs is not kept. It runs in a process of
   its own (`tradedisha.core.tools.move_market_data --copy-only`), which the app starts, so the
   day held in memory and the CPU it takes are outside the app and gone when it ends. DuckDB
   never opens the SQLite file: Python reads the rows and hands them over.
2. **The delete** is the app's, on its own connection: it looks once more that the day's file
   holds what SQLite has of the day, then deletes the day in a prune's batches (§8.2) and gives
   the pages back.

A day found in both places (the app stopped between the two) is checked again and deleted at
the next move; bias minutes written again are folded into the day's file, SQLite's replacing
the file's. A day whose copy or check fails stays in SQLite, is logged, written to
`feed_events` (`market_data_move_failed`; a day moved is `market_data_moved`) and tried again
(below); the other days go on.

**When.** The app moves once in each IST day of the wall clock, at the move's time or as soon
after it as the app is up and its session has started, with markets open or not: every day
before today still in SQLite (`core:main.py:move_earlier_days`). An app started after the time
moves at its start; waiting for the session keeps a move from running beside a start's own
settlement of the days it missed (§28.7). A settlement that falls due on a day already moved
reads the day's file and gets what SQLite gave. The app looks every 5 minutes (`MOVE_CHECK_S`), so
a move starts up to 5 minutes after its time, or after a later start. The time is in two places, and the
configuration's wins when it has one (`move_time`):

| Where | Name | Value |
|---|---|---|
| The settings (§3.1) | `move_market_data_time` | 08:00 |
| The parameters, core's section (§3.2) | `storage.move_time` | empty |

Empty is how the configuration says it has none: an empty time is not stored in a version at
all, so a version stored without the group and one saved with nothing set hold the same values,
and the settings' time applies until one is saved in the Config drawer. A saved time applies at
the next look, to a day not yet moved, and clearing it goes back to the settings'.
The editor shows such a value as a time box that may be left empty, with what applies then
(`FieldSpec.optional`, `when_empty`), and sends an empty box as null. The app never moves in a
replay, and not at all with `move_market_data` off, which is a setting alone.
`make move-market-data` does both halves with the app
stopped, every pending day at once, and compacts the recorded file after; it refuses while the
app answers on its port.

**A move that fails** is tried again at the first look 30 minutes or more after it ended
(`MOVE_RETRY_S`), and so on until one succeeds; past midnight, from the new day's move time. The
day is done only after a move in which nothing failed; the comparison of every row before a day is
deleted is what proves it. Until then the failure is an **alert** (`core:ops_alerts.py`,
`AppState.alerts`, in `/health` and the `health` frame), shown in the Ops pane (§10.2): one for
each reason, whatever number of days it held up, as each is one thing to do. Alerts are held in
memory alone, so a full disk cannot stop one; after a restart the next try raises it again.

An alert has a `level`: `alert`, something to do, or `info`, only to know. A `mismatch` is `info`, as
the next try most likely puts it right. A move that went well is information too
(`AppState.move_done`, `/health`'s `move_done`): when it ended and each day, table and rows moved,
the days of the day's earlier tries included. It stays until the next move that has something to
move, a failure or a restart; a move with nothing to move leaves it as it is.

| Reason (`core:store/move.py:reason_of`) | From | What the admin is asked to do |
|---|---|---|
| `disk_full` | no space or quota left, from the system, SQLite or DuckDB | Free space on the disk that holds the day files; what was free is shown |
| `not_writable` | permission denied, or a read-only disk or file | Let the app write to the folder |
| `memory` | DuckDB, or Python, out of memory | Raise `TRADEDISHA_DAY_FILES_MEMORY_MB` and restart |
| `mismatch` | the comparison, or a day file that cannot be read as it is | Nothing at first; the log if it is still there after the next try (**information**) |
| `stopped` | the copy's process ended badly | Check the machine's free memory, then the log |
| `other` | anything else | The log |

**A prune** (§8.2) counts a moved day's keys from its file and takes the pruned keys out by
rewriting the file, or removing it when nothing is left. `GET /data/usage` gives the day
files' size beside the database's.

**A migration that changes stored rows.** A migration reaches only the days still in SQLite;
the day files stay as they were written. A column added empty needs nothing. A migration that
does more to a moved table (an `UPDATE`, a `DELETE`, a renamed or dropped column, a column
added with a default, a rebuilt table) must bring a **step**: the table's version is raised
(`VERSIONS`) and `STEPS` gives the DuckDB SQL that rewrites a file of the version before the
same way, keeping every row. Three guards hold this: a test reads every package's migration
files and fails on such a statement that `ROW_CHANGES` does not name, with its step or the
reason it needs none (and on any `UPDATE` of a moved table in the packages' code); the move
rewrites every file below its table's version before it copies; and a reader that meets a
file of another version refuses it, so old values are never read as current. SQL run on the
database by hand is outside all three: it must be run on the day files too.

### 8.5 What is on disk

`core:store/disk_use.py`, `GET /data/disk`, for the Storage pane (§10.2). It answers with the
total, made of three groups, and the disk's free space: **your data** (what the owner would miss),
**app files** (what the app runs from, downloads again or writes about itself) and **other files**.
Every file is counted in exactly one line, at its own size, so the lines add up as well:

| Line | Files |
|---|---|
| your data: `books`, `recorded` | the database's two files, each with its WAL files; one line, `database`, while everything is still in one (`make split`, §8.1) |
| your data: `day_files` | the database's day files (§8.4) |
| your data: `backups` | `backup_dir` |
| app files: `program` | what the app runs from: its bundle, Python's libraries and the page included; run from source, its Python environment and the built page |
| app files: `logs` | `log_dir` |
| app files: `broker_files` | the files each connector downloads into the data folder, by the name patterns it declares (`ConnectorDeclaration.data_files`) |
| other files | anything else directly in the data folder, a folder whole, by name: another database, a copy kept by hand, research. The largest ten are named and the rest are one line |

A backup or log folder set outside the data folder counts with the files directly in it; the program's
folder counts whole, but for a data, backup or log folder inside it, which has its own line. A link is
not followed, and a file that goes during the look is left out. It only looks at the files, in a
worker thread, so it answers at once where `/data/usage` counts for seconds.

## 9. API and WebSocket

*Package:* `core` (`core:api/`); each market and connector adds its own routes and frames.

### 9.1 REST (`/api`)

Every route is `async def`, so it runs on the event loop that owns the engines, never in a
worker thread beside it (two clicks on one signal would otherwise both pass the "still
active" check). The one exception is Upstox's `GET /auth/login`, which only builds a redirect;
a test lists it. A route with long work on nothing the loop changes does that work in a worker
thread, from the loop: `/data/usage` counts the ticks on a read-only connection of its own,
`/data/disk` looks at the files, `/logs` reads the log files and `/chart` puts its answer
together.

The history routes (`/signals`, `/signals/{id}`, `/signals/scorecard`, `/paper-trades`,
`/paper-trades/{id}` and its `/path`, `/paper-trades/day`, `/paper-trades/summary`, `/bank`,
`/bank/statement`) read the database and the paper bank, which
needs no feed, so they answer before the feed has started: the day's and earlier days'
signals and trades can be read before the daily login. Until it has started, the session
has no index or metal yet: the routes for one (`/chain`, `/candles`, `/bias` and its
history, `/stats`, `/chart/{name}`, `/bullion/{metal}/candles`) answer 404, opening or closing a
trade answers 409 ("the feed has not started yet"), and the snapshots (`/instruments`, `/quotes`,
`/flow`, `/signals/active`, `/bullion`) are empty.

A request that cannot be read is answered 422 with each error's place and what was sent
(`core:api/invalid.py`). A number JSON has no word for (`Infinity`, `NaN`) is quoted as text,
so the refusal of an infinite price is that 422 and not a server error.

The signal routes are in two layers: `core:api/signals.py` serves every market's signals
alike, and each market adds its own fields through a `SignalPart` (`owns`, `active`,
`gates`, `live`, `extras`, listed in `AppState.signal_parts`): the index's outcome and its
scorecard and flow routes (`nse:api/signals.py`), a bullion signal's `trade`
(`bullion:api/signals.py`). Every signal carries both `outcome` and `trade`, None where its
market has none. The markets' fixed paths are registered before `/signals/{id}`.

Core's routes are below, then the trades'. The others are with what they serve: Upstox's logins
in §13.3, cTrader's credentials in §14.3, NSE's index routes in §21.1, bullion's snapshot in §26.1,
the shares' list in §27.3, their watchlists in §27.8 and headlines in §27.9, and the share book's in
§30.1, with its performance in §30.7 and tax report in §30.8. An app serves only its own packages'
routes. They are registered in this order: health, each connector's, each module's, then core's
parameters and charts, signals, data, app, logs and quotes.

| Method | Path | Returns |
|---|---|---|
| GET | `/health` | `status`, `app` (the app it runs: `full`, `nse`, `shares`, `bullion` or a list), `version`, `build` (the bundle's; a page of another reloads itself, §2.5), the market clock's `market_status` and `now_ms`, `replay_day`, auth state (the exchange feed's login) and `login`, the kind it is (`daily`, or `token` for one that lasts, §13.4), cTrader's credential state (`ctrader`, §14.1), feed health (with `limited`), `connections` (each bound connection: its roles, stream state, login, keys, reconnects and `limited`; empty before the session starts, §6.1), `modules` (the app's markets in its order, then its features), feed live, the banner, `serves_frontend`, the `bullion` (§26.1) and `shares` (§27.2) statuses, the app's `update` state (§2.6), and the Ops pane's `alerts` and `move_done` (§8.4) and `backup_failed` (§8.3) |
| POST | `/disclaimer/accept` | body `{accepted: true}` → the day's disclaimer, accepted (§9.5). Until then every other route that is not a GET answers 403, but `/session` and `/metrics/client` |
| GET | `/session` | `sign_in`, whether people sign in here (§9.6), and `name`, whose browser this is |
| POST | `/session` | `{name, code}` → 204 and the cookie, in place of the browser's earlier sign-in; 401 for a wrong one, 429 with `Retry-After` while no code is taken; 404 with the sign-in off, as for DELETE |
| DELETE | `/session` | signed out |
| GET | `/up` | `status`, `app`, `market_status` (the first market's) and `open_markets`, every market open or in its pre-open: what to ask before stopping the app (§2.4), with nobody signed in |
| GET | `/quotes` | the rates strip's market-wide quotes: SENSEX (§18.3), then XAUUSD and XAGUSD with cTrader's spot prices (§23.2), then the world futures by contract (§23.4) |
| GET | `/chart/{name}?interval=10s\|30s\|1m\|5m` | a chart (an index, a metal or a spot symbol, `XAUUSD`) at one interval (`1m` when left out): closed bars, the lines at each, `vol_candles` for VWAP and net volume (§5.2); at 10 s and 30 s it waits while a start is still reading the day's bars in (§12.3); 404 for no such chart |
| GET | `/signals?index=&status=&day=` | signals of a day (index and bullion) |
| GET | `/signals/active` | signals that can still be paper-traded, with their `live` levels |
| GET | `/signals/gates` | the last gate result per index and metal |
| GET | `/signals/{id}` | one signal with breakdown and outcome |
| GET | `/parameters` | the config in force: version, tag, created_ts, the `ParameterSet` and `sections` (the app's, each with its name and label) |
| GET | `/parameters/schema` | one entry per editable value: path, group, kind (number, integer, choice, time), limits, choices, help |
| PUT | `/parameters` | `{tag, params}`: saves a new version; 200 with it, or 422 with field errors (nothing saved) |
| GET | `/parameters/versions` | every version, newest first, with `active` on the one in force and `changed`: the sections it changed (name and label) |
| GET | `/parameters/versions/{n}` | one version with its stored values; 404 if there is none |
| POST | `/parameters/versions/{n}/revert` | `{tag?, shared?}`: saves version n's values for the app's markets (and the shared sections with `shared`) as a new version; 422 if n is unknown or nothing would change |
| PUT | `/parameters/factors/{scope}/{name}` | `{enabled}`: flips one factor switch as its own version (§7.2); 422 for an unknown scope or factor; no new version when already so |
| GET | `/data/usage?until_date=&stores=` | the recorded tables' and the day files' size, the app's tick rows/days together and per store, and what pruning the chosen stores (all by default) up to `until_date` would delete and keep, and for whom (§8.2) |
| GET | `/app` | the App pane (§2.6): `app`, its `markets`, `features` and `connectors`, `version`, `build`, `open_markets`, `updates` (the deployment's file, null without one), `pending` (a request not yet taken up), and `upgrade_refusal` / `rollback_refusal` (why the button cannot be pressed; null when it can) |
| POST | `/app/upgrade` | `{commit}`: leaves the request for an upgrade to that commit, which must be the file's `target`; 202 with the pane's answer, 409 with the reason when it may not be left (§2.6) |
| POST | `/app/rollback` | `{release}`: the same for a rollback to the release that ran before |
| GET | `/data/disk` | what is on disk: the total, your data and the app's files by their parts, the other files in the data folder by name, and the disk's free space (§8.5) |
| POST | `/data/prune-ticks` | body `{until_date, stores}` → deletes the chosen stores' ticks up to and including that date, a row another market still needs kept; returns the stores, rows removed, bytes freed and the instrument files removed |
| GET | `/logs?level=&q=&pkg=&all_apps=&limit=` | this app's log's newest entries (§12.1), or every app's merged by time with `all_apps`, at `level` and up (default `WARNING`), of package `pkg` if given, containing `q` in message, module or traceback, newest first, at most `limit` (200, up to 1000); each with its `app` and `pkg`; `path` (this app's current file) and `more` (older entries also match). The files are read in a worker thread |
| GET | `/logs/feed-events?problems=&all_apps=&limit=` | `feed_events` for the Logs drawer, newest first, each with its `label`, `source` and `app`: a gap's start and end as one `gap` row (market, `from_ms`, `duration_ms`, `ended`, `asleep`); this app's own (its packages' rows, and core's it wrote or that name no app), every app's with `all_apps`; with `problems` (the default) only gaps and the kinds declared a problem (a logout, a day not moved); at most `limit` (300, up to 1000) |
| GET | `/metrics` | latency p50/p95/p99 per hop (last 1 and 15 min), event-loop lag |
| POST | `/metrics/client` | the browser's per-minute latency summary (receive and paint hops, by market) → 204 |

The paper trades' and the bank's routes are the `trade` package's (`trade:api/trades.py`,
`trade:api/trade_path.py`), in an app that has the feature:

| Method | Path | Returns |
|---|---|---|
| POST | `/paper-trades` | body `{signal_id, lots?, product?}` → 201 and the trade (lots 1 to 100, the default if left out; `INTRADAY` unless `CARRY`; §28.1, §28.7) |
| GET | `/paper-trades/ticket?index=&direction=&strike=&contract=&lots=` | the ticket for a trade opened by hand (§28.1); a refusal is in its `refusal`; 404 for no such contract |
| POST | `/paper-trades/manual` | body `{index, direction, strike?, quoted?, target?, stop?, contract?, lots?, product?}` → 201 and the trade opened by hand (§28.1) |
| PATCH | `/paper-trades/{id}/levels` | body `{target, stop}` → the open trade with those levels (§28.1) |
| PATCH | `/paper-trades/{id}/product` | body `{product}` → the open trade as `INTRADAY` or `CARRY` (§28.7) |
| POST | `/paper-trades/{id}/close` | manual close |
| GET | `/paper-trades?index=&status=&from=&to=` | trades |
| GET | `/paper-trades/day?day=` | one day's trades and cash, the shares sold and the company events (§28.8); today when left out |
| GET | `/paper-trades/{id}/path` | the trade's chart (§28.6): its instrument's last price per step from just before the entry to just after the exit (to now while open), the underlying over the same steps, the trade's hint changes and the market's bias at each minute close |
| GET | `/paper-trades/{id}` | one trade (live P&L while open), the signal it was taken on with breakdown and outcome (none when opened by hand), every set of levels it has had, every hint (`hints`, §28.5), and every evening settlement (`marks`, §28.7) |
| GET | `/paper-trades/summary?from=&to=&index=` | the trades summary: overall (index options), per index, `bullion` and per contract, from signal trades; `manual` for trades opened by hand |
| GET | `/bank` | the paper bank: cash, margin held, money arriving, money free, a margin call and the ledger (§29.1) |
| GET | `/bank/statement?from=&to=&kind=&index=` | every cash move with the bank's figures after it: deposits, withdrawals, and what each trade paid, held and brought in (§29.1, §29.3) |

Errors: FastAPI's JSON `{"detail": "…"}`. 404 for an unknown signal or trade; 409 when a
paper trade is requested for a signal that has ended or is shadow, outside its
market's hours or after its square-off, or while its feed is not live; for a trade opened
by hand also after the signal cut-off or with levels the price has passed; for a change of
levels on a closed trade or levels the price has passed; the `detail` says which. In front of
the routes: 403 `other_site` for another website's page (§9.7), 401 `sign_in` for a browser not
signed in (§9.6), and 403 for a change before the day's disclaimer is accepted (§9.5).

### 9.2 WebSocket (`/ws`)

Server → client JSON frames `{type, ts, payload}`. Core's hub sends the generic ones; each
market's frame source (`core:api/frames.py:FrameSource`; `nse:api/frames.py`,
`shares:api/frames.py`, `bullion:api/frames.py`), and the paper trades' (`trade:api/frames.py`),
sends its own and adds its part to the `hello`, so an app without a market or the trades leaves
their `hello` keys and frames out:

| type | cadence | payload |
|---|---|---|
| `hello` | on connect, and to every page when a new day's session starts or a gap is repaired | full snapshot: health, the day's disclaimer, instruments, prices, chain per index, candles, bias (indices and metals), parameters, active signals, today's signals (without their evidence, `SignalBriefOut`: only the active signals' evidence is shown), gates, flow, today's trades, the share book, the paper bank, index stats, the list of shares, bullion snapshot, option chains and candles, news, quotes |
| `stats` | checked once a second, sent when it changed | `IndexStats` |
| `tick` | leading-edge throttle, max 20/s per index | `{index, spot_ltp, spot_ts, fut_ltp, fut_ts}` |
| `chain` | leading-edge throttle, max 2/s per index | full window (17 rows by default, `chain.strike_window` each side of ATM) + derived values, and `next_expiry` (the date the Option chain can show instead, §17.3); small enough that diffs are not worth it |
| `candle` | per minute | closed candle (`role` spot or fut; every candle carries `bv`/`sv`) |
| `bias` | per minute | bias + breakdown, the chart `overlay` and the current `gates` |
| `signal` | on change | full `Signal` with the current gates, shadow ones included (flagged) |
| `signal_live` | 1/s while any signal is active | the active signals with their `live` levels (§20.2) |
| `flow` | about 1/s per index | order-flow score and its three parts (§18.4) |
| `paper_trade` | on change, and 1/s while open | trade with live P&L |
| `share_book` | on change, and 1/s while shares are held | the shares held, on a loan or sold short, today's orders, what was sold today and the company events, as `GET /share-book` (§30.1 to §30.4) |
| `bank` | after any paper-trade or share-order change, after a parameters change, and when the day changes | the paper bank, as `GET /bank` (§29.1) |
| `health` | on change | feed/auth/market status, cTrader's credential state, banner, bullion status, the Ops pane's alerts, the app's `update` state (§2.6) |
| `disclaimer` | when the day changes, or it is accepted; where people sign in, to that user's pages only | `{day, title, intro, points: [{title, text}], accepted}` (§9.5) |
| `bullion` | leading-edge throttle like `tick` | the GOLD, GOLDM, SILVER and SILVERM snapshot |
| `quotes` | leading-edge throttle like `tick`, on a SENSEX, cTrader spot or world futures tick | the market-wide quotes (§18.3) |
| `shares` | 1/s, the shares that moved since the last | each one's price, day's volume, previous close and circuit limits (§27.3) |
| `share_list` | when a share or a watchlist is added, changed or taken off, and as the year's ranges come in after a start | the whole list, as `GET /shares` |
| `bullion_candle` | per closed bullion minute | `{metal, candle, overlay}` |
| `bullion_chain` | throttled like `chain`, on an MCX option tick or its future's | every metal's MCX options: series, expiry, the future and its price, ATM, step, PCR and its change, skew, the walls, and per strike the call and put LTP, OI, OI change over the window and IV (§23.1) |
| `chart_bar` | per closed 10 s, 30 s or 5 m bar of each chart, and per closed 1 m bar of a spot chart | `{name, interval, role (price or vol), candle, overlay (price bars)}` (§5.2) |
| `chart_forming` | every 5 s, when an open bar moved | `{bars: [{name, interval, role, candle}]}`: every chart's bars still open, at every interval (§5.2) |
| `parameters` | on a save or revert | as `GET /parameters`, with `effective_from_minute_ts`, the first minute it applies to |
| `news` | on change (at most once per poll, §11) | `NewsOut`: status, error, fetched_at, headlines newest first, and the indices each stock on the list is in |

Every frame carries `t_src` (exchange ts), `t_in` (backend ingest), `t_out` (backend send)
so the client can compute per-hop latency, and `t_mkt`, the market clock when it was sent
(in replay, the recorded day's; `ts` is the wall clock). A frame that carries a market's
tick names that market in `lat`, for the browser's latency (§12.5). The page re-bases its market
clock on each frame (`core/lib/marketClock.ts`) and measures against it everything compared
with market timestamps: the signal countdown, time held, the feed's age, the top-bar clock
and the minute a save applies from. Headlines and latency stay on the wall clock. Frames are
serialised with pydantic and the standard `json` module; throttled channels send only the
latest state of the window.

One pusher task sends them all.
- A pass that fails is logged, and the next pass carries on.
- A frame for an index the session does not have is skipped: one queued before a new day's
  session replaced the old.
- With no page connected nothing waits to be sent (prices, chains, flow), because the next
  `hello` carries it all.
- A page 64 frames behind is dropped: its socket is closed with 1008, and it connects again.
- More than 64 event frames due in one pass (the bars carried over hours of silence) go as one
  `hello` to every page, which says the same.

Client → server: `{"type":"ping"}` only, answered with a `pong` frame (queued like any
other frame: each socket has one task that sends). All mutations go through REST. The
client pings every 5 s and drops a socket whose ping has gone 15 s without a frame, then
connects again: a socket the network left half-open never reports
its close, and the page would otherwise show frozen prices with no banner. Silence is
counted from the ping sent, so a hidden tab's slowed timers are not taken for it. A
dropped or stopped socket's handlers are detached, so its late close event cannot touch
the next socket's state.

On reconnect the client receives a fresh `hello`, so no event replay is needed. Every open
page also gets one when a feed gap's minutes are repaired (`CandlesRepaired`, §5.3), so its
candles and interval charts reload with the real minutes.

### 9.3 Raw feed (`/ws/raw`)

The Live Feeds drawer's Broker ticks (§10.2) on a socket of its own, so its load can neither
slow nor drop the frames of `/ws` (which drops a page 64 frames behind), and the hub
stays as it is. Display only: nothing is stored and nothing reaches the engines.

`core:api/raw.py:RawTap` listens to the tick bus and keeps the last 2,000 ticks; it follows a
new day's session as the hub does, and starts empty then. While a page is connected, a
pass every 250 ms takes the ticks that arrived since the last and sends each page one
frame of those that pass its filter, the newest 500 at most (the rest counted as skipped).
A page joins in the same step as its `raw_hello` is built, so each tick reaches it once:
in the hello, or in a later batch. A page more than 16 frames behind is dropped. Names and
groups are read when sending, not on each tick (the names are kept for 10 s): the name is the
trading symbol from the
session's contracts (the instrument master, the indices' strikes, MCX futures and options,
the macro contracts, SENSEX, the cTrader symbol), otherwise the key; the group
is the index for its spot, future and option-chain keys, then Shares, MCX, Macro, cTrader,
Coinbase, or Other.

Server → client, `{type, t_out, t_mkt, payload}`:

| type | when | payload |
|---|---|---|
| `raw_hello` | on connect, and after each filter | `{provider, rate, skipped, ticks, groups}`: the newest 1,000 buffered ticks that pass the filter, and the groups to filter by |
| `raw_ticks` | every 250 ms while connected | `{provider, rate, skipped, ticks}` |
| `pong` | answering a ping | none |

A tick (`RawTickOut`) is every field of `Tick` (§6.1; a null: the feed did not send it), `t_in`, `name`, `group` and `source`: the connection that delivered it, stamped by the
hub (`upstox`, `ctrader`, `coinbase`, or `synthetic` or `replay`, whose one stand-in serves every
feed, so a replayed tick does not say where it was first recorded from). `ticks` are newest first,
and `rate` is ticks a second over every instrument across the last 2 s. Client → server:
`{"type":"filter", groups, text}` (no groups: all; text found in the name or key, case ignored) and
`{"type":"ping"}`. The page opens the socket while the tab shows, reconnects with backoff, and sends
its filter again on reconnecting.

### 9.4 A page's own socket

Something only one page shows, and that moves often, has a socket of its own instead of a frame
on `/ws`: the next expiry's chain (§17.3) and one share (§27.3). The main socket's frames go to
every page, and a page that cannot keep up with them is dropped.

`core:api/sockets.py:serve_while_open` runs one. The socket being open is the watch: its closing,
for whatever reason, ends the sending and lets go of what was watched. The page sends nothing. The
server closes it with 1012 when a new day's session replaces the one it was reading, and with 1013
after `{type: "unavailable", reason, retry: true}` while the session is still starting; the page
reconnects after both. An `unavailable` with `retry` false is final and closes with 1000.

On the page `core/api/ownSocket.ts:OwnSocket` is the other end: it reconnects with exponential
backoff, but not after a final `unavailable`, and a stopped one's handlers are detached.

### 9.5 The day's disclaimer

Once a day, before anything can be changed, the user accepts that the app is no investment advice
and that its author is not liable for their losses. The wording is in `core:disclaimer.py`. No
setting turns it off.

- **The day** is the IST date by the wall clock, in a replay too, and the server alone judges it.
  Weekends and holidays count.
- **The record** is a row of `disclaimer_acceptances` (§8.1) with the wording accepted and `via`,
  `web` or `cli`. A day is accepted when it has a row with the wording in force, so new wording is
  asked again the same day. One acceptance serves every browser and app on the database. The table
  is read each time and never cached, because another process may have written the row.
- **Where people sign in** (§9.6) each user accepts for themselves: the row has their `user_id`, the
  server judges a change by who sends it, and the hub keeps each page's user and sends the state
  to that user's pages. A row with no user does not count then, nor a user's with the sign-in off.
- **The refusal**: `core:api/deps.py:require_disclaimer` is a dependency of every router under
  `/api`, put there by `create_app`, so a new route has it too. Until the day is accepted, any
  method but GET, HEAD and OPTIONS answers 403. Three routers are left out: the disclaimer's own,
  the sign-in's (§9.6), and the metrics', whose only change is the page's latency summary. The daily
  Upstox login is a GET.
- **What carries on**: the feed, recording, signals, and the targets, stops and settlement of open
  trades. Only what the user does waits.
- **The page** gets the state in the `hello`, and in a `disclaimer` frame when it changes: the hub
  compares it once a second, which finds midnight, another tab's acceptance and the command's alike.
  Until it is accepted `Disclaimer` (§10.2) lies over the page, which is in sight and out of use.
- **Not accepting** closes the page, not the server, which goes on as above. Nothing is recorded, and
  the page asks again when it is next opened.
- **The command** `core:tools/accept_disclaimer.py` (`make accept`, or `dist/<app>/run.sh accept`)
  is for scripts, and for a user the page or the server will not let in. It shows the wording and
  takes a typed `yes`; `--yes` (`make accept YES=1`) asks nothing, and with no terminal it is
  required. It writes the row to the database itself, with the app running or stopped, and never
  makes or upgrades a database. Where people sign in, `--name` (`make accept NAME=...`) says who
  accepts; a sole user need not be named. It ends with 0 once the day is accepted, else with 1
  (which `make` reports as its own 2).

### 9.6 Signing in

An app on the internet asks everyone to sign in, with a name and the 6-digit code of an
authenticator app. The setting `sign_in` (§3.1) turns it on. It is off by default, for the owner's
own machine: then whoever opens the page can use the app, and nothing of this section shows.

- **Users** are all equal: they share the trades, the bank and Admin. A name is a name only, and
  nothing is sent to it. There is one key per user; two phones can scan the same QR code.
- **The code** (`core:codes.py`) is TOTP (RFC 6238: SHA-1, six digits, a new one every 30 seconds),
  worked out from the key and the wall clock, never the market clock. It is taken one step early or
  late, and once only.
- **Making a user** is done on the command line alone (`core:tools/users.py`); the page has no
  sign-up. The command draws the QR code in the terminal (`segno`; nothing is sent anywhere) and saves
  the user once a code from the phone proves the scan. `--no-check` leaves the proof out, for a
  picture (`--qr`) sent to someone else.

| Command | In a bundle | Does |
|---|---|---|
| `make user-new NAME=...` | – | writes the user, and `TRADEDISHA_SIGN_IN=true`, to `deploy/home.env`, the settings of a server not started yet |
| `make user-add NAME=...` | `dist/<app>/run.sh user add NAME` | adds one to the home's database, and makes the database if there is none |
| `make user-list` | `user list` | the names, when added and when last signed in; never a key |
| `make user-reset NAME=...` | `user reset NAME` | a new key, for a lost phone; the old one and its browsers end |
| `make user-remove NAME=...` | `user remove NAME` | ends their access at once |

- **The first user of a server** is made before it is deployed, as its database does not exist yet. The
  app takes each key in the setting `users` once, at a start (`core:users.py:Users.seed`), so a user
  removed since stays removed, and a new key under a name already there replaces that user's.
- **Nobody to sign in**: with the sign-in on and no user, the app does not start, so that it never
  comes up open. The commands write to the database themselves, with the app running or stopped.
  `user add` makes the database when there is none; no command upgrades one: a database without
  the users' table is left alone, with word to start the app once.
- **A sign-in** lasts until midnight IST, when the disclaimer is asked again too, and survives a
  restart. It is a random token in a cookie: `HttpOnly`, `SameSite=Strict`, `Secure` over HTTPS, with
  the port in its name, as two apps on one host share their cookies. The database has only its hash.
  It ends sooner on Sign out, or when its user is removed or given a new key.
- **Guessing.** Five wrong codes from one address (an IPv6 /64 counts as one) stop every code from
  it for 5 minutes, then twice as long each time, up to a day. Twenty for one name in a day, from
  anywhere, stop that name until midnight. An unknown name gets the same answers and waits. The
  counts are in memory, so a restart clears them. A browser already signed in is not affected, but
  whoever knows a name can stop new sign-ins with it for the day, so a name should not be easy to
  guess. Behind a proxy on the same machine the address is the one the proxy gives
  (`X-Forwarded-For`, which the server takes from this machine alone).
- **Closed by default** (`core:api/signed_in.py`): one check in front of the routes refuses every
  `/api` path with 401 `sign_in` and every socket. Open are `/session` and `/up`, and what a
  connector declares (`ConnectorDeclaration.open_paths`): Upstox's way back from its login, which
  comes without the cookie and takes only a `state` the app issued (§13.1). An open socket is closed
  with 4401 within a second of its sign-in ending. The API's own description (`/docs`) is not
  served. The page's files are open, as they hold no data. A test tries every route and socket of
  the full app.
- **The page** (`core/lib/session.ts`): `Gate` asks `/session` first, and shows `SignIn` or the app. It
  asks again when the socket closes or a call answers 401, which is how midnight shows. The name last
  used in the browser is filled in. `UserMenu`, at the end of the top bar, has the name and Sign out,
  which is not the broker's Logout. Signing in or out loads the page again, so nothing of the last
  user stays in it.
- **What it does not do.** The code is the only factor. The keys are stored as they are, as every
  authenticator scheme must, so whoever can read the database, a copy of it or the server's `.env` can
  sign in. It needs HTTPS off the machine, and a machine's clock right to half a minute. It is no
  permission to share: Upstox's API policy and Coinbase's terms are about who sees their
  data, signed in or not.

### 9.7 Other websites

*Package:* `core` (`core:api/signed_in.py:OwnSite`).

A browser lets any page it has open connect a socket to any address, this machine's included, and send
it a POST with no body. So one check stands in front of every `/api` route and every socket, with the
sign-in on or off, and refuses with 403 `other_site` what another website's page sends. The browser
says whose page it is, in `Origin`.

- **Allowed** are the app's own page, the `cors_origins` (the Vite dev server), and a request with no
  `Origin`: a script, a page opened by its address, and the way back from the broker's login.
- **The app's own page** is one from the `Host` the request was sent to. On an app that only its own
  machine can reach (the sign-in off, and `bind_host` a loopback address) it is one from `localhost`
  or a loopback address instead, at any port: another site can point its own name at this machine,
  and `Host` is then that name. An app like that behind a proxy needs the proxy's address in
  `cors_origins` (`TRADEDISHA_CORS_ORIGINS`, a JSON list that replaces Vite's; README has an
  example).
- **Open to other machines, the app asks everyone to sign in.** With `sign_in` off and a `bind_host`
  that is no loopback address, the page's own `Host` is whatever name the request came by, so a site
  that points a name at this machine would pass for the app's own page. The app does not start that
  way (`core:main.py:refuse_open_bind`, and the log says why): it takes the sign-in, a loopback
  address behind a proxy, or `open_bind` said outright, for a port nothing else reaches.
- **What it does not do.** A page's plain GET to its own site carries no `Origin`, so a site that points
  its name at this machine could still read what a GET answers. It cannot open a socket or change
  anything.

## 10. Frontend core

*Package:* `frontend/src/core/`, with `frontend/src/main.tsx` and the app files in
`frontend/src/apps/`; each market's part is in its module (§21.2, §26.2, §27.3), and everything
about paper trades and the bank in `frontend/src/modules/trade/` (§10.4).

### 10.1 Layout

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ TradeDisha  ● LIVE 11:42:07  ● Feed 0.4s   NIFTY 24,512.40   FUT 24,548.10   │
│                       Dashboard   Trade 1    Equity ▾   Admin ▾   ☾   Logout │
│ NIFTY 24,512.40 +0.42% │ SENSEX 80,911.05 +0.38% │ GOLD 1,34,914.00 −1.31% │…│
├────────────────────────────────────────────────┬─────────────────────────────┤
│ NSE [NIFTY] Equity │ MCX GOLD GOLDM SILVER …   │ OPTION CHAIN             [–]│
│  ┌ INDEX ─────────────────────────────── [–] ┐ │ NIFTY  [17/11/2026 ▾]       │
│  │ Spot 24,512.40  Fut 24,548.10             │ │ PCR 1.18   Max pain 24500   │
│  │ [AUTO 24,512 +0.82%] [IT 37,880 +1.24%] … │ │                             │
│  │ ▸ Details                                 │ │─────────────────────────────│
│  └───────────────────────────────────────────┘ │ OI ΔOI IV LTP │STRIKE│ LTP… │
│  ┌ SIGNAL ────────────────────────────── [–] ┐ │ ...                         │
│  │ BUY NIFTY 24500 CE   Live 142.5 T 185.3   │ │ ▌ 24500 ATM row highlighted │
│  │ Fired 140.0 T 182.0 S 119.0  04:12 left   │ │ ...                         │
│  │ [ Paper trade ]                           │ │                             │
│  └───────────────────────────────────────────┘ │                             │
│  ┌ MARKET VIEW ───────────────────────── [–] ┐ │                             │
│  │ Bearish ─────────┼──────▮ Bullish  62 Bul.│ │                             │
│  │ ───────────────────────────────────────── │ │                             │
│  │ EMA 9/21 cross   +0.71   0.133   +0.095   │ │                             │
│  │ …  Order flow +0.31                       │ │                             │
│  └───────────────────────────────────────────┘ │                             │
│  ┌ PRICE CHART ───────────────────────── [–] ┐ │                             │
│  │ 1-min candles, EMA9/21, VWAP, ▲▼ markers  │ │                             │
│  │ net volume ▆▂▇▃                           │ │                             │
│  └───────────────────────────────────────────┘ │                             │
│  ═══════════ drag: chart height ═════════════  │                             │
│  ┌ OPEN PAPER TRADES ─────────────────── [–] ┐ │                             │
│  │ 24400 PE ×75  98.0 → 85.5  −₹938  [Close] │ │                             │
│  └───────────────────────────────────────────┘ │                             │
│  ┌ SIGNALS TODAY ─────────────────────── [–] ┐ │                             │
│  │ 11:38:00  24500 CE  142.5  …  active      │ │                             │
│  └───────────────────────────────────────────┘ │                             │
├────────────────────────────────────────────────┴─────────────────────────────┤
│                       TradeDisha by Anuj Jain · PolyForm Noncommercial 1.0.0 │
└──────────────────────────────────────────────────────────────────────────────┘

A minimised panel is its title bar alone, with a one-line summary (the option chain and
the headlines go to the right-hand strip instead):
  ┌ PRICE CHART  last 24,512.40 ─────────── [▾] ┐
```

Minimum supported width 1280 px. The chain panel and the price chart are resizable (see
"Resizable layout" in §10.2). Every panel can be minimised ("PanelFrame" in §10.2).
The main column scrolls; its panels come in the order drawn above until the trader moves
them ("Panel order" in §10.2).

**Footer** (`Footer`): one line along the foot of every page, the dashboard and the Trade page
alike, crediting the author and linking to the licence's text. It is the same in every app and
cannot be hidden. The licence is PolyForm Noncommercial 1.0.0 (`LICENSE`), whose `Required Notice:`
line goes with every copy that is shared.

**Right column with headlines.** The right column holds the option chain on
top and Headlines (§11) below it, with a horizontal drag divider between them:

```
NIFTY tab                           Headlines minimised
┌────────────────────────┐           ┌──────────────────┬──┐
│ OPTION CHAIN       [–] │           │ OPTION CHAIN [–] │‹ │
│  strikes …             │           │  strikes …       │h │
├────── drag ────────────┤           │                  │e │
│ HEADLINES          [–] │           │                  │a │
│ TODAY                  │           │                  │d │
│▌09:50  SBIN BHARTIARTL │           │                  │l │
│▌SENSEX up 400 pts, …   │           │                  │… │
│ YESTERDAY              │           │                  │  │
└────────────────────────┘           └──────────────────┴──┘
▌ = unseen (accent bar). Earlier days' rows are muted.
```

- Both expanded: the chain fills, headlines take the remembered height.
- One minimised: it leaves the column for the 28 px strip on the right edge, a button
  with its name written down the strip ("option chain", "MCX options", "shares",
  "headlines"), and the other fills the column. The button expands it.
- Both minimised: the column goes and the strip is all that is left, a button for each,
  the chain's first.
- There is no way to take the headlines off the page: minimised is their only hidden
  state, and the top bar has no Headlines button.
- On an MCX tab the metal's MCX options (BullionOptions, §26.2) take the chain's place, and on
  the Equity tab the list of shares (§27.3). Each behaves as the chain does.

### 10.2 Components

- **TopBar**: the brand, a link home to the dashboard; a borderless status strip with the
  market status (pre-open / live / closed / holiday, with the IST clock), feed health with
  tick age colour (green < 2 s, amber < 10 s, red otherwise) and, in a replay, the day
  replayed (the login shows only as the Login or Logout button, §13.1); the open tab's
  tickers (TabTickers, below); on the right the pages as tabs, Dashboard · Trade (`#trades`;
  the `trade` module's page, §10.4, which holds the bank too) with icons, the open-trade
  count on Trade while another page is open and, on Dashboard, an amber count of the panels
  minimised, naming them on hover; then the tools: the modules' menus (Equity, §10.5), Admin (a
  menu holding Config, Live Feeds, Storage, Logs, Latency, Ops, App, Upstox and cTrader, with a
  chip beside it while cTrader's token, or the Analytics Token when it is the login chosen, is
  missing or expired, or cTrader refuses its login) and the theme switch; last the account: Login or a green Logout (neither on
  the Analytics Token, §13.4), then, where people sign in, the user's name and Sign out
  (`UserMenu`, §9.6). There is no Restore panels or Headlines button: each panel expands
  from its own frame, or the chain and headlines from the right-hand strip. The tick age is
  fixed-width so nothing moves as it changes; the bar wraps onto a second line instead of
  scrolling. Both pills follow the tab, through its market's module (`pill`, `lastTickTs`):
  on an index tab they read NSE status and the newest index tick; on an MCX tab
  `MCX LIVE` / `MCX CLOSED` and the newest bullion tick; on the Equity tab `Shares LIVE` /
  `Shares CLOSED` and the newest share tick. While that market is closed, a
  quiet feed is shown muted instead of amber or red; a feed that is not connected, or a lost
  backend ("Backend: disconnected, retrying"), is always red. The feed pill's hover names
  the provider, its state and the instruments subscribed, and says when the broker refused
  the socket (its connection limit). The pills and the clock are drawn by `LiveStatus`
  (`core/components/Live/Live.tsx`), so the bar itself stands still (§12.4).
  - **Hover card** (`HoverCard`): Trade shows a read-only preview under the button, after a
    quarter-second hover (a pass across the bar opens nothing) or on keyboard focus; it stays
    while the pointer moves into it and closes on leaving, Esc or a click, which does the
    button's own thing unchanged. No card while its full view is showing (the Trade page), and
    the button carries no native `title`, which would cover the card. A card is mounted only
    while open, so what it reads costs nothing otherwise.
    - Trade: every open paper trade in all markets, one line each (market, instrument,
      quantity, entry → now, live net P&L and the hint with its reason (§28.5), live from
      `paper_trade` frames), the total, or "No open paper trades." (`OpenTradesPeek`), and
      with shares held a line "Shares held (n)" with what they would make if sold now. The
      card is wider than others (up to 42rem, `HoverCard wide`) so each trade stays on one
      line.
- **TabTickers**: the open tab's prices in the top bar, after the status strip: on the NSE tab the
  index spot and its near-month future (`NIFTY FUT`); on an MCX tab the contract, then its metal's
  world future once priced (`XAGUSD-F` for SILVER and SILVERM, `XAUUSD-F` for GOLD and GOLDM,
  §23.4), then its spot price once cTrader has one (XAGUSD, XAUUSD). Each shows its name, price
  (larger, flashing green or red on a tick), and day change % by sign; the metals, their world
  futures and spot have the liveness dot, and are dimmed, as on the rates strip (below). Two
  highlights:
  - **Day high / low**: while the price is at or past the day's high (low), a green (red)
    ring and tint and a solid `DAY HIGH` (`DAY LOW`) badge; held 15 s of market time
    after the last touch, the badge outlined. None before the day has a range. Ranges:
    index spot and future from §18.3, a contract from its card (§26.2), spot from §23.2.
  - **Fast move**: a chip while the price has moved at least the instrument's threshold
    in five minutes against `ago_5m` (§18.3): 0.20 % for the index and its future, 0.25 %
    for gold, 0.40 % for silver; `▲ +0.42% · 5m` tinted green or red, solid with a double
    arrow from twice the threshold. The hover gives the move and the thresholds.
  Each market's module picks its tab's tickers (`MarketContribution.Tickers`:
  `modules/nse/tickers.ts`, `modules/bullion/tickers.ts`) and `core/lib/tickers.ts` judges
  both marks (pure, display only, the thresholds are constants). The module's component
  reads its own prices and the market clock, so their frames re-render only it, never `App`.
  The hover gives the source and the day's range.
- **RatesStrip**: a thin strip under the top bar on every page: NIFTY and SENSEX (NSE), then
  gold's prices together and silver's together, each metal in the order MCX, future, spot:
  GOLD, XAUUSD-F, XAUUSD, SILVER, XAGUSD-F, XAGUSD. NIFTY, SENSEX, GOLD and SILVER are always
  there; the world futures (Coinbase's, §23.4; the hover names the contract) and the spot
  prices (cTrader's, §23.2) each once priced, and not clickable. Each has its price and day
  change % (green up, red down by sign, muted flat).
  - **Groups** (`RateGroup`): the indices, gold and silver each stand in a group of their own.
    Gold's has a gold ground and outline and silver's a silver one, from theme colours set
    apart for the dark and the light page (`--gold`, `--gold-tint`, `--silver`,
    `--silver-tint`); the indices' is plain. The ▾ at a group's head hides its prices down to
    its name and their count ("INDICES ▸ 2", "GOLD ▸ 3") and shows them again, so the strip
    fits without scrolling; all three may be hidden. Remembered in the browser
    (`tradedisha.ratesHidden.<index|gold|silver>`). Display only, and apart from the exchange
    labels' switch below, which hides tabs too.

  NIFTY is the live spot against the stats' previous close; SENSEX comes from
  `quotes`; the metals from `bullion`. A rate not known yet (synthetic has no SENSEX) shows "—".
  A click opens the entry's tab on the dashboard: NIFTY its tab, GOLD or SILVER its MCX tab;
  SENSEX has no tab and is not a button, nor is an entry whose tab is not there. Too narrow a
  window scrolls it sideways. Each market's module builds its own entries
  (`MarketContribution.RatesPart`: `modules/nse/rates.ts:nseRates`,
  `modules/bullion/rates.ts:bullionRates`; the `Rate` they share is in `core/lib/rates.ts`)
  and reads its own store, and `LiveRatesStrip` gives them the market clock once a second,
  so their frames never re-render `App`.
  - **Liveness dot** (`PriceDot`, `core/lib/liveness.ts`): before each gold and silver price, MCX's,
    the world future's and spot, on the strip and in the top bar's tickers, judged on that price's
    own last tick on the market clock, once a second (`modules/bullion/liveness.ts`). Green, live;
    amber, slow; red, not updating; a grey ring while its market is shut. Red and the ring also
    dim the name and price beside them (never the dot), and the hover gives the state and the
    last price's time. The MCX contracts and spot gold are slow after 3 s and not updating after
    9 s; spot silver, quiet for more than 3 s about half the time on a healthy feed, after 30 s
    and 90 s; a world future after 10 s and 30 s. Display only: trades on MCX stop at the
    server's own limit, 15 s (§22.2), and the spot vote stops counting at 180 s. MCX is shut by
    the server's status; spot from 17:00 to 18:00 New York time and over the weekend, five
    minutes wider at each end, and a spot price that still ticks reads as live whatever the
    hour; a world future is never shut. Spot's holidays are not known: on one it reads as not
    updating. The dot says that prices arrive, not that they move.
- **StatusBanner**: one band under the rates strip. Errors (login, feed gap, lost backend)
  are red with ⚠. A market's session state (closed, holiday, pre-open; NSE, MCX on an
  MCX tab, the shares' auctions and after-close session on the Equity tab) is an amber band
  with ⏸ and a bold title such as "NSE MARKET CLOSED", so it is never mistaken for a quiet
  feed. A band that means the screen shows last-known data (`stale`) also dims the main
  column and the chain, never the headlines. With the Analytics Token chosen (§13.4), a missing or
  refused one has its own words, which point to Admin → Upstox, and no Login link. The login
  band carries a Login link (`/api/auth/login`). On a tab whose market has a banner of its own
  (`MarketContribution.banner`) that market decides the band, given the server's. A feed that
  has not started, the login's problems among the reasons, still comes first; then:
  - on an MCX tab an outage of MCX's prices or of the index feed (which dims nothing there while
    MCX's prices are live), then the lines of the US releases file that could not be read (§25),
    then MCX's hours;
  - on the Equity tab the shares' own state alone: another market's outage says nothing of their
    prices.

  With no tab open, as in the shares app when it has no shares, the app's first market decides the
  band and which panels there are, as the server's banner is about that market. A replay whose
  instrument file is gone (`no_instruments`, §6.3) has a red band titled "No instrument file", which
  dims nothing: the index's prices are the recorded ones. The shares app's and the bullion app's
  say that nothing of theirs is replayed.

  A page reconnecting after it was connected shows the lost-backend band at once, not only once
  the retry fails; the first connect of a page load shows none. A page built for another app
  than the server runs (health's `app` is not the page's) shows a red band naming both, after
  the lost backend and before the server's banner: "This page is the nse app's, but the server
  runs the bullion app…". Only development can show it, as a bundle serves its own page.
- **IndexTabs**: the tabs grouped by exchange, each group behind a small muted label with
  a thin rule between (`core/lib/tabs.ts:tabGroups`): **NSE**: NIFTY and Equity, one tab for
  all the shares (§27); **MCX**: GOLD, GOLDM, SILVER and SILVERM, one tab per contract loaded
  (§22). Markets on one exchange share its group, in the app's order. A group with no tabs is
  left out. Each tab is named for assistive tech with its exchange ("MCX GOLD"). Selection
  drives chart, meter, signal, evidence and chain panel. The selected tab survives a
  reconnect and gives way to the first tab offered when no market offers it (a metal not
  loaded; `settleTab` in core's store). Each exchange label is also a switch ("NSE ▾"): it
  hides that exchange's tabs down to the label and their count ("NSE ▸ 2") and shows them
  again (`core/lib/tabs.ts:shownGroups`). The choice is kept in the browser
  (`tradedisha.hiddenExchanges`). A hidden exchange's rates leave the RatesStrip too (NSE:
  NIFTY, SENSEX; MCX: GOLD, SILVER; the world prices always stay,
  `core/lib/rates.ts:visibleRates`). It is display only, so a hidden exchange's data, signals
  and trades carry on. The last open exchange cannot be hidden; its label is then plain text. A
  selected tab whose exchange is hidden moves to the first open tab (`fallbackTab`).
- **Resizable layout** (`Divider`, `core/lib/layout.ts`): three draggable dividers: a
  vertical one between the main column and the right column, a horizontal one under the
  price chart setting its height, and a horizontal one between the chain and Headlines in
  the right column, shown only while both are expanded. Each is a 4 px handle with a wider
  hit area, `role="separator"`; the keyboard arrows move it 16 px a press, and a
  double-click or Home resets it to the default. Defaults and limits: right column 640 px,
  420–900 px and never more than 60% of the window; chart 256 px, 200–700 px; headlines
  280 px, 120–900 px and never more than 70% of the column. Sizes are stored in
  `localStorage` (`tradedisha.layout`) and clamped again on load, on every drag and on
  window resize, so a layout saved on a large screen cannot hide a panel on a small one.
  Dragging is throttled to one layout per animation frame. No library is used for this.
- **Disclaimer**: wraps the whole page. Until the day's disclaimer is accepted (§9.5) the page
  stays live and in sight, dimmed, but `inert`: out of the mouse's and the keyboard's reach.
  Over it, in the middle, is a panel two thirds of the window wide and high (higher when the
  wording needs it; where the window is too short for that, the points scroll). It opens with
  the disclaimer in short, on a tint, and then has the points, each a title with its meaning
  beside it. Along the bottom are a box to tick and, beside it, "Accept and continue", solid,
  which waits for the tick. At the right, apart from them, "I do not accept: close TradeDisha"
  takes the whole page down, its socket too, and closes the tab; where the browser does not
  allow that, `Closed` says that the app is closed, with a button to open it again. Neither
  Escape nor a click outside closes the panel. A refusal is shown on it, and a new day's starts
  unticked.
- **Sign-in** (`Gate`, `SignIn`, `UserMenu`): only where people sign in; §9.6.
- **PanelFrame**: the frame around each of the eight dashboard panels (`tiles`, `bias`
  "Market view", `signal`, `trades`, `chart`, `history`, `chain`, `news` "Headlines"). It
  owns the box and a 32 px title bar with the panel's title and one minimise / expand
  button; the panel components inside draw no box or duplicate heading of their own.
  Minimised, only the title bar is left, with a one-line summary (`core/lib/panelSummary.ts`:
  spot and change, or on an MCX tab the contract's price and the ratio; strength and
  label; signal with entry and time left; open trades with live P&L; last close; signals
  today), and the panels below move up. The chain and the headlines go to the right-hand
  strip instead (SidePanel, below). Contents are not rendered while
  minimised, except the price chart, which is kept in the page hidden so its zoom
  survives (`keepMounted`). The state is remembered in `localStorage` (`tradedisha.panels`).
  There is no full-screen state. A panel an app's page has not got (the open trades in an
  app without `trade`, the signal, market view, trades and history on the shares' tab,
  `MarketContribution.absent`) is neither drawn nor counted; its saved state and place are
  kept.

  The chart-height divider is rendered only while the chart is expanded. While any panel
  is minimised, the TopBar's Dashboard tab carries a count of them (`Panels.hidden`,
  named by `PANEL_NAMES`); each is expanded from its own frame, or from the right-hand
  strip. State is shared by every tab. A minimised `signal` panel opens itself when an active
  signal id not seen in this page load arrives, and `trades` likewise for an open trade id;
  minimised again, it stays down until the next new id.
- **Panel order**: the main column is six panels, each moving on its
  own, drawn in a remembered order; the default is `tiles`, `signal`, `bias` (Market
  view: the meter with the evidence table and order-flow line below it, full width),
  `chart` (with its height divider), `trades`, `history`. Each PanelFrame has move-up and
  move-down buttons beside minimise; the button with nowhere to go is disabled. The index
  tabs and the option chain do not move. The order is kept in `localStorage`
  (`tradedisha.panelOrder`); a stored list is read tolerantly (unknown and repeated ids
  dropped, missing units added at the end). The default order comes back only by moving
  the panels. A move steps over a panel the page has not got, so it always shows. Units
  are keyed, so a moved chart is not remounted and keeps its zoom. `core/lib/panels.ts`
  holds the order logic.
- **SidePanel / SideStrip** (the right-hand column holding the option chain and the
  headlines, and the strip beside it): a minimised chain or headlines panel leaves the
  column for the 28 px strip on the right edge (`SideStrip`, "Minimised panels"), a
  "show" button each with the panel's name; with both minimised the main column takes
  the freed width (the chart resizes with it), and the width divider is not rendered.
  The remembered width is used again on show. Minimised means not rendered only: the
  chain keeps updating in the store, and indicators, signals and recording are
  unaffected. The rules are in `RightColumn` (§10.1 "Right column with headlines").
- **Headlines** (§11): a scrolling list, newest first, grouped by IST day
  under sticky headers: Today, Yesterday, then `Fri 14/11`. Each row: time (`HH:MM`; the
  day is in the header), the stock symbols as chips, the heading as a link opening the
  article in a new tab (`rel="noopener noreferrer"`; a link that is not http(s) is shown
  as plain text), and the summary behind a click (`aria-expanded`). No thumbnails.

  Colour (`core/lib/news.ts`), never green or red, which mean bullish and bearish here:
  - Freshness: the time is accent within the last hour, normal earlier today; an earlier
    day's row (time and heading) is muted, and so is its header.
  - Unseen: an accent bar down the row's left edge (`core/lib/useNewsSeen.ts`). While the list
    is on screen the newest headline is recorded as seen (`tradedisha.newsSeen`), but the
    bar is measured against what had been seen when the panel opened, so a new headline
    keeps its bar until the panel is next opened; nothing is unseen on a first visit.
  - Chips by index, from the stock list: a neutral tint for a NIFTY stock; muted for a
    stock with no index given. The chip's tooltip says which: "In NIFTY" or "Not in the index
    list".

  Stale-price dimming applies to the chain only, never to the headlines. States: "News
  needs the Upstox login", "Loading headlines", "No headlines in the last 7 days", and a
  muted error line ("Headlines unavailable: …"). When a login ends or a fetch fails, the last
  good list stays under its line. The panel id is `news`; it does not move. Minimised, it waits
  in the right-hand strip under its name alone (no summary of new headlines there). There is no
  hidden state of its own. Its height is `newsHeight` in the stored layout (default 280 px,
  120–900, clamped like the others; a stored layout without it gets the default).
- **BiasMeter**: horizontal gauge −100…+100 with a marker at the bias, the strength and
  label under it ("expiry day" beside them on one), the neutral band shaded around zero
  (the focus's `neutral_band`, `core/lib/signalBias.ts:neutralBand`) and the minute close
  the reading is of ("as of 11:42:00"; "waiting for first minute" before one). The marker
  eases to a new value.
- **PriceChart**: resizes with its container (its height is the layout's).
  `lightweight-charts` candlestick; the fast and slow EMA, VWAP (dashed) and supertrend
  line series, named in the legend; signal markers (▲ a call or long, ▼ a put or short)
  with the signal named beside them. A chart may be given no lines (a share's names its
  own, or none) and prices to mark across it with dashed lines (`levels`: a share's day
  before). A second pane below shows **net volume** per minute: a histogram of buy − sell
  volume, green above zero and red below, from the near-month future on index tabs and the
  metal's future on an MCX tab; it takes an eighth of the chart's height. The legend gives
  net, buy and sell for the minute under the crosshair (or the latest); minutes without
  side data have no bar. The legend and the interval switch sit in a narrow column left of
  the chart (`ChartSide`), so neither takes a row above it. The switch (`ChartIntervals`:
  10s · 30s · 1m · 5m, remembered in the browser as `tradedisha.chartInterval`, one choice
  for every tab) sets the bar size (§5.2). At 1m the chart is drawn from the market's own
  `candle` frames. At the others, `LiveIntervalChart` loads `GET /chart/{name}` once (again
  after a reconnect, since `hello` clears those series), then keeps it from `chart_bar`
  frames. Bars that arrive while it loads are held (up to 100) and merged over the loaded
  series, and an answer for an older request (the interval changed meanwhile) is dropped.
  A failed load is tried again after the next `hello`, and at once with **Retry** beside the
  reason. The chart redraws in full only when
  a series stops extending the one drawn (its last bar is neither the drawn last bar nor
  the next), so a load that replaces the series cannot be mistaken for one more bar. Lines
  and net volume are those of the chosen bars, the axis shows seconds below a minute, and
  signal markers sit on the bar that holds their minute. On the 1-minute chart, hovering a
  bar shows that minute's bias by the cursor (`Bias +0.42 Bullish · 42`, 13 px, coloured
  by its label; it moves to the left of the cursor near the right edge and goes when the
  mouse leaves). The points are today's `bias_minutes` rows, sent as `bias` in each
  `/candles/{index}` and `/bullion/{metal}/candles` answer (and so in `hello`), then added
  from each `bias` frame (store `biasPoints`, per index or metal). A minute with no stored
  bias (a backfilled candle, the bar still forming) shows nothing; the other intervals
  show none, since the bias is worked out per minute. At every interval a **bias bar**
  runs along the top of the chart, as on a trade's chart (§28.6; `components/BiasBar`):
  each bar's bias is the latest minute recorded within it (its own minute at 1 m, the
  minute it falls in at 10 s and 30 s, the newest so far at 5 m;
  `core/lib/biasBar.ts:biasRuns`), and bars in a row that show the same minute make one
  stretch, from half a bar's spacing before the first to half after the last (placed from
  `timeToCoordinate` on the next frame after new bars, a scroll, a zoom or a resize, and
  clipped off the right price scale). Red (Bearish), grey (Neutral) or green (Bullish),
  deeper the larger |bias|; its number stamped at the first stretch and at each that has
  moved 0.10 from the last stamped, with room; hovering a stretch shows the minute's close
  and `biasHoverText`. A bar with no bias (backfilled, or the minute still forming) leaves
  a gap. A **Bias** checkbox in the side column, on every tab and on by default, hides it
  (`tradedisha.chartBias`, one choice for every chart). Display only. At every interval
  the bar still open is drawn after the closed ones (`core/lib/chartSeries.ts:withForming`,
  from the store's `forming`, which each `chart_forming` frame replaces and `hello`
  clears), so the last bar moves every 5 s; one not newer than the last closed bar is left
  out, so the close replaces it. The 1-minute chart reads it in `LiveMinuteChart`, so
  those frames re-render the chart alone. When a bar is added, the one before it is
  updated too (`update(bar, true)`): it was drawn while forming and gets its close. On an
  MCX tab the chart also shades the **London and US sessions** behind the bars
  (`core/lib/sessions.ts`, drawn by the `SessionBands` series primitive): London 08:00–16:30
  London time, with the LBMA gold-price auctions (10:30 "AM", 15:00 "PM") as dashed lines,
  and the US stock market 09:30–16:00 New York time. Each band is labelled at its start
  and the legend gives the day's hours in IST. Hours are kept in each city's own time and
  converted through its time zone, so daylight saving needs no edits. Saturdays and
  Sundays have no band, and foreign holidays are not known. A session's edge that falls in
  a gap between bars (MCX closed) sits at the end of the bar before the gap, and one still
  open runs on past the last bar. A **Sessions** checkbox under the interval switch, shown
  only on MCX tabs and on by default, hides them (`tradedisha.chartSessions`). Display only. On an
  MCX tab a **source** dropdown heads the side column (`ChartSource`): **MCX · Upstox**,
  the contract's future as above, **Future XAUUSD-F · Coinbase** (XAGUSD-F on the silver tabs;
  GOLDM and SILVERM show their metal's), its world future (§23.4), or **Spot XAUUSD ·
  cTrader**, cTrader's spot price (§23.2). One choice for every metal tab, remembered as
  `tradedisha.chartSource`; the spot option, and the future's, is disabled until its symbol has
  a quote, and until then the MCX chart is shown. The spot chart, and the future's, is a
  `LiveIntervalChart` of the symbol at every interval, 1 m included (its 1 m bars come as
  `chart_bar` frames, since it has no `candle` frame). It keeps the session bands, the
  contract's bias bar and, at 1 m, its bias on hover; it has no signal arrows and no
  net-volume pane (a broker's quote has no volume, so no VWAP line either). The panel's summary
  then reads `XAUUSD · cTrader`, or `XAUUSD-F (<contract>) · Coinbase`. Display only: the bias
  and signals come from the MCX future whatever is chosen.
- **SignalCard**: direction, symbol, the Fired and Live rows of entry/target/stop (§20.2; points
  shown on expiry day; ATR levels tagged "ATR levels" with the stop and target distances, index
  points for an option, rupees for a future; a future shows its rupees per point), an option's
  delta now and its time decay a day for one unit and for a lot (§18.2), when it fired with
  the bias strength and the config version chip (one from the trigger rule adds "Fired at the
  ask", with the spread), the notes of the three strongest indicators pushing its way,
  countdown, an
  open-trades block when there are open trades on that index or metal (each with direction,
  entry, live P&L and minutes open, its hint, and a tag when it is on the opposite side;
  closing is done from the OpenTrades panel), Paper trade
  button (disabled, with the market's reason, while the tab's prices are not live: "Feed not
  live: no price to trade at"), beside
  it a **Lots** box and the quantity it makes, and for a bullion signal what the click opens
  ("trades GOLDM ×3", from `trade`, following the lots typed). The Lots
  box starts at the lots the market last opened a trade with
  (`modules/trade/lib/ticket.ts:rememberedLots`, shared with TradeTicket, kept until the page
  reloads), else the default (`paper.lots`, or the bullion contract's in `trade`); it sends lots
  only once typed or remembered, so a box left at the default leaves the server's default to
  apply. Anything but a whole number from 1 to 100 disables Paper trade, with the reason beside
  the box. Beside it is the **Intraday / Carry** choice (§28.7), Intraday each time. With no
  active signal it says so, with the reason the last minute did not fire. The open trades, the
  button, the Lots box and the choice are the `trade` module's `SignalActions` (§10.4), not the
  card's: without it the card ends at the indicators' notes.
- **OpenTrades** (the "Open paper trades" panel): one row per open paper trade on the selected
  index: option and quantity (a mini named, "GOLDM FUT long"), entry, the bank's money in it
  ("Money in"), current price, target, stop, live net P&L, the net P&L at the target and at the
  stop (from the fill, after charges, side-aware), time open, a "manual" badge on a trade opened
  by hand, a "carry" badge (its last day on hover) and a "margin call" one (§28.7), the trade's
  hint with its reason on a line of its own under the row (§28.5), the chart icon
  (TradeChartButton), a Levels button, one that switches the trade to Carry or back to Intraday,
  and a Close button (Levels and Close disabled while that market's prices are not live). Levels
  opens the **LevelsEditor** under the row: target and stop boxes filled with the trade's, the
  net P&L at each as typed, Save (`PATCH /paper-trades/{id}/levels`, waits for the server, shows
  its refusal) and Cancel. Levels changed since the trade opened carry a `*`. Always on the page;
  with none open it reads "No open paper trades." The paper bank's strip (§29.1) heads
  the panel, and a refused close is shown under the rows. By default it sits second last in
  the main column, directly above Signals today. Its border takes the accent colour while a
  trade is open.
- **SignalHistory** (the "Signals today" panel): today's signals on the selected index:
  time fired, option, entry, target, stop, bias strength, status with the time it changed,
  the config version it fired under (`ConfigVersionChip`) and the outcome (§20.3): target, stop,
  neither or "following", with the best and worst move. A line above the table counts the day's
  scored signals by result. Shadow signals (§20.4) are listed greyed and tagged, with their own
  count line, and so are those above the entry ceiling (§7.4), tagged "over limit"; neither is
  drawn on the chart. Last in the main column.
- **EvidenceTable**: one row per indicator: name, note, raw values on hover, score bar,
  weight, contribution; greyed when `quality != ok` or its factor is off; group subtotals, and
  the bias they add up to in the last row.
  An info icon beside each name opens a `HoverCard` (§7.1 evidence info): source, hours, the
  data span in IST (dated when not the reading's day, "none yet" without data) and the last
  tick. Rows stored without info have no icon.
  Each factor row carries a read-only ON/OFF label (`FactorSwitch` without `onChange`),
  with "(off from the next minute close)" or "(on from …)" while the bias shown predates
  a flip; a footer counts the factors switched off ("Change in Config, Factors.").
  Under it, the **FlowLine**: the order-flow score and its three parts (§18.4), marked
  "recorded only, not used for signals yet" while the trigger is the shadow rule.
- **TradeTicket**: a dialog for a paper trade opened by hand (§28.1), from the option chain or a
  bullion card's Buy / Sell. It loads `GET /paper-trades/ticket` and shows the contract and
  expiry, the price now (the socket's, once it has one; marked "(not live)" when the feed does
  not carry the contract), what it fills at ("You buy at", the best ask, or "You sell at", the
  best bid), quantity, charges (each line once
  opened), the money needed to open it and the money free for it, and Target and Stop boxes
  filled with the signal rule's levels, with the net P&L at each (`LevelPnl`: as typed, if
  filled at that price, after charges, a level rounded to the tick as the server will keep
  it; the arrows move one tick), and a **Lots** box filled with the lots the market last opened
  a trade with (as on the signal card), else the contract's default (`paper.lots`,
  `bullion.<contract>_lots`); a whole number from 1 to 100 asks the server again, so quantity,
  charges and money needed follow, and Open sends it; anything else is refused without asking.
  **Intraday / Carry** (§28.7), Intraday by default; Carry, once picked, shows the last day it
  may be carried to, or why it cannot be, and Intraday is disabled with the reason when the
  server refuses it. The heading names a mini (GOLDM). Left as they are, the levels are worked
  out again at the fill; typed ones are kept (the note under the boxes says which). A refusal is
  shown and Open is disabled; while one shows the ticket is asked for again every 5 seconds, so
  it can be opened as soon as the reason has passed (the feed is back, money is free), without
  closing it. Open waits for the server (`POST /paper-trades/manual`), puts the
  trade in the store and closes; a refusal is shown under the boxes. Escape, Cancel or the
  backdrop close it.
- **The browser's tab** (`core/lib/pageTitle.ts`) names what is on screen after the app:
  "TradeDisha · NIFTY" (the dashboard's open tab), "TradeDisha · Trade", "· Trade · Shares", "·
  Trade · Analytics" or "· Trade · Bank statement", and "TradeDisha · Admin · Config" while an
  Admin drawer is open over either ("TradeDisha · Equity · Portfolio" for a module's menu,
  §10.5); the Live Feeds page is "TradeDisha · Live Feeds". A page names its views in
  `PageEntry.titles`. It is "TradeDisha · Sign in" at the sign-in, "TradeDisha · Closed" once
  the disclaimer is declined, and "TradeDisha" alone until a market has loaded.
- **Trade page** (`TradePage`): the paper bank's strip (§29.1; with a notice during a margin call,
  §28.7; what is in shares, borrowed, and kept for waiting orders, when there is any) on top,
  which stays in view as the page scrolls, then its views as tabs: **Trades** (`#trades`),
  **Shares** (`#shares`, in an app with shares), **Analytics** (`#analytics`) and **Bank
  statement** (`#bank`). Each has its own hash, so a reload, the back button and a link keep the
  view. Trade in the top bar opens the first. An app where shares are all that is traded has no
  Trades view and opens on Shares.
- **Shares view** (`#shares`, `ShareBook`, §30.1): **Holdings**, each share with its quantity,
  average, price now, cost, worth, the day's change, the net if it were sold now, target and
  stop, and all of them together (no total while one has no price); a share's name opens its
  purchases with their dates, when each settles, and whether a gain would be long term (held for
  over a year; for bonus shares, since they were listed: they are marked, as they carry the date of
  the purchase they came from, and so are those sold today). Buy and Sell open the ticket, Levels a
  small form. **Bought with borrowed money** (§30.4) is the same with what the trader put in, the
  loan and the interest so far beside each share, what all of it costs a day in the heading, a
  notice for each margin call, and Pay off, which asks once more. **Intraday** is the same for
  shares bought or sold short intraday, with the margin each holds; a short has Buy back and
  Sell. **Waiting for the auction** (§30.3) lists what nobody sold back: what they were sold for
  and when, the auction's day and the money kept aside. These three show only while there are
  any. **Company events** (`ShareEvents`, §30.2), while there are any: those that wait for the
  trader first, with Correct and Dismiss, then what is coming and what was done in the last 30
  days, each with its ex-date and what it did to the shares held. A holding says how many bonus
  shares are not on sale yet, and "paused", with the reason, while it is in doubt; its opened
  purchases have Correct by hand, for an event the broker never listed. **Orders**
  (`ShareOrders`), today's and those placed for the next day, which say so, and why one lapsed
  (§30.5): time, side (or Sell short and Buy back), quantity (3 of 10 while it is part
  filled), limit, what it filled at, charges, state and product; a waiting one has Change and
  Withdraw. **Sold today** (`SoldShares`): each purchase sold, with how it was charged and its
  net. **Earlier days** brings back the orders, with their fills, the sales and the company
  events of the dates picked.
- **ShareTicket**: a paper order for a share, opened from the share on the Shares tab
  (`ShareActions`) or from a holding. Buy or Sell, Delivery, MTF (margin funding, §30.4) or
  Intraday, a quantity (the default in whole lots; all there is, to close what is held), Market
  or Limit, and a target and stop for an order that opens something, both empty. Its heading says
  Sell short or Buy back when it does (§30.3): Sell with nothing held turns to Intraday, with a
  holding to Delivery, and with only shares on a loan to MTF. Under them, from the server, the
  price now, what it would trade at over the book's levels, what it comes to, the charges line by
  line, the money needed and free (or what a sale brings), what is held and the settlement day.
  It is asked again when anything changes, and every second: in an auction the last price stands
  still while the session and the auction's own price change. With MTF
  it shows what is borrowed and the interest that adds a day. Delivery and MTF are disabled for a
  sale with nothing held in them, and Intraday, or MTF for a purchase, with the reason, for a
  share that has none. Outside continuous trading (§30.5) it says what the order would wait for and
  what an auction would trade at now; where only limits are taken Market cannot be picked
  from Limit, nor Limit from Market after the close. A refusal is shown and the order cannot be
  sent. Here and in the forms that change an order or its levels, nothing is sent while a box
  holds something that is no number, since an empty box means the market price or no level.
- **Bank statement** (`#bank`, `BankStatement`): every cash move (§29.1), newest first by default:
  a "Newest first" / "Oldest first" button beside the filters, or the Date header (↓ / ↑), flips
  the order, which is remembered in the browser; only the display flips, the rows keep their
  figures and nothing is refetched. Each row: date and time (a day alone for money arriving),
  kind (Opening deposit, Deposit, Withdrawal, Premium paid, Option sold, Margin held, Margin
  freed, Evening settlement, Money arrived; Blocked and Settled for a trade stored without its
  payments; Shares bought, Shares sold, Dividend, Part of a share and Correction; Shares bought
  on a loan, Shares sold, loan repaid, Interest, Margin changed and Loan paid off; Kept for the
  auction and Bought at the auction; each with its meaning on hover), the trade
  (linking to the Trades view, or a share and its quantity, linking to the Shares view; another
  app's market's trade, `own` false, as plain muted text whose title says its detail is on that
  app's Trade page), the change in cash, margin and money arriving and the charges in it ("This
  move"), then cash, margin held, arriving and balance after it ("The bank after it"; the balance
  is what is free, cash less the margin held, in red at or below zero). It is filtered by market,
  kind and date range on the server, and refetched when a trade changes or the socket's bank
  shows a new cash move or money arrived.
- **Trades view** (`#trades`, `TradeLog`): paper trades, index options and bullion, filtered by
  market and dates on the server (the filters, `TradeFilters`, are kept in the trade store and
  shared with Analytics until the page is reloaded). Open trades come first under "Open now"
  with their unrealised total: the price now, net so far and time held, ticking from the
  socket's `paper_trade` frames (a close shows before the page refetches). Open trades stand
  out: their rows (with any levels editor or detail opened under them) are tinted in the accent
  colour with an accent bar down the left edge, and a pulsing dot sits before the trade's name
  and on the "Open now" row (still under reduced motion, without the pulse). A trade's first
  cell is its market and instrument with a neutral side tag (call, put, long or short) in place
  of a bull or bear colour. Each has a Close button (`POST /paper-trades/{id}/close`, as on the
  dashboard), disabled while its own market has no live price: the index feed for NIFTY, MCX for
  the metal contracts. Closed trades follow by IST entry day (count, won/lost by net, net); the
  exit-reason and fill-quality filters narrow them on the page and hide the open ones;
  non-`live` fills badged, trades opened by hand badged "manual". Every row, open or closed, has
  the chart icon (TradeChartButton); an open row has Levels beside Close, opening the
  LevelsEditor, and the switch to Carry or Intraday, as on the dashboard. A time on another day
  than expected (an open trade not opened today, a close on a later day) has its date. A trade's
  row opens its detail from `GET /paper-trades/{id}`: signal price, fill and slippage; target
  and stop; risk : reward from the fill; the net P&L at the target and at the stop; exit with
  reason and fill quality; gross, charges (each line once opened), net and the result in R (net
  over the money risked at the entry, to the stop it opened with, §28.3); its premium or margin,
  and what reaches the bank on which day; its type (Intraday or Carry) and, open, its last day;
  its evening settlements (day, closing price, amount, when paid); the signal (time, call, bias
  and strength, entry rule, order flow, spread, expiry, config version chip); what its instrument
  did after (§20.3 outcome); and the evidence table rebuilt from the signal's stored breakdown.
  An open trade's detail shows the price now, net and R so far instead of the exit. A trade
  opened by hand reads "Opened by hand: no signal is behind this trade" in place of the signal,
  outcome and evidence, and "Ticket → fill" for its slippage. A trade whose levels were changed
  lists each set of levels, when and at what price. Its hints (§28.5) are there too: the one
  showing (once closed, the one at the close), the first Book profit or Cut loss with its time,
  price and the net had the trade closed then, and every hint it has had, oldest first. A
  trade's row carries its hint as well.
- **Analytics view** (`#analytics`, `TradeAnalytics`): first **Today** (`TradeDay`, §28.8), above
  the filters and apart from them: the day's net, closed and open trades together and apart, hit
  rate and charges; the cash at the start, in, out and now, and what arrives later; then each
  trade, open ones first, with its times, prices, exit and net, its name opening its chart. It
  ticks with the socket's trades and is refetched when a trade or the cash changes and when the
  market's day turns. Shares sold that day, and company events on those held, are in its net,
  each with a figure and a table of their own; shares still held are not. A date beside it shows
  an earlier day, and "Back to today" returns. The rest is worked out on the page from the trades
  the shared filters leave, exit reason and fill included. The summary (`TradeSummary`,
  `modules/trade/lib/tradeStats.ts`) comes first. Headline figures for closed trades: net (with
  gross and charges), hit rate (won and lost; a win is a positive net), profit factor (money won
  ÷ money lost), per trade (expectancy) and the average R (each trade's net over the money it
  risked at the entry, §28.3),
  average win and loss, best and worst trade, max drawdown (the deepest fall of the running net
  from a peak, in exit order) and the longest run of losses. Open trades are counted apart with
  their live net. A footnote gives exits by reason, the average time held and exits not on a live
  price. Then the patterns of the closed trades (`modules/trade/lib/tradePatterns.ts`): the five
  **top gainers** and five **top losers** by net, a name opening the trade's chart; and tables
  **by weekday**, **by expiry** (expiry day, day before, other days, from `expiry_when`; with
  more than one market shown, a note that each trade is held against its own contract's expiry),
  **by entry time** (each hour) and **by time held** (under 5 min, 5–15, 15–30, 30–60 min, 1–3
  hours, over 3 hours). Weekday, expiry and hour are the entry's, in IST; a row with no trades is
  left out. Each row has its days, trades, hit rate, net per trade and net, with a bar for the
  net, and its hover names its best and worst day: a pattern resting on one day shows as such.
  Last, when there are two or more of them, a "by market" table gives the same figures per
  group: Index options, Bullion and Opened by hand, a market group split into its markets when
  it has two or more. Signal trades and trades opened by hand are kept apart, as in §28.3.
  **Shares** (`ShareAnalytics`) come after them as a group of their own: of those sold, net, hit
  rate and charges, by how they were charged and by share, each purchase sold counted once, and
  apart, what company events made (§30.2). The dates apply by the day sold and by the ex-date;
  the group is left out while a market, exit or fill is picked, which shares do not have.
- **TradeChartButton**: a small line-chart icon ("Chart of this trade") on each trade row of
  the Trade page and the Open paper trades panel; it sets the trade store's `chartTradeId`,
  and the module's overlay (`TradeOverlay`, in
  `modules/trade/components/TradeLive/TradeLive.tsx`) opens TradeChart for it. It works with the
  feed down.
- **TradeChart** (the "Chart" drawer, §28.6, the wide drawer): the facts (entry price and time;
  exit price, time and reason, or the price now; net, or net so far; the step, and "live" while
  open), three boxes that show or hide a layer, **Underlying (NIFTY spot)** (with its left
  scale; disabled for a market with none), **Hints** and **Bias**, all on by default and
  remembered in the browser (`tradedisha.tradeChartUnderlying`, `tradedisha.tradeChartHints`,
  `tradedisha.tradeChartBias`; a hidden layer stays built, only out of sight, and the readout
  and notes leave it out), a readout of the hovered moment (time, price, the underlying, and the
  net P&L had the trade closed there, `modules/trade/lib/pnl.ts:netAt`), and a
  lightweight-charts canvas that takes the drawer's height the facts and notes leave (at least
  300px): the price line, the boldest (right scale), the entry as a dashed price line, markers
  for the entry and the exit with its reason, and the underlying on the left scale, a bolder
  line with its latest value labelled. Each underlying point is coloured by its move over the
  minute before it (`modules/trade/lib/tradePath.ts:trendOf`): light green (`--underlying-with`)
  the trade's way, that is rising for a call or long future and falling for a put or short
  future; light red (`--underlying-against`) against; soft gold (`--underlying`) before it has
  moved. The right scale carries a pill each for the entry, the target (green), the stop (red)
  and, once closed, the exit, the levels with no line across the chart: an open trade's as they
  are now, following a change, a closed one's as they ended. Each hint is a pill (green Book
  profit, red Cut loss, blue Hold) in a band above the lines, the price scales' top quarter kept
  clear for it, with a stem and an arrowhead down to the price where it changed (`HintPins`, an
  HTML layer over the canvas that never takes the mouse, placed again after new data, a scroll,
  a zoom or a resize). Pills that would overlap stack in rows
  (`modules/trade/lib/tradePath.ts:stackPins`). Along the top runs the bias bar
  (`components/BiasBar`, shared with the price chart, over the canvas, the hint band just under
  it): each minute's bias from its close to the next close, at most two minutes
  (`modules/trade/lib/tradePath.ts:biasSegments`), snapped to the price points, red (Bearish),
  grey (Neutral) or green (Bullish), its opacity from a quarter at 0 to full at ±1
  (`core/lib/biasBar.ts:biasAlpha`). Its number (`fmtSigned`, two places) is stamped on the bar
  at the first minute and at each whose bias has moved 0.10 or more from the last number stamped
  (`core/lib/biasBar.ts:biasStamps`, `BIAS_STAMP_MOVE`), unless it would sit within 36 px of the
  last stamp shown; hovering a stretch shows the close's time and `biasHoverText` (“Bias +0.42
  Bullish · 42”). While open, the minutes that close come from the store's `biasPoints`
  (`mergeBias`). The pins and the bar are placed from the time scale's x plus the left scale's
  width while it shows. A hint is pinned only where it changes: a run of the same hint, a new
  reason included, is marked once (`modules/trade/lib/tradePath.ts:hintChanges`). While open, a
  new hint from the live frames is added at the moment it first showed (`withLiveHint`), and a
  later frame with the same hint neither repeats nor moves it. Notes under it explain the bias
  bar (or say none is recorded), name the underlying, say when it has none or nothing recorded,
  and count the gaps where the line breaks (over a minute, or twice the points' step when
  that is longer) (`modules/trade/lib/tradePath.ts`).
  With no ticks recorded it says so in place of the canvas; a failed load says why, with Try
  again.
- **Admin menu** (`AdminMenu`, in the TopBar): a plain "Admin" button; its menu holds
  **Config**, **Live Feeds**, **Storage**, **Logs**, **Latency**, **Ops**, **App**, **Upstox** and
  **cTrader**, each opening a drawer (the last two their connectors'). It opens
  over an open drawer, and a choice there swaps the drawers. It closes on a choice, a
  click outside it or Escape (which then leaves the drawer open). Config waits for the
  parameters. While there are Ops alerts their number is on the button and on **Ops**;
  information is not counted. Beside it, on the button and on **App**, a mark follows the health
  frame's `update` (§2.6): "Update" while one waits, "Updating" while it is installed, "Update
  failed" in red.
- **Drawers** (`Drawer`): a drawer opens **on the right** over a dimmed backdrop, about two
  thirds of the window wide (66vw, at least 600px, at most the page); the trade chart's is
  wider, about three quarters (76vw, `width="wide"`), and Live Feeds' nearly all of it (96vw,
  `width="full"`), for its many columns. Drawer and backdrop
  cover only the main area (rendered into `<main>`, `DRAWER_HOST`): the top bar, the rates
  strip and any status banner stay in view and usable while it is open. It closes from the
  header line, the **✕ Close** button, a click on the backdrop, or Escape (an open tooltip
  takes Escape first; with the cursor in a box that has text, Escape leaves the box and the
  next one closes). A drawer holding work not saved (`unsaved`: Config with changed values)
  asks first, whichever way it is closed: "Close and lose 2 changed values?", with **Keep
  editing** (Escape) and **Close and lose them**. Config's editor stays as it is while its
  Factors or Versions tab shows, so a look there loses nothing either.
- **Storage drawer** (`StorageDrawer`): what is on disk, in three parts, read as it opens, on ↻
  in its header and after a delete (no timer: counting ticks is not cheap). A part that cannot be
  read says so and leaves the others: dashes alone would read as an empty disk.
  - **On disk** (`DiskUse`, from `/data/disk`, §8.5): the total = your data + app files + other
    files, a bar of the shares and the disk's free space; then your data and the app's files by
    their parts, and the other files by name, for information (nothing here deletes them), each
    table with its sum.
  - **Recorded ticks** (`StoredTicks`, from `/data/usage`): for each of the app's stores (§8.2) and
    together, the ticks, days, and oldest and newest day; "Counting…" until they are in.
  - **Delete old ticks** (`DeleteTicks`): **Delete old ticks…** lists the app's tick stores, each
    with its rows, days and oldest–newest day and a tick box (all ticked),
    and opens a date picker for "delete ticks up to and including"; a preview line ("N
    days, M rows, ~X MB") from `/data/usage` for the ticked stores, with a line for each
    store's rows another market still needs ("MCX bullion ticks: 12,340 rows kept: still
    needed by macro"), which says "Counting…" until the figures for the chosen date and
    stores are in (they take seconds); a confirm step that requires typing the date;
    progress and result,
    naming the instrument files removed. Derived data is stated as unaffected.
- **Live Feeds drawer** (`LiveFeedsDrawer`): the data as it streams (`LiveFeedsView`).
  **Open in a new tab ↗** in its header opens the same view over the whole main area in a browser
  tab of its own, at `#feeds` (`LiveFeedsPage`; `#data` opens it too), and leaves the
  drawer as it is. The page is core's own,
  so every app has it; the top bar has no button for it. It is the app like any other tab, with the
  sign-in and the day's disclaimer, and a socket of its own: its Sent to browser lists what that
  tab was sent.
  - **Broker ticks**: every tick as its provider decoded it, from `/ws/raw` (§9.3), which
    is open only while this tab shows. Newest first, at most 1,000 rows. Columns: arrived
    (`t_in`) and exchange time to the millisecond, the lag between them (hidden in a
    replay, whose exchange times are the recorded day's), the instrument's name, its source (the
    connection the tick came on, §9.3), LTP, LTQ, volume, OI, bid × qty, ask × qty, IV, the five
    greeks, ATP; a field the feed did not send is blank. A row opens to every field, the key and
    group among them. Group chips (All, then the groups the server names: each market's own, such
    as an index with its future and options, MCX and Macro, then cTrader, Coinbase and Other) and
    a search on name or key, sent 300 ms after the typing stops, go to the server, which filters.
    Pause freezes the list and counts what arrives (the socket stays open); Clear empties it. A
    status line gives the provider, ticks a second over every instrument, the rows shown and any
    skipped.
  - **Sent to browser**: the frames the page's main socket received (§9.2), newest first,
    from a log of the last 500 kept since page load outside the store (`core/lib/frameLog.ts`;
    recording one re-renders nothing). Each row: received time, type, tagged with the module
    that reads it (none for core's own), size, the server's
    ingest-to-send time, and a line on what it carries ("NIFTY spot … · fut …", "NIFTY
    21 strikes · ATM …"); a row opens to the frame's JSON, built only then. A type filter,
    Pause and Clear as above; the tab redraws at most four times a second.
- **Logs drawer** (`LogsDrawer`): what went wrong, readably. Two tabs, each read when it
  shows, on a change and on ↻ (no timer, nothing pushed). Each tab's chips end with an
  **All apps** switch, held by the drawer so it holds across the tabs and off each time it
  opens: off, this app's own (its log file, its packages' events); on, every app's in the
  home (`all_apps`), with an **app** column after the time (`—` for an event stored
  without one).
  - **App log**: the log file (§12.1) from `/logs`, newest first, at most 200 rows. Level
    chips Errors · Warnings (the default: warnings and errors) · Everything (INFO and up),
    and a search on message, module or traceback. A package filter (`pkg`): All packages,
    then the app's own in its order (`core`, its markets, its connectors, from the page's
    app), then any other package seen in an answer since the drawer opened (a library
    such as `httpx`, or with All apps another app's), sorted. Each row: date and time,
    level (coloured), module (the app's own without `tradedisha.`), the message's first
    line; a row opens to the whole message and its traceback. A status line names the
    file (with All apps, "every app's log") and says when older entries also match.
  - **Feed events**: `feed_events` from `/logs/feed-events`, newest first, as time, what
    and details. A gap is one line: its market, length, last tick and how it ended (the
    feed came back, the market closed, the app stopped) or "still silent"; a gap noted
    late says the app was not running then (the computer was probably asleep). Other
    kinds show the name their package gives them (`label`: Logged out, Feed started, Feed
    stopped, Candles filled in, Strikes re-centred, Old ticks deleted, …) and their stored
    detail. Problems (gaps and logouts)
    by default, All events for the rest; a status line counts the gaps shown, their total
    length and how many were while the app was not running.
- **App drawer** (`AppDrawer`, §2.6): read from `/app` as it opens, on ↻ and when the frame's
  `update` changes. Four parts:
  - **App**: the flavour, its markets, features and connectors, the version (`2.1.1 + 5 commits`;
    the packages' own where no deployment tells), the build's commit and time ("run from source"
    without one) and since when it runs.
  - **Update**: when the updater last looked; the commits that wait with their titles, authors and
    times, and **Upgrade to &lt;commit&gt;**; "Up to date." with none. While a market is open the
    button first asks, naming the open markets and what the restart costs (about 20 seconds of
    ticks; a paper trade whose target or stop is touched meanwhile fills after the gap). It says
    when the update changes the database and cannot be rolled back, when the app runs commits its
    source lacks (no button), why a button cannot be pressed, that the source was not reached, and
    how the last request failed. After a press: "Upgrading…" until the page reloads itself, or
    that nothing picked the request up.
  - **Last updates**: up to five, the one that runs first, each with its commit, when it went live
    and the titles it brought; **Roll back to &lt;commit&gt;** with the same question, or that
    there is no way back once the database has changed.
  - **Changelog**: the Unreleased section, open, and the last release's.
  With nothing telling of updates the pane has the first part and one line.
- **Latency drawer** (`LatencyDrawer`, §12.5): read from `/metrics` as it opens and every 2 s
  while open, over the last minute or the last 15 (a switch in its header). Its parts:
  - **Tick in to painted**: one card per market the app loads, with the p95 of the three
    budgeted hops added up (the app, the network, the browser), a bar against the 250 ms total
    (§12.2) and how it stands: "Within budget", "Over budget" (the sum past the total, or a hop
    past its own) or "No samples". A hop without samples is left out of the sum and named.
  - **One part per market**: its hops in the order a price travels, each with its samples, p50,
    p95, p99, the worst, its budget and the p95 as a bar against it, red past the budget. The
    source's hop (Upstox's, cTrader's for spot) has no budget and says so; MCX's has the bullion
    evaluation lag after its four. No samples reads as dashes.
  - **The app**: the event-loop lag, which every market shares.
  - **This browser, now**: its newest frame's network and paint time per market; the figures
    above are the app's, from every open page.
  A read that fails says why and keeps the figures it had.
- **Ops drawer** (`OpsDrawer`): what needs the admin's attention, from the health frame's `alerts`,
  so it follows them while it is open. One block for each: what happened, what to do, the days
  and tables not moved with the error of each, when it failed and when it is tried again (§8.4). A
  backup of the books that failed comes first, with the time of the newest one there is (§8.3). An
  alert cannot be dismissed: it goes when a move, or a backup, succeeds. Information is marked "Info" in a
  plain frame: a file that did not match, and the last move that went well, with what it moved.
  "No alerts." when there is neither.
- **Config drawer** (`ConfigDrawer`, from Admin → Config): its header reads "Config  in
  force: v7 higher bar, saved DD/MM/YYYY HH:MM", with "the bias and signals from HH:MM" after a
  save until that minute comes. Three tabs:
  - **Parameters**: a form built from `/parameters/schema`, one group per section and group as
    in §3.2, headed by the schema's label ("Shared · news", "Trades · bank", "NIFTY · bias",
    "Bullion", the metals' own group, "Bullion · trend"), in the app's sections only. Each row
    has two columns. On the left: the field's name, its one-line help, then "Higher: …" and
    "Lower: …" ("Later" / "Earlier" for a time; none for a choice), and a muted line with the
    default and the doc section ("default 0.65 · signal.md §7.2", plus "in force differs" when
    the saved value is not the default). On the right: the input, with the allowed range
    directly under it ("0 – 1", "> 0, ≤ 1", "≥ 1, whole number", "HH:MM IST"; the input's
    accessible description). A changed field is outlined and shows its previous value ("was
    0.5"). Saving needs a tag and at least one change; the server's field errors appear beside
    the field, its group or the tag, and the draft is kept. Discard drops the draft. Beside
    Save it says that the bias and the signals take a save from the next minute close, and the rest at
    once. When a new version arrives (a save, a factor
    flip or a revert), values the trader has not touched follow it and unsaved edits are kept.
  - **Factors · N off**: the factor switches (§7.2), one section per index and metal contract
    (NIFTY, GOLD, GOLDM, SILVER, SILVERM) with its count of factors off. Each row has the
    toggle, the factor's name and a one-line plain explanation below it (`FACTOR_HELP` in
    `core/lib/factors.ts`); a factor switched off is dimmed. A flip is saved at once as its own
    version; "saving…" shows while it is in flight.
  - **Versions**: the versions that changed a section the app loads, and the one in
    force, newest first; "Show all" lists every version, and a line above says how many
    are hidden. Each shows its date, time, source (from the seed files, edited, revert to
    vN) and the sections it changed ("changed NIFTY · Bullion", or "no value changed").
    The one in force carries an "in force" badge and the others a Revert button, which
    asks for a tag (pre-filled "Revert to vN") and a confirmation, says which markets it
    restores, and has an "also restore shared settings" box, off by default, which names the
    groups of the shared sections (core's news; `trade`'s hints, bank and the rest).
  There is no "Reload config" button.
- **ConfigVersionChip**: "v7" beside a signal in the signal card and in the Config column
  of "Signals today"; nothing for a signal with no version. Hovering or focusing it opens
  a panel, fixed to the window so the scrolling column cannot clip it, with that
  version's tag, when it was saved and all its values; values that differ from the
  config in force are highlighted and their tooltip gives the current value. A version
  is fetched once and cached, since versions never change.

### 10.3 Visual design

- **Theme**: dark default, light toggle, persisted in `localStorage` (`tradedisha.theme`).
  The design tokens are CSS variables in `frontend/src/index.css`, exposed to Tailwind v4
  through `@theme inline` (there is no Tailwind config file); `[data-theme='light']` swaps the
  palette, so both themes use the same names. Bullish green, bearish red, neutral slate. There is
  no colour-blind palette; one would be another token swap.
- **Dates**: every date shown is DD/MM/YYYY, produced by one `fmtDate` helper in
  `core/lib/format.ts` that accepts an ISO date string or epoch ms (IST). This covers the Trade
  page's dates, option and futures expiry on the tiles, signal card and chain
  header, the replay day in the top bar, and the Storage pane (oldest/newest day, preview,
  result). Dates stay ISO on the wire, in the config file and in file names. Native date
  pickers follow the browser's locale and are not overridden; the Storage
  drawer's typed confirmation asks for, and accepts, the date as it is displayed.
- **Density**: tabular numerals, 12–13 px data rows, 4 px vertical rhythm in the chain.
  The top bar, rates strip, tabs and right-hand column stay in place; the main column
  scrolls (§10.1).
- **Motion**: value changes flash subtly (150 ms, `core/lib/useFlash.ts`) and the meter eases
  over 300 ms. The only continuous animation is the pulsing dot on the Trade page's open
  trades, which reduced motion stills.
- **Performance**: incoming WS frames are merged into the store and each panel reads only
  the slice it shows (§12), so a frame re-renders what it changes and nothing else; the
  chart uses canvas (`lightweight-charts`) and receives only the changed bar; rows that a
  clock tick cannot change are memoised; no layout thrash on tick.

### 10.4 State and data flow

- **Modules.** The page has the backend's seam (§2.2): each market is a `FrontendModule`
  (`core/lib/modules.ts`; `modules/nse/module.ts`, `modules/bullion/module.ts`,
  `modules/shares/module.ts`, `modules/macro/module.ts`), so is each feature
  (`modules/trade/module.ts`), and each connector a `FrontendConnector`
  (`connectors/upstox/index.ts`, `connectors/ctrader/index.ts`, `connectors/coinbase/index.ts`).
  Each app's page lists its markets, then its features, and its connectors in its backend app's
  order (`apps/full.ts`, `apps/nse.ts`, `apps/shares.ts`, `apps/bullion.ts`; a test checks them
  against `backend/apps`). A module gives its part of `hello`, its frame handlers and their
  Sent-to-browser lines, and, for a market, a `MarketContribution`: its exchange, its tabs' names
  where they are not their ids (`tabLabels`), the panels its tabs have not got (`absent`), the
  names it claims (NSE claims every name no other market does), its trade group (none: nothing on
  it is traded), factor scopes and neutral band, its liveness and why nothing can be traded
  without it (`notLive`), pill and banner, its newest tick (a `Reader` over its own store,
  `core/lib/reader.ts`), a trade chart's underlying when that is its own price
  (`watchUnderlying`), and the components core renders for the focus: tiles, chart, chain (with
  the name on its strip button, `chainName`), any bias extra (NSE's flow line), tickers and its
  part of the rates strip. A connector gives its top-bar control (Upstox's login) and its Admin
  entries (Upstox's and cTrader's drawers and chips). Core never calls a module's hook in a loop,
  so the hooks stay in one order when the focus moves between markets. The list is filtered at
  run time by the health's `modules`, so a page against a lean app shows only that app's markets;
  before the first health every module counts.
- **Trades on the page.** The `trade` module has a `TradingContribution` in place of a market's:
  its page (Trade, with its open count and hover card), the open trades panel, an overlay mounted
  on every page (the trade chart's drawer, and opening the panel on a new trade), what goes under
  a signal (`SignalActions`), what goes under the open share (`ShareActions`) and the ticket.
  Core and the markets reach it only through `useTrading()`, and no market imports it. A market
  says what one of its trades takes by default (`MarketContribution.defaultLots`) and asks for
  the ticket with `useTicket()`. Without the module (an app that leaves it out, or a backend
  whose `health.modules` lacks it) the page has no trade buttons, ticket, open trades panel or
  Trade page; `#bank`, `#shares` and `#trades` open the dashboard, and the panel keeps its place
  in the saved order for an app that has it.
- **One page per app.** `main.tsx` imports the app from `@app/modules`, which `vite.config.ts`
  points at `apps/<app>.ts` for `TRADEDISHA_APP` (else the repo `.env`'s, else full), and
  renders `App` with it; only what that file imports is bundled, so the bullion page carries no
  NSE code and the NSE page no cTrader. For a list of apps (§2.2) it is a module the build writes,
  which joins their files with `apps/join.ts`, in the backend's order (`apps/choose.ts`).
  `appGuard`, a plugin in the same file, fails the
  build when the bundle holds a module or connector none of its app files imports. The boundaries
  are an ESLint rule of the project's own (`boundaries/folders` in `eslint.config.js`), checked
  on resolved paths, type imports included: core imports no module, connector or app (its tests
  may use the full app's list and `apps/test`, as may a feature's); a module imports core, macro
  and itself, so no market imports `trade` nor `trade` a market; a connector core and itself. A
  market's tests live with it; tests across markets (the whole page, the hello, the full rates
  strip) are the app's, in `apps/`. Each app gate builds its page through the guard and runs its
  page tests (§32). The factor names and help text, and the latency overlay's labels, are core's
  display text: the stored evidence of any market reads with them.
- **The socket** (`core/api/ws.ts:MarketSocket`): one WebSocket with exponential reconnect
  (0.5 s doubling to 10 s). On `hello` it replaces all live stores: core's keys first, then
  each of the app's modules' own, then the tab rule below. Core's frames are handled in the
  client; a module's go to the module that declares them (`frameRoutes`; two modules may
  not claim one type), and the frame log records which module owns each. A socket can stay
  open and go silent, so it is pinged every 5 s and one that leaves a ping unanswered for
  15 s is dropped and reconnected. A `hello` from another build than the one that served
  the page reloads it (§2.5). Frames are applied once per paint (§12.4). The next expiry's
  chain and the open share come on sockets of their own (`core/api/ownSocket.ts`, §9.4), as the
  raw ticks of Live Feeds do (`core/api/rawFeed.ts`, §9.3), each open only while it is shown.
- **Stores.** One Zustand store per module, keyed by name where it varies:
  - core's (`core/state/store.ts`): `bias`, `overlays`, `signals` (the active one, with `live`
    levels), `gates`, `ws`, `selectedIndex`, `tabs` (each module's tab names),
    `signalHistory` (briefs: a `signal` frame's evidence is not kept there), `health`,
    `disclaimer`, `parameters`, `parametersEffectiveFrom`, `quotes` and `news`; for the charts
    (§10.2), `biasPoints`, `chartBars`, `chartLoading`, `forming` and `helloSeq`;
  - NSE's (`modules/nse/store.ts`): `instruments`, `prices`, `chains`, `candles`,
    `futCandles`, `flow` and `stats`;
  - bullion's (`modules/bullion/store.ts`): `bullion`, `bullionCandles`, `bullionOverlays`
    and `bullionChains`;
  - the shares' (`modules/shares/store.ts`): `shares` (the list, or the `reason` there is
    none), the watchlists (`lists`), the day's `session`, their `live` prices and the newest
    tick (`lastTs`), the share `chosen`, the one the page is `watching` or why it cannot
    (`unavailable`), and the open share's `detail`, `minutes` and `lines`;
  - the trades' (`modules/trade/store.ts`): `trades`, `shareBook`, `bank`, `chartTradeId`, the
    trade whose chart is open, and the Trade page's `filters`.

  Who is signed in is a small store of its own (`core/lib/session.ts`, §9.6).

  `selectedIndex` is any module's tab (an index, the shares' tab or a metal contract). When
  no market offers the open tab, the first offered tab opens: a bullion-only app opens on
  its first metal. A slice that changes with the frames is read by the component that shows it
  (`core/components/Live/`, a module's components), not by `App`, which selects small values
  (`useShallow`); `useNow` is one shared clock per interval, and `useMarketNow` the same on the
  market's clock (§9.2), for whatever is compared with market times.
- Per-browser preferences in `localStorage`, read through one small hook
  (`core/lib/usePref.ts`: each with a parser, so a missing or damaged entry falls back to
  the default, and storage that cannot be read or written leaves the choice for the page
  load; `theme` and `openShare` are read by `core/theme/useTheme.ts` and
  `modules/shares/store.ts` themselves, by the same rules). Core's: `theme`, `layout`
  (`{chainWidth, chartHeight, newsHeight}`), `panels` (which panels are minimised), `panelOrder`
  (the order of the main column's units), `hiddenExchanges`, `ratesHidden.<index|gold|silver>`,
  `newsSeen`, `chartInterval`, `chartBias` and `userName` (the name last signed in with). NSE's:
  `detailsOpen`, `sectorsOpen`, `chainView` and `optionWeek.index`. Bullion's:
  `bullionDetailsOpen.<card>` (one per bullion card), `chartSessions` and `chartSource`. The
  shares': `openShare`, `shareBars`, `shareLines`, `shareSort`, `shareSortFlipped`, `shareShown` and
  `watchlistTab`. The trades': `tradeChartUnderlying`, `tradeChartHints`, `tradeChartBias`,
  `bankOrder`, `portfolioSort` and `performanceRange`. All keys are prefixed `tradedisha.`.
- REST via plain `fetch` (`core/api/client.ts`) for history and mutations; a module's or
  connector's own calls are in its `api.ts` (`modules/trade/api.ts`: the bank statement,
  `/paper-trades`, `/share-book`). Every call goes through `send`, which on a 401 asks whether
  the sign-in is over (§9.6). A failed answer becomes an error in one place (`refusalOf`), for
  every call, read or change: the server's own reason (`detail`) when it gave one in words, else
  the status (a read names its path too).
- Optimistic UI is not used for paper trades; the button shows a spinner until the server
  confirms, because the fill price comes from the server.

### 10.5 The modules' menus

- **A module can put entries in a menu on the top bar** (`FrontendModule.menus`, a `MenuEntry`
  each: the menu's name, the entry's id, label and icon, and the drawer it opens). The modules
  that name the same menu share it, their entries in the app's order of modules; core draws one
  button for each name, before Admin (`ModuleMenus.tsx`), and names none itself.
- **An entry can need another module** (`needs`): it shows only while that one runs too, so the
  share book's panes are not offered by an app without the shares (`menuEntries`).
- **Each drawer is loaded when it is first opened** (a `later` part), on core's `Drawer`, whose
  widths are narrow (480px), the default, wide and full. A dialog a drawer opens over itself (an
  order's ticket) takes Escape first, and the next one closes the drawer. The open drawer's
  label is in the browser's tab, as an Admin drawer's is.
- **Opening one of a market's own from elsewhere** (`MarketContribution.show`,
  `core/lib/showInMarket.ts`): a pane that lists shares asks core to show one by its symbol; the
  market that has it puts it on show and gives its tab, which core selects on the dashboard.
- **The Equity menu**: the shares' Watchlists (§27.8) and the trades' Portfolio (§30.6),
  Performance (§30.7) and Tax report (§30.8).

## 11. Headlines

*Package:* `core` (`core:market/news.py`); the exchange connection's `NewsSource` (§6.1).

A quick check on what is moving the market. **Display only**: news is not an input to the
bias, signals or paper trades, and nothing about it is stored.

- **Source:** Upstox `GET /v2/news?category=instrument_keys&instrument_keys=…` with the Bearer
  token of the login in force (§13.4). Up to 30 keys a call; the last 7 days; paged
  (`page_number` 1–100, `page_size` 1–100). Each item has `heading`, `summary`, `thumbnail`,
  `article_link` and `published_time` (epoch ms), grouped by the key it is attached to. Only
  `NSE_EQ` stock keys carry news; `NSE_INDEX`, `NSE_FO` and `MCX_FO` keys and
  `category=positions` return nothing, so there is no index or bullion news. Volume is low
  (about 25 items a week over 11 heavyweights), much of it market wraps, and one story is often
  attached to several stocks.
- **Which stocks:** `config/core/news-stocks.txt`, one `SYMBOL INSTRUMENT_KEY INDEX` per line,
  `#` comments, at most 30 (one call); the heaviest NIFTY stocks, edited by
  hand (Upstox publishes no index weights). `INDEX` is `N` (in NIFTY) and only colours
  the stock's chip; it may be left out. A malformed file does not stop the app: the panel shows
  the error. Without the file there are no stocks to ask about, and no headlines.
- **Fetching** is the exchange connection's `NewsSource` (§6.1): Upstox's `fetch_news`
  (`upstox:feed/client.py`, beside the other REST helpers) reads every page, and
  `parse_news` (pure) flattens the per-key lists, merges items with the same
  `article_link` (else the same `heading`) into one headline carrying every symbol, and
  sorts newest first; items without a heading or a numeric time are skipped.
- **`core:market/news.py`:** `NewsService` is built in `build_state` on the
  `exchange_feed` connection, hung on `AppState.news`, and started and
  stopped in the lifespan. It is independent of the `Session`, so a login that has not
  started the feed still gets news, and it can never hold up the feed. Every
  `core.news.poll_seconds` (a parameter, §3.2; default 900, edited in the Config drawer) while
  that connection is logged in it fetches, and when the list or status changed publishes
  `NewsChanged` on the `EventBus`. `AuthChanged("valid")` makes it fetch at once;
  `ParametersChanged` makes it re-read the interval without fetching early.
- **Status:** `needs_login` (no valid token: always so on synthetic and replay), `loading`
  (token valid, first fetch pending), `ok`, `error`. A 401 (`LoginNeededError`) calls the
  connection's `mark_expired()`; any other failure (HTTP error, timeout) sets `error` and keeps
  the last good list; the next success clears it.
- **API:** `news` (`NewsOut`: status, error, fetched_at, items of `HeadlineOut`: heading,
  summary, link, published_ts, symbols; and `stock_indices`, each listed symbol's indices)
  in `hello`, and a `news` frame on change. No REST endpoint.

## 12. Logging and latency

*Package:* `core` (`core:logs.py`, `core:store/feed_events.py`,
`core:metrics/latency.py`).

### 12.1 The log and feed events

- **The log.** The app logs `log_level` (INFO) and up, and a package in `log_levels`
  from its own level (§3.1), to the terminal (text, tagged `[<app>]`) and to its own
  file, `<log_dir>/tradedisha-<app>.log`, so apps on one machine never share one: one
  JSON record a line (`t` epoch ms, `level`, `logger`, `app`, `pkg` the package that
  wrote it, `msg`, `exc` with the traceback), 10 MB a file with five older ones kept
  (`.1` the newest of them). A `tradedisha.log` in the same folder, without an app in its name,
  is read as the full app's. The log is set up by the app factory when it runs for real, in the
  dev server's reload worker too; tests leave logging alone. uvicorn's own errors reach the file,
  its access lines do not. One of asyncio's is left out: a name lookup that failed after its
  connect had timed out. uvloop does not end such a lookup, and the connect is logged already. The Logs drawer reads it (§10.2).
- **The startup line.** Once the state is built, one INFO line says what the process
  is: the app, its packages with their versions, the roles and the connectors bound to
  them (the stand-in's name on replay and synthetic), the feed, the home folder, the
  `.env` files present, the database and each package's schema version. Before it, keys no
  package reads and `log_levels` keys naming no package or logger are a warning each, and keys
  only another app's packages read an INFO line (§3.1).
- **No secrets.** Both outputs mask the values of credential-named parameters (`client_secret=`,
  `refresh_token=`, `code=`, a JSON `"access_token": "..."`, `Bearer ...`) and every value a
  package hands over (`core:logs.py:hide_in_log`; a value under 8 characters is not masked on
  its own): core each user's sign-in key (§9.6), Upstox its API secret, each access token
  and the Analytics Token, cTrader its client secret and both tokens as it reads or refreshes
  them. cTrader's token refresh sends its secret and refresh token in the URL, which httpx logs.
  Why a stream dropped or would not connect is logged as `core:logs.py:why` gives it: the error's
  kind and the first line of what it said, masked the same way.
- **Feed events** (`core:store/feed_events.py`). Each `feed_events` row names the package
  that wrote it (`source`) and the app. Each package declares its kinds (`EventKind`, on
  its `AppModule` or `ConnectorDeclaration`; core's in `CORE_EVENT_KINDS`): the label,
  whether it is a problem, and for a gap's start and end (`edge`) the market whose feed
  went silent, so `core:api/logs.py` pairs and names them without knowing the markets.
  nse declares `feed_gap*`, `backfill` and `next_chain`; bullion `bullion_gap*`; shares
  `share_gap*` and `share_list`; upstox `logout` and `login_change`; core `session_start`,
  `session_stop`, `recentre`, `gap_backfill`, `ticks_pruned`, `market_data_moved` and
  `market_data_move_failed`. A re-centre or a gap's backfill names the market it was for. The kinds
  are read from every installed package, so another app's events still pair and read as
  words; a kind declared twice is an error. Feed events are never pruned. A gap in
  `feed_events` noted more than 30 s after its last tick was noted when the app ran
  again (housekeeping notes one within the liveness limit plus half a second): the
  process was not running, usually because the computer slept.

### 12.2 Budget (p95)

| Hop | Budget | Measured as |
|---|---|---|
| Exchange timestamp → backend ingest (network + Upstox) | not under our control; reported | `src_to_in` |
| Ingest → WS frame sent | 50 ms (leading-edge throttle at 20 Hz, `ws_tick_hz`, polled every quarter of its gap, 12.5 ms, so a fresh tick leaves within ~12 ms and a coalesced one within 50 ms) | `in_to_out` |
| WS sent → browser receive | 20 ms | `out_to_recv` |
| Browser receive → painted | one animation frame (≤ 16 ms) | `recv_to_paint` |
| **Ingest → painted, total** | **< 250 ms** | the sum of the three |
| Event-loop lag | 20 ms | `loop_lag` |
| Ingest → tick bus fan-out complete | 2 ms | not measured (a design target) |
| Minute close detected → bias + signal computed | 30 ms | not measured |
| Minute close detected → signal painted | **< 100 ms** | not measured |

The measured hops are sampled continuously (Measurement, below); Admin → Latency and the
overlay mark a p95 over its budget, and the pane adds the three hops up against the total.

The clock starts at **arrival at the app** (`t_in`), not at the exchange timestamp: the
broker→app hop is reported as its own row in the overlay and `/metrics` but is not part of the
budget. The same hops and budgets are kept for MCX and
the spot prices (Measurement, below). "Minute close detected" is the moment the candle
builder closes the candle: normally the first tick of the next minute, or the wall-clock
fallback (`CandleBuilder.flush_stale`, 2 s after the minute ends) when ticks are sparse. The
detection delay is not measured.

### 12.3 Backend techniques

- uvicorn's standard event loop (uvloop where installed); JSON through pydantic and the
  standard library; protobuf decode in the feed task only.
- The tick bus is a synchronous fan-out; consumers never block. SQLite writes are kept
  off the per-tick path: ticks are buffered and written in batches (500 rows, or the
  twice-a-second flush), each batch one commit (`core:store/db.py:transaction`; the
  connection is in autocommit mode, where `with conn:` alone commits row by row).
- Chain derived values are recomputed over the window on each tick that changes OI or
  LTP (§18.1); with a few dozen rows (NIFTY's 17 and a metal's 21 by default) this is cheap.
- WS push is throttled per channel (§9.2) on the leading edge and coalesced: a dirty
  index is pushed as soon as its minimum gap has elapsed and the latest state wins, so a
  slow client never builds a backlog. Candle, bias and parameter frames bypass the throttle
  and go out on the next pusher pass.
- Indicators recompute over the candle window (400 bars for NIFTY and the shares, 900 for
  the metals and the macro contracts) at each minute close rather
  than carrying incremental state; measured cost is microseconds and the functions stay
  pure. Revisit only if the instrument count grows by orders of magnitude. A client with
  64 frames queued (`SLOW_CLIENT_LIMIT`) is closed with code 1008 ("client too slow") and
  reconnects to a fresh `hello`. When more than that fall due in one pass, every page is sent
  one `hello` in their place.
- After hours with no ticks (a sleeping Mac) the next tick closes every bar carried over them at
  once. The chart's lines run over the whole day's bars, so they are worked out once for all the
  bars that close together (`core:market/chart_bars.py:ChartBars._send`), never once per bar.
  While nobody takes the bars (a replay that scores signals has no page) they are built and
  kept, and none is sent, so those lines are not worked out at all.
- Event-loop lag is sampled every 100 ms and reported as the `loop_lag` hop in `/metrics`
  and the dev overlay.
- Replay at `speed=0` is used as the load test: a full day must process in under 60 s on
  the development Mac.
- **The start reads the day back without holding the app up.** Late in the day the recorded
  ticks are hundreds of thousands, and each costs Python time, so:
  - A key's ticks are read through the `(key, ts)` index, only the columns wanted, each row
    straight into a `Tick` (`TickStore.iter_key`): only that key's rows are touched, where a
    read by time touches every key's and keeps a few.
  - The charts' 10 s and 30 s bars are display only, so they are read in a thread on a
    read-only connection of its own (`Session.seed_chart`, `chart-seed`) while the app starts and
    runs. The keys' live ticks wait meanwhile (`ChartBars.hold`) and follow the stored ones
    (`release`); only rows recorded before the read began are read (`TickStore.mark`), so no tick
    counts twice; `/chart` at 10 s or 30 s waits for the bars (`Session.chart_seeded`). A read
    that fails is logged and the charts start from there. The thread holds a few thousand ticks
    at a time, never the day, and while it runs the event loop's lag is about 12 ms (measured),
    within its budget. A chart added after the start (the world's futures) is read in the same way.
  - What a bias needs is read before the start goes on: the bullion book and split from each
    near contract's own ticks, only the columns they need (`RESTORE_COLS`), and the metals'
    options.
  - `merge_tick` lays a tick over the last in one pass over the fields: it runs for every tick
    of a metal and of its options, live as well.
  - What a market asks the broker for at the start is asked for together and taken in a fixed
    order: NIFTY's two candle series, opening OI and year range; each metal's year range and
    candles; each macro contract's candles.
  - Each step of the start is in the log with its time (`start: bullion: the book from recorded
    ticks took 640 ms`; `core:logs.py:timed`), so a slow start says where its time went.
- **What a tick sets off stays small and does not grow with the day.** Every tick passes
  through every market's parts on the event loop, a few hundred a second in NSE's hours, so
  nothing in that path is worked out again from the day so far:
  - The chart's lines at a closed bar are carried on from the bars before
    (`core:indicators/chart.py:LineRun`, one per chart and interval in `ChartBars`): the EMAs,
    the supertrend and the VWAP each take one step, and the point is the one
    `overlay_series` gives for the bar over the same bars, to the last digit. A chart whose
    bars are not the ones carried on from (read in again at a start, an earlier one changed,
    the oldest dropped, other settings) starts again from its first bar. While nobody takes
    the bars the lines wait, and catch up when somebody does.
  - A set of keys asked for at every tick is kept until what it is made of changes: the
    metals' option window (`MetalChain.keys`, `BullionChains.keys`).
  - `MarketClock.status` and `in_session` read the hours of the day last asked about, kept
    until the moment is another day's or the calendar another list; the calendar is found by
    its exchange and file name.
  - `/chart` puts its answer together in a thread, from its own copies of the bars: the lines
    over a day at 10 s and a model for each bar take a tenth of a second.
- The page's files and any answer of 1 kB or more are sent compressed (gzip at level 4, where
  the browser takes it: the work is on the event loop, and 4 halves it for a twentieth more
  bytes); a socket's frames are compressed by the socket itself. A file in the build's assets
  folder, named by its content's hash, is sent with `Cache-Control: immutable` and a year to keep
  it; every other file (`index.html`, which names them) with `no-cache`, so a new release
  shows at the next load and nothing else is asked for again (`core:api/page.py`). The app does
  this itself, so it holds wherever it runs (§2.4).

### 12.4 Frontend techniques

See §10.3 Performance. Additionally:
- WS parsing in the main thread (frames are small); no state in context that changes per
  tick; `React.memo` on chain rows keyed by strike; chart updates via `series.update()`
  not `setData()`. A chart without lines (a share's) gives its four line series nothing, the
  bias bar is placed only on a chart that has one, and a chart built anew (the theme, a volume
  pane) is filled again with its bars and arrows.
- A store slice that changes with the frames (prices, chains, bullion, flow, stats, the
  live signal and trades) is read by the component that shows it (`core/components/Live/`),
  never by `App`, so a tick re-renders the tiles and the top bar's status, not the page; a clock
  tick re-renders only what shows time. In the top bar that is its status strip alone (the
  market pill, the clock, the feed's age: `LiveStatus`); the page tabs, the tools and the
  account stand still. The list of shares reads no price: each row reads its own, so the
  once-a-second `shares` frame redraws the rows that moved and never works the list out again.
  The closed trades of the Trade page are one list for as long as none of them changes, so its
  day totals and the Analytics tables are not worked out again with each price of an open
  trade. The headlines look at the clock twice a minute, their ages being a day and "within
  the hour".
- The clock (`useNow`) is one shared timer per interval: every reader sees the same
  moment, and only readers re-render. Headline rows and Trade-page rows are memoised and
  given what they show (a headline's freshness band, `now` only for an open trade), so
  the clock does not re-render a row whose text cannot change.
- The production build (`vite.config.ts`) splits the libraries from the app's code:
  `charts` (`lightweight-charts`), `vendor` (React, Zustand) and the app, so no file
  passes Vite's 500 kB warning and the library files stay cached when only the app
  changes.
- What is seldom opened is loaded when it first is: each of core's Admin panes, each
  connector's and the option week's chart are files of their own (`React.lazy`). Each is opened
  as a transition (`startTransition`), so the page stays as it is until the file is here and
  the pane then shows at once: shown in place of a fallback, React would hold it back some
  300 ms.
- The Trade page, a trade's chart and the ticket are files of their own too, of a second kind
  (`core/lib/later.tsx:later`): fetched two seconds after the page shows (`loadLaterParts`) or at
  their first use, whichever is first. Once its file is here such a part is drawn as any
  component is, with no suspending, so a page opened by the URL hash, which cannot be a
  transition, still shows at once. The Trade page's live pieces are in its file
  (`modules/trade/components/TradePage/TradePageLive.tsx`), the dashboard's in
  `modules/trade/components/TradeLive/TradeLive.tsx`.
- A write to a store that changes nothing returns the state itself: Zustand wakes every reader
  for a new object, an empty one included.
- The net volume pane, as the candles: its last bar (and the one a new bar followed) by
  `series.update()`, the whole set only when the data is another's, shorter, or the chart is
  built anew. Its colours are read when the chart is built.
- Frames are applied once per paint (`core/lib/frameBatch.ts`): a socket reads and logs each
  frame as it comes, and puts all that came since the last paint into the stores in one task at
  the next animation frame, in the order they came, none dropped or merged, each with its own
  time of receipt. The stores change many times and the page is drawn once. A hidden tab applies
  each frame as it comes (it paints nothing, and its timers are slowed); frames that wait 100 ms
  without a paint are applied then. The main socket and the page's other sockets (the next
  expiry's chain, an open share) do it. The receive → paint sample is taken once the batch is drawn.
- A frame resends what did not move, as new objects. The stores keep the old object of every
  part that reads the same (`core/lib/keep.ts:keepSame`: a chain's rows, the bullion snapshot's
  contracts, the quotes, an index's prices, flow and statistics), so a memoised row is drawn
  again only when its own values move, and a frame that moved nothing wakes no reader. A row is
  given the values it shows, never the whole of what it is a row of, and each side of a strike
  is memoised by itself: a call that moved does not draw its put.

### 12.5 Measurement

- Every WS frame carries `t_src`, `t_in`, `t_out`; the client stamps the time each frame
  arrives and the next animation frame after it (`requestAnimationFrame`), giving
  `out_to_recv` and `recv_to_paint`, and posts a per-minute summary to
  `POST /api/metrics/client`. One animation-frame callback stamps every frame
  received since the last paint, and none is queued while the tab is hidden: a hidden tab
  paints nothing, so callbacks queued there would pile up and then report minutes of
  "paint" time.
- `/api/metrics`, Admin → Latency (the pane, §10.2) and the overlay show per-hop p50/p95/p99.
  The overlay is the last minute's table in a corner of the page, for watching while the page
  is used: on with `?debug=1` in the address.
- **Per market.** The four price hops (`src_to_in`, `in_to_out`, `out_to_recv`,
  `recv_to_paint`) are kept for each market's tickers under the same budget:
  - NSE: unsuffixed, measured on `tick` frames.
  - MCX: `*_mcx`, measured on `bullion` frames.
  - Spot: `*_spot`, measured on `quotes` frames (cTrader's XAUUSD and XAGUSD).
  - Shares: `*_shares`, measured on the open share's own socket (§27.3), once a tick.

  Only a frame a tick of that market set off is measured; it carries `lat: "mcx" | "spot" |
  "shares"`, so a `quotes` frame moved only by SENSEX or a world future counts for none. The
  browser posts them as `mcx`, `spot` and `shares` beside NSE's samples
  (`core:metrics/latency.py:hop`).
- **The app's hops.** Each market and connector declares the hops it records
  (`AppModule.latency_hops`, `ConnectorDeclaration.latency_hops`): nse NSE's four, bullion MCX's
  four and `bullion_eval_lag`, shares the shares' four, cTrader the spot four; `loop_lag` is
  core's. The tracker keeps only the app's, in that order, and drops a sample of another (the
  browser posts every market's lists), so `/api/metrics` and `latency_samples` hold the loaded
  markets alone, and the pane and the overlay show a part only for a market whose hops
  `/metrics` lists.

  The source hop means different things. For NSE, the shares and MCX it starts at Upstox's send
  stamp, so it covers the network and decode. For spot it starts at cTrader's spot-event
  timestamp, so it covers cTrader's server to the app. Currency futures and MCX crude are macro
  inputs, not tickers, and are not measured. `loop_lag` is shared.
- `bullion_eval_lag` is the time from an MCX minute close to its bullion evaluation
  (§25). That is the configured offset plus any delay. It is in `/api/metrics`,
  `latency_samples`, the pane and the overlay, with no budget.
- Per-minute summaries are stored in `latency_samples` so a slow afternoon can be
  diagnosed afterwards.

### 12.6 What an app costs to run

*Package:* `testsupport` (`testsupport:bench.py`, `testsupport:bench_usage.py`); no app
ships it.

The latency hops say how fast an app is, not what it takes to run. The benchmark compares
the apps' CPU, memory, disk and latency on the same market.

- **The recording.** `make bench-fixture` copies one stretch recorded by the full app
  (every tick table, no gap: 18/12/2026, 10:23:30 to 12:49:00) into `data/bench/fixture/`, with
  the saved parameters and that day's instrument files. The source is opened read-only,
  and no login, credential or trade is copied. That stretch holds no share ticks, so the
  shares' cost is not in these figures; a stretch with them is replayed with its shares.
- **`make bench`** builds each app's bundle into `data/bench/dist/` (`scripts/build.sh` with
  `TRADEDISHA_DIST`; never `dist/`, which a live app may be running from), then replays the
  recording through each in turn, on port 8011 in a temporary home folder:
  - `steady`: market speed with one WebSocket client, ten minutes measured after one of
    warm-up. Gives CPU as a share of one core, memory, and the hops' p95.
  - `flat`: speed 0 to the recording's end, with no client. Gives CPU seconds per market
    hour and how many times faster than the market the app can go.
- **`make bench-attach`** measures the app already running on port 8000 and only reads from
  it. It covers what a replay leaves out: the broker's socket and its decoding, the
  backfill at start, and the tick writes.
- **`make bench-docker`** finds the smallest server: a shorter steady run (three minutes
  measured after half a minute of warm-up) in a Linux container with no swap, the memory raised
  from 128 MB (in steps to 1,024 MB) until a run passes with one CPU, then the CPU halved (to a
  quarter) while it still passes. A run passes when the app is not killed and the p95 of
  `loop_lag`, `in_to_out` and `in_to_out_mcx` are within their budgets (§12.2). The CPUs are the
  host's, so the CPU figure is a guide to a server's, not a measurement of it.
- **Counters.** On macOS the kernel's own for the process (`proc_pid_rusage`), read without
  pausing it: memory is its footprint, as Activity Monitor shows it. In a container, its
  cgroup's. A hop's p95 is the median of its minutes' p95.
- **A replay streams.** `TickStore.iter_day` reads the day a few seconds at a time, so the
  replay's own memory stays out of the figures (and a full day fits a small machine).
- Results are printed as a table and kept in `data/bench/results/` with the commit and the
  machine. The README's system requirements come from them.

---

# Part III. Connectors

## 13. Upstox

*Package:* `upstox` (`upstox:connection.py`, `upstox:auth.py`, `upstox:feed/`,
`upstox:instruments/master.py`); bound to the `exchange_feed` role (§6.1).

### 13.1 Login (OAuth)

Upstox issues an access token valid until ~03:30 IST the next day, so login is a daily
manual step. It is used when chosen in Admin → Upstox; the default is the Analytics Token
(§13.4).

- `GET /auth/login` → 302 to Upstox authorisation URL with `client_id`, `redirect_uri`,
  `state`. 400 for a feed that needs no login, on the Analytics Token, and while the API key
  or secret is not set (`TRADEDISHA_UPSTOX_API_KEY`, `TRADEDISHA_UPSTOX_API_SECRET`).
- `GET /auth/callback?code=…&state=…` → `state` must be one this app gave out and has not
  used (the 16 newest are kept), else 400; exchanges code for access token via Upstox token
  endpoint; stores `{token, obtained_at, expires_at}` in `sessions`; publishes
  `AuthChanged("valid")`; starts the feed (`AppState.start_session()`, 502 if it fails);
  then redirects to `/` when the backend serves the frontend, else to `frontend_url`. (Both
  routes sit under `/api`, like every REST route.)

  Within a day a login keeps the running session (`Session.start()` is idempotent).
  A login on a later IST day than the session was started on replaces it with a fresh
  one (`Session.fresh()`), started as a process restart would be: today's instrument
  file, expiries and strikes, and the day's candles backfilled. The token ends at 03:30,
  so this is each trading morning's first login. The WebSocket hub then follows the new
  session (`SessionReplaced`) and sends every open page a fresh `hello`. Left running
  overnight, a session would otherwise open on yesterday's instruments.
  - The hub follows even when the fresh session fails to start: the old one is already
    stopped, and a retried login starts the new one in place.
  - Logins are taken one at a time (`AppState.start_session`), so two that finish
    together replace the session once.
  - The day recorded is the one the start began on, so a start that runs past midnight
    is still seen as stale at the next morning's login.
- `POST /auth/logout` ends the login before 03:30: the token is revoked at
  Upstox (`DELETE /v2/logout`, best effort: a failure is logged and the local logout
  still happens), every `sessions` row is deleted, `AuthChanged("missing")` is published,
  and the Upstox socket is closed (`Session.drop_feed()` → `UpstoxProvider.drop()`).
  The login belongs to the Upstox connection (`upstox:connection.py:UpstoxConnection`):
  its state is the exchange feed's `auth` in the health response, and its REST calls
  raise `LoginNeededError` (`core:connections/sources.py`) without a token or on a 401.
  Nothing else is torn down: the feed reads as down (degraded mode, §4) and the provider
  keeps polling once a second for a token, so the next login reconnects and re-subscribes
  without a restart. 400 when the feed needs no login, and on the Analytics Token, which is
  forgotten in Admin → Upstox instead (§13.4). The top bar's rightmost control is
  the only sign of the login: **Login** while it is missing or expired, and **Logout**,
  green, while it is valid (red on hover; a second click confirms, amber while it asks,
  for 4 s). With no login needed (synthetic, replay), and on the Analytics Token, there is
  neither.
- `AuthState` is one of `missing | valid | expired`, and `not_required` on the synthetic
  and replay feeds. It is computed from `expires_at`. A token Upstox refuses before then (a
  401 when the stream asks for its address, or on a headlines request) is marked expired
  (`AuthService.mark_expired`).
- When `AuthState != valid`, the feed adapter does not connect and the rest of the app
  continues on last-known state. On the daily login the banner says "Login required" and the
  top bar offers Login. On the Analytics Token there is no Login: the banner says that no token
  is saved, or that Upstox does not take the saved one, and points to Admin → Upstox. The
  health response's banner codes are `login_missing`, `login_expired`, `token_missing` and
  `token_expired` (`core:api/health.py:status_banner`).

### 13.2 Market-data socket

- Obtains a websocket authorisation URL via REST, connects, sends a binary subscribe
  message for the key list in `full` mode (LTP, depth, OI, Greeks where available).
- Messages are protobuf (`MarketDataFeed.proto`); decoded to `Tick` objects. Only fields
  that changed are populated; `Tick` consumers treat `None` as "unchanged".
- Reconnect with exponential backoff (1s → 30s cap), re-subscribe on reconnect, surface
  every disconnect as a `FeedHealthChanged` event. The wait starts again from 1 s once a price
  has come, not on the market's status that greets each socket. A socket given up on is closed,
  whatever ended it (a frame that could not be read too), as an open one counts against the
  account's two.
- No rate or subscription limit is applied on the client: each index's chain window, spot and
  future, the market-wide keys of §18.3 and the side markets of §22 and §15.1 are small, and the
  shares keep to a limit of their own (§27.1), as one login takes 1,500 instruments in this mode.
  The keys are subscribed at start and change when a chain re-centres or the list of shares does.
- Upstox allows two market-data sockets per account. A handshake refused with HTTP 403
  is that limit: it is logged as such, the stream's health reads `limited` until a
  connect succeeds, and the Feed pill's tooltip says so (§10.2). Upstox may also answer 403
  to an Analytics Token it does not take for the stream (§13.4): the log always names that as
  a possible cause, and the tooltip does when the token is the login in force.
- It is the Upstox connection's stream (`UpstoxConnection.open_stream`), bound to
  `exchange_feed`; Upstox's REST calls, instrument files and login sit behind the same
  connection, so its quirks (paise tick sizes, the weekly rows, the live price in a full
  quote's `ohlc.close`, placeholder prices on untraded days, a 401 as `LoginNeededError`)
  stay in the connector.

**Order-flow fields.** From `marketFF` the provider also keeps the
quantity at the best bid and ask (`bid_qty`, `ask_qty`), the quantity summed over the five
book levels (`bid_qty5`, `ask_qty5`), total buy and sell quantity (`tbq`, `tsq`), the
exchange average traded price (`atp`) and the last traded quantity (`ltq`). They are
recorded with every tick so the order-flow trigger (§20.4) can be studied and replayed; a
day recorded without them reads back as `None`. The synthetic provider generates the
same fields, with the books leaning the way its market is drifting. For a share (`NSE_EQ|`) the five
levels themselves are kept too (`Tick.depth`), and while an auction is on what it would trade
(`iep`, `ieq`) and its reference price (`ref_price`, §30.5).

**REST calls.** `UpstoxConnection` answers the capabilities of §6.1 from Upstox's REST API
(`https://api.upstox.com`), over one shared client with a 20 s timeout. A 401 is a
`LoginNeededError` and any other failure an error of its own (`upstox:rest.py`).

| What | Address |
|---|---|
| today's 1-minute candles | `/v3/historical-candle/intraday/{key}/minutes/1` |
| past days' 1-minute candles | `/v3/historical-candle/{key}/minutes/1/{to}/{from}` |
| an expired contract's 1-minute candles, with OI | `/v2/expired-instruments/historical-candle/{key}/1minute/{to}/{from}`; the key ends in the expiry (`…\|DD-MM-YYYY`) |
| an expired expiry's options | `/v2/expired-instruments/option/contract` |
| daily candles, and the one-year range | `/v3/historical-candle/{key}/days/1/{to}/{from}` |
| last prices | `/v3/market-quote/ltp`, else `/v2/market-quote/ltp` |
| full quotes | `/v2/market-quote/quotes`, at most 500 keys at a time |
| an expiry's chain, with each option's previous-day OI | `/v2/option/chain`; an OI it leaves out is unknown, never 0 |
| headlines | `/v2/news` (§11) |
| FII and DII figures | `/v2/market/fii`, `/v2/market/dii` (§18.6) |
| a share's company events | `/v2/fundamentals/{isin}/corporate-actions` (§16.1, §30.2) |
| both exchanges' holidays | `/v2/market/holidays`, without a login (§4.1) |

The instrument files and the shares' margin lists (§16.1) are public files, read without a
login.

### 13.3 Routes

| Method | Path | Returns |
|---|---|---|
| GET | `/auth/login` | 302 to Upstox |
| GET | `/auth/callback` | handles code, starts the feed, 302 to `/` or `frontend_url` (§13.1) |
| POST | `/auth/logout` | revokes and forgets the token, closes the feed socket (§13.1); 400 on the Analytics Token |
| GET | `/upstox` | the Upstox drawer's status (§13.4): `method`, `state`, `live`, the saved token masked (`••••ab12`), when it was saved and ends, and whether Upstox refused it |
| PUT | `/upstox/login` | save `{method?, token?}` (a field left out keeps what is there) and move the feed to that login; 400 to choose the token with none saved; 502 when it is saved but the feed did not start; the status |
| POST | `/upstox/test` | try `{token?}`, or the saved one, with Upstox and save nothing: `prices` and `stream`, each `ok` with its detail; 400 with no token |
| DELETE | `/upstox/token` | forget the Analytics Token here; the status |

### 13.4 The Analytics Token and the choice of login

Upstox's Analytics Token is read-only, lasts a year, and is made by the trader on Upstox's
Developer Apps page (one per account). It fetches prices and candles and opens the stream,
and cannot place an order. Admin → Upstox chooses between it and the daily login (§13.1).
Until a choice is made there, the Analytics Token is the login
(`upstox:auth.py:DEFAULT_METHOD`): an install with nothing saved asks for a token, and the
first one saved is used at once. A choice once made is kept across restarts.

- **What is kept.** `upstox:auth.py` keeps the choice and the token in `upstox_login`
  (§8.1). Choosing one login leaves the other as it was, and nothing here is ever revoked at
  Upstox: `logout()` and `begin_login()` raise `AuthError` on the token, since Upstox's
  logout would end it for good. **Forget** drops it from the app alone.
- **One way to read it.** `valid_token` gives the token of the login in force, so the
  stream, the REST calls and the history tool (§20.3) follow the choice without knowing of
  it.
- **Its state.** `missing` with none saved; `expired` a year after the save (Upstox does not
  say when it was made) or once Upstox refuses it; else `valid`. A refusal counts only
  against the token still in force. A refused token stays refused across restarts until
  another is saved, or a test of it passes.
- **Switching.** A save that changes the token in force starts the day's session when none
  runs (`AppState.start_session`), else reopens the exchange feed's stream
  (`Session.restart_role`), with no restart of the app. With no valid token in the login
  chosen, the stream waits for one as it does after a logout. Changes are taken one at a
  time, and each writes a `login_change` event. A save whose start fails answers 502 and
  keeps what was saved; when Upstox refused the token, it is marked refused. On the
  synthetic and replay feeds a save is kept and nothing else happens.
- **A new day.** The daily login is also what starts each trading day (§13.1). On the token
  nobody logs in, so core does it: `core:main.py:watch_new_day` asks `AppState.renew_session`
  every 30 s, and from 08:45 IST a session from an earlier day, or one that has not started, is
  started for today, every day of the week. One started today before 08:45 (a restart just after
  midnight) is renewed too, but only until 09:00, when the markets open. A start that fails is
  tried again at the next check. Core knows only the kind of login (`Connection.login_kind()`:
  `daily` or `token`), never Upstox's names for them; on the daily login the check does nothing.
- **Test** (`UpstoxConnection.try_token`) asks for NIFTY 50's price, then opens the stream
  on a socket of its own and closes it. The two are reported apart, because Upstox can
  take a token for one and refuse it for the other.
- **Upstox drawer** (`UpstoxDrawer`), read from `/upstox` as it opens and every 2 s while
  open:
  - a badge with the login in use (Daily login in use, Login needed, Login expired;
    Analytics Token in use, No token, Token refused, Token expired; Not in use on the
    synthetic and replay feeds);
  - the choice, **Daily login** or **Analytics Token**; the second can be saved only with a
    token typed or already kept;
  - the token (a password field; a stored one shows only as "set ••••ab12 · blank keeps
    it"), when it was saved and to about when it lasts;
  - **Save**, **Test** (the token typed, else the saved one) and **Forget token**, each
    waiting for the server and saying what happened; and how to get a token.
  - With the token chosen and missing or expired, a warn chip beside Admin, "Upstox token"
    or "Upstox token expired", opens this drawer.

## 14. cTrader

*Package:* `ctrader` (`ctrader:connection.py`, `ctrader:auth.py`,
`ctrader:feed/stream.py`, `ctrader:api/routes.py`); bound to the `spot_metals` role
(§6.1); on the page, `frontend/src/connectors/ctrader/`.

### 14.1 Credentials

The spot prices of §14.2 come from cTrader's Open API, which needs an application (client id
and secret) and an access token for a cTrader account. The trader gets the tokens from the
application's Playground on `openapi.ctrader.com` (its only registered redirect URI), so
TradeDisha has no login route for cTrader: the credentials are entered in the app, in the
**cTrader drawer** (§14.3), and take effect at once.

- `ctrader:auth.py:CtraderCredentials` keeps them in `ctrader_credentials` (§8.1). Each save,
  refresh or forget is a new row holding the whole set, and the latest is in force. Only that
  row keeps its client secret and tokens: the rows before it are blanked of them as it is
  written, and stay as the history of when and how. A blank
  client id or secret falls back to `TRADEDISHA_CTRADER_CLIENT_ID` / `_CLIENT_SECRET`, which
  are not copied into the table. Nothing of them is logged, and the page sees each secret
  masked to its last four characters.
- `state()` is `not_configured` (no client id or secret), `missing` (no access token),
  `valid` or `expired`. An access token lasts 2,628,000 s (about 30 days); a pasted one is
  dated from its save, a refreshed one by cTrader's `expiresIn`. The refresh token does not
  expire. The connection's `auth_state()` is `refused` in the place of `valid` while a refusal
  stands that no new token has mended, until the stream is opened again.
- **Refresh.** `POST https://openapi.ctrader.com/apps/token?grant_type=refresh_token…`
  swaps the refresh token for a new pair. It is done before the stream opens and from an
  hourly check when under three days are left (both the connection's upkeep, run by the
  hub, §6.1), on **Refresh token now**, and once when cTrader refuses the token
  mid-stream; each is followed by a new connection. Refreshes go one after the other, as a
  refresh token is good once: a check of the token's age that waited for another finds it
  fresh, and a refusal of a token already replaced takes the one in force.
- **Save, refresh, forget** (`PUT`/`DELETE /ctrader/credentials`, `POST /ctrader/refresh`)
  each end in `Session.restart_role(SPOT_METALS)`: the bullion market first makes its spot
  tracker if it has none and wants its symbols, then the hub closes the `spot_metals`
  stream and opens it again on the credentials in force (`ConnectionHub.restart`), with no
  app restart. The tracker and its candles stay. The drawer's prices are the symbols wanted
  on that connection, at their last tick. Each change
  publishes `CtraderChanged`, so the `health` frame (`ctrader`) follows.
- TradeDisha never builds a consent URL. The token's scope is whatever the Playground gave
  (shown in the drawer); either way the client sends no trading message (§14.2).

### 14.2 The spot stream

Spot gold and silver (XAUUSD, XAGUSD) are world prices, which trade about 23 hours
a day, so the bullion bias has a world read through most of the MCX session, not only in
US hours. They come from the `spot_metals` connection (§6.1): cTrader's Open API
(`ctrader:connection.py:CtraderConnection`, its socket `ctrader:feed/stream.py`), JSON
over one WebSocket to `demo.ctraderapi.com:5036` (`TRADEDISHA_CTRADER_HOST=live` for the
live server), on the live feed when cTrader is set up (§14.1); the hub opens it once
credentials exist. Symbols are bullion's `ctrader_symbols` (gold XAUUSD, silver XAGUSD),
the keys core's spot keys (`core:connections/sources.py:spot_key`).

**Market data only.** cTrader's API can trade; this client cannot. It sends only the
messages in `SENDABLE`: application auth (2100), the accounts for the token (2149),
account auth (2102), the symbol list (2114), the spot subscription (2127), trend bars
(2137) and the heartbeat (51). `_frame` refuses any other type, and a test checks that no
order, position, deal or margin message is in the set and that every address is in
`DATA_HOSTS` (the two API servers and the token host).

The handshake: application auth, then the token's accounts (the first of the server's
kind, demo or live), account auth, and the symbol list, matched by name. The first
connect then fetches each symbol's 1-minute bars up to the last closed minute (1,440
minutes; only into an empty series, so a reconnect never adds them twice) and its daily
bars, whose last closed close is the previous close. Every later connect (a reconnect)
instead fetches each symbol's 1-minute bars from its last tick's minute to the last
closed minute, when a whole minute was missed, and hands them to the session as core
candles (`CtraderStream.on_gap` → the connection's `SpotHistory` hook →
`BullionMarket._world_gap`), which puts them in for the missed
minutes (`CandleBuilder.fill`), writes a `gap_backfill` row (`spot:`) and publishes
`CandlesRepaired` (§5.3). A symbol that never ticked asks nothing, and a failed request
leaves its minutes carried forward. Then spot prices are subscribed, with their
timestamps. Bar and spot prices are integers in 1/100000; a bar is a low and
deltas above it.

What becomes a `Tick`: each spot event, keyed `CT|<symbol>`, its price the mid of bid and
ask. An event may carry one side only, so each symbol's last bid and ask are kept. A
heartbeat goes every 10 s. A drop reconnects with backoff (1 s doubling to 60 s); a
refused token or account (`CH_ACCESS_TOKEN_INVALID`, `OA_AUTH_TOKEN_EXPIRED` and the
like, or a token-invalidated event) stops the stream until new credentials or a refresh.
The refresh after a refusal is tried once for a stream, and only when it was the access token
that was refused (`TOKEN_ERRORS`, or the token-invalidated event): a new token would not change
the application, the account or the symbols, and one refused straight after its refresh stays
refused.

### 14.3 Routes and the drawer

| Method | Path | Returns |
|---|---|---|
| GET | `/ctrader` | the cTrader drawer's status (§14.1): `state`, host, the client id, each secret masked (`••••ab12`), expiry, and the stream (connected, refused with its error, reconnects, account, broker, token scope, symbols not listed, each symbol's last price and time) |
| PUT | `/ctrader/credentials` | save `{client_id?, client_secret?, access_token?, refresh_token?}` (a blank keeps the value in force), reconnect on them; the status |
| POST | `/ctrader/refresh` | a new access token for the refresh token now, then reconnect; 400 with cTrader's reason; the status |
| DELETE | `/ctrader/credentials` | forget both tokens and stop the stream; the status |

- **cTrader drawer** (`CtraderDrawer`): the credentials for spot gold and silver (§14.1) and
  how the stream is doing, read from `/ctrader` as it opens and every 2 s while open (a
  pull only while it shows; nothing reads it while closed).
  - Status: a badge (Token valid, Token expired, No token, Not set up), the expiry ("expires
    12/01/2027 · 28 days"), the server (demo or live); the stream (Connected, Connecting…,
    Refused: and cTrader's reason, Not running) and its reconnects; the account, broker and
    token scope; any symbol the account does not list; each symbol's last price and time.
  - Credentials: client id (text), client secret, access token and refresh token (password
    fields). A stored value shows only as the placeholder "set ••••ab12 · blank keeps it";
    a blank field keeps it. **Save and connect** sends the fields filled in and clears them;
    **Refresh token now**; **Forget tokens** (the client id and secret stay). Each waits for
    the server and says what happened, or cTrader's reason.
  - A line on getting the tokens from the Playground, with a link to
    `openapi.ctrader.com/apps`.
  - While the login is `missing`, `expired` or `refused` (and cTrader is set up), a warn chip
    beside Admin, "cTrader token", "cTrader expired" or "cTrader refused", opens this drawer.

---

# Part IV. Macro

## 15. Macro

*Package:* `macro` (`macro:market/part.py`, `macro:market/tracker.py`,
`macro:indicators/votes.py`, `macro:parameters.py`); in every app but `shares`, read by both
biases.

### 15.1 Macro data

The data behind the macro group of the bias (§15.2). There is no dollar index: Upstox has
no DXY, and a rebuild from NSE's EUR/INR, GBP/INR and JPY/INR futures is too thin to be
live (JPY/INR trades a few times a day), so the rupee (USD/INR) is the dollar read. Once the
NSE currency market shuts at 17:00, the bullion bias has no dollar read; the world spot
price (§23.2) carries the move from abroad. The macro market
(`macro:market/part.py:MacroMarket`, §2.2) holds the tracker, and the NSE and bullion
markets read it only through its `view` and `info`, so neither depends on the other.

- **Contracts:** the near-month monthly USD/INR future (`NCD_FO` rows of the NSE file,
  `upstox:instruments/master.py:parse_currency_futures`; rows marked `weekly` are skipped,
  as they do not trade) and MCX CRUDEOIL, GOLD and SILVER (`parse_commodities`), each by
  `core:instruments/months.py:resolve_commodity_months` (rolls on expiry day). A name with no
  future is left out and logged. Gold and silver are the same
  near futures the bullion tracker trades (§22), tracked here too, so the index's gold
  vote needs no bullion tracker; with both loaded, the key is subscribed once
  (`Session.subscription_keys()`).
- **`macro:market/tracker.py:MacroTracker`:** its own `CandleBuilder` (a quiet minute closes on
  time, as in every 1-minute builder) and the latest tick time per contract, which a late tick
  never moves back. `build_view()` gives each indicator its 1-minute closes up to the minute
  being evaluated (the forming minute included) and whether its last tick is within
  `macro.max_age_seconds`.
- **Side market:** `Session.is_side_market()` treats every `MCX_FO|` and `NCD_FO|` key (and any
  key a market claims, `MarketPart.side_key`) alike: never the index candle builder, never index
  liveness, recorded in `bullion_ticks` (currency trades to 17:00, crude to 23:30; `ticks` would
  stretch NSE replays).
- **Loading:** with the `upstox` provider; in a replay that plays the side markets (§6.3;
  contracts from that day's kept instrument files, no network); and on the synthetic feed
  with `synthetic_mcx` (generated contracts, `macro:instruments/synthetic_master.py`). On the
  live feed today's candles are backfilled at the start, so the window is full at once.
  Every step fails soft: the index feed always starts.
- **Hours:** MCX's clock is macro's (`macro:market/part.py:mcx_clock`: the `mcx_open` and
  `mcx_close` settings and MCX's holidays, on the app clock's time source, so a replay
  drives both), and bullion reads it. The rupee future trades from 09:00 to 17:00 on NSE's
  trading days (`MacroMarket.currency_clock`). The synthetic walk keeps to those hours when
  hours are enforced. `MacroMarket.usdinr()`, the latest rate, which bullion's world price in
  rupees reads (§23.3), dates a rate sent outside them to its last close: Upstox sends the
  day's last rate again after the close, stamped with the time it sent it.
- **Settings and ticks:** `mcx_open`, `mcx_close`, `mcx_holidays_file` and
  `currency_holidays_file` (`macro:config.py`, §3.1). Its tick store is `macro`: the `NCD_FO|`
  and `MCX_FO|` keys in `bullion_ticks` (§8.2).

### 15.2 Macro group

The rupee, crude and bullion trends, live with a small weight (`weights.macro` 0.10), in
the index bias and in the bullion bias too. Pure functions in `macro:indicators/votes.py` over
the data of §15.1; the metals' own votes from other markets (`peer_metal`, `world_metal`)
are in `bullion:indicators/metals.py`. While no macro reading is live the group's share goes
back to the other groups (§7.2).

Macro has no parameter section of its own. Each market's section holds a `macro` group
built on `macro:parameters.py`: `MacroParams` (the window, the oldest price that counts and
the rupee's full move), which is bullion's, and `IndexMacro`, which adds crude and gold and
is the base of NIFTY's (`nse:parameters.py:NiftyMacro`, §19.4, §19.5). So each market's
macro votes are tuned apart.

Each reading is the instrument's move over `macro.window_minutes` (30) of 1-minute
closes: `score = sign · clamp(change% / full%)`. With no price, too few closes or a price
older than `macro.max_age_seconds` (180) it is `warming` and carries no weight.

| Indicator | Instrument | Index sign | Bullion sign | Full % |
|---|---|---|---|---|
| `usd_inr` | USD/INR future | − (weak rupee) | + (MCX price = world price × USD/INR) | `usdinr_full_pct` 0.10 |
| `crude` | MCX CRUDEOIL | − (import bill, inflation) | — | `crude_full_pct` 0.80 |
| `gold` | MCX GOLD | − (money seeking safety) | — | `gold_full_pct` 0.40 |
| `silver` | MCX SILVER | shown, never scored (`info`) | — | — |

Every reading is in the bias breakdown, so each bias minute and each signal keeps its
macro evidence, and `signals.config_version` records the weights it fired under. On the page
the macro module (`frontend/src/modules/macro/module.ts`) has no tab and no frame of its own:
its readings are rows of evidence in each market's bias.

The window, the full-strength moves and the signs are starting values, taken from how these
markets usually relate to Indian equities and not from TradeDisha's own data.
`nse:tools/research.py factors --live` measures the votes from the bias minutes the app kept.
`nse:tools/score.py` cannot: it replays NSE's ticks alone, without these contracts (§20.3).

---

# Part V. NSE

## 16. Instruments

*Package:* `nse` (`nse:instruments/resolve.py`); the instrument files are the upstox
connector's (§13).

### 16.1 Instrument master

- Upstox publishes a public gzipped JSON file per exchange of what is tradable
  (`upstox:instruments/master.py`; no login needed). The NSE file, which holds the shares too
  (§27.1), is downloaded once per
  day at startup into `data/instruments-YYYY-MM-DD.json.gz`, the MCX file into
  `data/mcx-instruments-YYYY-MM-DD.json.gz` (§22.1). Both are kept, so a recorded day
  replays against its own day's instruments.
- Upstox's list of the shares it takes intraday, and the margin of each, is a second public file
  (`NSE_MIS.json.gz`, `upstox:instruments/margins.py`), read once a day for the shares (§27.5) into
  `data/intraday-margins-YYYY-MM-DD.json.gz`; earlier days' are deleted. Its list of the shares it
  lends on (`MTF.json.gz`, into `data/funded-margins-YYYY-MM-DD.json.gz`) is read in the same way:
  `mtf_bracket` is the trader's own part, a percentage, though Upstox's page calls it a factor; a
  row without `mtf_enabled`, or of 100 %, is left out.
- A share's company events (§30.2) are asked for by its ISIN
  (`/v2/fundamentals/{isin}/corporate-actions`, with the login; `upstox:market/company.py`). The
  answer's `expiry_date` is the ex-date. A bonus of 3:1 is three new shares for each one held; a
  split of 2:10 is the new face value over the old. A share with a new ISIN has all its events under
  that one. About a year is listed, and an event still to come is not always there. An answer of
  another shape is an error, never "no events".
- `parse_instruments` keeps, in memory, the rows the markets ask for (`InstrumentRequest`):
  for NSE the spot index and the futures and options of each index in `indices`
  (`nse:instruments/resolve.py:index_requests`). Nothing of the file is written to the
  database.
- Fields used: `instrument_key`, `trading_symbol`, `exchange`, `segment`, `name`,
  `expiry`, `strike`, `instrument_type` (CE/PE/FUT/INDEX), `lot_size`, `tick_size` (quoted
  in paise in the file).

### 16.2 Resolution per index

For each index in the `indices` setting (§3.1):
1. **Spot**: the index instrument (`NSE_INDEX|Nifty 50`).
2. **Futures**: nearest monthly future whose expiry ≥ today.
3. **Options expiry**: nearest expiry ≥ today among that index's options. NIFTY has weekly
   expiries; the rule ("nearest ≥ today") does not assume it: the data decides. Same-day
   expiry is *included* (expiring contract traded all day).
4. **Strike set**: ATM ± `chain.strike_window` strikes at that expiry, using the exchange's
   strike step inferred from the master (the most common gap between strikes; 50 for
   NIFTY). A strike without both a call and a put is left out, so at the edge of the listed
   chain the window is narrower.
5. **Expiry-day flag**: `is_expiry_day = (options_expiry == today)`.
6. **The next expiry** (`expiry_rank=1`): the options expiry after the nearest, with its
   own ATM ± `strike_window` strikes around the same spot. It is resolved only while a
   page shows it in the Option chain (§17.3); nothing else reads it. The current chain
   carries its date as `next_expiry` (§9.2).

## 17. Option chains

*Package:* `nse` (`nse:market/chain_manager.py`, `nse:market/next_expiry.py`,
`nse:api/next_chain.py`).

### 17.1 ATM and re-centring

- `ATM = floor(spot / step + 0.5) * step`: the nearest strike, a midpoint rounding up.
- `ChainManager` (`nse:market/chain_manager.py`) holds the current window: ATM ±
  `strike_window` strikes. When ATM moves ≥ `recenter_strikes` from the window centre, it
  resolves the new window, publishes `WindowChanged` and queues the subscription change.
  Both are the `chain` parameters (§3.2), read at each tick of the index: a saved
  `recenter_strikes` decides from the next tick, and a saved `strike_window` makes a new
  window around spot at the next tick, the same way, moved or not. The first window of the
  day is made with the width in force at the start. The session then
  subscribes the new strikes, unsubscribes those that fell out, and on the live feed
  requests a chain REST snapshot for the new strikes, so they have opening-OI baselines.
- A tick that opens a new minute closes the chain's minute before it is applied, and
  before it can re-centre the window: the closed minute's snapshot and its
  `chain_minutes` rows are the chain as that minute left it, on its own window and spot.
  A chain's minute closes only on its next tick, never by the clock, and a run of minutes
  without a tick leaves no rows.
- The next expiry's chain (`nse:market/next_expiry.py:NextExpiryChains`) is a second
  `ChainManager` per index, made with no store and no event bus: it re-centres the same
  way and on the same two parameters, at its chain's own expiry, but writes no
  `chain_minutes` and publishes no `WindowChanged`. Its key changes go through the same subscription queue, labelled
  `"NIFTY next"`, and are baselined from the chain REST snapshot at its expiry.

### 17.2 Roll-over

- The expiring contracts are worked all through expiry day, and a restart that evening
  resolves them again, as the rule of §16.2 takes an expiry of today. The next day's start
  resolves the next expiry: a restart, or the new day's session (the first login, §13.1, or
  on the Analytics Token the new day's start, §13.4). There is no intraday roll.

### 17.3 Next expiry's chain (`/ws/next-chain/{index}`)

The Option chain's next expiry (§21.2) on a socket of its own (§9.4), open only while a page shows
it; `/ws` and its hub are untouched. The socket being open is the watch
(`NseMarket.watch_next_chain`): the first page builds the chain around the current spot
and queues its strikes' subscription; later pages share it; when the last one closes, for
whatever reason, the chain is dropped and the removal of the keys it has then is queued,
behind any re-centre already queued, so no key stays on the feed. Display and view only:
nothing reads it but the page, nothing of it is in `chain_minutes`, and no trade is opened
from it. Its ticks are not recorded (`NseMarket.unrecorded` claims any key a next
expiry's chain has subscribed this session, a tick arriving after the last page has left
included): nothing would read them back.

Server → client:

| type | when | payload |
|---|---|---|
| `chain` | on connect, then whenever the chain moved (an option tick, a re-centre, a new baseline), at most `ws_chain_hz` a second | `ChainOut` at the next expiry (`next_expiry` null), with `t_out` |
| `unavailable` | instead, on connect, then the socket closes | `{reason, retry}`: "Feed not started" (the session has not finished starting: a new day's, or before the login) has `retry` true and closes with 1013, and the page tries again; "Live feed only" (a replay cannot subscribe), "Unknown index" and "No next expiry" are final (1000) |

A new day's session closes it with 1012, and the page reconnects to the new one (which
answers "Feed not started" until its start has finished). The chain is built from the day
the session started on, so after midnight it is still the one the dropdown names. A start
that fails drops the subscription changes it had queued, and a change the feed refuses is logged
and the next one applied. The page sends nothing; it
reconnects with backoff, but not after a final `unavailable`.

### 17.4 The expiry week's chart

The 1-minute candles of the ten strikes nearest the index, calls and puts, and of the index,
over an expiry's week (`nse:market/option_chart.py:OptionCharts`, on `NseMarket.option_charts`).
They come from the broker's history, so the days the app was off are there. Display only.

- **Fetched only when asked.** `GET /option-chart/{index}` reads the database and never asks the
  broker. `POST /option-chart/{index}/refresh` fetches: the page sends it by itself when nothing
  is stored for the expiry, and otherwise only from its Refresh button. Two at once share one
  fetch.
- **Expiries**: the current and the next, then past ones with a stored chart. The week runs from
  the first trading day after the expiry before (the usual weekday less seven days, holidays
  counted) to the expiry. The next expiry's own week has yet to begin, so it shows the current
  one's.
- **Strikes**: the ten nearest the index's price at the fetch, of those with a call and a put. A
  refresh chooses again; a strike left out keeps its candles. A past expiry keeps its last ten.
- **What a refresh asks for**, per contract, five requests at a time: the past days after
  `done_to` in one range (`CandleSource.days`; a contract that has expired, from Upstox's
  expired-instruments history), then today's. `done_to` is the last day stored whole: a past day
  once it has come, and today from five minutes after the options' close. An expiry whose
  contracts are all whole to the end is not fetched again.
- **The index** is fetched and stored as one more line of the chart, under the same rules, on a
  row of `option_contracts` of its own (side `IDX`, strike 0). It is not read from `candles_1m`,
  which has only the days the app ran. A chart stored without it is not whole: the page fetches
  once by itself (`index_line` is null), and a chart otherwise whole then asks for the index
  alone.
- **Failures.** A contract that fails keeps what it had and is marked `behind`; the page names
  it. When all the options fail the stored chart stays as it was and the answer is a 502 with
  the reason. It is a 409 without a login, before the feed starts, and on the synthetic and
  replay feeds, which show what is stored.
- **Tables** (§8.1): `option_contracts`, `option_candles` and `option_charts`. The broker gives an
  expired contract's key to a later one, so candles hang on the contract's own id.

### 17.5 A past expiry's closing chain

An expiry before the current one, shown in the Option chain (§21.2) as it closed on its last day
(`nse:market/past_chain.py:PastChains`, on `NseMarket.past_chains`). It is a `ChainState` like the
current one, so its PCR, max pain and `ChainOut` are worked out the same way. Display only: no
engine reads it, and no trade is opened from it.

- **Which expiries**: from the last before the current one back to the first day with a
  `chain_minutes` row, the newest first. A recorded minute does not say its expiry, so the dates are
  worked out: a week apart on the usual weekday of those listed, or the trading day before when that
  day was a holiday (`nse:market/option_chart.py:due_day`, as for §17.4's week).
- **The recording comes first**: the expiry day's last minute in `chain_minutes`, when the app ran to
  the close or was started later that evening, which still shows the closing prices. The price change
  is from the first price recorded since the open. The opening OI is the recorded OI less its
  recorded change, with one correction (`nse:store/past_chain.py`): Upstox's previous-day OI
  rolls on only shortly before the open, so an opening OI read before it is the close before
  last's (§18.1). Where the closing minute still carries the opening OI recorded before that
  day's open, the OI recorded then, with nothing traded yet, takes its place. The greeks
  are shown where the recording has them (§18.2).
- **Otherwise the broker's**: a recording that stopped before the close is not shown. The index's
  last minute of the day gives the ATM, and the strikes are `chain.strike_window` each side of it.
  Each option's minutes of that day and the trading day before, five requests at a time, give its
  last price and OI before the close, the price change from the day's first, the OI change from the
  day before's last, and the build-up over its last two minutes. The history has no IV and no
  greeks, so those are empty.
- **Fetched once, whole.** `GET /past-chains/{index}/{expiry}` reads the database and never asks the
  broker; `POST …/fetch` fetches, and two at once share one fetch. If any option fails nothing is
  stored, so a stored close is always whole. It is a 502 with the reason then, and a 409 without a
  login or on the synthetic and replay feeds, which show what is stored.
- **Table** (§8.1): `expiry_closes`. It is apart from `chain_minutes`, which keeps only what the app
  saw live: research reads it as that.
- A trial of a recorded day (`make try DAY=`) is given the chains, closes and charts of the expiries
  before it (`nse:tools/score.py:copy_past_chains`).

## 18. Market state

*Package:* `nse` (`nse:market/chain.py`, `nse:market/stats.py`, `nse:market/flow.py`,
`nse:market/gift.py`, `nse:market/institutions.py`, `nse:market/pre_open.py`).

### 18.1 Chain state

Per index, in memory:

```python
class LegState:                   # one option: a strike's call or put
    key: str
    ltp, open_ltp: float | None   # open_ltp: the first price seen this session
    oi, oi_open, oi_prev_min: int | None
    iv: float | None              # a fraction, as the feed sends it (§18.2)
    delta, gamma, theta, vega, rho: float | None
    volume: int | None; bid, ask: float | None
    buildup: BuildUp; oi_delta_min: int; ltp_delta_min: float   # of the last closed minute
    baselined: bool               # oi_open is a snapshot's, not the first tick's
class StrikeRow:
    strike: float
    ce: LegState; pe: LegState
class ChainState:
    index: str; expiry: date; step: float; atm: float; spot: float | None
    rows: dict[float, StrikeRow]
    history: deque[ChainSnapshotMinute]   # 61 minutes: the longest window, and its first
    oi_baseline: "session_open" | "partial"
    next_expiry: date | None      # on the current chain only (§16.2)
```

Derived values, worked out from the rows when they are read (cheap: 17 rows at the default
window):
- **PCR** = `Σ PE OI / Σ CE OI` over ATM ± 5 strikes for the chain's header and each
  minute's snapshot; the `pcr` vote reads it over ATM ± `oi.pcr_strike_range` (§19.2).
- **OI change since open** and **since previous minute**, per leg.
- **Max pain** = strike minimising total payout to option buyers across the window.
- **Build-up classification** per leg per minute, from sign of Δprice and ΔOI:
  long build-up (+,+), short build-up (−,+), short covering (+,−), long unwinding (−,−);
  none when either did not change.

A `ChainSnapshotMinute` (the ATM, PCR, max pain, spot, ATM IV and every strike's call and
put price) is appended on each minute close, and the legs are persisted to `chain_minutes`
(one row per strike per minute) for replay and tuning.

**The opening OI** is the previous close's, from the chain REST snapshot (`apply_baseline`,
§5.3); until a leg has one, its opening OI is the first value seen. `oi_baseline` says whether
the change can be read as the day's. It is `session_open` from the start, and `partial`:
after a start more than a minute past the open, until a snapshot has set every leg; after a
snapshot that left a leg without one; and after a re-centre whose snapshot failed or could not
be asked for, until the next one that comes. The page then says that the OI change is measured
from the app's start.

Upstox's previous-day OI rolls on only shortly before the open, so a snapshot
read earlier that morning is a session old. On the live feed `NseMarket._opening_oi_poll`
therefore looks every 5 s and, once the market has opened on a trading day, reads the
snapshot again for every chain (a next expiry's being watched with them), once a day,
trying again until it comes. A start after the open has read it already. A read that failed for
strikes that entered later is made up by the same poll (§5.3).

### 18.2 IV and Greeks

IV and delta are taken from the feed where it sends them. Delta is needed for expiry-day
targets and for live levels; when the feed has none it is computed with Black-Scholes
(`core:indicators/greeks.py:bs_delta`) from spot, strike, time to the 15:30 close on expiry
day, the option's IV from the feed (15 % if unknown) and the `risk_free_rate` setting (0.065,
§3.1). NIFTY's IV is never solved for: the IV-change indicator uses the feed's alone.
(The MCX options' is, when the feed sends none, §23.1.)

The feed's IV is a fraction, and is kept so on the tick, on the leg (`LegState.iv`), in `ticks`
and in `chain_minutes`. What reads it takes percent (`LegState.iv_pct`, through
`core:indicators/greeks.py:iv_percent`): the ATM IV behind `iv_change`, the page's chain and
the Black-Scholes delta.

**The greeks** are the feed's, each for one unit of the option:

| Greek | Unit |
|---|---|
| delta | the premium's change per point of the underlying |
| gamma | delta's change per point |
| theta | ₹ a calendar day |
| vega | ₹ per point of IV |
| rho | ₹ per percentage point of the interest rate |

Upstox rounds them to four decimals, so a 0 among them is a value when any is sent
(`upstox:feed/client.py`). Gold's and silver's gamma, near 0.00005, is lost in that rounding;
their other greeks are sound.

They are kept in three places. On `ticks` and `bullion_ticks`, delta is on every tick and the
other four are stored together, when one of them has changed (`TickStore`). `chain_minutes` has
each leg's at the minute's close. `signal_outcomes` has the IV and greeks of the signal's option
as it fired (§20.3). The signals read delta, and gamma and theta where §20.5 is switched on. They
are shown on NIFTY's option chain (its **OI / Greeks** switch, `tradedisha.chainView` in
the browser: the greeks take the place of OI, ΔOI, IV and chg %), theta with delta on the
signal card, and all five in the Live Feeds drawer. Gold's and silver's are not on their panel, as
their signals trade futures.

### 18.3 Index day statistics

One `IndexStats` per index, for the details view. It is display-only: no indicator, signal
or paper trade reads it.

```python
class IndexStats:
    index: str
    day_open, day_high, day_low: float | None
    range_pos: float | None        # 0 at the day's low, 1 at the day's high
    prev_close: float | None
    change, change_pct: float | None
    high_52w, low_52w: float | None
    fut_premium: float | None      # futures LTP − spot LTP
    vix, vix_change_pct: float | None
    updated_ts: int | None
    sectors: tuple[SectorQuote, ...]   # the index's sector indices
    fut_day_high, fut_day_low: float | None   # the future's own day, for the top bar
    fut_change_pct: float | None
    spot_ago_5m, fut_ago_5m: float | None     # each price five minutes ago
    spot_pre_open, fut_pre_open: PreOpenReading | None   # §18.7, None outside its times
    gift_pct: float | None         # GIFT Nifty's overnight move, with spot_pre_open

class SectorQuote:
    name: str                      # Upstox NSE_INDEX name: "Nifty Fin Service"
    label: str                     # without "Nifty ": "Fin Service"
    ltp, prev_close: float | None
    change, change_pct: float | None
```

| Value | Source |
|---|---|
| Day open / high / low | today's closed spot candles plus the candle being formed; complete from 09:15 after a late start because of the candle backfill (§5.3) |
| Range position | `(spot − day_low) / (day_high − day_low)`; empty while high equals low |
| Previous close, change, change % | previous close from the feed (`cp` on the spot tick); change = spot − previous close |
| 52-week high / low | the range before today from §5.3 step 3, widened by today's high/low on every update, so a new extreme shows the moment it happens |
| Futures premium | latest futures LTP − latest spot LTP |
| India VIX and its change % | the VIX key's LTP and previous close (below) |
| Sectors | for each name in `sector_indices[index]`, in that order, the `NSE_INDEX\|<name>` key's LTP and previous close; change = LTP − previous close |
| Future's day high / low, change % | as the spot's, from the future's own candles and latest tick, against its own previous close (`FutDay`) |
| Spot and future five minutes ago | `price_ago`: the close of the newest closed 1-minute candle that had ended five minutes before now (market clock); `None` when there is none, or when it ended more than two minutes before that (a gap or a shut market), so no fast move is read across one |

Any value without a source is `None` and shown as "—". On the synthetic feed that is the
52-week range, previous close, VIX and the sectors; on replay it is the 52-week range, and
previous close and VIX for a day recorded without them (previous close is stored with the
ticks, once per instrument whenever it changes).

It is worked out when asked for: once a second for the `stats` frame, which is sent only when
something changed, and at each `hello` and `GET /stats/{index}`.

**India VIX.** `NSE_INDEX|India VIX` is subscribed alongside the index as an
index-only key: its ticks are recorded and its latest price and previous close are kept,
but it has no candles, no futures and no chain. It feeds the index details view (above).

**Sector indices.** `market_wide_keys()` subscribes India VIX and every configured sector
key once, on every feed but the synthetic one. Their ticks are recorded in `ticks` like
VIX, so a replay brings them back, and they count toward NSE liveness as VIX does; nothing
else reads them (the candle builder takes spot and futures keys only). The default names
were checked against the Upstox instrument file; a wrong name is not rejected, it just
never ticks and shows "—".

**SENSEX.** `market_wide_keys()` also subscribes `BSE_INDEX|SENSEX` (checked against
Upstox's BSE instrument file), for the rates strip (§10.2) only. Like VIX it is recorded in
`ticks` and counts toward liveness (one socket, the same hours); it has no candles, stats
or tab. `market_quotes()` gives its price, previous close and change (`STRIP_QUOTES`), in
`GET /api/quotes`, the `hello` and the `quotes` frame. The spot symbols' quotes (§23.2)
come after it in the same list and carry `day_high`, `day_low` and `ago_5m`, which are
`None` for SENSEX.

### 18.4 Order flow

Not part of the bias. A separate, faster reading per index, from the order-flow fields of
the feed (§13.2), of who is leaning on the book and who is paying up. Three parts, each
from −1 (selling) to +1 (buying):

- **Futures book:** `(bid − ask) / (bid + ask)` on the five-level quantities and the same
  on total buy and sell quantity, averaged; then the mean of the readings seen in the
  window.
- **Futures trades:** each rise in day volume is a trade, counted as buying if the price
  is at or above the ask that stood before it, selling if at or below the bid, and
  neither in between; net signed volume ÷ total volume in the window.
- **Options:** (flow in the ATM call − flow in the ATM put) ÷ 2, where a leg's flow is the
  mean of its book and trades readings. Needs both legs; follows the current ATM strike.

The score is the weighted mean (`w_fut_book` 0.4, `w_fut_trades` 0.3, `w_options` 0.3) of the
parts that have data in the last `window_seconds` (15). A part with no data is left out, never
counted as zero; with no part the score is unknown. A `FlowReading` is produced about once
a second per index, timed by tick timestamps so replay reads the same as live. A day
recorded without the order-flow fields still has bid, ask and volume, so it gives a score
from the trades readings alone, without either book reading.

The window, the weights and the trigger's 0.25 (§20.4) are starting values with no evidence
behind them. The shadow engine's scorecard (§20.3) is what they are to be judged by.

### 18.5 GIFT Nifty

GIFT Nifty is not in the NSE or MCX files: Upstox lists it in its
global instrument file (`global.json.gz`) as `GLOBAL_INDEX|SGX NIFTY` with a 120 s
refresh, for the quote and candle APIs (the WebSocket is not documented for it, and it
is not subscribed). `nse:market/gift.py:GiftNifty` fetches,
once NSE has been open a minute, the previous NSE trading day's and today's 1-minute
candles (the exchange connection's `CandleSource`), retrying every 2 minutes until
it has a reading, and stores GIFT's last close before the previous 15:30 and its last
close before today's 09:15 in `gift_nifty`, one row per day. The reference must be within
30 minutes of that close. Replay reads that row whatever `replay_bullion` says;
`nse:tools/score.py` copies it with the ticks. On synthetic there is none.

In the pre-open, live only, the same prices are read every 2 minutes for the spot's card (`peek`,
§18.7). That reading is kept in memory and never stored, and the vote does not read it.

### 18.6 FII and DII figures

What foreign (FII) and domestic (DII) institutions bought and sold each day. The exchange
publishes them in the evening, so a trading day reads those of the trading day before.

- **Source.** The exchange connection's `InstitutionSource` gives `InstitutionDay`s
  (`core:market/institutions.py`): FIIs' index futures (contracts, all indices together) and
  shares (₹ crore), and DIIs' shares, which is all Upstox has for them.
  `upstox:market/institutions.py` reads `/v2/market/fii` and `/v2/market/dii`. Upstox documents
  `from` as the first day of the range and the amounts as rupees; it is the last day, of the
  30 trading days up to it, and they are crore (checked on 23/12/2026). It has history from
  01/04/2026.
- **Fetch.** `nse:market/institutions.py:Institutions`, live only: from the app's start on a
  trading day until the close, every 10 minutes until the day before's three rows are held.
  The first fetch takes all the history, a later one everything since the last whole day, so
  days the app was off are filled in. A failure is logged and leaves the votes warming.
- **Kept** in `institution_days`, one row per day, investor and segment. Replay reads them, and
  `nse:tools/score.py` and `nse:tools/research.py` copy those of the days before the one
  replayed. On synthetic there are none.

### 18.7 The pre-open

From 09:00 to 09:15 the exchange runs its opening auction, and the prices that arrive are not
trades. The spot's and the future's cards say what each price is and its gap on the previous
close. Display only: no indicator, signal or paper trade reads it.

`nse:market/pre_open.py:PreOpen` follows both keys on the tick bus and gives a `PreOpenReading`
(`state`, `gap` in points, `gap_pct`), which travels in the index's stats (§18.3).

| State | Spot | Future |
|---|---|---|
| `waiting` | still at its first value, which is yesterday's close | still at its last trade: no auction price yet |
| `estimate` | an estimate of the open, changing as orders come and go | never |
| `settled` | from 09:08 on, once it has not changed for 60 s; one that moves again is an `estimate` | the auction gave its one price |
| `opened` | 09:15 to 09:45: the opening minute's open | the same |

- **The previous close** is the feed's, from a tick of the pre-open itself: one sent before 09:00 is
  still the day before's.
- **Nothing is said** (`None`) outside these times, while the previous close is not known, while the
  feed is silent, when the opening minute has no candle, and on a day without a pre-open (a holiday,
  a late opening).
- **A start in the pre-open** first reads the ticks recorded since 09:00. A start after the open says
  how the day opened, from the backfilled candle.
- **GIFT Nifty's move** (§18.5) is beside the spot's. In a replay it shows from 09:15 on, since the
  stored reading was not known before.
- The 8 minutes, 60 seconds and 30 minutes are constants: they shape no signal.

## 19. Indicators

*Package:* `nse` (`nse:indicators/`, `nse:engine/bias.py`); the trend votes are core's
(`core:indicators/trend.py`).

NIFTY's bias reads the three groups below and the macro group (§15.2, with the GIFT Nifty
gap of §19.4 and the institutions of §19.5), aggregated as in §7.2
(`nse:engine/bias.py:BiasEngine`, at each close of the spot's 1-minute candle). The weights in
the headings (`weights.trend`, `weights.oi`, `weights.premium`, which sum to 1) are shares of
what `weights.macro` (0.10) leaves, so 0.45, 0.27 and 0.18 of the bias
(`nse:parameters.py:effective_group_weights`):

| Group | Its weight | Of the bias | Of the bias on expiry day |
|---|---|---|---|
| trend | 0.50 | 0.45 | 0.533 |
| OI structure | 0.30 | 0.27 | 0.135 |
| premium behaviour | 0.20 | 0.18 | 0.213 |
| macro | 0.10, taken first | 0.10 | 0.118 |

A group with nothing live gives its share to the others in proportion (§7.2). So while no
macro reading is live, the headings' 0.50, 0.30 and 0.20 are the weights in force.

The numbers in the tables below are the defaults of the `trend`, `oi` and `premium`
parameters. A vote is `warming`, and weighs nothing, until it has what it reads: 21 closed
candles for `ema_cross` and `supertrend`, and for a vote over a window of the chain's minutes
one minute more than the window.

### 19.1 Price trend group (weight 0.50, equal split within group)

| Indicator | Inputs | Score |
|---|---|---|
| `ema_cross` | spot 1-min closes | `tanh(k · (EMA9 − EMA21) / EMA21 · 100)` with *k = 8*; sign gives direction, magnitude saturates near ±0.25 % separation |
| `vwap_position` | futures close, VWAP | `clamp((close − VWAP) / VWAP · 100 / 0.3, −1, 1)`: ±0.3 % from VWAP is full strength |
| `supertrend` | spot OHLC | +1 if close above supertrend line (period 20, multiplier 3), −1 if below, scaled by `min(1, bars_since_flip / 3)` so a fresh flip starts at 0.33 |

**The future's minute is taken by time.** A minute is evaluated when the spot's first tick
of the next one closes it, and the future closes its own candle at its own next tick, which
is often later. `vwap_position` therefore reads the future's candles up to and including
the evaluated minute, the one still open when it is that minute, and the VWAP as it stood
at the end of it (`CandleBuilder.upto`, `CandleBuilder.vwap(key, upto=...)`): the same
close and VWAP whichever of the two ticked first, and, when several minutes close together
(§5.3), each minute's own and not the future's latest.

### 19.2 OI structure group (weight 0.30, equal split)

| Indicator | Inputs | Score |
|---|---|---|
| `pcr` | ChainState, ATM ± 5 | `clamp((PCR − 1.0) / 0.5, −1, 1)`: PCR 1.5 is fully bullish (put writers confident), 0.5 fully bearish |
| `oi_change_atm` | ATM ± 2 build-up classes, weighted by ΔOI size | The premium's direction decides the side, the OI moved is the weight. Call long build-up and short covering (premium up) → bullish; call short build-up and long unwinding (premium down) → bearish; puts the mirror image. Not every OI rise on a call is writing, so a rise alone is not read as bearish. Score = `(bull_oi − bear_oi) / (bull_oi + bear_oi)` over those strikes, from the last closed minute's changes alone |
| `max_pain_drift` | ChainState history | `clamp((max_pain_now − max_pain_15m_ago) / (2 · step), −1, 1)`: max pain migrating up is bullish |

On expiry day the group's weight is multiplied by `weights.expiry_oi_weight_factor` (0.5),
and what it gives up goes to trend, premium and macro in proportion to their weights. The
bias carries `is_expiry_day`.

### 19.3 Premium behaviour group (weight 0.20, equal split)

`iv_change` starts switched off (§3.2), so the other two share the group until it is
switched on.

| Indicator | Inputs | Score |
|---|---|---|
| `premium_momentum` | the CE and PE LTP of the strike at the money now, 5-min ROC | `clamp((roc_ce − roc_pe) / 20, −1, 1)`: a 20-point spread in % ROC is full strength |
| `iv_change` | ATM IV vs 15 min ago, with spot direction | rising IV with rising spot → bullish continuation (+); rising IV with falling spot → bearish (−); falling IV, or a flat spot, scores 0. Score = `sign(Δspot) · clamp(ΔIV / 2, 0, 1)`, ΔIV in points |
| `premium_confirmation` | Δspot over 5 min, ΔCE, ΔPE of the strike at the money now | on a rise of the spot, when the call rose and by at least as much as the put fell (both in %), `clamp(roc_ce / confirmation_full_rise)`: a 10 % rise is a full vote. When it did not (the call fell, stood still or rose by less), `divergence_score` (−0.5), a vote against the move. Mirrored with the put on a fall; a flat spot scores 0 |

**One strike across the window.** At the money moves with the spot, and the next strike's
call is cheaper by about half the step: comparing "the ATM call now" with "the ATM call
five minutes ago" across a re-centre reads that difference as a fall in premium while the
market rose. So each closed minute keeps the call's and the put's price of every strike in
the chain (`ChainSnapshotMinute.premiums`), and the two votes compare the strike at the
money now with **that same strike** at the start of the window. While it had no price then
(not yet traded, or outside the chain's window) the vote is `warming` and weighs nothing.
`iv_change` still compares the at-the-money IV of each minute: neighbouring strikes' IVs
are close, and their premiums are not.

### 19.4 GIFT Nifty gap

A member of NIFTY's macro group alone. During NSE hours
GIFT Nifty is a 2-minute-late copy of the NIFTY future the bias already reads, so it is
used only for what it knows while NSE is shut: the overnight move,
`move% = preopen / ref − 1` (both GIFT's own prices, §18.5, so its premium over spot
cancels). `nse:indicators/gift.py:gift_gap` scores it
`dir · clamp(move% / gift_full_pct) · (1 − m / gift_fade_minutes)`, where `m` is the
minutes since the open at the close of the minute evaluated and `dir` is +1 for
`gift_direction = "follow"`, −1 for `"fade"`. From `m ≥ gift_fade_minutes` (and before the
open) it is `info`; without a reading it is `warming`. Defaults: 0.50 %, 30 minutes,
follow. It is one more macro member, so it shares the group's weight equally with the live
ones; alone (a replay without `replay_bullion`) it carries the whole group.

### 19.5 FII and DII activity

Two more members of NIFTY's macro group alone (`nse:indicators/institutions.py`), on the
figures of the trading day before (§18.6). They hold all day.

| Indicator | Reading | Score |
|---|---|---|
| `fii_activity` | FIIs' index futures: `net% = (bought − sold) / (long + short held)` | `dir · clamp(net% / fii_full_pct)` |
| `dii_activity` | DIIs' shares: `net% = (bought − sold) / (bought + sold)`, less its average over the 20 trading days before | `dir · clamp(excess% / dii_full_pct)` |

`dir` is +1 for `fii_direction` / `dii_direction` = `"follow"` (net buying is bullish), −1 for
`"fade"`. A vote is `warming` while its figures for the day before are not held, and the DIIs'
until there are 20 days to average; an older day never stands in.

- **FIIs' position is not used:** it was net short on every one of the 181 days from
  01/04/2026 to 22/12/2026, so it would say the same each day, and it jumps at each monthly
  expiry.
- **DIIs are read against their usual** because they were net buyers on 79% of those days; less
  the average it is 50%.
- **FIIs' shares are in their row's note, never scored:** DIIs mostly buy what FIIs sell
  (correlation −0.72), so the two votes would cancel.
- **Both start switched off** (§7.2). They are shown with their figures, and their scores kept in
  each minute's breakdown, so their worth can be measured before they carry weight. A
  parameter version stored without their switches reads them as off.

Full strength, 7% and 18%, is the 90th percentile of each reading's size over those days. It
comes from the spread of the figures alone, not from how signals did.

**What they foretell: nothing that can be measured.** Over those days, against NIFTY's next
session from open to close, the FII vote's rank correlation is +0.03 (t 0.5, 179 days) and the DIIs' −0.06
(t −0.7, 160 days). FIIs' buying does go with the index on the day itself (+0.71), but that day
is over when the figures come out. `nse:tools/research.py factors` measures both again as days
are added; a vote that holds all day has no within-day figure there.

## 20. Signal engine

*Package:* `nse` (`nse:engine/signals.py`, `nse:engine/outcomes.py`, `nse:tools/score.py`,
`nse:tools/research.py`).

### 20.1 State machine per index

```
          |bias| ≥ entry_threshold ∧ no active ∧ within hours ∧ feed live
 IDLE ───────────────────────────────────────────────────────────────► ACTIVE
   ▲                                                                      │
   │  lapsed (TTL) │ reversed (bias sign flips or |bias| < neutral_band)  │ traded
   └──────────────────────────────────────────────────────────────────────┘
```

- Evaluated once per minute close. The only gates are: bias beyond threshold (and no
  higher than `bias.entry_ceiling`, §7.4), no signal currently active on that index, within
  signal hours, options that have not expired, feed live. **Open paper trades
  never gate a signal, in either direction.**
- `ACTIVE → traded` when a paper trade is opened from it. The signal is kept as the
  trade's origin and stops being active, so if bias is still beyond threshold at the next
  minute close a fresh signal fires at the then-current ATM and price. Likewise after a
  lapse. The trader is never without a current signal while bias supports one.
- The active signal is held in memory. An engine starts with none, so a signal active as the
  app stopped is not offered again: the next minute close may fire a fresh one. As the app
  starts, before the feed and whether or not it can start, every row still `active` is ended as
  `lapsed`, whichever market's or rule's it is (`core:main.py:lapse_left_waiting`,
  `SignalStore.lapse_left_waiting`): at its `expires_at`, or at the start if that is sooner.
- `rearm_hysteresis` (default 0 = off): if set > 0, a new signal in the *same* direction as
  the one that just ended requires `|bias|` to fall below
  `entry_threshold − rearm_hysteresis` (`setup_threshold` in the place of `entry_threshold`
  under the trigger rule, §20.4) and re-cross first. It is kept below `setup_threshold` (the
  metals': below their `entry_threshold`), or no bias would ever re-arm the side.
- Within hours: `market_open ≤ now < last_signal_time` (`last_signal_time_expiry` on
  expiry day; both 15:30 by default), and before the intraday day of the index's options ends
  (§28.1; the engine is given the paper trades' `TradeRules`), whichever is first: by
  default the 15:25 square-off.
- Not expired: from the day after the chain's expiry on, nothing fires, whether or not hours are
  enforced (gate `expired`). A session is replaced each day (§13.1, §13.4); one left running overnight
  still has the expired options on its chain at their last price, while the index goes on ticking.
- Feed live: feed health `connected` and the last index-side tick within
  `feed_live_max_tick_age_ms` (5,000 ms, §4); otherwise the engine still computes bias
  (greyed) but fires nothing.
- **A minute the feed was silent through** is not evaluated for a signal at all
  (`SignalEngine._missed`, gate `feed_down`): one evaluated more than that age
  after it closed by the market clock
  (`core:engine/signal_common.py:caught_up`), which is every minute the first tick after an outage
  closes at once (§5.3), or one whose index candle is carried forward. By then the feed is
  live again, so the gate above would let it through, on a bias worked out from the price
  before the outage and at an option price from after it. Such a minute fires nothing,
  reverses no active signal and sets no side up for the trigger rule (a side set up before
  it is dropped); an active signal still lapses on its TTL. The first minute that closes
  on time afterwards is evaluated as usual.
- Each evaluation records a `Gate` per index (fired or the reason it did not:
  `below_threshold`, `active_exists`, `rearm`, `outside_hours`, `expired`, `feed_down`, `no_price`; in
  trigger mode also `no_setup`, `flow_not_confirmed`, `spread_wide`; with a decay limit
  `decay_fast` (§20.5); with an entry ceiling `above_ceiling` (§7.4); for bullion also
  `disabled` and `event_pause`, §25) so the signal card can explain an empty state.

### 20.2 Target and stop

- **Normal day, ATR** (`levels = atr`, the default): the stop is `atr_stop_mult` (3) 1-minute
  ATRs of the index (Wilder, `atr_period`, 25, candles of today's spot,
  `core:indicators/levels.py`), turned into premium through |delta| (as on expiry day) and held
  between `atr_min_stop_pct` (8 %) and `atr_max_stop_pct` (25 %) of the entry; the target is
  `reward_risk` (1.5) times that distance:
  `stop = entry − d`, `target = entry + reward_risk × d`. The points (the clamped distance
  over |delta|) and the delta are stored, `target_basis = atr`. A stop outside the index's
  ordinary 1-minute noise is not taken out by a spike, and a quiet market's stop is
  closer.
- **Normal day, percentage** (`levels = pct`; and while today's spot has fewer than
  `atr_period` closed candles, or there is no delta): `target = entry × (1 +
  target_pct/100)`, `stop = entry × (1 + stop_pct/100)`, at +20 and −15 by default.
- **Expiry day**: points → premium via delta at fire time:
  `target = entry + |delta| × target_points`, `stop = entry − |delta| × stop_points`,
  floored at `0.05`. The points are the index's `expiry_points` (NIFTY: target 40, stop 20),
  the `delta` from the feed or computed (§18.2). Both the point and premium
  values are stored and shown. An option with no delta, or one of 0, gets the percentage
  levels instead, as it does on a normal day: the points through it would be no distance.
- **The exchange's tick.** Every target and stop is rounded to the contract's price step, half
  a step up (`core:engine/signal_common.py:round_levels`): ₹0.05 for an NSE index option
  (`nse:engine/signals.py:OPTION_TICK`), ₹1 for an MCX gold or silver future, minis included
  (`bullion:engine/signals.py:FUTURE_TICK`). Each market gives its step to its trades as
  `TradeRules.tick`, and the page gets it as `tick` on the ticket and the trade. It holds as
  fired, live, at a paper trade's fill, on the ticket, and when the trader types or changes
  them. A level the rounding puts
  on or past the entry moves out to the next tick beyond it, so no trade opens on its
  own target or stop; an option's stop never goes below `0.05`. A typed level is only
  rounded, never moved: one that lands on or past the price is refused (§28.1).
- **Live levels.** The fired levels are stored and never change. While a
  signal is active, `SignalEngine.live()` / `BullionSignalEngine.live()` apply the same rule
  to the price now (`core:engine/signal_common.py:rescale_levels`): a percentage signal keeps its target/entry
  and stop/entry ratios (so a config change after it fired does not move it; the ratios are
  of the rounded fired levels, so they can differ from the percentages by up to half a
  tick over the entry); an expiry-day signal re-applies its index points through the
  option's **current** delta (from the feed, else Black-Scholes); an ATR signal re-applies
  its own through the delta it **fired** with, so its target and stop keep their distances in
  rupees from the price (`SignalEngine.levels_at`, which a paper trade's fill reads too).
  `SignalOut.live` = {ltp, target, stop, delta, theta}
  (the last two the option's from the feed, for the card alone; None on a future), `None` once
  the signal has ended; a `signal_live` frame carries every active signal once a second. The
  signal card shows the Fired and Live rows side by side.

### 20.3 Outcomes and the scorecard

Every signal is scored by what its option did next, whether or not it was paper-traded and
whatever became of it (lapsed, reversed, traded). This is the yardstick for any change to
the signal rules.

- The `OutcomeTracker` follows the signal's option from `ts_fired` to the earlier of
  `ts_fired + outcome_horizon_minutes` (30) and the square-off time.
- **Result:** `target` or `stop`, whichever price was touched first; `neither` if the
  horizon ends untouched; `open` while neither has happened. Prices are last traded prices
  against the signal's own target and stop.
- The best and worst option prices keep being followed to the end of the horizon even
  after the result is known, so a stop hit just before a run to the target shows as that.
- Also kept: the option price 1, 5 and 15 minutes after firing; the spot at firing; the
  spot move over the 10 minutes before firing and the best spot move after it, both
  signed in the signal's direction.
- **Lateness** (`late_share`) = move before ÷ (move before + best move after), counting
  only favourable moves: 0 means the signal fired at the start of the move, 1 at its end.
- Each signal also stores the best ask and the bid-ask spread (% of mid) at firing, and
  its outcome the option's IV and greeks as the feed sent them then (§18.2).
- Time comes from tick timestamps, never the wall clock, so a replayed day scores the same
  at any speed. Unfinished outcomes are reloaded after a restart.
- A result or a closed horizon re-sends the signal on the websocket with its outcome.

The **scorecard** sums a date range: signals, how many are scored, the share that reached
target first, stop first or neither, the average best and worst move (% of entry), and the
average lateness; one row for everything and one per index.

`uv run python -m tradedisha.nse.tools.score [--days D ...] [--db FILE] [--params FILE]` replays
recorded days at full speed, each in a scratch database, with the given parameter file, and
prints the scorecard. The recorded database (`--db`, default `TRADEDISHA_DB_PATH`) is opened
read-only. Running it with the current file and with a trial file is how a parameter change
is judged. It copies the day's `ticks`, GIFT Nifty's row, the institutions' figures and the day's
instrument file, and no macro contracts: the bias it replays has no rupee, crude or gold vote, and GIFT Nifty's
carries the whole macro group in the first half-hour. So compare a trial with the current
file replayed the same way, not with the scorecard of the live day.

`uv run python -m tradedisha.nse.tools.research <command>` studies the bias over days the app
did not record:

- `pull` fetches NIFTY's 1-minute candles, with OI, from Upstox under the app's login: spot,
  India VIX, the day's future and its weekly options. Expired contracts come from the
  expired-instruments API. Research reads them through `core:feed/history.py:HistorySource`;
  Upstox's is `upstox:feed/history.py:UpstoxHistory`, which alone reads the login
  (`auth.valid_token`, the database opened read-only).
- `rebuild` turns each day's candles into ticks and replays them through the same pipeline,
  under the app's parameters in force or a trial change (`--set`). A rebuilt day has no macro
  contracts and no order flow.
- `factors` gives the rank IC of the bias, its groups and its factors with the price's move
  5, 15 and 30 minutes on, over the period (t by leave-one-day-out jackknife) and within
  each day. It reads the rebuilt days, or with `--live` the app's own record, for NIFTY or a
  metal (`--index`).
- `fit` weights the factors with evidence, and finds the threshold at which that bias fires as often
  as the app's did over the training days. It prints how often each fires: a bias of few factors is
  often at its very limit, where no threshold can match the app's.
- `rebuild --challenger` runs a `SignalEngine` on that re-weighted bias beside the app's, as
  a shadow.
- `score` gives net rupees per signal for both.
- `signals` (`nse:research/signal_report.py`) reports how the recorded signals turned out, cut
  by what was known as each fired: the strength of the bias, the time of day, the days to expiry,
  the votes on its side. An index's options signals take the outcomes above, with the index
  points their levels stood for and the premium's change the index did not explain. A metal's
  futures signals, which the tracker does not follow (§25), are walked over the future's 1-minute
  candles to the first of the stop, the target and the session's close; a minute that touches
  both is a stop. Either can be scored again on other levels or a longer hold (an option over
  its minute closes in the chain). Each signal is one lot after a flat cost, and an average's
  error is a leave-one-day-out jackknife. The two kinds are never in one table.
- Both tools look for a day's instrument file beside `--db`, in the data folder of the app that
  recorded it, and then in the data folder of their own settings (`nse:tools/instrument_files.py`).
  They read it there and write nothing: a replay runs on a copy in a folder of its own. `score`
  warns of a day whose file is in neither, which shows no signals (§6.3).
- A day whose ticks were pruned has lost its instrument file (§8.2): the rebuild then reads the
  copy an earlier pull kept in the research folder, and a metal's minutes are priced on the
  contract that day's signals named.

Its data is kept under `data/research/`. What the tool has found is in
[research.md](research.md): Part 1, NIFTY's factors, and Part 2, signal accuracy.

The scorecard keeps each entry rule apart (§20.4): rows carry the rule and whether it was
running in shadow, live rules first. Signals fired above the entry ceiling (§7.4) have a row of
their own, `above_ceiling`, whichever rule fired them; the research report takes them with
`signals --above-ceiling`, and leaves them out of the live and the shadow rule's.

### 20.4 Entry rules and the shadow engine

`signal.entry_mode` picks the live rule:

- **`minute_close`** (default): §20.1 as it stands.
- **`trigger`** (setup, then trigger):
  - *Setup.* At a minute close, `|bias| ≥ setup_threshold` (0.35) sets up that direction; below
    it the setup is dropped. `setup_threshold` must lie above `neutral_band` and no higher
    than `entry_threshold`.
  - *Trigger.* On each flow reading while a setup stands and no signal is active: the flow
    score must agree with the setup's direction at `trigger_score` (0.25) or beyond,
    continuously for `hold_seconds` (5); a reading that fails restarts the count. Then the
    shared gates apply (re-arm, signal hours, feed live), and the option must have a
    two-sided quote no wider than `max_spread_pct` (1 %) of its mid price.
  - *Signal.* Entry is the option's ask, not the last traded price; target and stop are
    worked from it as in §20.2. The signal carries the bias and breakdown of the minute
    that set it up, the flow score, and `entry_mode = trigger`.
  - One active signal per index, TTL, reversal and `traded` behave as in §20.1.
  - Gate reasons of its own: `no_setup`, `flow_not_confirmed`, `spread_wide`.

**Shadow engine.** A second `SignalEngine` always runs the rule that is not live, on the
same bias and flow. Its signals are stored with `shadow = 1` and scored (§20.3), sent to
the screen for the "Signals today" list only, never become the active signal, and cannot
be paper-traded (409). Saving another `entry_mode` swaps which rule is live from the next
evaluation; the other carries on in shadow, so the comparison never stops.

**Above the ceiling.** A third engine (`NseMarket.ceiling_signals`) runs the live rule on
the readings above `bias.entry_ceiling` alone (§7.4), so what the ceiling holds back is
still scored. Its signals are shadow signals marked `above_ceiling`. With the ceiling at 1
it fires nothing.

### 20.5 The greeks in the signals

Two switches bring gamma and theta (§18.2) into the rules above. Both are off by default, and
with them off nothing here is worked out. They hold for the live and the shadow engine.

- **Decay.** What a unit loses to time in `signal.decay_minutes` (30, about how long a trade is
  held): |theta| × minutes ÷ 1,440, theta being ₹ a calendar day, the minutes ending at the
  option's expiry (`core:indicators/greeks.py:time_decay`).
- **The decay limit**, `signal.max_decay_pct` (0 = off): no signal fires while the ATM option on
  the bias's side would lose more than this % of its last price in those minutes. The gate
  reason is `decay_fast`, checked after re-arm, hours and the feed, for both entry rules.
- **Target and stop**, `signal.level_greeks` (`delta` or `all`). The index points stay those of
  §20.2 (expiry day's, or the ATR's); `all` changes what they are worth in premium:

      rise(points) = |delta| × points + ½ × gamma × points²     (premium_move)
      target = entry + rise(target_points) − decay
      stop   = entry − (|delta| × stop_points − ½ × gamma × stop_points²) − decay

  Delta never leaves 0 to 1 along the way: past 1 a point is worth a rupee, past 0 nothing more
  is lost. An ATR stop is held between its floor and cap again afterwards. Percentage levels
  have no points and do not change. Where decay would bring the target nearer than the stop, as it
  does late on expiry day, the levels stay those of delta alone.
- **Where the feed sends no gamma or theta**, both are Black-76's at the option's IV (15 % if
  unknown), the spot and the time left. A day recorded without the greeks replays this way.
- **Stored.** `gamma_used` and `decay_used` (₹) on the signal, None when delta alone was used.
  The live levels and a paper trade's fill keep the rule and both figures it fired with
  (`rescale_levels`): an expiry-day signal re-applies its points through the current delta, an
  ATR one keeps its distances from the entry. A trade opened by hand takes the rule in force.

## 21. NSE API and page

*Package:* `nse` (`nse:api/`); on the page, `frontend/src/modules/nse/`.

### 21.1 Routes

| Method | Path | Returns |
|---|---|---|
| GET | `/instruments` | resolved spot/futures/expiry/window per index |
| GET | `/chain/{index}` | current `ChainState` snapshot + derived values |
| GET | `/stats/{index}` | `IndexStats` for the details view (§18.3) |
| GET | `/candles/{index}?minutes=375` | today's spot candles (the last `minutes`, 400 at most) with EMA/VWAP/supertrend series, `fut_candles` (the near-month future's, whose `bv`/`sv` give net volume), and `bias`: today's bias per minute (`t`, `bias`, `label`, `strength`) for the chart's hover |
| GET | `/option-chart/{index}?expiry=&side=CE\|PE` | an expiry week's middle strikes as stored (§17.4): per strike its candles as columns, `index_line` the same for the index, `data_to`, `expiries` to choose from, `refresh_block` |
| POST | `/option-chart/{index}/refresh?expiry=&side=` | fetch what that expiry lacks, both sides, then answer as the GET; 409 when it cannot, 502 when nothing came |
| GET | `/past-chains/{index}` | the past expiries, the newest first: `expiry`, and `chart`, whether its week's chart is stored (§17.5) |
| GET | `/past-chains/{index}/{expiry}` | that expiry's closing `chain` as stored, or null and `blocked`, why it cannot be fetched now |
| POST | `/past-chains/{index}/{expiry}/fetch` | fetch and store it, then answer as the GET; 409 when it cannot, 502 when the broker did not give it whole |
| GET | `/bias/{index}` | latest bias + breakdown; null before the first |
| GET | `/bias/{index}/history?day=` | per-minute bias for a day |
| GET | `/signals/scorecard?from=&to=&index=` | how the signals of a date range turned out, per entry rule (§20.3); today by default; 422 when `to` is before `from` |
| GET | `/flow` | latest order-flow reading per index (§18.4) and whether it is live or shadow |

A route that names an index answers 404 for one the app does not follow.

**Frames** (`nse:api/frames.py:NseFrames`). NSE sends `tick`, `chain`, `candle`, `flow` and
`stats` on `/ws` (their payloads: §9.2). A tick only marks an index's `tick` or `chain` frame
due, and a re-centred window its `chain`; each goes at the next pass its rate allows. A
`candle` goes at the next pass after its close, `flow` is the newest reading, and the
statistics are looked at once a second and sent when they changed. NSE's part of the `hello` is
`instruments`, `prices`, `chains`, `candles` (400 minutes, as `/candles`), `flow` and `stats`.
A SENSEX tick makes core's `quotes` frame due. The next expiry's chain has its own socket
(§17.3).

**What the module declares** (`nse:module.py`; it requires `macro`): the routes above, the next
chain's socket, NSE's clock, its signal part (`nse:api/signals.py`), its frames, SENSEX for the
`quotes` frame, the latency hops of the market `nse`, the feed events `feed_gap`,
`feed_gap_start`, `feed_gap_end`, `backfill` and `next_chain`, the tick store `nse` over
`ticks` (§8.2) and the `nse` parameter section (§3.2).

### 21.2 Components

- **IndexTiles**: the index with its options' expiry (marked on expiry day), strike step and lot;
  its spot and future, each with a `PreOpenNote` under its
  price from 09:00 to 09:45 (§18.7); under them the **Sectors**
  block, which opens and closes like Details (open by default, remembered as
  `tradedisha.sectorsOpen`; closed, it shows how many sectors are up and down, e.g.
  `6 up · 4 down`). Open, it is a small box per sector in config order with three lines:
  name (normal size, semi-bold, full text colour, to be easily read), value (flashing on
  each tick like spot), and
  change in points with change % in brackets, `+464.00 (+1.24%)` (green up, red down,
  muted at zero; "—" without a price). Two boxes across narrow, three on small and five
  on medium screens and up (NIFTY's ten in two rows); the full name and previous close on
  hover; no block for an index with no sectors. Then a collapsible
  **details view** showing `IndexStats` (§18.3) in six groups: options (ATM and the number
  of strikes in the chain window); day open / high
  / low with a small range bar marking the current price; 52-week high / low, a bar the same,
  with the distance of the current price from each; previous close with change and change %;
  futures premium over spot; India VIX with its change %. Closed by default, showing the day's
  change beside its name;
  a chevron button toggles it and the state is remembered (`tradedisha.detailsOpen`).
  Missing values render as "—".
  The view follows the index tabs; NIFTY shows ten sectors.
- **OptionChain**: a plain table of the window's rows (17 at the default
  `chain.strike_window`, so not virtualised;
  each row memoised by strike), ATM centred and highlighted, OI build-up heat
  shading (log scale of ΔOI), build-up class badge on hover, header with expiry, PCR,
  max pain, ATM and last update time, and each side's total OI over its columns. While the
  opening OI is `partial` (§18.1) a line says "OI change is measured from app start, not
  market open." Each call and put LTP is a button ("Paper trade 25000 CE")
  that opens the **TradeTicket** for that option.
  An "OI | Greeks" switch beside the update time (`ViewSwitch`, remembered in the browser as
  `tradedisha.chainView`) swaps the OI, ΔOI, IV and price change columns for the greeks,
  mirrored about the strike: Delta, Gamma, Theta, Vega, Rho, LTP, then the same in reverse. A
  greek the feed has not sent shows a dash.
  The expiry is a dropdown (`ExpirySelect`) of the current and the next expiry dates,
  DD/MM/YYYY. It opens on the current one every time (not remembered). The next one opens
  `/ws/next-chain/{index}` (§17.3, `modules/nse/useNextChain.ts`) for as long as it is shown and
  draws that chain with no trade buttons ("Loading the next expiry…" until its first
  frame, or the server's reason it cannot), and the panel's summary starts "next expiry".
  Switching back closes the socket; a ticket already open stays on the current chain. In
  a replay the next date is disabled ("Live feed only"); with no later expiry listed only
  the current date is offered.
  Below them, in a group "Past, at the close", are the past expiries (§17.5,
  `modules/nse/usePastChain.ts`), in a replay too. One shows its closing chain in the same table with
  no trade buttons; one the server lacks is fetched by itself, once ("Loading how this expiry
  closed…"), and a fetch that failed shows the reason and Try again. The panel's summary starts
  "past expiry". The chart button is disabled for one whose week has no stored chart.
- **OptionWeek** (the "Strikes" drawer, §17.4, the wide drawer): opened by the chart button
  beside the expiry, on the expiry the panel shows. Expiry, Calls or Puts, "Data to 22/12/2026
  10:42" and Refresh (disabled with the reason as its title). A box per strike has its newest
  price and its change since the chart's start, or those at the hovered minute. Below, a line
  per strike in a colour of its own, each named at its end; a click on a box shows that strike's
  candles over its volume, another click all of them. The view stays put through both. An expiry
  with nothing stored is fetched at once, with a line saying so.
  - Colours (`modules/nse/optionWeek.ts:strikeColours`): ten per theme, ordered so that
    neighbours are furthest apart, to colour-blind eyes too. A colour goes with the strike, so a
    refresh that moves the ten does not repaint those that stay.
  - Days (`dayBands.ts`): every other day is shaded, a line and an empty stretch part each from the
    next, and its date is on top. No line joins one day's close to the next open. Each line carries
    marks at the day's open (●), high (▼), low (▲) and close (■, once the day is over).
  - Pointing at a box thickens its line and writes its open, close, high and low under each date, as
    does a strike shown alone; a day too narrow for them has its date only.
  - A click on a day of the week's chart, or its button beside Week, fills the chart with that
    day alone. The boxes then have the day's open, high, low and close, and the change since its
    open. The day stays through a change of side or strike; another expiry goes back to the
    week.
  - The index: a switch ("NIFTY line", on at first, kept in the browser as
    `tradedisha.optionWeek.index`) shows it as a line over the strikes, on the left scale, over
    the week or the day shown, with one strike's candles too. It has a strip of its own at the
    top: over the strikes' lines, which move with it, it could not be told from them. Beside the
    switch are its price and change, now or at the hovered minute, and for one day its open,
    high, low and close. Off, the strikes take the whole height.
- **FlowLine**: one line under the bias's evidence table, the order-flow score and its three
  parts (§18.4), green for buying and red for selling; "Order flow: no data yet" without a
  score, and "recorded only, not used for signals yet" while the trigger rule runs in
  shadow.
- **Tickers and rates** (`modules/nse/tickers.ts`, `modules/nse/rates.ts`): an index tab's
  two tickers in the top bar, its spot and its near-month future, each with its change %,
  day high and low and price five minutes ago (§18.3); and NIFTY and SENSEX on the rates
  strip (§10.2), NIFTY opening its tab.
- The module (`modules/nse/module.ts`) takes the frames of §21.1 into its own store
  (`modules/nse/store.ts`); each piece above reads that store itself
  (`modules/nse/components/NseLive/NseLive.tsx`), so a frame re-renders only the piece that
  shows it.

---

# Part VI. Bullion

## 22. Contracts and the tracker

*Package:* `bullion` (`bullion:market/part.py`, `bullion:market/tracker.py`).

Gold and silver on their own MCX tabs, GOLD, GOLDM, SILVER and SILVERM, beside the NSE
tabs (§10.2). Each contract has its own bias, long/short signals on the near-month future
and paper trades (§25). Bullion never feeds the index bias or signals, it never reaches
the shared `CandleBuilder` or the `ticks` table, and there is no real-order path for it.
The bullion market (`bullion:market/part.py:BullionMarket`, §2.2) owns all of it: the
tracker, the desk, the options chains, the world prices and MCX liveness; the bullion app
runs it without NSE.

### 22.1 Contracts and prices

- **Contracts.** Upstox has no spot price for gold or silver, so the prices are MCX
  futures of `GOLD` (₹ per 10 g) and `SILVER` (₹ per kg). Upstox's MCX instrument file
  (`.../exchange/MCX.json.gz`, public) is downloaded once a day to
  `data/mcx-instruments-YYYY-MM-DD.json.gz`. Records are matched on `segment = MCX_FO`,
  `instrument_type = FUT` and `underlying_symbol`, because `name` is `GOLD` for every gold
  contract, minis and petals included. The **near** contract is the nearest expiry strictly
  after today, so it rolls on expiry day, when the expiring one is in its delivery period.
  The **next** contract is the one after it. Every contract's near and next months are
  subscribed, the minis' included (below). A contract with no future after today is logged and
  left out.
- **Minis.** GOLDM (100 g, ₹10 a point) and SILVERM (5 kg, ₹5 a point) are matched the same way
  (`bullion:market/tracker.py:MINIS`) and are **markets of their own**, like the full futures:
  the tracker holds four contracts in tab order, GOLD, GOLDM, SILVER, SILVERM
  (`bullion:market/tracker.py:MARKETS`). Each has its near and next month, start quote, one-year
  and day ranges, its own 1-minute candles and order-book readings, its own bias and signals
  (§24), and is recorded in `bullion_ticks`. `family(name)` gives the metal a contract is of
  (GOLDM is GOLD's), for its margin rate, its quote unit, its options and world price, and the
  peer it reads. A mini that is not in the file, or whose metal is not, is left out.
- **Live, from the feed** (`full` mode), for each near contract:
  - last price and previous close (`cp`)
  - the day's open, high and low, from the `1d` row of `marketOHLC`; if that row is absent,
    the start quote widened by each price
  - average traded price, volume and open interest
  - best bid and ask with their quantities
  - total buy and sell quantity
  - for the next contract, its price only
- **Once at a live start** (`enrich`, `backfill`; every contract's asked for together):
  - the full quote (`GET /v2/market-quote/quotes`): circuit limits, and the open, high, low
    and previous close shown before the first tick. Its `ohlc.close` is the live price, so
    the previous close is `last_price − net_change`; its `oi_day_high` and `oi_day_low` are
    0 for MCX and not used.
  - each near contract's high and low over a year of daily
    candles to yesterday, the same request
    as the 52-week range in §5.3, widened by today; days with no volume are skipped, since
    an untraded future's early days carry placeholder prices (a gold contract showed
    ₹2,47,917 on one)
  - today's 1-minute candles of each contract's near month from the intraday candle API
  - each of these fails soft: logged, the field left empty
- **Derived** (`bullion:market/tracker.py`, pure):
  - change and change % on the day
  - position in the day's range
  - bid-ask spread
  - buy/sell quantity ratio
  - calendar spread (next minus near, and as % of near)
  - rupees per point per lot (`point_value`, the file's `qty_multiplier`)
  - **gold/silver ratio** = gold × 100 / silver, i.e. kilograms of silver one kilogram of
    gold buys, from the two full futures
  - the price five minutes ago (`ago_5m`), added by the snapshot (`bullion:api/snapshot.py`,
    `core:market/quotes.py:price_ago` over the contract's own candles), for the top bar's fast
    move (§10.2)
- **Chart.** Bullion has its own `CandleBuilder` (900 minutes; MCX runs 09:00–23:30),
  because the shared one drives the bias engine. The VWAP line is the running close ×
  volume from the first candle of the day.

### 22.2 Loading, hours and recording

- **Where it loads** (`BullionMarket.load`). At a session's start, in the app's order of
  markets and before the feed connects: with the `upstox` provider, live; in a replay only
  when it plays the side markets (`replay_bullion`, or the bullion app; §6.3), from that day's
  cached MCX file; on the synthetic feed with `synthetic_mcx`, from generated futures and
  options (`bullion:instruments/synthetic_master.py`, §6.2). A replay and the synthetic feed
  have no start quote, year range or backfill. Every step fails soft: a failure leaves the MCX
  tabs out and never stops another market's feed.
- **Recorded apart.** Bullion ticks are never written to `ticks`: MCX trades until 23:30,
  and evening ticks there would stretch every NSE replay and drive its clock past the NSE
  close. They go to their own table, `bullion_ticks` (the `ticks` columns plus the feed's day
  candle), and closed bullion candles to `candles_1m` under the MCX key.
- **Hours and liveness.** MCX keeps its own hours: `mcx_open`/`mcx_close` in settings (09:00 to
  23:30; 23:55 while the US is on standard time, set by hand with the season; `macro:config.py`)
  and its own
  calendar (§4.1), in which most NSE holidays are days with the morning shut and an evening
  session from 17:00. The macro and bullion markets' `mcx_clock`
  (`macro:market/part.py:mcx_clock`) is a second `MarketClock` on the app clock's time source,
  so replay drives both; in the bullion app MCX's hours are the app clock's own. One socket
  carries both exchanges, but liveness is judged per exchange: index liveness (§4) counts NSE
  ticks only, so gold ticking never hides an index outage. Bullion is `live` when MCX is open
  and a tick of one of the four contracts, either month, arrived within
  `bullion_live_max_tick_age_ms` (15 s); otherwise `stale`, `closed` or `holiday`
  (`BullionMarket.status`). Where hours are not enforced (the synthetic feed by default, §4) MCX
  counts as open at any hour. An MCX outage is logged to `feed_events`
  (`bullion_gap_start`/`bullion_gap_end`, or `bullion_gap` when only the next tick showed it;
  §4.2) and acts on bullion alone: while bullion is not live
  no bullion signal fires (§25) and no bullion paper trade opens or closes by hand, and a bullion
  trade's first exit after the gap is marked `after_gap` (§28.1). The index side is
  untouched: no index degraded mode. In the bullion app this state is the app's banner: MCX's
  session first, then a start that has not happened, then stale prices.
- **Replay.** `TRADEDISHA_REPLAY_BULLION=true` (always, in the bullion app) merges that day's
  bullion ticks into the replay, the recorded spot and world futures prices included, and
  loads the day's contracts from the cached MCX file (no network). Without that file bullion
  is not replayed.

## 23. MCX options and spot prices

*Package:* `bullion` (`bullion:market/chain.py`, `bullion:market/world.py`).

### 23.1 MCX options

`bullion:market/chain.py`. GOLD and SILVER each have an option
chain, read as evidence for the bullion bias (§24) and shown in the MCX options panel
(§26.2); nothing is traded on it. GOLDM and SILVERM read their metal's chain. MCX
options are written on a future, and each series expires days to weeks before it,
sometimes on a later future than the near month (GOLD's February options on the April
future), so the chain is its own, not the index chain of §17.1:
- The options come from the same cached MCX file as the futures
  (`core:connections/sources.py:options`: CE and PE rows of the metal, not weekly, each with the
  `underlying_key` it is written on).
- The **series** read is the nearest expiring more than `bullion.option_roll_days` (2)
  days ahead; on a new day inside that it rolls to the next, and its minutes are
  cleared, since another expiry's OI is not comparable. Only strikes with both a call and
  a put count; the strike step is the series' smallest gap, and its future the one most of
  its options name.
- The **window** is ATM ± `option_strike_window` (10) strikes on the series' *own*
  future: subscribed for its price if no tab trades it. It is placed at the start where that
  future is the tab's near month and its price is known, else on the future's first tick, and
  re-centred when the price moves `option_recenter_strikes` (3) strikes
  from the centre, at a minute's turn, so it follows ticks alone in a flat-out replay.
  New and dropped keys are subscribed and unsubscribed from housekeeping (the hub's owner
  `bullion_options`, logged as `recentre`); a futures key a tab trades is never dropped. A
  replay subscribes every strike of the series. `option_recenter_strikes` plus
  `option_pcr_strikes` may not exceed `option_strike_window`, so the strikes the PCR reads
  stay inside the window.
- At each minute's end the chain keeps the window's OI, IV, premiums and the future's
  price (`ChainMinute`, 121 minutes). IV, in percent, is the feed's when it sends one
  (Upstox sends a fraction: 0.22 is 22%), else Black-76 from the last premium
  (`core:indicators/greeks.py:black76_iv`, undiscounted, to 23:30 IST on the expiry day); a
  premium at or below intrinsic has none.
- Option ticks are `MCX_FO|` keys, so they are side-market ticks recorded in
  `bullion_ticks`, never the index pipeline; `BullionTracker` ignores them. After a live
  restart the day's recorded option ticks rebuild the chain's minutes, under the rule
  the futures use (`restore_max_gap_minutes`), judged on the chain's recording as a whole
  (`TickStore.unbroken_since`). Only each key's last tick of each minute is read
  (`TickStore.minute_ends`, with the minute's last IV when that tick has none), as that is
  all a `ChainMinute` holds: about a thirtieth of the ticks, so a late restart stays small.
- The synthetic feed generates the options with its futures.
- Everything fails soft: without the file, the rows or a tick the options group is idle
  and bullion runs as without it.

### 23.2 World spot prices

Spot gold and silver, XAUUSD and XAGUSD (the `ctrader_symbols` setting: the symbol each metal
reads), come from the connection bound to the `spot_metals` role (cTrader, §14.2) as `CT|<symbol>`
ticks on the tick bus. The tracker is loaded live when that connection is set up, and in a replay
that plays the side markets. A session started before the credentials were entered gains it when
the role is restarted (`BullionMarket.before_restart`).

`"CT|"` is a side-market segment: never the index candles or liveness, recorded in
`bullion_ticks`, and read by `bullion:market/world.py:WorldTracker` (its own candles, the latest
quote, the previous close). The connection's first connect hands over the closed minutes it
backfilled, taken only into an empty series, and the previous close; a reconnect hands over the
minutes missed, which are put in, logged as `gap_backfill` and told to the pages
(`BullionMarket.on_bind`). Its day's range is over the spot day (`world.spot_day`): 18:00 to
17:00 the next day, New York time (04:30 to 03:30 IST on US standard time, 03:30 to 02:30 IST on
daylight time; the `America/New_York` zone follows the change of clocks). Days open Sunday to
Thursday; in the hour's break and over the weekend it is the day just ended. The range is over
the tracker's 1-minute candles in the day and the minute in progress (`WorldTracker.day_range`);
the tracker keeps 1,440 minutes, so a whole 23-hour day. A replay reads it the same way. With
the price five minutes ago (`core:market/quotes.py:price_ago` over the tracker's candles) it goes in each spot
symbol's quote (`day_high`, `day_low`, `ago_5m`), for the top bar's tickers (§10.2). Each symbol
is also a chart of its own, named by the symbol (`XAUUSD`), at every interval (§5.2,
"PriceChart" in §10.2): its minutes are the tracker's, and the housekeeping closes a quiet
minute on time. A replay that plays the side markets (§6.3) plays the recorded `CT|` ticks too,
so the world vote reads as it did live. `"US|"` keys are side-market too: some recorded days
hold `US|` ticks in `bullion_ticks`, which a bullion replay plays and nothing reads. Every step
fails soft. Bid and ask are a broker's CFD quotes, so only the price is used. The spot ticks are
timed as the latency market `spot` (§12.5). The page judges each price on its own last tick
(`modules/bullion/liveness.ts`): quiet after 3 s and stale after 9 s, spot silver after 30 s and
90 s, and "closed" when an old price falls in the spot market's daily break or its weekend.

### 23.3 MCX against the world price

Each contract's snapshot carries `world` (`bullion:api/snapshot.py:WorldOut`): its metal's world
price in MCX's own unit, with the import duty, and how far the contract is above (+) or below (−)
it. The maths is `bullion:indicators/parity.py`:

- world in rupees = $ per troy ounce × USD/INR ÷ 31.1034768 × 10 (gold, per 10 g) or × 1,000
  (silver, per kg) × (1 + `bullion.import_duty_pct` / 100);
- premium % = (the contract's price ÷ that − 1) × 100.

What is left between them is the cost of carrying the future to its expiry, the local demand, and
the small differences the sum leaves out (purity, and the rupee future against the spot rupee). It
is display only: no vote or signal reads it.

The rupee is the near USD/INR future's latest price (`macro:market/part.py:MacroMarket.usdinr`),
which trades 09:00 to 17:00. Upstox sends the day's last rate again in the evening, stamped with the
time it sent it, so a rate that comes outside the currency market's hours is dated its last close.
`world` is null without a world price or a rupee rate. The page judges the ages
(`modules/bullion/worldPrice.ts`): with the world or the MCX price over three minutes old it shows
"—", and a rupee rate over five minutes old is shown with its time.

`world_future` is the same against the metal's world future (§23.4), on a line of its own.

### 23.4 World futures

*Packages:* `coinbase` (`coinbase:connection.py`, `coinbase:rest.py`, `coinbase:feed/stream.py`),
bound to the `metal_futures` role (§6.1); `bullion:market/part.py` reads them.

Beside the spot prices, the live feed has the world's gold and silver **futures**, from Coinbase
Derivatives' public market data. They need no login and no key, so there is nothing in Admin. They
are Coinbase's own dated contracts, in dollars per troy ounce, not COMEX's.

**Which contract.** `front_contracts` reads the public list of futures and takes, for each metal's
code (`coinbase_codes`: GOL, SLR), the dated contract most traded over the last 24 hours, the
nearer expiry when equal; perpetuals and contracts within a day of expiry are passed over.
`BullionMarket.find_futures` asks in the background once the session runs, and again every minute
until it has an answer, so Coinbase never delays the start. A new day's session (§13.4) asks anew,
which is how the contract rolls. `GOL-27JAN27-CDE` is the symbol `GOL-27JAN27` and the key
`CB|GOL-27JAN27`, so a recorded day says which contract it was. Once found, the contracts'
charts take the day's recorded ticks and the role is restarted, which opens the stream on them.

**The stream.** One WebSocket to `advanced-trade-ws.coinbase.com`, subscribed to `ticker` and
`heartbeats`. A tick's price is the middle of the best bid and ask, as the last trade can be a
minute old while the quotes move; with a one-sided, crossed or very wide quote (over 0.5%) it is
the last trade. Heartbeats come every second, so 15 s of silence is a dead socket. A drop
reconnects with backoff (1 s doubling to 60 s). The first connect fetches a day of 1-minute
candles over REST, a reconnect the minutes missed; Coinbase leaves out a minute with no trade, and
the last price is carried through it. The candles carry no volume: the live minutes are made
from quotes. The previous close is the contract's settlement price.

**Prices only.** The client can subscribe to the two channels in `CHANNELS` and nothing else, sends
no credentials, and names only the public REST products path and the public socket; tests check each.

**In the app.** `"CB|"` is a side-market segment like `"CT|"`: never the index candles or
liveness, recorded in `bullion_ticks` (a tick store of its own, `futures`, §8.2), and read by a
second `WorldTracker` (`BullionMarket.futures`). Each contract has a quote, with the spot day's
range (§23.2), and a chart named by its symbol; `BullionOut.futures` tells the page which contract
is which metal's. A replay plays the day's recorded `CB|` ticks, for each metal the contract with
the most. Their delay is not among the latency figures. The page counts a price quiet after 10 s
and stale after 30 s, at any hour (`futureLive`).

The bias reads them only with `bullion.world_price = "future"` (§24); by default it reads spot.

## 24. Bias

*Package:* `bullion` (`bullion:engine/bias.py`, `bullion:indicators/`).

- **One bias and signal per contract.** Each contract's bias reads its own candles, OI and
  order book, so a metal and its mini can differ and even hold opposite signals. The
  macro group's peer is the *other metal's full future* for both (GOLD and GOLDM read
  SILVER's trend; SILVER and SILVERM read GOLD's), because the full contract trades the
  most; a market never reads its own metal. USD/INR is the same for all four.
  Parameters (thresholds, weights, hours, levels, the US-release pause) are shared, and
  factor switches are per contract (§7.2).
- **Evidence.** The bias has five groups, read from the near future up to the minute
  being worked out (`bullion:indicators/futures.py`, except trend), and from the metal's MCX
  options (§23.1):
  - *trend*: EMA cross, VWAP position and supertrend over the closed 1-minute candles;
  - *oi*: `futures_oi`, the price change against the OI change over
    `oi_window_minutes` (15). Build-up (OI up) counts fully in the price's direction, short
    covering and long unwinding (OI down) by `oi_unwind_factor` (0.5); the strength is the
    OI change over `oi_full_pct` (0.50 %), and a price move under `oi_price_flat_pct`
    (0.02 %) reads 0. It warms across a feed gap: the reading compared against must be
    within 5 minutes of the window's start;
  - *flow*: `net_volume`, the buyer- less seller-initiated share of the signed volume over
    `flow_window_minutes` (15) candles, full at `flow_trades_full` (0.50), and
    `book_imbalance`, the book's lean (the mean of the total and the five-level quantities'
    imbalances) against its own average over `flow_book_minutes` (30) readings, full at
    `flow_book_full` (0.20), because MCX books lean one way for hours;
  - *macro*: `usd_inr` with the bullion sign of §15.2, and
    `peer_metal`, the other metal's trend (the mean of its `ok` trend votes); and, with
    cTrader's spot prices (§23.2), `world_metal`: spot XAUUSD for GOLD and GOLDM, XAGUSD for
    SILVER and SILVERM, rising is bullish, `clamp(move% / bullion.world_metal_full_pct)`
    (0.25 %) over `bullion.world_window_minutes` (15), live about 23 hours a day; a price
    older than `macro.max_age_seconds` is not live and the vote is not `ok`. With
    `bullion.world_price = "future"` it reads the metal's world future instead (§23.4), and
    warms up while that has no live price, never reading spot in its place;
  - *options* (`bullion:indicators/options.py`), each comparing the chain's latest closed
    minute with the last one `option_window_minutes` (30) before it, and warming until both
    exist: `option_pcr`, the change in put OI over call OI on the strikes within
    `option_pcr_strikes` (5) of ATM (a strike with no OI left out), full at
    `option_pcr_full_change` (0.15): rising reads bullish, read on its change because MCX's resting
    ratio is not NSE's; `option_walls`, the put wall (the strike below the price with the
    most put OI) and the call wall (above, most call OI): their move in strikes, full when
    they move `option_wall_full_strikes` (2) on average, and a close beyond the earlier call or
    put wall a full vote that way; and `option_skew`, the change in ATM call IV minus put
    IV (ATM and one strike either side, where both are known), full at
    `option_skew_full_pts` (1.5): calls bid up against puts reads bullish. A vote with no
    readings (no call OI, no wall, no IVs) is `warming`, so the group hands its share on. The
    options panel reads the same helpers (`pcr_at`, `walls_at`, `skew_at`), so it and the
    votes agree.

  OI and book readings come from `BullionTracker.minute_book()`: the near contract as it
  stood at the end of each minute (its last tick), kept 900 minutes. On a live start,
  after the candle backfill, `BullionMarket.restore` reads the day's recorded
  near-contract ticks from `bullion_ticks` (before the minute in progress) and
  `BullionTracker.restore` rebuilds that book and the buy/sell split of the backfilled
  minutes they traded in (`CandleBuilder.set_sides`); the candles stay Upstox's. Only
  recording that runs up to the restart is used, contract by contract: its last tick no
  more than `bullion.restore_max_gap_minutes` (5) before the restart, and only since its
  last silence longer than that, so no vote reads readings from before a gap as recent. A
  minute nothing was recorded in keeps no split, so net volume still needs a whole window
  of recorded minutes. It fails soft; a replay feeds the same ticks itself. Weights from
  `bullion_weights()`: OI `oi_weight` (0.15), flow `flow_weight` (0.15), macro
  `macro_weight` (0.10), options `options_weight` (0.15), trend the rest (0.45); the four
  must leave trend a share. A group
  with no `ok` reading gives its share to the live ones (`BULLION_IDLE`), so at the
  day's first start, before the OI, flow and options votes warm up, the bias is the trend and
  the macro group: `peer_metal` reads as soon as the other metal's trend does. Indicator
  periods come from `trend`; thresholds from the `bullion` section. Stored in
  `bias_minutes` under the contract (GOLD, GOLDM, SILVER, SILVERM) and sent in the `bias`
  frame.

## 25. Signals, the desk and US releases

*Package:* `bullion` (`bullion:engine/desk.py`, `bullion:engine/signals.py`,
`bullion:market/us_events.py`).

The MCX near-month futures GOLD, GOLDM, SILVER and SILVERM, each a market of its own, run
by `bullion:engine/desk.py:BullionDesk` (bias -> signals -> paper trades) on the MCX clock
and bullion liveness (§22.2).

- **The contract traded.** A signal trades its own contract
  (`BullionSignalEngine.trade_contract`), with that contract's default lots
  (`bullion.<contract>_lots`), at its price, as `index` GOLDM (say) with GOLD's margin
  rate (`margin_pct` by family). An active bullion signal carries `trade` (contract,
  symbol, lots, quantity; `bullion:api/signals.py`), so the card can say what it opens.
- **Evaluation offset.** A bullion minute is worked out `bullion.eval_offset_seconds`
  (default 10) after it closes, not at the close, so it never competes with the index
  engines; the index "minute close -> signal" budget (§12.2) is untouched. A close queues the
  minute with its due time; due minutes run on each tick and in housekeeping, on
  the market clock, so replay times them as live did. Each tick first closes the minutes
  the clock says have ended, as the housekeeping does: a replay flat out has only its ticks
  to tell the time by, and a contract that does not trade into the next minute is still
  worked out at its offset, not at its own next tick. The lag is the latency hop
  `bullion_eval_lag`. A changed offset applies from the next minute. An evaluation that
  fails is logged and the other contracts' go on.
- **A contract's new bias**, in order: the signals fire or end, the trades opposed to it are
  flagged (§28.4) and its open trades' hints worked out (§28.5), then it is sent on to the
  listeners (the `bias` frame).
- **Rule: minute close only** (no trigger or flow rule, and no second entry rule). |bias| from
  `entry_threshold` (0.60) up to `entry_ceiling` (1, no upper limit; §7.4) fires `BUY_FUT`
  (bias > 0) or `SELL_FUT` at the future's latest price. The stop is `atr_stop_mult` (10) ATRs
  (`atr_period` 25) of the contract's own 1-minute candles against the signal, held
  between `atr_min_stop_pct` (0.4) and `atr_max_stop_pct` (1.2) of the price, and the target
  `reward_risk` (2) times that in its favour (`target_basis = atr`, the rupee distances
  stored as `target_points` / `stop_points`; a live level and a fill keep those distances
  on the signal's side); with `levels = pct` or until the ATR is known, `target_pct` /
  `stop_pct` (1 % each) of the price. On MCX's tick, whole rupees (§20.2). One active
  signal per contract; TTL lapse (`signal_ttl_seconds`, 120), reversal (sign flip or inside
  the `neutral_band`, 0.20) and re-arm (`rearm_hysteresis`, 0: off) as §20.1.
- **Above the ceiling.** A second engine of the same class (`BullionDesk.ceiling_signals`)
  fires on the readings above `entry_ceiling` alone. Its signals are stored as shadow
  signals marked `above_ceiling` and are never offered (§7.4).
- **Gates**, in order: `disabled` (`bullion.signals = off`), `below_threshold`,
  `above_ceiling` (§7.4), `active_exists`, `rearm`, `outside_hours` (MCX open, `first_signal_time` <= t <
  `last_signal_time`, 09:00–23:55 by default, and before the intraday day ends, §28.1: half an
  hour before MCX closes), `event_pause` (a US data release is near,
  below), `feed_down` (bullion status not `live`), `no_price`. Where hours are not enforced
  the hours gate is dropped.
- **A minute evaluated long after it was due** fires nothing and reverses nothing (gate
  `feed_down`), as NIFTY's (§20.1): due is the close plus the evaluation offset, and long
  after is more than bullion's liveness age (`bullion_live_max_tick_age_ms`). These are the
  minutes MCX was silent through, which the first tick after closes together (§5.3). A
  carried-forward candle alone does not count here: a mini's quiet minute at night is an
  ordinary one when the contract's next tick, which closes it, comes within that age of when it
  was due, and a missed one when it comes later. Lapses and the release pause still run.
- **US data-release pause.** CPI, payrolls and similar releases move gold
  and silver sharply, so a 1-minute trend signal around one is mostly noise. The releases
  are hand-kept in `config/bullion/us-events.txt` (`YYYY-MM-DD HH:MM label`, IST, `#` starts a
  comment, a line without a label is "US data"; read once, at start;
  `us_events_file`). A line that cannot be read is left out, logged and listed in bullion's
  status (`release_errors`, §26.1); the other lines' pauses hold. From `bullion.event_pause_before_minutes` (15) before a release to
  `bullion.event_pause_after_minutes` (15) after it, `[release − before, release + after)`
  on the MCX clock, no bullion signal fires (gate `event_pause`); both 0 turn it off. Two
  switches set what else stops: `bullion.event_end_waiting = on` ends a signal still
  waiting when the window opens (`lapsed`, at the next evaluation or housekeeping pass),
  and `bullion.event_block_trades = on` refuses opening a bullion paper trade in the window
  (409, "paused around US data: CPI 19:00"). Both are off by default. Open trades are never
  touched. A missing file means no pause; one that cannot be opened is logged, listed in
  `release_errors`, and bullion runs without a pause (the load fails soft). The index
  engines never read it.
- **Stored** in `signals`: `index` is the contract, `strike` 0, `expiry` the future's, and
  `lot_size` the rupees per point per lot (the MCX file's `qty_multiplier`: GOLD 100,
  GOLDM 10, SILVER 30, SILVERM 5); `entry_ask` is the touch the trade would cross (the ask
  to buy, the bid to sell) and `spread_pct` the spread at the fire. Bullion signals skip the
  outcome yardstick and the scorecard (they score NSE spot moves).
- **The paper trades' rules** (`bullion:engine/trade_rules.py`, §28): the `bullion` section's
  `square_off_time` (23:58) and `square_off_before_close` (30 minutes before MCX closes), the
  contract's default lots, a future's charges, MCX's tick, the margin a trade blocks
  (`gold_margin_pct` 10 %, `silver_margin_pct` 12 %, a mini at its metal's rate), no trade by
  hand from `last_signal_time` (§28.1), and a carried future's last day: the trading day before the
  contract's last `delivery_days` (3) trading days (§28.7). With `event_block_trades` the
  rules refuse an entry in a release's pause.

## 26. Bullion API and page

*Package:* `bullion` (`bullion:api/`); on the page, `frontend/src/modules/bullion/`.

### 26.1 Routes and frames

- **What the module declares** (`bullion:module.py`; it requires `macro`): its router, its
  frames (`bullion:api/frames.py`), its signal part (`bullion:api/signals.py`: the active
  signals, the gates, the live levels and each active signal's `trade`), the spot and world
  futures quotes for the `quotes` frame, MCX's clock where bullion is the app's first market,
  the feed events `bullion_gap_start`, `bullion_gap_end` and `bullion_gap`, the latency hops
  of the market `mcx` with `bullion_eval_lag`, and three tick stores over `bullion_ticks`,
  pruned apart (§8.2): `bullion` (`MCX_FO|`), `spot` (`CT|`, `US|`) and `futures` (`CB|`).
- `bullion` (status, `since_ms` and `release_errors`, the lines of the releases file that could
  not be read, §25) in the health response and `health` frame. On an
  MCX tab the banner follows it instead of the NSE session: no "Market closed" while
  MCX trades, "Bullion prices are not updating" when stale. Login and connection banners
  still come first, and an index outage is still shown there, without dimming bullion. Lines
  of the releases file that could not be read are a banner of their own there ("US releases
  file": how many, the first one, "Correct the file and restart"), after any outage and
  before "MCX closed", since each is a release that will not pause the signals.
- `bullion` and `bullion_candles` (each contract's last 900 minutes, with its bias per
  minute) in `hello`
- a `bullion` frame, the whole snapshot, throttled like `tick` and timed as `mcx`, and a
  `bullion_candle` frame on each close (the contract, the candle and the day's VWAP at it)
- `bullion_chains` in `hello` and the `bullion_chain` frame, every metal's chain at most once
  a `ws_chain_hz` interval: the MCX options (§9.2). Each chain has its series, the future it
  is on and its price, ATM, the strike step, the summary read from the last closed minute
  (PCR and its change, skew, the two walls, over `window_minutes`) and the window's rows:
  each side's premium, OI, OI change over the window and IV (`bullion:api/chain.py`)
- a tick of a spot symbol or a world future makes the `quotes` frame due

| Method | Path | Returns |
|---|---|---|
| GET | `/bullion` | the snapshot: each of the four contracts, the gold/silver ratio and `futures`, the world future read for each metal; no metals where bullion is not loaded |
| GET | `/bullion/{metal}/candles?minutes=` | today's bullion candles (the last `minutes`, 900 by default) with VWAP, and `bias`: the contract's bias per minute today; 404 for no such contract |

### 26.2 Components

- **MCX tabs** (GOLD, GOLDM, SILVER, SILVERM). The main column's panels, the same units in
  the same trader-set order with the same ↑ ↓ and minimise controls as the index tabs, for
  that contract. The tiles unit is `BullionCards` (below) instead of the index tiles;
  Signal, Market view (its evidence has the trend, OI, flow, macro and options groups, and
  no order-flow line), Price chart, Open paper trades and Signals today show that contract
  (§25). In the right-hand column the metal's MCX options (BullionOptions) take the option
  chain's place. The top bar (§10.2) and the banner (§26.1) follow MCX.
- **BullionCards** (an MCX tab's tiles, `BullionView.tsx`): the tab's contract's card, across the panel's
  full width, with the gold/silver ratio (of the two full futures) in its price row beside
  Buy and Sell. Given no contract (or one it has no data for) it shows every contract two
  to a row, with the ratio below them.
  - A card per contract, headed by the contract, expiry, lot and rupees per point a lot:
    - LTP with its metal's unit (a mini is quoted like its metal: ₹ / 10 g, ₹ / kg),
      change and change % (always shown)
    - on the tab's own card, under the MCX price, the metal's world future once it has a price
      (§23.4), `Future: GOL-27JAN27 $…`, then its spot price once cTrader has one (§23.2),
      `Spot: XAUUSD $…`; each with its day change % and "live", "slow", "not updating" or
      "closed", muted when not updating or closed
    - under them, once there is a rupee rate too, each world price in rupees and the contract
      against it (§23.3), the future's first: `World future in ₹ / 10 g: … · GOLD vs future …`,
      then `World in ₹ / 10 g: ₹1,23,299 (XAUUSD × ₹93.05 + 15% duty) · GOLD vs world +0.45%`
    - a **Details** toggle, like the index tile's, closed by default. Each card opens and
      closes on its own and is remembered on its own in `localStorage`
      (`tradedisha.bullionDetailsOpen.<card>`: `.GOLD`, `.GOLDM`, `.SILVER`, `.SILVERM`),
      apart from the index's `tradedisha.detailsOpen`. Opened, it shows four groups, in one
      row on a tab's one card on a wide screen, two by two when the cards are side by side:
      - Today: open, high, low with range bar, previous close, ATP
      - Liquidity: volume, OI, bid and ask with quantities, spread, buy/sell quantity and
        ratio
      - Contract, 1 year: high and low with distance and range bar, circuit limits
      - Next month: price, spread over near
    - in the price row, in an app with the trades, Buy and Sell, opening the TradeTicket for
      that contract
  - `Price`, `Group`, `Fact` and `RangeBar` are shared with IndexTiles
    (`core/components/Facts/Facts.tsx`).
  - Minimised, the panel reads the contract's price and the ratio (`modules/bullion/summary.ts`).
- **BullionOptions**: the MCX options panel, in the right column on an MCX tab where the
  index tab has its option chain; a mini's tab shows its metal's. A title line (the
  series, its expiry and the future it is on, at its price), a summary ("PCR 0.84 (+0.06)
  · skew +0.8 pts · ΔOI over 30 min") and the window's strikes: call OI, ΔOI, LTP and IV,
  the strike, then the put side mirrored. ATM is highlighted, and the walls the votes read
  are tagged "resistance" (the call wall) and "support" (the put wall). Display only: no
  ticket, since bullion signals trade the future. With no chain: "No option data for GOLD".
- **Tickers, rates and the chart** (`BullionLive.tsx`; §10.2): the tab's tickers are the
  contract, then its metal's world future and spot price, each once it has one
  (`modules/bullion/tickers.ts`); the rates strip has GOLD and SILVER, each with its world
  future and spot price (`modules/bullion/rates.ts`); the chart's side column has the source
  dropdown (`ChartSource`: the MCX future, the world future or the spot price) and the
  Sessions switch (`ChartSessions`: the hours London and the US market are open, shaded).
- **Liveness on the page** (`modules/bullion/liveness.ts`): each price is judged on its own
  last tick. An MCX contract is quiet after 3 s and stale after 9 s, before the server's own
  15 s, which is what stops signals and trades.
- **Store and frames** (`modules/bullion/store.ts`, `modules/bullion/module.ts`): the
  snapshot, the candles and the chains; an MCX tab is offered for each contract the snapshot
  has, and goes when its data does.

---

# Part VII. Shares

## 27. Shares

*Package:* `shares` (`backend/packages/shares/`, `frontend/src/modules/shares/`); the instrument
rows, candles and quotes come from the exchange connection (§13).

NSE's shares, on a tab of their own: a list with live prices, and one share open with its day,
its circuit limits, its five best buyers and sellers and its chart. In an app with the trades it
can be bought and sold there on paper (§30.1). Shares have no bias and no signals. They are a
side market (§5.1): no share's tick reaches NIFTY's candles, bias, liveness or `ticks`.

### 27.1 The list

- **Which rows are shares** (`upstox:instruments/master.py`): the NSE file's `NSE_EQ` rows in the
  series EQ, BE, BZ, SZ, SM and ST with a company's ISIN (`INE`, `IN9`). Bonds and government paper
  have other series; funds and ETFs trade in the same series under an `INF` ISIN and are left out.
  A share keeps its series, its price step and its lot, more than one share for a small company's.
- **The F&O stocks** are the shares that have a stock future that day, found by the futures'
  underlying symbols (`shares:instruments/universe.py:Universe`), so the list follows NSE's own
  changes with no file to keep.
- **The list** is the shares on the trader's watchlists (§27.8), in their order, any other share
  held or on order on paper (§30.1), then every F&O stock by symbol. Any share on NSE can be
  watched. An F&O stock is always on the list, as is a share that is held or has an order waiting,
  whose price must keep coming; any other share leaves it with its last watchlist, and its
  recorded days stay. A split gives a share a new ISIN, and so a new key: one whose key is gone is
  found by its symbol. One that is not listed any more is left out with a warning in the log.
- **Its size** is at most 1,200 (`MOST_LISTED`): one Upstox login takes 1,500 instruments, which
  NIFTY and the metals share. A share that would take it past that is refused (409).
- **The search** looks in every share's symbol and company, at most 20 found: the symbol itself,
  then symbols that begin with the text, then those that hold it, then companies.
- **The synthetic feed** has made-up shares, `synthetic_shares` (20) of them F&O stocks and a few
  more to add, with days, circuit limits 10 % either side of the previous close, and a walk each;
  0 leaves the shares out.
- **A replay** plays the shares with `replay_shares`, and always where they are the app's first
  market (the shares app). Its list is read from that day's recorded instrument file; without
  one there are no shares, unless the synthetic feed's were recorded (§6.3).

### 27.2 Prices

- **Everything on the list is streamed and recorded** for as long as the app runs
  (owner `shares` on `exchange_feed`, §6.1), in `share_ticks`. A share added is subscribed at
  once, and the change is a `share_list` row in `feed_events`.
- **One share's state** (`shares:market/tracker.py:ShareState`) is its last price, previous close,
  day's open, high, low, volume and average price, the pending buy and sell quantities, the five
  levels of the book, and the circuit limits. A field the feed leaves out keeps its last value, but
  for an auction's figures (`iep`, `ieq`, `ref_price`, §30.5), which the feed sends only while one
  is on. While an auction gathers orders the last price is no trade of now, so it does not widen
  the day's open, high and low.
- **Circuit limits** are not on the socket. One quote request for the whole list (500 keys a
  request) brings them at the start, when a share is added, and every minute while the market is
  open or in its pre-open, since an F&O stock's limits can move during the day. The quote also
  gives a price and a day to a share that has not ticked yet. The synthetic feed's limits are
  made up.
- **Minutes** are built from the ticks by a candle builder of the shares' own (§5.2), inside the
  market's hours, and written to `candles_1m` together at the next housekeeping pass, as the whole
  list closes at once. After a restart the day's are read back; a replay reads and writes none.
  The broker's own minutes of today are asked for only when a share is open on a page, at
  most once a minute for each, and replace those built from ticks, which keep their buy and sell
  volume (`merge_minutes`): they fill a late start, and an outage once it has ended.
- **Days**: a year of daily candles to yesterday, kept in `share_days` and read for the whole list
  (§27.6). A replay has none.
- **Hours** are the cash market's (`shares_pre_open` 09:00, `shares_open` 09:15, `shares_close`
  15:30) on NSE's holidays (§4.1). Outside continuous trading the state is `closed`; the health's `session` says which
  of the sessions of §30.5 it is, for a share with a closing auction, and the banner names it.
- **Liveness** is the shares' own: a tick of any share on the list within
  `shares_live_max_tick_age_ms` (5 s), while connected. The state is `live`, `stale`, `closed` or
  `holiday`, in the health's `shares` with the time the prices went stale, or the reason shares are
  not loaded. An outage's start and end are in `feed_events` (`share_gap_start`, `share_gap_end`;
  `share_gap` when only the next tick showed it, §4.2). Where hours are not enforced the shares
  are open whenever they tick. On the page one share's price is quiet after 30 s and stale after
  5 minutes (`modules/shares/status.ts`).
- **Alone or beside others.** In the shares app this market gives the clock, the banner and `feed
  live` (§2.2), and a list that cannot be read stops the start. Beside other markets every step
  fails soft: the reason is shown and the other markets start.

### 27.3 Routes, frames and page

| Method | Path | Returns |
|---|---|---|
| GET | `/shares` | the list (`SharesOut`): each share with its key, name, series, price step, lot, whether it is an F&O stock (`fno`) or on a watchlist (`added`; neither for one only held), its price as it stands and its `year` (§27.6); the watchlists (`lists`, §27.8); today's continuous trading (`session_start`, `session_end`); `reason` when there is no list |
| GET | `/shares/search?q=` | shares on NSE by symbol or company (at most 60 characters asked, 20 found), each with `listed` |
| POST | `/shares/{symbol}` | puts a share on the list (on the first watchlist, §27.8) and returns the list; 409 says why not |
| DELETE | `/shares/{symbol}` | takes it off; 409 for an F&O stock, a share held or on order, or one not on the list |
| GET | `/shares/{symbol}/days` | its daily candles and the daily chart's two averages (§27.7); 404 for no such share, 409 without a login, 502 when the broker did not answer; empty in a replay |

The watchlists' routes are in §27.8 and the open share's headlines and events in §27.9. Every
route answers 404 in an app without shares.

- **On `/ws`** (§9.2): the list in `hello`, `share_list` when it changes, and once a second
  `shares`, the prices that moved. Hundreds of shares ticking never crowd the index's frames.
- **`/ws/share/{symbol}`**, a socket of its own (§9.4) while a page shows that share:
  `share_day`, its minutes so far, on connect and again when the broker's own arrive; and
  `share`, the share as it stands with its book and its newest minutes, on connect, then as it
  moves, at most `ws_tick_hz` a second, and once a second while it does not. It is timed as the
  shares' latency (§12.5), once a tick.
  A share taken off the list ends it with a final `unavailable`, as does a symbol that is not
  on the list; while the session is still starting the `unavailable` says to try again
  (`retry`). A new day's session closes the socket (1012) and the page connects to the new one
  (`modules/shares/shareFeed.ts`).
- **The tab.** The exchange group NSE has one tab, "Equity", for them all, after the indices; hiding
  the group hides both. Elsewhere on the page they are called shares. The tab's left column
  has the Share and Price chart panels only: Signal, Market view, Open paper trades and Signals
  today are absent there and keep their places for the other tabs.
  - **ShareView**: the open share's name and series, its price and move, its day, volume, average
    price and circuit limits, whether it is at one, and while an auction is on what it would trade.
    Under it, in an app with the trades, Buy and
    Sell, what is held of it and its waiting orders (`ShareActions`, §30.1), then its headlines
    and company events (§27.9).
  - **Price chart**: today a minute a bar with net volume, or a year of days with today as the last
    (`shareBars`, remembered), with its lines (§27.7).
  - **Right column**: the five best buyers and sellers (a side with nobody says what an order
    would do: wait), the search, and the list: every share, the F&O stocks or one watchlist
    (§27.8), ranked as chosen (§27.6), and what the search found that is not shown, with Add. A
    share at a circuit limit is marked UC or LC. The open share is remembered (`openShare`).
  - **Tickers**: the open share's price in the top bar.
  - **Pill and banner** (`modules/shares/status.ts`): the shares' own state; outside continuous
    trading the banner names the session: the opening auction, the closing auction, after the
    close, else "NSE closed" or "NSE holiday".

### 27.4 Tables

`shares:store/migrations/001_baseline.sql`; the auctions' columns are in `002_auction_ticks.sql`.

- **`share_ticks`**, one row a tick, apart from `ticks` because it grows many times as fast. An
  option's columns are left out. `depth` is the five levels packed into 80 bytes (prices in paise
  and quantities, `core:store/ticks.py:pack_book`); the best bid and ask and the five-level sums
  are read back from it, not stored twice. The feed repeats the previous close and the day's
  open, high and low on every tick, so each is written only when it changes for a share.
- **Its size** is about 200 bytes a tick with its indexes. A whole trading day measured live
  (28/12/2026) was 3.5 million ticks for 218 shares: about 0.7 GB until the day is moved, and 82 MB
  as a day file (§8.4). Old days are pruned as the store "Share ticks" (§8.2).
- **`share_watchlists`** and **`share_watchlist_shares`** (`004_watchlists.sql`), in the books
  (§27.8). **`share_picks`** (the baseline's) is read by that migration alone (§27.8).
- **`share_days`** (`003_share_days.sql`), one row a share and day, in the recorded file (§27.6).

### 27.5 For the orders

What the market gives the share book (§30.1), through `ShareBookSpec`
(`core:engine/share_book.py`), which `SharesMarket` fills in and opens with
`session.trading.open_share_book`:

- **A share's terms** (`terms`): its price step and lot, whether it is trade-to-trade (series BE,
  BZ, SZ and ST: every purchase is delivered, and nothing is sold before it has settled), and the
  margin of an intraday order in it and of a purchase with borrowed money, or why it has none; and
  whether it has a closing auction (§30.5), which the broker's file says for each share.
- **The margins** are the broker's two lists of the day (`ShareMargins`, §16.1), a percentage of the
  order's value: a share not on the first has no intraday, and one not on the second no margin
  funding (§30.4). A trade-to-trade share has neither. While a list cannot be read its orders are
  refused, and it is asked for again with the circuit limits (§27.2). The synthetic feed and a
  replay have made-up ones.
- **Its price as it stands** (`quote`): the last price, the five levels, the day's volume and the
  circuit limits, and what an auction would trade. Before its first tick `known` gives the price of
  the broker's quote, for an order at night.
- **Its sessions** (`day`, §30.5): the market's clock with the times of `shares.sessions`.
- **The calls**: every tick of a share once its state has it, the half-second timer, the start of an
  outage, the broker's company events and the auctions' prices.
- **Company events** (`ask_events`, §30.2) are asked for, a share at a time, for those kept
  from day to day and those sold in the last week, whose event may be listed late: at the start, then
  every hour while the market is open or in its pre-open. A share in doubt is asked about every
  minute in those hours, and one the broker did not answer for every minute at any hour. The
  synthetic feed has two shares that pay a dividend every month (HDFCBANK and TCS); a replay asks
  for none.
- **An auction's prices** (`ask_auctions`, §30.3): the share's highest price from the sale to the
  auction's day and that day's close, from the broker's daily candles. They are asked for from half
  an hour after that day's close, and every 15 minutes until the broker has them. The synthetic feed
  makes them up; a replay has no auctions.
- **Closing prices of days gone by** (`close_on`), for the portfolio's evenings (§30.7): a share's
  from its daily candles (§27.6), those read this session, else those kept. And **the index the
  shares kept are measured against** (`benchmark_on`): the `shares_benchmark` setting names it by
  its instrument key (`NSE_INDEX|Nifty 50`), its name on the page the part after the bar; its year of days is
  read first among the list's and kept in `share_days` with them. The synthetic feed makes an
  index up; empty, there is none.
- **Parameters** (`shares:parameters.py`, §3.2), in three groups: `orders` (`default_quantity`
  1, `last_intraday_entry` 15:15, `square_off_time` 15:20, in that order), `sessions` (the
  auctions' minutes and `closing_band_pct`, §30.5) and `chart` (the lines' periods, §27.7).
  A change applies at once.

### 27.6 A share's year, and the list ranked

- **The year** (`shares:market/year.py:ShareYear`) is what a share's daily candles to yesterday
  say of it: the 52-week high and low, a usual day's volume (the mean of the last 20 days it
  traded on), and the day before's high, low and close. Pure, over the candles.
- **The days are kept** in `share_days` (`shares:store/days.py`), so a start asks the broker only
  for the days since the last one kept, and for nothing when that is the last trading day. The
  request begins at the last day kept: a close more than 0.1 % from the one kept means the broker
  restated the share's history (a bonus changes every earlier price), and its year is read afresh.
  Days older than the year go as new ones are written.
- **The whole list is read in the background** (`SharesMarket.load_years`), never in the start:
  three shares at once and then a second's pause, which keeps a list of 1,200 inside the broker's
  limit of requests a minute. A share added is read at once; one the broker did not answer for is
  asked about again a minute later, in five passes at the most. A page that opens a share's daily
  chart meanwhile shares the one request. The synthetic feed makes its days up, without the
  pause; a replay has no year.
- **To the page**: each share's `year` in the list (`hello`, `GET /shares` and `share_list`, which
  is sent again as the years come, every 60 shares), never in the once-a-second `shares` frame.
  That frame's rows carry the day's open, high and low, and the list today's continuous trading
  (`session_start`, `session_end`).
- **The list ranked** (`modules/shares/views.ts:rankOf`, `sortShares`), by a choice kept in the
  browser (`shareSort`, `shareSortFlipped`):

  | Sort | Figure | First |
  |---|---|---|
  | Symbol | none: the list's own order | |
  | % change | the last price against the previous close | the biggest rise |
  | Gap | the day's open against the previous close | the biggest gap up |
  | Volume | today's volume over a usual day's times the part of the session gone | the heaviest |
  | 52w high | per cent below the 52-week high, today's high included | the nearest |
  | 52w low | per cent above the 52-week low, today's low included | the nearest |

  A button turns the order round. A share with no figure is last either way. The gap and the
  volume have none before continuous trading begins: an auction's volume is what would trade, and
  its open is no trade yet (§30.5). The volume's scaling overstates in the first half hour, when
  every share trades heavily, which changes the figure shown and not the order.
- **The order is taken every five seconds** from the prices as they stand, not at every tick: a
  row that jumped could not be read or clicked. Each row still reads its own price, and shows the
  figure the list is ranked by where it does not show it already.

### 27.7 The lines on a share's chart

- **On the minutes** (`shares:indicators/lines.py:minute_lines`): the day's volume-weighted
  average price and two exponential moving averages of the closes, as the index's chart has them
  (`core:indicators/series.py`), and no supertrend. A point a closed minute; the minute in
  progress has none until it closes.
- **On the days** (`day_lines`): the plain averages of the last `day_fast` and `day_slow` closes,
  in the fields the minute chart's two averages have. No average price.
- **The periods** are the `chart` group of the shares' parameters (§3.2): `ema_fast` 9 and
  `ema_slow` 21 minutes, `day_fast` 20 and `day_slow` 50 days. A year of days is kept (§27.6), so
  a longer average starts later on the chart.
- **To the page**: `share_day` carries the lines of every minute it has, and each `share` frame
  those of the closed minutes among its bars (§27.3). The socket's sender works them out again
  only when a minute closes or a period changes, never at a tick; the page keeps its lines as
  they are when a frame brings the last closed minute's again. `GET /shares/{symbol}/days`
  returns the days with their lines.
- **The day before's high, low and close** (the share's year, §27.6) are marked across the
  minute chart by dashed lines named on the price scale (`PriceChart`'s `levels`).
- **A switch** beside the chart, Lines, kept in the browser (`shareLines`), hides the lines, the
  levels and their names. The chart names only the lines it has (`lineNames`).

### 27.8 Watchlists

- **A watchlist** is a named list of shares in the trader's order; there can be any number, and
  a share can be on several. Any share on NSE can be put on one, an F&O stock too.
- **What is streamed.** A share on any watchlist is on the list (§27.1): streamed and recorded
  from the moment it is put on its first. Off its last it leaves the list and its socket (§27.3)
  ends, unless it is an F&O stock, held or on order; its recorded days stay. Deleting a watchlist
  does the same for each of its shares.
- **Kept** in the books (`shares:store/watchlists.py`): `share_watchlists` (id, name, position)
  and `share_watchlist_shares` (list_id, symbol, key, position). A share is kept by its symbol
  with the key it had, and found by the symbol when a split has changed the key. A name is
  trimmed, its spaces single, at most 40 characters, and no two lists have the same one,
  whatever its capitals. A share put on a watchlist goes at its end; one on it already keeps
  its place.
- **Rows of `share_picks`** become the first watchlist, "My list", in the order they were
  added (the migration); no code reads that table.
- **Routes**, under a path of their own (`/shares/{symbol}` would take them). Each answers with
  the list as it then is (`SharesOut`, with `lists`: each watchlist's id, name and symbols,
  without a share NSE lists no more), and every page is sent `share_list`. 404 for a watchlist
  there is not, 409 with the reason for a change refused.

  | Method | Path | Does |
  |---|---|---|
  | POST | `/share-lists` | a new, empty watchlist named `name`, after the others |
  | PUT | `/share-lists/{id}` | renames it to `name` |
  | POST | `/share-lists/{id}/move` | puts it at place `to` among the lists, from 0 |
  | DELETE | `/share-lists/{id}` | deletes it |
  | POST | `/share-lists/{id}/shares/{symbol}` | puts a share on it |
  | DELETE | `/share-lists/{id}/shares/{symbol}` | takes a share off it |

  `POST /shares/{symbol}` puts a share on the first watchlist, made as "My list" where there is
  none, and `DELETE /shares/{symbol}` takes it off every one.
- **On the page** (`ShareList.tsx`): a choice of what the list shows, every share, the F&O
  stocks or one watchlist in its own order, kept in the browser (`shareShown`); a watchlist that
  is gone shows every share. With a watchlist shown, the search's Add puts a share on it, one
  already on the list too, and a row's cross takes it off that watchlist alone. The open share's
  row can put it on any watchlist it is not on. **Lists** opens the watchlists themselves
  (`Watchlists.tsx`): a new one, a new name, up and down, and Delete, which asks once more.
- **The Watchlists pane** of the Equity menu (§10.5; `WatchlistTabs.tsx`, a wide drawer): a tab
  for each watchlist, in their order, and a last one, Manage lists, with the watchlists
  themselves. The tab chosen is kept in the browser (`watchlistTab`); one whose watchlist is
  gone gives way to the first, and with no watchlist the pane is on Manage lists. A watchlist
  made there is gone to at once.
- **A watchlist's tab** is its shares in its order, one row each: the price and the day's move,
  open, high, low, the previous close, the volume and the 52-week low and high (§27.6), drawn
  again as the list's prices come (§27.3), a row by itself. The share's name opens it on the
  Equity tab and closes the pane; a cross takes it off this watchlist; the field over the rows
  adds one. Where the app trades shares each row has Buy and Sell, the trades' own buttons in
  their small form (`ShareActionsProps.compact`, §10.4): one click opens the order's ticket for
  that share and side, over the pane, and nothing is ordered before the ticket is confirmed.
- **A watchlist's shares where the lists are managed**: its count opens it, and a new watchlist
  opens at once.
  Open, it shows its shares, each with a cross, and a field that finds a share as it is typed
  (`SharePicker.tsx`): the symbols and companies on NSE that match (the search of §27.3, the
  closest eight), picked with the pointer or with the arrows and Enter, the first when no arrow
  was pressed. Only a share the search found can be picked, and one on the watchlist already is
  marked and cannot be.

### 27.9 The open share's headlines and company events

- **What is shown** under the open share's figures (`ShareNews.tsx`): its headlines of the last
  days, newest first, and its company events: the dividends, bonuses, splits and the like to
  come, the nearest first, then the past year's, the latest first. Six of each at the most.
  Display only: nothing is stored, and the orders' own company events (§30.2) are read apart,
  for the shares held.
- **Asked for when the share changes**, never on a timer, and for any share listed on NSE.

  | Method | Path | Answers |
  |---|---|---|
  | GET | `/shares/{symbol}/news` | the headlines (§11's `HeadlineOut`) |
  | GET | `/shares/{symbol}/events` | the events: kind, ex-date, label, the broker's words, a dividend's rupees a share, `gives` shares for every `per` |

  404 for a symbol that is no share, 409 without a login, 502 when the broker does not answer.
- **Kept in memory** by the market (`SharesMarket.headlines`, `.events`): a share's headlines a
  quarter of an hour, its events for the day, so a share opened again asks the broker nothing.
  The route gives every event, the latest first; the page picks and orders what it shows
  (`modules/shares/views.ts:eventsShown`).
- **Sources**: the exchange connection's `NewsSource` and `CompanyEventSource`. The synthetic
  feed makes both up; a replay has none. The broker has no dates of results or board meetings,
  and lists some events only once they have happened.

---

# Part VIII. Paper trading

## 28. Paper trades

*Package:* `trade`, a feature an app lists (§2.2): `trade:desk.py` (the session's desk),
`trade:trades.py` (a market's book), `trade:paper_trade.py` (one trade), `trade:trade_store.py`,
`trade:hints.py`, `trade:trade_stats.py`, and the routes and frames in `trade:api/trades.py`,
`trade:api/trade_path.py` and `trade:api/frames.py`. The evening settlements and the shares' tables
(§30) are its own (`trade:store/migrations/`), and `paper_trades`, the levels, the hints and the
bank's ledger are in core's schema (§8.1). On the page it is `frontend/src/modules/trade/` (§10.4).
Each market gives its rules (`TradeRules`: `nse:engine/trade_rules.py`,
`bullion:engine/trade_rules.py`). The bank that pays for the trades is §29, and the shares'
orders §30.

A market does not know who trades its signals. It hands the session's `Trading`
(`core:engine/trading.py`) a `BookSpec` (its rules, clock, parameters, signal engine and prices)
and gets a `TradeBook`, which it calls at fixed points: every tick, every bias after the signal
engines have had it, the half-second timer, and an outage. The contract of an open trade stays
on the feed whatever else drops it: the book asks for it through `BookSpec.hold`, and the hub
keeps it under an owner of its own (`nse_held`, `bullion_held`), so a chain that re-centres away
from the strike does not end its prices. `TradeDesk` (`trade:desk.py`, one per session) opens
the books as `PaperTradeManager`s and holds the one bank; in an app without the feature,
`NoTrades` gives books that do nothing. A market tells the trade pages which names it trades,
where their prices are, its clock and its book with one `MarketTrading` (`MarketPart.trading`).
Neither core nor a market imports `trade` (`core:tests/test_boundaries.py`), and `trade` imports
no connector and nothing that can reach a network (`core:tests/test_no_orders.py`).

Each market has its own `PaperTradeManager`, on its own rules (clock, square-off, lots, charge
schedule, price step, margin). All of them share the `paper_trades` table: a manager restores
and runs only the trades its market owns (`TradeRules.owns`), and the API sends an open, a
change or a close to the manager that owns the signal or the trade. With no market loaded a
request is refused (409), as it is before a market has loaded its book
(`MarketTrading.not_loaded`).

**Parameters** (`trade:parameters.py`, starting values in `config/trade/params.toml`; §3.2). One
section, `trade`, for every market: `hints` (§28.5), `settlement` (the margin call, §28.7),
`charges` (§29.2), `bank` (§29.1), and for shares `share_charges` (§30.1, §30.3, §30.4),
`share_auction` (§30.3), `share_funding` (§30.4) and `share_events` (§30.2). What differs by market
is in its own section: the default lots, the square-off, the signal cut-off and the margins.

**Frames** (`trade:api/frames.py:TradeFrames`, on `/ws`, §9.2). `paper_trade` carries the trade
that changed, at once, and every open trade once a second with its live P&L. `bank` (§29.1) and
`share_book` (§30.1) follow their own changes. `hello` has `paper_trades` (every open trade and
every trade entered today, newest first), `bank` and `share_book`.

### 28.1 Lifecycle

```
POST /paper-trades {signal_id, lots?, product?}
  → lots, if sent, must be from 1 to 100 (else 409, the signal untouched)
  → validate signal is ACTIVE (not a shadow signal, §20.4, nor one that fired above the
    entry ceiling, §7.4), the contract it trades loaded, not past its expiry and trading (NSE, or
    MCX for bullion), an intraday trade before the end of the intraday day (below), not in a US-release pause
    when `bullion.event_block_trades` is on (§25), its feed live (else 409 with the reason;
    404 for an unknown signal)
  → open at the ask of signal.instrument_key now (a short future: at the bid), not at
    signal.entry_price; with no usable quote, at the LTP; with no price yet, 409
  → slippage = fill − signal.entry_price
  → quantity = lot_size × lots: the lots sent, else the default (`nse.paper.lots`; bullion:
    the contract's point value × its lots, by default `bullion.gold_lots`, `goldm_lots`,
    `silver_lots` or `silverm_lots`, §25)
  → the paper bank pays for it, or refuses (409) if it cannot (§29.1, §29.3)
  → product: INTRADAY (the default), or CARRY, refused (409) if the contract cannot be
    carried (§28.7)
  → status `open`; target/stop = the signal's live levels at the fill price (§20.2), so the
    trade gets what the card's Live row showed; signal_entry keeps the fired entry
  → the signal is marked traded
```

There is no cap on concurrent open paper trades per index or direction. The paper bank (§29.1)
is the only limit: a trade it cannot fund is refused with a 409, and the signal stays active.
A trade's id is twelve hex digits.

**Opened by hand.** The trader can also open a paper trade with no signal behind it: any
option in the chain window (the chain's expiry), or a bullion contract's near-month future
(GOLD, GOLDM, SILVER or SILVERM), bought or sold. It is stored like any other trade, with
`signal_id = 'manual'` (`trade:paper_trade.py:MANUAL_SIGNAL_ID`; a signal id is twelve hex
digits, so none can clash).

```
GET /paper-trades/ticket?index=&direction=&strike=&contract=&lots=
  (strike for an option only; `index` names the bullion contract, and `contract`, if
  sent, must be the same; lots 1 to 100, the contract's default by default)
  → the contract, its price now, lots and quantity, charges, the money it needs
    (`needed`) and the money free for it, the signal rule's target and stop at that price, and
    `refusal`: why an open would be refused now, if it would be. `carry_until` is the last
    day it could be carried to, `carry_refusal` why it cannot be, and `intraday_refusal`
    why it cannot be an intraday trade (the intraday day is over) while one to carry still
    can. `refusal` is what refuses either. Nothing is opened.
POST /paper-trades/manual {index, direction, strike?, quoted?, target?, stop?, contract?, lots?,
                           product?}
  → lots outside 1 to 100 are refused (409); on the ticket they are its refusal
  → the same gates as a signal trade, plus the signal cut-off: no index trade at or
    after `nse.signal.last_signal_time` (`last_signal_time_expiry` on expiry day), no
    bullion trade at or after `bullion.last_signal_time` (else 409 with the reason)
  → open at the contract's ask now (a sale: its bid), or its LTP with no usable quote; the
    ticket's `fill` is that price
  → a level left out is the one the signal rule gives at the fill then: an option's from the
    index's ATR, or its points on expiry day, through the option's delta, else a percentage
    (§20.2); a future's from its own ATR, else a percentage (§25). A typed level is kept,
    rounded to the exchange's tick (§20.2)
  → both must stand at the fill and at the LTP: stop < price < target, mirrored for a
    short (else 409, nothing opened)
  → signal_entry = `quoted`, the price the ticket showed (the fill if none), so
    slippage = fill − quoted
  → the paper bank pays as for a signal trade; no signal is marked traded
```

The level rule lives in one place for signals and these trades
(`nse:engine/signals.py:SignalEngine.levels_for`, `bullion:engine/signals.py:future_level_set`), so
the two cannot drift.

**Changing the levels.** `PATCH /paper-trades/{id}/levels {target, stop}` changes the target and
stop of any open trade, from a signal or by hand. They are checked against the current price the
same way (so a live feed is needed), the trade is marked `levels_edited`, and the next tick is
checked against them. They are rounded to the exchange's tick first (§20.2). Every set of levels a
trade has had is a row in `paper_trade_levels`: the ones it opened with (`entry`), then each change
(`edit`), with the time and the price then. `GET /paper-trades/{id}` returns them as `levels`, with
the trade, the signal it was taken from (none for one opened by hand), its hints (§28.5) and its
evening settlements (`marks`, §28.7); 404 for an unknown trade.

**Prices.** A trade buys at the ask and sells at the bid (`core:engine/trading.py:Price`), so
the spread is paid as it would be. A quote that is missing, one-sided or crossed is not used;
the LTP is. The **close price** is what closing now gives: the bid, or the ask for a
short. It is also the price behind an open trade's live P&L, its best price and its hints.

On every tick for an open trade's instrument (for a short future, `SELL_FUT`, the
comparisons are mirrored: the target is below the entry):
- `close price ≥ target` → close `TARGET` (a target is a resting limit order: it needs a
  buyer there, not just a trade)
- `ltp ≤ stop` → close `STOP` (the LTP sets a stop off; it then sells at the bid, which can be
  lower)
- Timer: at the square-off → close `SQUARE_OFF` (an intraday trade)
- `POST /paper-trades/{id}/close` → close `MANUAL` (409 if the trade is closed already, the
  contract's market is shut, the feed is not live, or the contract has no price yet that day;
  404 for an unknown trade)
- A carried trade has no daily square-off; it can also close `EXPIRY`, `DELIVERY` or
  `MARGIN_CALL` (§28.7)

Every exit fills at the close price of that moment, but for an option held to its expiry, which
is paid what it is worth then. An exit is never stamped before the entry. With hours enforced, a
tick stamped outside the contract's own hours sets nothing off. Hours are not enforced on the
synthetic feed, by default (`BookSpec.enforce_hours`): a trade then opens at any hour and no
square-off is done on time; an intraday trade left open from an earlier day is closed at the next
start.

**Hours.** A contract trades from its market's open until `TradeRules.closes(expiry, day)`: an
index option until `derivatives_close` (15:45), or `market_close` (15:30) on the day it expires;
an MCX future until `mcx_close`. On a day the market closes at another time than usual (§4.1),
the contract stops with it (`TradeRules.stops_at`).

**The intraday day** ends as it does at a broker (`TradeRules.intraday_ends`,
`core:engine/trading.py`): at the market's square-off time (`nse.paper.square_off_time`, 15:25;
`bullion.square_off_time` on the MCX clock, 23:58), but at the latest the market's
`square_off_before_close` minutes before the contract stops trading (NIFTY 5, bullion 30). So
NIFTY's ends at 15:25, on an expiry day too, and bullion's half an hour before MCX closes: 23:00
for a close at 23:30, and 23:25 while it is at 23:55. At that moment:

- intraday trades are squared off;
- no intraday trade opens ("past the square-off time for intraday trades"), from a signal or by
  hand;
- the market's signals stop (gate `outside_hours`, §20.1, §25), so none fires that cannot be
  taken intraday.

A trade to carry (§28.7) opens for as long as its contract trades: a signal still on offer, or a
trade by hand up to the signal cut-off. An option bought to carry on its expiry day is held to
the expiry and settled there. The ticket disables Intraday with the reason and leaves Carry; it
never changes the product by itself. The times are Upstox's for intraday trades (F&O 15:25, MCX
30 minutes before its close).

**Fill quality.** Every exit records `exit_fill_quality`:

| Value | When |
|---|---|
| `live` | the exit was at a price of a healthy feed: a level a tick reached, a close by hand or one that fell due on time; and an option's expiry settled at the index's price |
| `after_gap` | the feed was down while the trade was open and the exit was triggered by the first tick after it resumed (price may have gapped past target/stop) |
| `stale` | a close that fell due while the feed was down or the app off (square-off, delivery), or an expiry with no index price; fill is the last price the app saw, else the last one recorded since the entry, with its age in `exit_price_age_ms`; with neither, the entry price |

While the feed is down, target/stop are not evaluated (no prices). On the first tick after
resume, all open trades on that instrument are evaluated against it. The square-off timer
fires regardless of feed state; one missed while the app was off or asleep is done as of its own
day (§28.7). A trade restored at a start counts as having lived through an outage. Entry always
requires a live feed, so there is no entry fill quality. The Trade page shows a badge for
anything other than `live`.

**Stored, then in force.** Each change to a trade (its opening, a change of its levels or its
product, a warning or a hint, its close) is written first, and only then becomes the trade the
ticks are checked against and is sent to the page. An opening writes the trade and its first
levels in one transaction, and the signal is marked traded last, once the trade is watched, held
on the feed and sent: a trade that is written is open whatever fails after it. So a write that
fails (a full disk) raises with nothing changed: the trade in memory, its hold on the feed's keys
and the page are as the database has them.

### 28.2 P&L

```
gross = side × (exit − entry) × quantity        side = −1 for SELL_FUT, else +1
net   = gross − cost                            cost = both orders' charges (§29.2)
```
Hit = `net > 0`. Gross and net are rounded to the paisa. While a trade is open its stored
`cost` is the charges if it closed at its entry price; its live net uses the charges at the
close price, and the API sends that `cost` and its lines with `ltp`, `close_price`, `live_gross`
and `live_net`. An option settled at its expiry has the payoff of §28.7 as its exit price.

### 28.3 Trade statistics

`GET /paper-trades/summary?index=&from=&to=` (`trade:trade_stats.py`) gives the figures of the
trades entered in the range: a row a scope over those closed, and how many are open. The scopes:
`overall` (index options only), each index, and, when there are bullion trades, a `bullion` total
and each metal contract; these count only trades taken from signals, so they measure the signals.
Last, when there are any, `manual`: every trade opened by hand, index and bullion together. An
option or a future is told by its direction, so a trade of a market the app does not load counts
where it belongs. For each: trades, hits, hit rate, average win (net), average loss (net), net
total, gross total, average duration, breakdown by exit reason, count of non-`live` fills. A trade
that breaks even counts as a loss. Computed on request from `paper_trades`; small enough not to
cache. The page does not call it: the Analytics view (§10.2) works its figures out from the trades
the filters leave, with the same groups and the same win rule.

`GET /paper-trades?index=&status=&from=&to=` lists the trades by their day of entry (IST,
inclusive), newest first. Each carries `expiry_when` for the Analytics view: `expiry_day` when it
was opened on its contract's expiry day, `day_before` on its market's last trading day before
that, else null.

A trade's **result in R** is its net over the money it risked at the entry: from the fill to the
stop it opened with, on the losing side, times its quantity. Moving the stop afterwards changes
neither that risk nor the R of the trade, so a stop trailed up to the fill does not turn a small
gain into a large R. Each trade carries that stop as `first_stop` (its stop until the levels are
changed, then the `entry` row of `paper_trade_levels`), and the page works R out in one place
(`modules/trade/lib/risk.ts`), for the trade's detail and the average R alike. A trade that
filled at or past its first stop risked nothing that can be divided by and has no R.

### 28.4 Open trades and signals

Open trades never block signals. When a signal is shown on an index with open trades,
the signal card lists them prominently (option, entry, current P&L, time open, and
"opposite side" when they disagree with the signal). The frontend takes them from the open
trades it already holds; the signal itself carries nothing about them.

Independently of signals, on every `BiasComputed` the `PaperTradeManager` sets
`warning = "bias_reversed"` on each open trade whose direction opposes the new label
(CE trade with `Bearish` label, PE trade with `Bullish` label) and clears the warning when
the label stops opposing it (for bullion: a long future while Bearish, a short while
Bullish). Each change goes to the trade listeners and out as a `paper_trade` frame. The
warning is informational; it never closes a trade. The page does not show it as a flag of
its own: the bias reversal is one of the trade's hint reasons (§28.5).

### 28.5 Trade hints

Each open paper trade, index or bullion, carries a hint: **Book profit**, **Cut loss** or
**Hold**, with a one-line reason. It is advice only: no trade is closed, and no target or
stop is moved, because of a hint.

`trade:hints.py:trade_hint` is a pure function of the trade (side, the view it backs, entry,
target, stop), its instrument's latest price, its best price since entry, the cost per unit, its
market's latest bias label and the minutes left until the app ends it: its square-off or, for an
option carried to its expiry day, its expiry (none on any other day of a carried trade, or when
the square-off is not enforced). "In profit" is after charges. The first reason that applies
wins:

| | in profit | otherwise |
|---|---|---|
| 1 | Book profit: within `hints.square_off_minutes` of the square-off | Cut loss: the bias reversed against it |
| 2 | Book profit: past `hints.target_share` of the way from entry to target | Cut loss: past `hints.stop_share` of the way from entry to stop |
| 3 | Book profit: given back `hints.giveback_share` of its best move, once that best move reached `hints.giveback_min_share` of the way to target | Cut loss: within the square-off minutes, with the bias Neutral |
| 4 | Book profit: the bias reversed or turned Neutral | Hold, with the stop |
| 5 | Hold: the bias still backs it (or none yet) | |

A call or a long future backs a Bullish view, a put or a short future a Bearish one. A
reason names the threshold crossed ("Past 80% of the way to target", "Square-off at
15:25", "Expires at 15:30"), not the live figure, so it changes only when the situation does.
The thresholds are the `trade.hints` parameters: `target_share` (0.8), `stop_share` (0.6),
`giveback_share` (0.5), `giveback_min_share` (0.4) and `square_off_minutes` (10).

`PaperTradeManager` keeps each market's latest bias label and each trade's best price (set
on every tick, stored at the next housekeeping pass). It works the hints out on its
housekeeping pass, twice a second, and when its market's bias arrives; not while the feed
is silent (the price is stale). A change of hint or reason updates `hint`, `hint_reason`
and `hint_ts` on the trade, appends a row to `paper_trade_hints` (time, hint, reason, the
price then) and goes out as a `paper_trade` frame. The first Book profit or Cut loss is
also kept on the trade (`first_exit_hint`, its time and price) and stays; the API adds
`first_exit_hint_net`, the net had the trade closed at that price, to judge later what
following the hint would have made. A closed trade keeps the hint it closed under.

The page shows the hint wherever a trade is shown, as one bold, bordered badge (green Book
profit, red Cut loss, blue Hold) with the reason on hover: the Open trades panel, the
open-trades peek and the open trades on the signal card (each with the reason beside it),
and the Trade page rows. The Trade page detail adds the hint and reason ("Hint at close"
for a closed trade), the first Book profit or Cut loss with its time, price and net, and
every change (`GET /paper-trades/{id}` returns them as `hints`).

### 28.6 Trade chart

Any paper trade, open or closed, can be charted over its life, from the chart icon on its
row (§10.2, TradeChartButton). Display only: nothing is stored, and nothing here feeds the
bias or the signals.

```
GET /paper-trades/{id}/path
  → window: entry − 2 min to exit + 2 min (never past now); an open trade's runs to now
  → step: the finest of 1 s, 2 s, 5 s, 10 s, 15 s, 30 s, 1 m, 2 m, 5 m that keeps the
    window under 1,200 points, else 5 m (`trade:api/trade_path.py:path_step`)
  → points: the instrument's last recorded price in each step (`TickStore.price_path`),
    from `ticks` for an option, `bullion_ticks` for a future (the market that owns the trade
    says which, `MarketTrading.source`; a trade no loaded market owns reads `ticks`, with no
    underlying); the tick stores' buffers are written first, so the last seconds are there
  → underlying: the index spot for an option (`{index} spot`, the resolved index's spot
    key; none before the session resolves), the metal's world spot for a future
    (`ctrader_symbols`, XAUUSD or XAGUSD, `CT|` keys in `bullion_ticks`), over the same
    window and steps; its points are empty when none is recorded
  → the trade (as `GET /paper-trades/{id}`) and every hint change it has had, as
    recorded (§28.5); the page drops repeats
  → bias: the market's `bias_minutes` rows (index or contract) whose close is in force
    over the window, from the one in force at its start, oldest first (`t`, bias, label,
    strength, as the 1-minute chart's points)
  → 404 for an unknown trade
```

The page draws it in a drawer (§10.2, TradeChart). An open trade's chart grows from the
`paper_trade` frames (its price once a second), the underlying's live price (the index prices,
or the rates strip's spot quote) and the bias frames (each minute's bias), without polling. More
than a minute with no tick, or than two steps when that is longer, breaks the line rather than
drawing across it (a night the trade was carried, a feed gap), with twelve empty slots of room
across it (`modules/trade/lib/tradePath.ts:withGapBreaks`); a tick alone between two gaps is a
short dash. A trade whose ticks were pruned (§8.2) has no points, and the drawer says so.

### 28.7 Carried overnight

Each paper trade is **Intraday** (the default), squared off the day it was opened, or **Carry**,
held until it is closed, hits a level or its contract ends. `paper_trades.product` says which.
The ticket and the signal card ask for it when a trade opens.

**Switching.** `PATCH /paper-trades/{id}/product {product}` changes an open trade either way.

- An intraday trade can be carried until its square-off, while its contract can still be
  carried (below).
- A carried one made intraday is squared off that day or, once that day's square-off is past, on
  the next working day (`square_off_day`). After its last day's square-off it cannot be.
- A funded trade stored with no `opening_cash` (§29.3) cannot be carried.

**The last day** (`PaperTradeManager.last_day`). An option may be carried to its expiry day. A
future is closed at the square-off on the trading day before its delivery period (exit `DELIVERY`),
which is the contract's last `bullion.delivery_days` (3) trading days, when it may be settled in
metal: the app never models that (`TradeRules.last_carry`,
`bullion:engine/trade_rules.py:last_carry_day`). From its last day on a future cannot be made one to
carry ("too near the contract's delivery period to be carried"), and an option cannot once its
contract has stopped trading. A later change of the parameter never moves a trade's last day to one
already settled. Each open trade the API sends carries `last_day`, and the ticket `carry_until`.

**Target and stop** stay on overnight and are checked on the contract's own ticks in its own
hours. A market that opens past a level closes the trade at its first price that day.

**The evening settlement** (`trade:settlement.py:evening`). Once its contract stops trading, each
future held past the day is settled in cash:

| | Cash | Margin | Arriving the next working day |
|---|---|---|---|
| The price moved for the trade since the last evening | | worked out again at the closing price | + the gain |
| It moved against it | − the loss | the same | |

- The closing price is the contract's last traded price of the day, not MCX's official settlement
  price.
- Each settlement is a `paper_trade_marks` row, one per trade and day, written in one transaction
  with the trade's new margin, so a restart cannot settle an evening twice.
- A close later pays only the change since the last evening. Carrying a trade changes when its
  money moves, never how much.
- With no price recorded on a day, its change goes into the next evening.
- A gain arrives on the market's next trading day; a loss leaves the cash that evening.
- The margin is the market's rate (§29.3) on the contract's value at the closing price.
- On the bank statement it is a `DAILY` row ("Evening settlement"), with its own `ARRIVE` after a
  gain. An option was paid for in full, so nothing moves in the evening.

**Margin call.** After the settlement the bank is checked as it will stand at the next open, with
the money arriving by then, and what settled shares were sold for counted before it arrives
(`PaperBank.shortfall`). If its cash does not cover the margins, every future that has been settled
for an evening is called (`call_due`): `trade.settlement.margin_call_minutes` (60) after that open,
futures are closed at the price then, the largest margin first, until the rest are covered (exit
`MARGIN_CALL`). A trade already called keeps its time. Adding money or closing a trade before that
clears the call. One whose time passed while the app was off, the feed silent or its market shut
closes at the first live price in its hours. While there is a call the bank says how much it is
short and when (`call`, §29.1).

**Expiry** (exit `EXPIRY`). An option still held when its contract stops trading is settled in cash
at what it is worth: for a call, the index's price less the strike; for a put, the strike less the
index's price; never below zero.

- The index's price is the mean of its 1-minute closes over its last half hour, 15:00 to 15:30
  (`nse:market/part.py:NseMarket.expiry_price`, through `TradeRules.expiry_price`). That is close
  to the exchange's own average, which weighs every trade in the index's stocks.
- On the live feed, missing minutes (those carried forward over an outage too) are fetched from the
  broker's history, every 20 seconds for up to ten minutes (`TradeBook.expired` says what is waited
  for).
- The option is settled a minute after its close, once the index's last minute is in, and is
  stamped at the close. With no index price 15 minutes after it was first looked for, the option
  closes at its own last price, marked `stale`.
- It pays no closing order's charges, only the exercise tax on what it is worth (§29.2).

**Days missed.** The manager goes through every day not yet over for each open trade, oldest first
(`_settle_up`): the trades that end on it, then its evening settlement, then the margin check. It
runs twice a second and at start-up, so evenings, square-offs and expiries missed while the app was
off are done from recorded prices and dated as of their own day. Targets and stops crossed while it
was off are not looked for: the first live tick is, and its fill is marked `after_gap`.

**Replay.** A replay cannot carry a trade ("a replay's trades cannot be carried"), and leaves
the database's carried trades alone: its days are in the past.

### 28.8 One day's trades and cash

`GET /paper-trades/day?day=` (an IST day; the market clock's today when left out) gives what the
Analytics view shows first (§10.2): every market's trades and the bank's cash, for one day.
`today` says whether it is the market clock's day.

- **Its trades** are those held at any time that day: opened on it, closed on it, or carried
  through it. `GET /paper-trades` goes by the day of entry, so it misses one carried in and closed
  that day. A trade counts on the day it closed, with its whole net. Today's open trades carry
  their live P&L; no past day's is kept, so an earlier day shows them as held, with no figure.
- **Its shares** (`shares`) are the lots sold that day (§30.1), each with its whole net.
- **Its company events** (`share_events`) are those done on the shares held (§30.2), by their
  ex-date, with what each made.
- **Its cash**, from the statement's rows (§29.1): at the start, paid in, paid out, at the end (so
  far, today), and `arriving`, what that day's own moves bring in later. An option's sale money and
  a future's gain come the next working day (§29.3), so a day's cash does not move by its profit.
  The opening deposit counts as there before any day it was not made on: in a replay its wall
  clock is later than the market's.

## 29. The paper bank

*Package:* `trade` (`trade:bank.py`, `trade:statement.py`, `trade:charges.py`,
`trade:payments.py`, `trade:settlement.py`).

One paper bank account funds everything traded on paper: the trades of §28 and the shares' orders
of §30. This section is the account, its figures, its deposits and its statement (§29.1), the
charges a broker and the exchange would take on a trade's orders (§29.2), and what each order
pays and when its money arrives (§29.3). `TradeDesk.bank` is the one `PaperBank` of a session; it
needs no feed.

### 29.1 The account

There is one account for every market: NIFTY, the shares, GOLD, GOLDM, SILVER and SILVERM draw
on the same money. Nothing is ever deleted.

```
balance           = opening balance + what every trade has paid in or out so far (the cash)
blocked           = Σ margin of the open futures, and of the shares held intraday, with a loan
                    or waiting for the auction
on_orders         = what the share orders still waiting would take
arriving          = what sales, closed trades, evening settlements and dividends bring in on a
                    later day
available         = balance − blocked − on_orders + what settled shares were sold for, not yet in
available_options = available + what options were sold for, still arriving
```

What each order moves, and when, is §29.3, and §30.1 for shares; what each evening moves for a
future held overnight, §28.7.

- **Entry.** After the usual checks (§28.1), a trade opens only if the money it needs is free
  (`PaperBank.reserve`): an option's premium, or a future's margin, and the opening order's
  charges, out of `available_options` for an option and `available` for a future. Otherwise 409
  `not enough money in the paper bank: needs ₹X, ₹Y available`, and, when money is on its way
  that cannot be used yet, `; ₹Z more arrives by DD/MM/YYYY`. The signal is not marked traded,
  so it can still be taken once money frees up. The trade stores `banked = 1`.
- **Below zero.** A futures loss can exceed its margin, so the balance can go negative; every
  new trade is then refused. It also goes below zero when options or shares are bought with sale
  money that has not arrived, or when interest is charged with nothing free (§30.4).
- **Parameters.** `trade.bank.opening_balance` (default ₹25 lakh), `bullion.gold_margin_pct`
  (10) and `bullion.silver_margin_pct` (12), edited in Config → Parameters.
- **Deposits and withdrawals.** The opening balance is the cash put in. Its first read records an
  `OPEN` row in `bank_ledger`. When the parameter changes, the difference is recorded as a `DEPOSIT`
  (new amount bigger) or a `WITHDRAW` (smaller), and the balance moves by exactly that amount. Each
  row has the wall-clock time, the amount (always positive), the opening balance after it and the
  parameter version in force (`config_version`). P&L made so far keeps counting, and open trades are
  untouched. Each save is recorded at once, because the `bank` frame pushed on a parameters change
  reads the bank. An edit made while the app was down is recorded on the next read. Saving the same
  amount moves no cash. A withdrawal is not capped by the free money: it can leave available below
  zero, and then new trades are refused until trades close.
- **Derived, not stored.** No running balance is kept: each read sums the funded trades in
  `paper_trades` (`banked = 1`), their evening settlements (`paper_trade_marks`) and the shares'
  `bank_moves`. A trade with `banked = 0` (recorded without the bank) was not funded and never
  counts. `realised` is the net of every funded trade closed and of every share lot sold, with
  the dividends and corrections of §30.2.
- **API.** `GET /api/bank` → opening balance, when the bank opened, deposited, withdrawn, realised,
  balance, blocked, available, `available_options`, `on_orders`, `shares_at_cost` (what the shares
  held for delivery were bought for, already out of the balance), `borrowed` (the broker's part of
  the shares bought with borrowed money, §30.4, never in the balance), `arriving` and `arrivals` (by
  day), `call` while there is a margin call (how much the bank is short, and when futures are closed
  for it; §28.7), open trades and the ledger (oldest first). The same object is in `hello` (`bank`)
  and in a `bank` frame after any paper-trade change, after any change of the share book, after a
  parameters change, and when the market clock's day changes, since money then arrives. The page
  shows it as a strip above the open trades and at the top of the Trade page, with unrealised P&L
  (the live net of the open trades and the shares held) beside it. Each open trade shows the money
  in it: its premium or its margin. An unrealised total, here and wherever the page shows one (the
  open trades' panel and its hover card, "Open now" on the Trade page, the Analytics summary), is
  one rule (`modules/trade/lib/summary.ts`): a dash until every trade in it has a price, never the
  sum of those that have.
- **Statement.** `GET /api/bank/statement?from=&to=&kind=&index=` (`trade:statement.py`; `from` and
  `to` are IST days, both included, and `kind` may be given more than once) lists every cash move up
  to the market clock's day, oldest first: the ledger's rows (`OPEN`, `DEPOSIT`, `WITHDRAW`), and
  each funded trade's (§29.3; `DAILY` for an evening's settlement, §28.7). Each row has the change
  in the margin (`held`), in the cash (`cash`) and in what is arriving (`due`), the order's
  `charges` (already in those), the balance, blocked, arriving and available after it, and the trade
  (id, market, direction, strike, symbol) for trade rows. A share order's rows are under the market
  `SHARES`, with its `order_id`, symbol and `qty`: `BUY` and `SELL` for delivery, `MARGIN` and
  `RELEASE` for intraday, `SHORTAGE` and `AUCTION` for a short sale nobody sold back (§30.3),
  `FUNDED`, `REPAID`, `INTEREST`, `TOPUP` and `PAYOFF` for those bought with borrowed money (§30.4),
  `DIVIDEND`, `FRACTION` and `CORRECTION` for company events (§30.2), and `ARRIVE`; fills of one
  order with nothing between them are one row, and so is the money of one order that arrives on one
  day. There is one account per database, so every app lists every row and the balance adds up from
  the rows shown; `own` is false on a trade of a market the app does not load (no loaded part's
  `MarketTrading` owns it, or there is no share book for a share's row), which the page shows as a
  plain ledger row: its date, contract and side and its money as any other row, but no link to the
  Trade page, which holds only this app's markets (and so no detail view or chart). The running
  figures are worked out over the whole history and then filtered, so a filtered row still shows the
  bank as it stood. A market filter keeps trade rows only. The opening deposit is always first:
  ledger rows carry the wall clock and trades the market clock, which in a replay is another day.
  The last row's balance, blocked and arriving equal the summary's; a row's `available` is the
  balance less what is blocked, with what settled shares were sold for, and leaves out what waiting
  share orders keep (`on_orders`). The Trade page's Bank statement view is this statement.

### 29.2 Charges

`trade:charges.py` works out what a real order would pay, from the `trade.charges` parameters.
A trade has two orders. Each is charged on its own value (`price × quantity`: an option's
premium, a future's full value), and each line is rounded to the paisa:

| Line | Index option | MCX future |
|---|---|---|
| Brokerage, an order whatever its lots | ₹20 | ₹20 |
| Transaction tax (STT, CTT), on the sale | 0.15 % | 0.01 % |
| Exchange fee | 0.03553 % | 0.0021 % |
| SEBI fee | ₹10 a crore | ₹10 a crore |
| Stamp duty, on the purchase | 0.003 % | 0.002 % |
| Square-off fee, when the app closes it for the trader (square-off, delivery, margin call) | ₹50 | ₹50 |
| GST, on the brokerage and the three fees | 18 % | 18 % |

An option held to its expiry is not sold. It pays only the exercise tax (`exercise_tax_pct`,
0.15 %) on what it is worth, and nothing when that is zero.

A short future is sold first, so it pays the tax going in and the stamp duty coming out. The
defaults are one discount broker's published rates on 20/12/2026; check them against a real
contract note.

- **Schedule.** `TradeRules.charges` says which set a market's contracts pay: `option` or
  `future`.
- **The trade keeps its rates.** They are stored with it when it opens
  (`paper_trades.rates`, JSON), so a later change of the parameters never alters it. Its
  lines are worked out from them, never stored.
- **A trade stored with no rates** keeps the one flat figure it was charged (`cost`), shown as
  the single line "Flat cost".
- **The lines** are named Brokerage, Transaction tax, Exchange fee, SEBI fee, Stamp duty and
  GST, with Square-off fee when there is one (`charges`, each a name and an amount). An open
  trade's are as if it closed at its close price now.
- **On the page.** The ticket and a trade's details show the total, and the lines once opened.
  Every trade the API sends carries `entry_charges`, and its closing order's charges as a flat
  part and a percentage (`exit_fixed`, `exit_pct`), so `modules/trade/lib/pnl.ts:netAt` gives
  the net at any price. It can differ from the server by a few paise, from each line's rounding.

### 29.3 Payments

`trade:payments.py` says what each order does to the bank's money, as at a broker. A purchase
and a loss are paid at once; what a trade brings in arrives the next working day.

| Event | Cash | Margin | Arriving |
|---|---|---|---|
| An option is bought | − premium − charges | | |
| An option is sold | | | + sale money − charges |
| A future is opened | − charges | + `margin_pct(metal)` % of its value (a mini: its metal's) | |
| A future is closed at a profit | − charges | − its margin | + the profit |
| A future is closed at a loss | − charges − the loss | − its margin | |
| The day comes | + what was arriving | | − the same |

- **The working day** is the trade's own market's: the first day after the close that is not a
  weekend or one of its holidays (§4.1; `core:clock.py:MarketClock.next_trading_day`). The money
  is in from the first moment of that day on the market clock. A trade squared off for an
  earlier day (§28.1) is paid from that day.
- **Sale money.** What options were sold for buys other options before it arrives, and nothing
  else. `TradeRules.margin` tells the two kinds apart: None for a contract paid for in full.
- **An option sold for less than its charges** brings nothing in; the difference is paid at once.
- **Stored with the trade.** `paper_trades` keeps what opening and closing it moved at once
  (`opening_cash`, `closing_cash`), what its close brings in (`arriving`) and the day
  (`arrives_on`). The bank adds them up. For a closed trade the three amounts are its net, less
  what its evenings had already settled (§28.7).
- **On the statement** an option has a `PREMIUM` and a `SALE` row and a future a `MARGIN` and a
  `RELEASE`, and either has an `ARRIVE` once its money is in.
- **An option held to its expiry** (§28.7) brings in what it is worth, less the exercise tax,
  as a sale does.
- **A funded trade stored with no `opening_cash`** holds its premium or margin plus its charges
  (`blocked`) while open, and settles its whole net when it closes: a `BLOCK` and a `SETTLE`
  row.

## 30. Share trading

*Package:* `trade` (`trade:shares/`, the routes in `trade:api/share_book.py`); its tables are
`paper_orders`, `paper_fills`, `share_lots`, `share_levels`, `bank_moves`, `share_events` and
`share_portfolio_days` (§8.1). The shares market gives the prices and the rules of each share
(§27.5).

Shares are bought and sold by hand, through orders and lots of their own (§30.1), drawing on the
one bank (§29.1). The rest of the section is what a holding lives through: company events (§30.2),
short sales (§30.3), margin funding (§30.4), the auctions and the hours around them (§30.5), and
what the trader reads of it afterwards: the portfolio (§30.6), its performance (§30.7) and the
tax report (§30.8).

### 30.1 Shares

A share is not a trade with an end. It is bought and sold by orders that may wait or fill in parts,
and what is held adds up over them. So shares have a book of their own beside the trades of §28,
with the same seam: the market hands the session's `Trading` a `ShareBookSpec` (each share's
terms and price, the sessions, the times, the closing prices and the index to measure against)
and drives the `ShareBook` it gets (`core:engine/share_book.py`; `NoShareBook` in an app without
trades). The one bank (§29.1) pays for both. Every order is a paper order: nothing here reaches a
broker.

**Orders** (`trade:shares/book.py:ShareOrders`). An order buys or sells a number of shares, for
**delivery** (paid in full, kept as long as wanted), with **margin funding** (kept too, a part of
the price borrowed, §30.4) or **intraday** (on a margin, sold the same day, or sold first and
bought back, §30.3), at the market or at a **limit**. It is good for its day; one placed at night is
for the next trading day (§30.5). Its state is `open` while any of it waits, then `filled`,
`lapsed` when its day is over, or `withdrawn`. It is a `paper_orders` row, and each part that
fills a `paper_fills` row. A waiting order's quantity and limit can be changed; the quantity must
stay above what has filled. An order the app placed (at a target, a stop, the square-off or for
want of margin) is at the market and is not changed, and one of the last two is not taken back
either. Selling shares that are not held is refused, except intraday.

**What an order meets** in continuous trading (`trade:shares/fills.py`; the other sessions are in
§30.5):
- It trades only with the five levels of the book on the other side, best price first, never at the
  last price. A large order pays more, or fills in part and waits for the rest. At a circuit limit
  one side is empty, so it waits.
- What our own orders have taken from a level stays taken while the level is shown, so the next tick
  does not sell the same shares to them again.
- A market order fills at each level's price. A limit order does too when it is placed; once it is
  waiting it fills at its own limit, as whoever comes to it takes its price.
- A waiting limit order also fills when others trade at a worse price than its own, up to the volume
  traded since the last tick, or since it was placed. A trade at just its price does not count: its
  place in the queue is not known.
- Orders waiting in one share are served in turn: those at the market, then the better limits, then
  the earlier. What one of them gets of the volume traded, the next does not.

**Refused** (`trade:shares/refusals.py`; 409 with the reason; the ticket shows it before the order
is sent; a share that is not on the list is a 404): a session that does not take the order (§30.5),
or prices that are not live; a quantity below 1 or not in whole lots; a limit outside the day's
circuit limits or off the share's price step; an intraday order in a share that has none, or one
that opens from `shares.orders.last_intraday_entry` (15:15) on; a purchase with borrowed money of a
share the broker does not lend on; more than is held and not already on a sale; a trade-to-trade
share (series BE, BZ, SZ, ST) before it has settled; bonus shares before they are listed (§30.2); a
sale of shares kept from day to day while the share is in doubt (§30.2); a target at or below the
price, or a stop at or above it (a short sale's the other way round); not enough money. The price is
the order's limit, and also what it would get now: a limit above the sellers' price buys at theirs.
A change of an order is refused for the same reasons, on its own target and stop until some of it
has filled.

**Lots** (`trade:shares/lots.py`, rows of `share_lots`). Shares bought at one price by one order are
a lot. A sale takes those bought today first, as only the day's difference settles, then the first
into the account (`arrival`), as an account gives them up and a tax return counts them: a purchase
came on the day it settled, and shares a bonus gave on the day they were listed (§30.2), after what
else came that day. It takes whole lots and splits the last. The page lists a holding's lots in the
same order. The average is what the lots left cost.

**What is held** (`trade:shares/positions.py`): holdings and positions are the open lots added up,
and are never stored. In continuous trading they are worth what the best buyer pays (a short is
bought back at what the best seller asks), or the last price when nobody is there. The net is what
closing all of it at that price would make, after the charges paid, those of the closing order and
the interest so far (§30.4). The day's change is counted from yesterday's close, or from the
purchase for shares bought today.

**Settlement** (`trade:shares/money.py`). Shares and money change hands on the next settlement day:
a weekday on which NSE keeps its usual morning and the banks are open (`MarketClock.settlement_day`,
§4.1).

| Event | Cash | Margin | Arriving on the settlement day |
|---|---|---|---|
| Bought for delivery | − the cost − charges | | |
| Sold, from settled shares | | | + the sale − charges; it can be spent at once |
| Sold, from shares not yet settled | | | + the sale − charges; it waits |
| Bought or sold short intraday | − charges | + the margin | |
| Intraday shares closed at a profit | − charges | − the margin | + the profit |
| Intraday shares closed at a loss | − charges − the loss | − the margin | |
| Bought for delivery and sold the same day | + the cost, − any loss − charges | | + any profit |

What shares bought with borrowed money move is in §30.4.

Each fill writes the order, its lots, their charges and one `bank_moves` row in one transaction, so
what is stored always adds up. The ledger does the writing (`trade:shares/ledger.py:FillLedger`): it
reads the database alone, never the book in memory, and hands back what it wrote (the lots open,
the targets and stops, and any other order whose charges the fill changed). The book takes that
into memory once the transaction is through, so a fill that cannot be written is undone as a whole
and leaves the book as it was. Intraday shares left open at the day's end are delivered, or sent to
the auction, the same way. The money a waiting order would need is kept free for it
(`paper_orders.reserved`; the bank's `on_orders`) and is free again as it fills or ends.

**Charges** (`trade:shares/charges.py`, from `trade.share_charges`; the SEBI fee, GST and square-off
fee are `trade.charges`', §29.2). Each line is rounded to the paisa:

| Line | Delivery | Intraday |
|---|---|---|
| Brokerage, an order | ₹20 | 0.1 % of its value, at most ₹20 |
| Transaction tax (STT) | 0.1 %, buying and selling | 0.025 %, selling |
| Exchange fee | 0.00307 % | 0.00307 % |
| Stamp duty, buying | 0.015 % | 0.003 % |
| Depository charge, once a day for each share sold from the account | ₹20 | none |
| Square-off fee, when the app closes them at the square-off | none | ₹50 |

GST is on every line but the transaction tax and the stamp duty. Shares bought with borrowed money
are charged as a delivery, and the fees of §30.4.

- Shares bought for delivery and sold the same day are charged as intraday on both orders, as on a
  contract note. The purchase's charges are worked out again when that happens, and the net shown
  while they are held allows for it. An order with any part delivered pays the delivery brokerage.
- An order keeps the rates it was placed with (`paper_orders.rates`), and is charged once however
  many parts it fills in. Its charges are shared over its lots, each with its own tax.

**Target and stop.** Either may be set on what is held of a share in a product, with the purchase
or later (`share_levels`). An order gives the holding its own with the first part that fills: one
it does not have leaves the holding's as it was, and the parts after it change neither. They are
watched in continuous trading only. The target sells once a buyer pays it, the stop once the last
price reaches it. Either sells everything at the market, in place of any sale waiting. They stay on
overnight, and go when nothing is left of the holding. A change of them is rounded to the share's
price step and checked against the price now, so it needs a live feed.

**The square-off.** At `shares.orders.square_off_time` (15:20), or a minute before the close of a
shorter session, waiting orders to open intraday shares are withdrawn, and what was bought is sold
and what was sold short is bought back at the market. What nobody has bought by the close becomes a
delivery holding, paid for in full, with delivery charges; what nobody has sold back goes to the
auction (§30.3).

**Days missed.** What falls due is worked out from what is stored, twice a second and at start-up:
orders of an earlier day lapse, and intraday shares of an earlier day are closed at the last price
recorded before their square-off (`stale`), or left as at a close with nobody to trade with when
none was. Doing it twice changes nothing. Limits, targets and stops crossed while the app was off
are not looked for; the first tick after an outage fills as `after_gap`.

**Stand-in feeds.** The synthetic feed takes orders at any hour and squares nothing off until the
day turns, then at the last price recorded before the square-off time or the last purchase,
whichever is later. A replay's day is over, so its shares are traded intraday only, with nothing
borrowed, and what the database holds from other days is left alone.

**API.**

| Method | Path | Returns |
|---|---|---|
| GET | `/share-book` | `holdings`, those bought with borrowed money (`funded`) and what all of it costs a day (`interest`, §30.4), intraday `positions`, those that wait for the auction (`auctions`, §30.3), today's `orders` and those for the next day, what was sold today (`closed`), the company `events` (§30.2), the default quantity; `reason` when the app has no share book |
| GET | `/share-book/ticket?symbol=&side=&qty=&product=&limit=&target=&stop=` | what the order would be now: its average price, value, charges line by line, the money needed and free, the settlement day, what is held, whether it is part of a short sale (`short`, §30.3), and with margin funding what is `borrowed` and what that adds a day (`interest`, §30.4); the session it would go into and its day (`phase`, `day`, §30.5), and what an auction that is on would trade at (`iep`, `ieq`); a refusal is in its `refusal`; 404 for a share not on the list |
| POST | `/share-book` | body `{symbol, side, product, qty, limit?, target?, stop?}` → the order as it stands |
| PATCH | `/share-book/{id}` | body `{qty, limit?}` → the waiting order changed; no limit makes it a market order |
| DELETE | `/share-book/{id}` | takes a waiting order back; what has filled stays |
| PUT | `/share-book/levels/{product}/{symbol}` | body `{target?, stop?}`; one left out is taken off |
| GET | `/share-book/history?from=&to=` | some days' orders with their fills, and the shares sold and the company events done on them |
| GET | `/share-book/performance?from=&to=` | how the shares kept have done (§30.7) |
| GET | `/share-book/tax?year=` | a tax year's sales (§30.8) |
| PUT | `/share-book/holdings/{symbol}` | body `{qty, average, cash?}` → the share book, with that delivery holding set by hand (§30.2) |
| POST | `/share-book/payoff/{symbol}` | repays the loan on a share from the bank (§30.4) → the share book |
| DELETE | `/share-book/events/{id}` | dismisses a company event that waits (§30.2) → the share book; 404 when none does |

The `share_book` frame carries the same object as `GET /share-book`: after every change (once
however many changes a tick makes), and once a second while shares are held. It is a key of
`hello` too. While the shares are not loaded the routes that need the book answer 409 `shares are
not loaded`; the history, the performance and the tax report read the database alone.

### 30.2 Company events

*Package:* `trade` (`trade:shares/events.py:EventDesk`, the sums in `trade:shares/actions.py`); the
shares market asks the broker for them (§27.5).

A company can pay its shareholders a dividend, give them bonus shares, or split each share into
several. Whoever holds the share on the evening before the **ex-date** is entitled, sold since or
not; from the ex-date the share trades without it, so its price falls by as much. An intraday
position is never entitled; shares bought with borrowed money are, as a holding is (§30.4). What the
broker lists for a share held, or sold in the last seven days, is kept in `share_events` and done
once its ex-date comes, at the start of that day or as soon as it is known. One the broker takes off
its list before then is forgotten. Each is done once: one that cannot be written leaves those done
before it done, and is tried again. The share book shows those that wait for the trader, those that
are coming, and those done in the last 30 days or whose money is still on its way.

| Event | What it does to a holding |
|---|---|
| **Dividend** | Its rupees a share, less the tax held back, arrive `dividend_days` (30) after the ex-date, or on the next settlement day (§30.1); no payment date is published. The money cannot be spent before. What the shares cost stays as it was. |
| **Split** | Each lot has more shares, each at less. The lot's cost, its charges and its purchase date stay. The new shares can be sold at once. |
| **Bonus** | New shares for so many held, each lot's cost spread over all of them, with the purchase date kept; its charges stay with the shares bought. The new ones are a lot of their own, which can be sold from the second trading day after the ex-date, when the exchange lists them. |

- **On one day** a dividend is paid on the shares as they were, then a split is done, then a bonus.
  A dividend the broker lists only after a later split or bonus was done is paid on the shares as
  they were before it (`trade:shares/actions.py:as_they_were`).
- **A part of a share** is not given: it is paid in cash at the last close before the ex-date,
  divided as the price is by it and by what was done since, and arrives as a dividend does
  (statement kind `FRACTION`). An event listed late is paid at that close too, never at a later one,
  which is the new price already. Where that close was not recorded under a key the shares have, the
  part is paid at what the shares cost.
- **The target and the stop** are divided as the price is, and rounded to its step, if they were
  set before the ex-date. One set since is at the new price already and stays: the day each was last
  set is kept (`target_day`, `stop_day`), and one with no day counts as set before.
- **The tax held back** is `dividend_tax_pct` (10 %) of all a company has paid in the financial year
  (from 1 April) once that passes `dividend_tax_above` (₹10,000); the dividend that passes it bears
  the tax of the earlier ones. The three parameters are `trade.share_events`'.
- **Profit.** Dividends, parts of a share and corrections count in the bank's realised profit
  (§29.1) once they are done, and in a day's figures by their ex-date (§28.8). The statement has a
  `DIVIDEND`, a `FRACTION` or a `CORRECTION`, and for the first two an `ARRIVE` the day the money
  comes; a correction's cash moves at once.

**What waits for the trader** (`by_hand`). Rights, mergers, demergers, consolidations, bonuses of
anything but shares, and whatever the app does not understand are shown with the broker's words and
change nothing. So is a share that has left the exchange's list. The trader either **dismisses** the
event or **corrects** the holding: how many shares are held now, what each cost, and the cash that
came with it, or was paid. A share not held can be given too, for a company split off. A correction
takes the target and stop off, is refused while an order waits in the share, and settles whatever
waited for it. Cash paid must be free in the bank. What it does to the holding's cost, with the
cash, is profit or loss, so the bank always adds up. Shares given, and those of a corrected holding
that were bought the same day, count as held since the trading day before, so selling them that day
is no intraday trade. A split or bonus the broker lists only after a correction made on its ex-date
or later waits for the trader too: they may have counted it in.

**A price that does not fit.** News of a split can be late, and its price then looks like a fall
of 80 %. A share held overnight is **in doubt** when the middle of the day's circuit limits is
more than 8 % from its last recorded close of the trading day before (`OUT_OF_LINE`; the smallest
bonus in use moves it by 10 %), or its ISIN has changed, with no event to say why.
- Its target, its stop and its sales then wait (a sale placed by hand and its share of an opening
  auction too), a sale placed after that is refused, and the reason is shown. It is lifted when the
  event becomes known, when the trader corrects or dismisses it, or when a change of ISIN alone
  turns out to fit yesterday's price.
- While its price lies outside the day's limits, which are then still yesterday's, nothing is done
  at it.
- A close that was not recorded, as when the app was off, leaves the price unchecked.

**A new key or symbol.** At the start of a day a holding whose share has a new ISIN takes the new
key, found by its symbol; one whose company took a new symbol follows it, found by its key.

**In a replay** there are no events: it holds nothing overnight.

### 30.3 Short sales

*Package:* `trade` (`trade:shares/`); the shares market gives the auction's prices (§27.5).

Intraday, shares may be sold first and bought back the same day: a **short sale**. It earns when the
price falls. It is on the share's intraday margin, for shares that have one, and is otherwise the
intraday purchase of §30.1 the other way round:

- **A sale opens it and a purchase closes it.** An intraday sale of a share that was not bought
  intraday sells it short. While it is short, a sale adds to it and a purchase buys back, at most as
  many as were sold.
- **One way at a time.** Intraday a share is held or short, never both. An order to open the other
  way is refused while one to open this way waits, as it may still fill. A delivery holding is apart
  and is not touched.
- **Its lots** are rows of `share_lots` with `short` set. The sale is the lot's opening: its `day`,
  `price`, `charges` and `order_id` are the sale's, and the `sold_` and `sale_` columns the
  purchase's. The first sold are bought back first.
- **Charges**: the transaction tax is on the sale and the stamp duty on the purchase, whichever
  comes first.
- **The target** is below the price and buys back once a seller asks it or less. **The stop** is
  above it, and buys back once the last price reaches it.
- **At the square-off** it is bought back at the market. One missed is bought back at the last price
  recorded before it.

**The auction.** At its upper circuit limit a share has no sellers, so a short cannot be bought
back. At the close the sale stands and the shares are owed: the exchange buys them in at its auction
on the settlement day, at the seller's cost.

| When | What happens | Statement |
|---|---|---|
| The day's close | The lots' product becomes `AUCTION`. The sale is charged as a delivery. The margin is replaced by what the auction may cost: the last price and `trade.share_auction.over_close_pct` (20 %), less what the shares were sold for. | `SHORTAGE` |
| The auction's prices are known | The shares are bought at the higher of two prices: the highest since the day of the sale, or the auction day's close and 20 %. The loss is paid at once, with the exchange's penalty (`trade.share_charges.auction_penalty_pct`, 0.05 % of what they cost) and its GST, and what was kept aside is free again. | `AUCTION` |

- What the auction really pays is not published by any feed the app has. This is the price at
  which the exchange closes out shares that its auction does not find, so it is as a rule the
  most the trader would pay, and an auction that finds them costs less.
- The purchase is dated at the auction day's close, whenever its prices come. They are asked for
  from half an hour after that close; with the app off, at the next start.
- Until then the shares are a list of their own, with no profit or loss shown. Nothing can be done
  with them, and the same share can be traded meanwhile.
- A split or bonus between the sale and the auction is not allowed for.

### 30.4 Margin funding

*Package:* `trade` (`trade:shares/loans.py:LoanDesk`, the sums in `trade:shares/funding.py`); the
shares market gives the trader's part of each share (§27.5).

Shares can be bought to keep with a part of the price borrowed from the broker (the margin trading
facility, MTF), for the shares on its list. The trader's own part is that list's percentage of the
price, and is held in the bank as a **margin**; the rest is **borrowed**. The shares are kept as a
holding is, for as long as wanted, and are sold the same way, with a target and a stop. Their lots
have the product `MTF`.

| Event | Cash | Margin | Arriving on the settlement day | Statement |
|---|---|---|---|---|
| Bought | − charges | + the trader's part | | `FUNDED` |
| Sold | − the margin | − the margin | + the margin, + the profit or − the loss, − charges; it cannot be spent before | `REPAID` |
| A day of the loan | − interest | | | `INTEREST` |
| An evening's closing price | | + what is missing, or − what is free again | | `TOPUP` |
| Paid off | − the cost, − the fee | − the margin | | `PAYOFF` |

A sale that brings less than the loan and the charges takes the rest from the cash at once. Shares
bought and sold the same day borrowed nothing: they are charged and settled as intraday ones. The
parameters named here are `trade.share_funding`'s.

- **Interest** is `interest_per_day` (₹20) for every `interest_slab` (₹40,000) borrowed, a part of
  one as a whole, on all the loans together. It runs from the day the purchase settles to the day
  before the sale does, weekends and holidays included, and is charged at the end of each day. It is
  shared over the lots by what each borrowed, and is in their net.
- **Charges** are those of a delivery (§30.1), and `trade.share_charges.pledge_fee` (₹20, and GST)
  for pledging the shares to the broker: once a day for each share bought, once a day for each
  sold, and when a loan is paid off. A sale by the broker has the square-off fee too.
- **Every evening**, once the last session is over (§30.5), the margin is worked out again at the
  closing price: the loss so far, and the list's percentage of what the shares are worth. It is
  never less than the part the trader put in, so a gain frees nothing. What is missing is taken from
  what is free in the bank, and is free again when the price recovers. An evening the app was off is
  done at the next start, for the last day that is over: at its last recorded price, or without one
  at the first price after it.
- **A margin call.** What the bank cannot give is called for, and must be there within `call_days`
  (5) trading days. The call ends as soon as the free money or the price covers it. A later
  evening's loss adds to it and gives no more time. Not met by the square-off time of its last day,
  the shares are sold at the market, all of that share, with the reason `margin_call`; with the app
  off, at the first live price after it.
- **A large loss.** Once the last price puts the loss above `loss_limit_pct` (70 %) of the margin,
  the shares are sold at once, in the same way. Waiting purchases of the share with borrowed money
  are withdrawn.
- **Paying off.** The trader can repay the loan on a share from the bank at any time. Its lots are
  then a delivery holding, with their purchase dates, and their target and stop unless that holding
  has its own; what the loan cost stays in their net. The borrowed part and the fee must be free in
  the bank; shares bought the same day are not pledged yet and pay no fee. It is refused while an
  order waits in the share.
- **Company events** (§30.2) are done on them as on a holding, with the loan and the margin as they
  were. While a share is in doubt no margin is worked out at its price and nothing is sold. A
  holding with a loan on it cannot be corrected by hand: the loan is paid off first.
- **Left out:** a limit on how much is lent in all, and the broker taking a share off its list,
  after which a real one asks for the loan back; here its margin stays at the percentage it was
  bought at.

### 30.5 Auctions and the hours around them

*Package:* the sessions are in `core:engine/share_sessions.py:ShareDay`; the auctions in `trade`
(`trade:shares/auctions.py`, `trade:shares/book.py`); the shares market gives the times and the
share's own (§27.5).

Shares trade in more than the continuous session of §30.1. An **auction** gathers orders for some
minutes and then trades all it can at one price. The opening one finds the day's first price, and
for the shares with futures and options a closing one finds the closing price (the broker's file
says for which, §27.5). After it shares trade for ten minutes at that price.

| Session (`Phase`) | Usual time | What it takes |
|---|---|---|
| `overnight` | 16:00 to 09:00, and days off | any order, for the next trading day |
| `opening` | 09:00 to 09:05 | market and limit orders, for the opening auction |
| `opening_limits` | 09:05 to 09:08 | limit orders; a market order can be neither changed nor taken back |
| `opening_match` | 09:08 to 09:15 | nothing: the auction is worked out |
| `open` | 09:15 to 15:30 | everything (§30.1) |
| `closing_pause` | 15:30 to 15:31 | nothing: the closing auction's reference price is worked out |
| `closing` | 15:31 to 15:36 | market and limit orders of shares to keep, for the closing auction |
| `closing_limits` | 15:36 to 15:38 | limit orders, as in the morning |
| `closing_match` | 15:38 to 15:45 | nothing |
| `closed` | 15:45 to 15:50 | nothing; for a share with no closing auction, from 15:30 |
| `post_close` | 15:50 to 16:00 | market orders of shares to keep, at the closing price |

- **The times** are `shares.sessions` (§3.2), in minutes from the start of the pre-open
  (`shares_pre_open`) and from the close, so a special session keeps them. The exchange stops taking
  an auction's orders at a random moment of its last two minutes; the app always stops at the first.
- A day that opens late has no pre-open, and its waiting orders go straight to the market.
- **Shares to keep** are those for delivery and with margin funding. Intraday nothing new opens
  after `last_intraday_entry`, so no such order reaches the closing auction.

**Orders placed at night.** They need no live prices, and wait for the next day's opening auction. A
limit is not held against the day's circuit limits, as the next day's are not known. As soon as the
auction has its result each is looked at again, on that day's limits, margins and holdings. One that
would be refused now lapses, with the reason in its `note`: a limit outside the day's limits, a
share that lost its intraday margin or has a new ISIN, more on sale than is held after a company
event, a target or a stop the auction's price has passed, not enough money. Of several sales the
latest gives way first.

**The money kept free** for a market order that waits for an auction is the most it can cost: the
day's upper circuit limit, or at the close the auction's own. At night it is the last price raised
as far as today's upper limit is above yesterday's close. The ticket shows the likely price and this
amount.

**What an auction gives** (`auctions.py:allot`). Everyone it reaches trades at its one price. Of our
orders on one side the market orders come first, then limits better than the price, the best first,
and earlier before later. Together they get at most what the auction traded. A limit at just the
price gets nothing: its place in the queue is not known. So does an order whose own target or stop
the price has passed: what it bought would be sold again at once. It lapses, with the reason.

**How it ended** is read from the ticks of every share (`AuctionWatch`), and is known for that day
alone: an app that runs through the night does not fill the next day's orders from it.
- While an auction gathers orders the feed gives the price it would trade at (`iep`) and how many
  shares (`ieq`), and the last price stays as it was.
- In the morning the day's volume is then only what would trade. It has traded once the day's
  average price appears: the last price is then the auction's, and the volume what it traded.
- At the close it is what the day's volume grew by, at the last price, looked at when the trades
  are confirmed (`closing_matched`, 15:45).
- A result the feed did not send is taken from the last `iep` and `ieq`.

**After the opening auction** what it did not take goes on to the market. A limit order waits at its
limit. A market order becomes a limit order at the auction's price, or at yesterday's close when
nothing traded. Orders whose auction the app did not see, as when it was off, meet the first live
price, marked `after_gap`.

**The closing auction** is for the shares with futures and options
(`Instrument.closing_auction`). It may trade `closing_band_pct` (3 %) either side of its reference
price, the average of the last fifteen minutes, which the feed gives (`ref_price`).
- At the close every waiting order lapses but the trader's own limit orders for shares to keep.
  Those inside the limits go into the auction, and the others lapse. One changed during the auction
  counts as placed in it, so it can become a market order.
- When it is over its orders get theirs, and the rest lapse.
- With the app off at its end they all lapse, as nothing says what it traded.

**At the closing price.** An order placed after the close trades as others do: it gets the volume
that trades while it waits, and lapses at 16:00.

**What is held is worth** what buyers pay (§30.1) only in continuous trading. In every other
session it is valued at the last price, which after the close is the closing price: the buyers and
sellers last seen are from before trading stopped.

**What the day's end is.** The evening's margin (§30.4) and the portfolio's evening (§30.7) are
worked out at 16:00, on the closing price and with what was bought in the last sessions. An interest
day and the settlement of what was squared off (§30.1) still end with continuous trading.

**Stand-in feeds.** With its hours not enforced the synthetic feed has no auctions: a share trades
at any hour. With them enforced it acts them out. A replay has them where they were recorded, and
takes no order for a next day.

### 30.6 The portfolio

- **The Portfolio pane** (the Equity menu, §10.5; `SharePortfolio.tsx`) is every share kept from
  day to day in one table: those paid for in full and those bought with borrowed money (§30.4),
  the second marked. Intraday positions are left out, and counted in a line under the table.
- **Each row**: quantity, average, the price now, cost, worth, today's move in rupees and as a
  part of yesterday's worth, the net P&L (what selling it all now would make, after charges), that
  as a part of the cost, and the share's part of the whole portfolio's worth.
- **Totals** over the rows; a total with a share that has no price is not shown, so a part never
  reads as the whole.
- **Sorted** by any of symbol, worth (at first), today, net P&L, return or weight: a figure largest
  first, the other way at a second click; the column is kept in the browser
  (`tradedisha.portfolioSort`).
- **Nothing is worked out on the server**: the figures are the `share_book` frame's (§30.1), so the
  pane moves with the prices. A click on a symbol opens the share on its tab (§10.5); orders are
  placed there.

### 30.7 The portfolio's performance

- **An evening is one row** of `share_portfolio_days`, for the shares kept from day to day
  (delivery and bought with borrowed money; never intraday or sold short): what those held at
  the close are worth at its price, what they cost, what of that is borrowed, what the day's
  purchases cost with their charges, what its sales brought after theirs, the money of the company
  events it counts, the net profit of the lots sold, and the index's close.
- **Written once, when the day is over** (`trade:shares/portfolio.py`, from the book's evening
  work, §30.4): after the evening's margin and before the next day's company events, so it is of
  the shares as they were. The day is its key, so a second writing changes nothing. Not in a
  replay.
- **The record begins the first evening shares are held.** Nothing is worked out for the days
  before it, and the lines start there at nothing made.
- **A day the app missed** is written at the next start, the oldest first, and a day that cannot
  be written keeps the later ones waiting; it is tried again every minute. What was held that
  day is read from the lots, open and sold since.
- **What is written stays, and no money is left out.** An event's money (§30.2) is in the row of its
  ex-date's evening, or, when it is done after that was written, in the next one. The event keeps
  which (`share_events.evening`), written with the row, so it is counted once.
- **A correction made by hand** counts as what it is: cash it cost was put in, as a purchase's; cash
  it brought was taken out, as a sale's; and its profit or loss is realised, as in the bank. It is in
  the first evening written after it, which is the first worked out from the shares as it left them.
  Shares bought and corrected on one day count as held since the trading day before (§30.2), and no
  lot says any more what was paid for them: the correction keeps it (`share_events.bought`).
- **A lot's closing price**: its last price while that is still the day's, else the day's last
  recorded tick, else its daily close (§27.5). A lot a split or a bonus has changed since is
  priced at the daily close alone, which the broker restates in the new shares; while such an
  event is due and not done the evening waits, as it does for a share in doubt (§30.2).
- **The index's close** (the `shares_benchmark` setting's, §27.5) comes with the next day's candles:
  the row is written without it and given it when it is known, for the last ten evenings that wait.
- **The return** (`trade:shares/performance.py`, pure) chains the days. A day's growth is
  (worth + sold + dividends) / (the evening before's worth + bought): purchases count from the
  day's start and sales to its end, so money put in or taken out is neither a gain nor a loss,
  and charges are a cost. With nothing at work a day makes nothing. Borrowed money is not taken
  off: the return is the shares', and interest is not in it. A dividend that comes when no share is
  held any more is therefore in the dividends below and not in the return.
- **Beside it**: the index over the same days, a missing close read as the one before; the
  largest fall, from a highest point to the lowest after it; the money put in (bought less
  sold), realised, unrealised (the last worth less its cost) and dividends over the days. They add
  up: the worth less the money put in is what was realised and is unrealised, less the charges on the
  shares still held, and but for the interest on a loan, which the realised profit alone counts.
- **A range is measured from the evening before it.**

  | Method | Path | Answers |
  |---|---|---|
  | GET | `/share-book/performance?from=&to=` | the points (day, worth, the two returns in per cent), the figures above, the index's name and the first evening on record |

- **The Performance pane** (the Equity menu, §10.5; `SharePerformance.tsx`): the days shown (1, 3 or
  6 months, a year, all; three months at first, kept in the browser as
  `tradedisha.performanceRange`), the figures, the two lines on one axis of per cent
  (`ReturnChart.tsx`, the index dashed, each named at its end, the day under the pointer read
  out), and the days as a table.

### 30.8 The tax report

- **A tax year's sales as a return asks for them** (`trade:shares/tax.py`, pure): the year runs
  from 1 April to 31 March and is named by the year of its April. Every lot sold in it is one
  row. The figures are the ones a return is filled in from; no tax is worked out, and no
  exemption or set-off is applied.
- **Three groups.** Intraday: a lot bought and sold the same day whatever its product, one sold
  first (§30.3) and one the exchange bought in; income of a business. Short-term: held twelve
  months or less. Long-term: sold after the same date a year on from the purchase (a 29th of
  February counts to the 28th).
- **Shares a bonus gave** are marked, cost nothing, and count as held from the day they can first be
  sold. The shares they came from carry the whole of what the purchase cost, with its charges and its
  transaction tax. The two are never in one row, not even sold by one order. The holding goes on
  spreading the cost over both (§30.2), so the gain of one sale here can differ from the profit the
  book shows for it; over all the shares of a purchase the two are the same. A lot keeps the figure
  for the return beside its price (`tax_price`): later splits, bonuses and part sales carry it on,
  and a correction by hand moves it as it moves the price. A split's lots keep their purchase day.
- **The gain** is the proceeds less the cost less the charges a return takes off: every line of
  §30.1, §30.3 and §30.4 but the transaction tax. That is not taken off and is shown apart, worked
  out again from the rates each order was charged at (§30.1); so is the interest on borrowed money
  (§30.4).
- **A short sale's** row has the sale as its proceeds and the purchase that closed it as its
  cost, and is in the year of that purchase.
- **Dividends** are in the year they are paid (the ex-date when no pay day is known), each with
  the tax held back. Cash for a part of a share and a holding put right by hand have no sale
  behind them and are listed apart.
- **The figures are as they stand**: a company event that arrives late can change a year
  already past.

  | Method | Path | Answers |
  |---|---|---|
  | GET | `/share-book/tax?year=` | the year (the present one when none is named), its rows, a total for each group, the dividends with their totals, the rest, and the years there is anything for |

- **The Tax report pane** (the Equity menu, §10.5; `ShareTax.tsx`): the year, the three groups
  each with its rows and totals, the dividends and the rest. "Download CSV" saves the same
  figures as a file the page makes itself (`taxCsv` in `modules/trade/lib/tax.ts`), each part
  under its heading.

---

# Part IX. Quality

## 31. Code quality standards

*Package:* every one.

- **Python**: 3.12; ruff (lint + format; rules `E F W I N UP B SIM PL RUF ANN ASYNC T20 PT DTZ`,
  at most 8 arguments, line length 100), mypy `--strict` with the pydantic plugin over every
  package's code and tests, no bare `Any` in a signature (`ANN`; an exception is marked). `T20`
  refuses a `print`. `DTZ` refuses a date or a time made without its zone, so nothing reads the
  machine's own day for the market's. The tests are checked as the code is: none holds a
  `type: ignore` (a test checks), and a helper that would take anything is given real parameters.
  Generated code (`upstox:feed/proto/`) is left out of both. Pydantic models at the API and
  settings boundaries, pure functions for all trading maths, docstrings on public
  functions stating units and conventions (IST vs UTC, % vs fraction). Modules are aimed at
  ~300 lines; the largest are candidates to split: `trade:shares/book.py` (~1,300), then
  `trade:trades.py`, `nse:market/part.py`, `shares:market/part.py` and `core:market/session.py`
  (~1,000 each).
- **TypeScript**: `strict: true`, ESLint (typescript-eslint strict and stylistic, type-checked;
  react-hooks, react-refresh, jsx-a11y) with zero warnings, Prettier, no `any`. API types are a
  hand-written mirror of `core:api/schemas.py` and the WS frames, split by the part that reads
  them (`frontend/src/core/api/types.ts`, `modules/nse/types.ts`, `modules/shares/types.ts`,
  `modules/bullion/types.ts`, `modules/trade/types.ts`, `connectors/upstox/types.ts`,
  `connectors/ctrader/types.ts`); both sides change together (a test compares each field and
  whether it may be null, `backend/apps/full/tests/test_page_types.py`).
- **Structure**: dependencies point inward: `api` → `engine`/`market` → `store`;
  `indicators` imports nothing from `api`, `feed` or `store`. Kept by convention within a
  package; between packages the boundary test enforces it, and in the frontend the
  `boundaries/folders` ESLint rule between core, the modules, the connectors and the apps
  (§10.4). A package's `pyproject.toml` names the libraries its code imports and no other
  (the same test checks), so a package installed without the rest has what it needs.
- **Tests**: see §32. Trading logic is written test-first, with table-driven lifecycle
  tests and property tests for score bounds. Coverage is not measured.
- **Automation**: pre-commit (`.pre-commit-config.yaml`) runs ruff (with `--fix`), ruff format and
  mypy over the backend when a commit has Python files, and tsc, ESLint and Prettier over the page
  when it has the page's; it runs no test. `make test` runs the tests a change needs (§32.1) while
  working; `make check` (`scripts/check.sh`) runs every gate and every backend and frontend test,
  and nothing is done while it is red.
- **Conventions**: one way to do each thing (one HTTP client, one time helper, one event
  bus); no feature flags for dead code; no TODO is committed. Comments say what the code does and
  why, and cite this document (`spec §8.4`).
- **Routes** are `async`, so each runs on the event loop that owns the engines and never in a thread
  of FastAPI's while a tick is handled (`backend/apps/full/tests/test_api_threads.py`). The one
  exception sends the browser to Upstox's login, and touches nothing the loop changes.
- **Writes**: a change is written to the database first and adopted in memory after, so a
  write that fails leaves the two agreeing (§28.1, §30.1). Several statements that belong
  together go in `core:store/db.py:transaction`; `with conn:` is not used on the app's
  connection, which is in autocommit mode: there it opens nothing, and would commit a
  transaction it sits inside. Money and prices in a request are finite, and a price is above
  zero (`trade:api/common.py:Amount`, `PriceIn`).

## 32. Testing strategy

*Package:* every one; the shared helpers are `testsupport`.

| Layer | Approach |
|---|---|
| Indicators | pure-function unit tests on synthetic candle/chain series with known answers; property tests for score bounds |
| Chain derived values | small chains filled by hand, with the PCR and max pain worked out by hand |
| Candle builder | tick fixtures covering gaps, out-of-order ticks, minute boundaries |
| Signal engine | table-driven lifecycle tests: fire, lapse, reversal, hysteresis, time cut-offs, expiry-day mode, open-trade interaction |
| Paper trading | every exit path, slippage recording, charges, square-off timer, carrying and settlement, degraded-mode behaviour (entry refused, `after_gap` and `stale` fills), the warning set and cleared as the bias turns |
| Share orders | table-driven fills against the five levels and at a limit others trade past, lots and part sales, charges, short sales and their auction, loans and margin calls, company events, the opening and closing auctions, the evening's work done once however often it runs; property tests that waiting orders never get more between them than was on offer and traded |
| Tick pruning | preview matches deletion; derived tables untouched; prune during live append; vacuum reclaims space; the last-owner rule (a shared row kept until every owner lets go; each app only its own stores; pruning every store equals one prune of everything); instrument files go with their exchange's last ticks of a day, never today's or on the synthetic feed |
| Integration | replay recorded ticks through the full session (fault injection, a recorded live day, a bullion evening) and assert the persisted results; there is no golden-file comparison |
| The database | every package's migrations on an empty file and on an older one, a newer database refused, the two files, finished days moved to day files and read from there, backups; a migration that changes rows already stored names what it does to the day files |
| API | FastAPI test client for REST contracts; WS `hello` and per-second frames; with the sign-in on, every route and socket refuses a stranger; another website's page is refused |
| Frontend | Vitest component tests beside each component (SignalCard states, EvidenceTable, TopBar, StatusBanner, BullionView, …) and store tests, a market's in its module; each app's page (`apps/<app>.test.tsx`: its tabs, rates strip, panels and Admin menu) and its list against the backend app's (`apps/apps.test.ts`); no browser end-to-end suite |
| Bullion | parameters, five-group aggregation (trend, OI, flow, macro, MCX options), the offset queue, the signal gates and lifecycle, short P&L, MCX square-off, ownership on restore, recording and replay |
| Shares | the universe and the search, the list's rules, states and minutes, circuit limits, liveness and gaps, the packed book there and back, recording and replay, the share's own socket |
| Fault injection | replay provider configured to withhold time ranges (`replay_drop`); assert the gap's events, that its minutes fire no signal, and degraded-mode behaviour. The connectors' own tests assert reconnecting and subscribing again, on a stand-in socket, and the repair of a gap runs against faked REST |
| The suite's own rules | tests that read the source: the package boundaries and libraries, no order call in any connector or in the paper trades (§33), the page's types against the API's, the paths and sections the documents cite, the app's code naming nothing it is deployed on (§2.4) |
| The updater | what `deploy/mac/updates.py` writes, against a throwaway repository, read back by the app (§2.6) |
| A release | `deploy/mac/live.sh` itself, on a throwaway home with a small stand-in for the app (on a Mac only): a release that changes the data and does not start, one that hangs or cannot be stopped, the data kept and put back, a build that fails (§2.5) |
| App gates | each lean app (`nse`, `shares`, `bullion`) in an environment of its own packages only (below) |

The full suite runs once, in the full environment, where every package is installed, on up to
eight processes (pytest-xdist): each test makes its own database and app, so none waits for
another. A test of a running app writes to its database on the app's loop
(`testsupport:app.py:on_loop`), as the app does: from its own thread, a write could land inside the
feed's transaction. Then `make check` runs an **app gate** for `nse`, `shares` and `bullion`, and
for `nse,shares` as a list (`scripts/app-gate.sh`, `testsupport:gate.py`; `make gate APP=…` runs
one; `full` has none, as the full run is its test). Each gate runs only what can catch an import of
a package its app leaves out, and no test the full run has already done but the one that starts the
app (a list's gate, in `backend/.venv-nse-shares`, covers all its apps' packages and starts the
list, with the `full` app not installed):

1. `uv sync --package tradedisha-app-<app>` into `backend/.venv-<app>`, with that app's dev
   group (testsupport, pytest, mypy, hypothesis). A list's other apps are added to it one at a
   time: one sync naming several would bring the workspace's own dev group, which holds every app.
   A left-out package, or another app, installed there fails the gate.
2. mypy with the workspace's settings over the app's packages, their tests and the
   testsupport modules those tests reach. Only the app's own sources are on `mypy_path`,
   so an absent package resolves nowhere. Reached helpers are listed as files because mypy
   silences errors in a folder an editable install names.
3. `pytest --collect-only` over the tests of the app's packages and of the app: a module
   importing an absent package fails.
4. The app's smoke test: `create_app` on the synthetic feed loads the app's modules, serves routes
   from its own packages only, names exactly those packages in the startup line, sends a `hello`
   and a market frame, and holds no left-out package in `sys.modules`. A list has no smoke test:
   its gate starts it and checks its name and modules.
5. The app's page: `TRADEDISHA_APP=<app> vite build`, through `appGuard` (a module or
   connector the app leaves out in the bundle fails it).

So that a lean environment can load the shared helpers, `tradedisha-testsupport` depends on core
alone. `app.py` and `apps.py` are core only. A market's or connector's helpers are in a module of
its own (`nse.py`, `shares.py`, `bullion.py`, `macro.py`, `upstox.py`, ...) and import that
package. `FullSettings` (`settings.py`) is for the full app's tests.

What no test can show, because it needs the live feed, is in §34. What an app costs to run is
measured by the benchmark (§12.6), which `make check` does not run.

### 32.1 The tests a change needs

`make test` runs them, for work in progress; `make check` never picks, it runs everything.

The backend's are chosen by `testsupport:affected.py`, in one parallel run (the plugin
`testsupport:also.py` adds its choice to testmon's):

- **By what a test runs.** pytest-testmon records which functions each test runs, and picks the
  tests of those that changed. A test that failed runs again until it passes.
- **By what a file defines** (`testsupport:definitions.py`). testmon does not see a constant, a
  model's field or default, or a route's path that a test uses without running code of that
  file; nor how a function that something registers is called (a route's arguments, whether it
  is `async`), which a test may look at without running it. A changed one adds every test that
  imports its file, directly or through other modules
  (`testsupport:imports.py`). A test that starts an app, by its fixture or by core's loader, counts
  as importing every package of that app, which are loaded by name; a tool that loads whatever is
  installed imports them all.
- **Property tests** run different code each time, as their examples are random. One runs whenever
  a file it imports changes.
- **By what a test reads.** Tests that read the source tree, the documents or the page's types as
  text are listed with the files they read (`READS`; a test checks that none is missing). A change
  to the documents, the page, the scripts or the `Makefile` runs those alone.
- **Any other file runs everything:** SQL, TOML, a lock file. So does the first run.

Both records, testmon's and what each file held at the last finished run, are in
`backend/.testmondata*`, which git ignores and which can be deleted at any time. testmon can also
keep its record on a server (`--tmnet`); that is never used, so nothing leaves the machine.

The page's are `vitest run --changed`: the test files that import a file changed since the last
commit. The test configuration, the packages and a backend app's declaration, which the page's
tests read as text, run them all (`forceRerunTriggers` in `frontend/vite.config.ts`).

### 32.2 Where a test lives

A test lives in the lowest place that can run it, as that decides how many changes run it:

| The test needs | It is in |
|---|---|
| one package, and what that imports | `packages/<name>/tests` |
| a running app, or a market with `trade` | the lean app of its market: `apps/nse/tests`, `apps/shares/tests`, `apps/bullion/tests` |
| two markets at once, or every package | `apps/full/tests` |

- The `client`, `settings` and `mcx_client` fixtures (`testsupport:plugin.py`) start the app whose
  folder the test is in; a test outside `apps/` that asks for one fails. `mcx_client` has MCX
  prices; in the others the MCX markets are empty and a test attaches its own.
- A session without an app around it names its app (`testsupport:session.py:make_session`).
- A book of paper trades is tested in `trade`, from the entry to every way out and a write that
  fails, on signals made by hand (`testsupport:trade_book.py`), with the bank behind it as in the
  app. A market's tests keep what the trade takes from that market: its signal engine, its chain
  and its parameters.
- What a middleware lets through is tested in core before a stand-in app (whose page a request
  came from, `core:tests/test_own_site.py`); an app's tests check only that it is in front of
  the app's routes and sockets.
- What stays in the full app: one market's ticks never reaching another's
  (`backend/apps/full/tests/market/test_side_markets.py`), one bank and one database for every app,
  the order of the modules, and what every package declares: settings, parameter sections, schemas,
  event kinds, routes and the app lists.
- Each app gate checks that its app's tests import nothing the app leaves out.

## 33. Security and safety notes

*Package:* every one.

- **No order code.** There is no order-placement code in any package. The Upstox connector calls
  only its login, market data (quotes, chains, candles, instruments, news, holidays, the FII and
  DII figures, companies' events and margin lists) and the feed's address; order endpoints are not
  implemented. `core:tests/test_no_orders.py` scans every installed connector and the paper trades
  for an order, position or trade call, and holds every Upstox address to a list. The `trade`
  package imports no connector and nothing that reaches a network or starts a program.
- **Credentials.** Upstox's application and tokens are read from the home's `.env` and from SQLite in
  `data/`, both gitignored. The Analytics Token (§13.4) is read-only, is never logged, and reaches
  the page only masked. Every credential a connector reads is masked in the log
  (`core:logs.py:hide_in_log`, §12.1).
- **What leaves the machine.** The app talks to Upstox and, for prices only, cTrader and Coinbase,
  and to nothing else. It starts no program but a copy of itself that writes a finished day's file
  (§8.4): updates are the deployment's (§2.6).
- **Who can reach it.** The backend listens on `127.0.0.1` by default. With the sign-in off it does
  not start on an address other machines can reach, unless `open_bind` says so (§9.7). Where a
  server puts it on the internet, the sign-in (§9.6) closes everything but itself to a stranger.
  With the sign-in on or off, another website's page can open no socket and change nothing (§9.7).
- **What the copies hold.** The books hold the tokens, cTrader's credentials and the users' keys as
  they are, so a backup (§8.3) or any other copy of the database is as secret as the `.env`. The
  users' keys are never logged and never sent to the page.
- cTrader (spot prices, §14.2) is a broker's platform whose API can trade: `ctrader:feed/stream.py`
  can send only the messages in `SENDABLE` (none of them a trading message) to the hosts in
  `DATA_HOSTS`, and tests check both. Its credentials live in `.env` and in SQLite
  (`ctrader_credentials`, §14.1), are never logged, and reach the page only masked.
- Coinbase (world futures, §23.4) can trade too, but the app has no account there: it sends no
  credentials, and can only subscribe to public prices (`coinbase:feed/stream.py:CHANNELS`). Tests
  check its channels and addresses.

## 34. Checks against the live feed

*Package:* every one.

| Item | Checked by | Fallback | Status |
|---|---|---|---|
| Indicator constants (k, bands) | the scorecard over recorded days | tune on recorded days | open: tuned with `nse:tools/score.py` as days accumulate |
| How fast the recorded ticks grow (§8.1, §27.4) | the Storage pane over live days | prune older days; record fewer levels or fewer shares | measured on 28/12/2026, a whole trading day: 3.5 million ticks of 218 shares, 2.2 million of NIFTY's keys and 1.4 million of MCX's and the world's; as day files 82, 35 and 18 MB (§8.4) |
| Whether order flow leads price on these contracts at all | the shadow scorecard (§20.3, §20.4) | keep the minute-close rule; try the alternatives under "Deferred" in enhancements.md | open: the trigger goes live only once at least five live sessions of shadow scores show it is better |
| A trading day on the Analytics Token and its 08:45 start (§13.4), the hourly refresh of the holiday lists (§4.1), a start with Upstox, cTrader and Coinbase together (§6.1), and the fetch of the FII and DII figures (§18.6) | the live app's log and recordings | the daily login; the hand-kept holiday files; the connections that open; the days already stored | seen on the live app on 29/12/2026 and 30/12/2026 |
| Refresh on the expiry week's chart (§17.4), a past expiry's closing chain (§17.5) and the opening OI read again at the open (§5.3) | the running app on a live market | the stored bars; what was recorded of the expiry; the opening OI read at the start | open: built and tested, not yet watched live |
| Paper orders for shares in the opening and closing auctions (§30.5), and their charges, interest and pledge fees (§30.1, §30.4) | the running app; a real contract note | a result the feed did not send is taken from the last likely price; the rates are parameters | open: built and tested, not yet watched live |
| A company event on a share held on its ex-date (§30.2), and a share locked at its circuit limit | the running app on a live market | a correction by hand; an order that waits | open: built and tested, not yet watched live |
| How a short sale that nobody bought back is priced (§30.3) | NSE's own text | the price and the penalty are parameters | open: the rule is from brokers' pages |
| Which world price `world_metal` reads (§23.4), spot or the future | the vote on each over recorded days | `bullion.world_price` | open: spot until the days are compared |
| Time decay and the greeks in NIFTY's signals (§20.5) | replays with `nse:tools/score.py` | both start switched off | open: too few expiry days recorded |
