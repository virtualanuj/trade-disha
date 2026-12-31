# TradeDisha: Implementation Plan

Requirements: [intent.md](intent.md). Design: [spec.md](spec.md). How a signal is worked out:
[signal.md](signal.md). Tables and terms: [dd.md](dd.md). A guided reading of the code:
[developer.md](developer.md). Where the app runs: [deploy.md](deploy.md).

This is the plan to build version 1 from an empty repository: 46 milestones in ten phases. Each
milestone builds only on earlier ones and ends in something that runs. spec.md says what each piece
is; this plan says in which order to build it, how to test it and how to show that it works. What is
built after version 1 follows at the end.

## How to read it

- Each milestone is its goal, then a list: what is built (the packages and the main files, with the
  spec sections that describe them, which list the rest), the tests that prove it, and the demo,
  which is what a person runs and sees.
- Backend paths are written `<package>:<path in the package>`: `nse:engine/signals.py` is
  `backend/packages/nse/src/tradedisha/nse/engine/signals.py`, and `nse:tests/test_signals.py` is
  `backend/packages/nse/tests/test_signals.py`. An app's tests are in `backend/`
  (`apps/nse/tests/`). Page paths are read from `frontend/src/`.
- A test folder is given once, and the bare names after it are in it.

## The stack

As `backend/pyproject.toml`, each package's `pyproject.toml` and `frontend/package.json` have it.

- **Backend**: Python 3.12, managed with uv as one workspace of packages. FastAPI and uvicorn;
  pydantic and pydantic-settings for models and settings; `httpx`, `websockets` and `protobuf` for
  the brokers (`grpcio-tools` in development, to generate the protobuf code); SQLite through the
  standard `sqlite3` module; DuckDB to write and read the day files; `segno` for the sign-in's QR
  code. The indicator maths is plain Python.
- **Backend tools**: pytest with pytest-asyncio, pytest-xdist and pytest-testmon; hypothesis; ruff
  (lint and format); mypy strict with the pydantic plugin; pre-commit.
- **Page**: Vite, React 19 and TypeScript (strict); Zustand for the live stores; plain `fetch` for
  REST; TradingView's `lightweight-charts`; Tailwind v4 with a design-token theme.
- **Page tools**: Vitest with Testing Library and jsdom; ESLint (typescript-eslint strict,
  react-hooks, jsx-a11y) with zero warnings; Prettier.
- **Layout** (spec §2.1): `backend/` (`packages/` and `apps/`), `frontend/`, `config/` (the default
  files a home folder starts with), `scripts/`, `deploy/` (a deployment's own files) and `docs/`.

## What every milestone follows

1. **No real orders, ever.** There is no real-order code path, and none is added, not even behind a
   flag. A connector never gains an order, position or trade call. `core:tests/test_no_orders.py`
   scans each one, and `trade`, from the day it exists.
2. **Tests first for trading logic.** Indicators, signal rules, paper-trade exits and share fills
   are written against tests before the code: table-driven lifecycle tests, and hypothesis property
   tests for score bounds (spec §32).
3. **`make check` is green** (`scripts/check.sh`): ruff, ruff format, mypy, every backend test and
   the page's typecheck, lint, format check and tests; the app gates too from milestone 38.
4. **A demo that runs.** Each milestone ends with the app running and the new thing visible, on the
   synthetic feed unless the demo says otherwise, so that it waits for no market.
5. **One commit per milestone**, named `Milestone N: ...`, made only when the owner confirms. The
   README's "What it does" summary is kept current.
6. **The layering holds**: core ← connectors, core ← trade, core ← shares, core ← macro ← {nse,
   bullion}. Markets never import a connector or each other, nothing imports `trade`, and core
   imports no market. `core:tests/test_boundaries.py` checks it, and the ESLint rule
   `boundaries/folders` checks the page (spec §31).
7. **A test lives in the lowest place that can run it** (spec §32.2): its package, then its market's
   lean app (`backend/apps/nse/tests/`), and `backend/apps/full/tests/` only for two markets at once
   or every package. Helpers two test modules share are in `testsupport`.
8. **Time is injected.** Nothing reads the wall clock for market time: every component takes the
   `MarketClock` (spec §4). Timestamps are epoch milliseconds; market times are IST.
9. **Write, then adopt.** A change is written to the database first and put in memory and on the
   page after (spec §31). A table comes with the milestone that needs it, in a numbered migration of
   the package that owns it (spec §8.1).
10. **Both sides together.** The page's types are a hand-written mirror of the API's schemas and
    frames; a change to one side changes the other in the same milestone (spec §31).
11. **The documents follow.** A behaviour is described in spec.md in the milestone that builds it,
    and a comment in the code cites the spec section, never a milestone.

## The milestones at a glance

| Phase | Milestones | What stands at its end |
|---|---|---|
| 1. Skeleton and core | 1 to 6 | NIFTY's spot and future ticking on the synthetic feed, from the socket to the page, with logs and latency |
| 2. NIFTY on the synthetic feed | 7 to 13 | Parameters, option chain, candles, bias, signals, scorecard, replay and degraded mode |
| 3. Paper trading | 14 to 16 | Paper trades, the bank with charges and payments, hints, carried trades, the Trade page |
| 4. The live market | 17 to 21 | Upstox's login and socket, backfill, a new day, holidays, the pre-open, headlines, the chain's other expiries |
| 5. Macro and bullion | 22 to 28 | The macro votes, GIFT Nifty and the institutions, four MCX contracts with bias, signals and trades, MCX options, world prices, the scoring tools |
| 6. Shares | 29 to 34 | The Equity tab, watchlists, orders and lots, auctions, company events, short sales, margin funding, portfolio, tax report |
| 7. Storage | 35 to 37 | Tick pruning, the books' backup, earlier days in day files |
| 8. Apps and releases | 38 to 40 | Lean apps and their gates, bundles, releases, updates from the page, trials |
| 9. Safety | 41 to 42 | The day's disclaimer, signing in, other websites refused |
| 10. Quality | 43 to 46 | Performance, test selection, the benchmark, the version 1 checks |

## Phase 1. The suite's skeleton and core

### Milestone 1. A repository, its gates and an app that starts

**Goal.** An empty app that starts, serves a page and passes every gate.

- `backend/pyproject.toml`: the uv workspace's root, the `dev` group, the tools' settings
  (spec §2.1).
- The `core` package, with `tradedisha` a namespace that has no `__init__.py`: `core:main.py`
  (`create_app`, `run`), `core:api/health.py`, `core:api/deps.py`, `core:app_state.py`.
- The full app's declaration, `backend/apps/full/` (`core:apps.py:AppDeclaration`), and the
  `testsupport` package with its pytest plugin (`testsupport:plugin.py`).
- `frontend/`: Vite, React, TypeScript, Tailwind, ESLint, Prettier and Vitest
  (`frontend/vite.config.ts`, `frontend/eslint.config.js`); `main.tsx` and `core/App.tsx`.
- `Makefile` (`setup`, `backend`, `frontend`, `dev`, `check`), `scripts/check.sh`,
  `.pre-commit-config.yaml`, `LICENSE`.
- **Tests.** The standing ones: in `core:tests/` `test_boundaries.py`, `test_no_orders.py`,
  `test_typed_tests.py`; the health route answers.
- **Demo.** `make setup`, then `make dev`: the page at http://localhost:5173 shows the app's name
  and that the backend answers. `make check` is green.

### Milestone 2. Settings and the database

**Goal.** One typed settings object, and one connection over two files of tables the packages own.

- `core:config.py:CoreSettings` and `core:appsettings.py`: the app's settings are of a class
  composed from its packages' models, read from the home folder's `.env`, then `.env.<app>`, then
  the real environment; the home is `TRADEDISHA_HOME` (spec §3.1).
- `core:tools/env_example.py` (`make env-example`): `.env.example` from the models' docstrings.
- `core:store/db.py` (spec §8.1): `connect` opens the books (`db_path`) and attaches the recorded
  file beside it as `recorded`, in autocommit mode with WAL; `transaction`, `read_only`,
  `database_files`, `schema_of`.
- Schemas per package: numbered files (`core:store/migrations/`) registered in the
  `tradedisha.schemas` entry points, core's first, tracked in `schema_versions`.
- **Tests.** `core:tests/test_config.py`, `apps/full/tests/test_settings.py` (the layers of `.env`,
  unread keys, `.env.example` is current), in `core:tests/store/` `test_db.py`, `test_two_files.py`,
  `test_recorded_file_lost.py`, `apps/full/tests/test_schema.py`.
- **Demo.** Start the app in an empty home: `data/tradedisha.sqlite` and
  `data/tradedisha.recorded.sqlite` appear, and a second start changes nothing.

### Milestone 3. Modules, apps and the market's clock

**Goal.** The seam through which core knows a market, and the first market's hours behind it.

- `core:clock.py`: `MarketClock` (`pre_open | live | closed | holiday`), the `DrivenClock` a replay
  advances, `MarketCalendar`, `epoch_ms_now()` for wall-clock stamps (spec §4).
  `core:market/days.py:MarketDays` makes an exchange's calendar (spec §4.1).
- `core:modules.py`: `AppModule` in the `tradedisha.modules` entry points, and `select_app` and
  `app_modules`, which turn `TRADEDISHA_APP` into an ordered list of modules (spec §2.2).
- The `nse` package begun: `nse:module.py`, `nse:config.py` (its hours and
  `config/nse/nse-holidays.txt`); the `macro` package it requires, empty for now
  (`macro:module.py`). The lean app `backend/apps/nse/`, where NSE's app-level tests live.
- `core:main.py:build_state` constructs every long-lived object once on `app.state.td`.
- The same seam on the page: `core/lib/modules.ts` (`FrontendModule`, `FrontendConnector`,
  `AppDefinition`, `MarketContribution`), `modules/nse/module.ts`, `apps/full.ts`, `apps/nse.ts`,
  and `@app/modules` in `frontend/vite.config.ts` (spec §10.4).
- **Tests.** `core:tests/test_clock.py` (each boundary, holidays, special sessions),
  `core:tests/market/test_days.py`, `core:tests/test_modules.py`,
  `apps/full/tests/test_app_selection.py`; `apps/apps.test.ts` (against `backend/apps`).
- **Demo.** `/api/health` shows the app's modules and NSE's status by the clock. Write today's date
  in the holidays file and start again: the status is `holiday`.

### Milestone 4. The session, connections and the synthetic feed

**Goal.** Ticks flow from a stream through one bus into the database, with no broker.

- `core:feed/provider.py` (`MarketDataProvider`, `Tick`) and the capability protocols a market takes
  in place of a broker (`core:connections/sources.py`) (spec §6.1).
- `core:connections/connector.py:ConnectorDeclaration` (the `tradedisha.connectors` entry points)
  and `core:connections/hub.py:ConnectionHub`: roles (`exchange_feed`, `spot_metals`,
  `metal_futures`) bound to connections, keys counted per owner, one pump per stream onto the bus,
  health per connection. `core:feed/reconnect.py` (spec §6.4).
- `core:connections/stand_in.py` and `core:feed/synthetic.py`: a seeded random walk per
  `SyntheticUniverse`, one stand-in on `exchange_feed` (spec §6.2).
- `core:feed/bus.py:TickBus`, `core:store/ticks.py:TickStore` (batched writes, spec §5.1),
  `core:events.py:EventBus` for low-rate changes, listener lists for the hot path (spec §1.1).
- `core:market/session.py:Session`: owns the hub, builds each market's `MarketPart` in the app's
  order and drives them; `start()` is idempotent within a day, `fresh()` is a new day's.
- `core:instruments/`, `nse:instruments/synthetic_master.py`, `nse:instruments/resolve.py` and
  `nse:market/part.py:NseMarket`, for now with the spot and the near future alone (spec §16.2).
- **Tests.** `core:tests/test_connections.py`, in `core:tests/feed/` `test_reconnect.py`,
  `test_synthetic_universes.py`, `core:tests/store/test_ticks.py`,
  `core:tests/instruments/test_synthetic_instruments.py`, `nse:tests/feed/test_providers.py`,
  `nse:tests/instruments/test_resolve.py`.
- **Demo.** Start the app: the `ticks` table grows, `/api/instruments` names NIFTY's contracts, and
  `/api/health` shows `exchange_feed` connected with its key count.

### Milestone 5. The API, the socket and the page's frame

**Goal.** Live state reaches the browser on one WebSocket and shows without polling.

- `core:api/ws.py:WsHub` and `core:api/frames.py:FrameSource`: the `hello` that replaces all live
  state, throttled frames, `pong`, and a page dropped when it falls 64 frames behind (spec §9.2).
  Every frame carries `t_src`, `t_in`, `t_out`.
- `core:api/schemas.py`; `core:api/invalid.py`, the 422 that says what is wrong; every route
  `async def` (spec §9.1). `core:api/page.py` serves the built page when `serve_frontend` is set.
- The page's data flow (spec §10.4): `core/api/ws.ts:MarketSocket`, `core/lib/frameBatch.ts`,
  `core/state/store.ts`, `core/api/client.ts`, `core/api/types.ts`, `core/lib/marketClock.ts`.
- The page's frame (spec §10.1 to §10.3): `TopBar`, `StatusBanner`, `IndexTabs`, `PanelFrame`,
  `SidePanel`, `RightColumn`, `Divider`, `Drawer`, `AdminMenu`, `Footer`; two themes
  (`core/theme/useTheme.ts`); `core/lib/view.ts` (routing by the URL hash), `core/lib/usePref.ts`.
- NIFTY's tab: `nse:api/instruments.py`, `nse:api/frames.py` (`tick`), `modules/nse/store.ts`,
  `NseLive` and `IndexTiles` with the spot and the future.
- **Tests.** `core:tests/test_page.py`, in `apps/nse/tests/` `test_ws.py`, `test_health.py`;
  `core/api/ws.test.ts`, `core/lib/frameBatch.test.ts`, `core/state/store.test.ts`,
  `modules/nse/store.test.ts`, and a test beside each component.
- **Demo.** NIFTY's tab shows spot and future ticking, and the top bar the market, the clock and the
  feed's tick age. Stop the backend: the banner says so. Start it: the page reconnects by itself.

### Milestone 6. Logs, feed events, latency and the Live Feeds drawer

**Goal.** What the app did, how fast it was and what the feed sent can all be read in the app.

- `core:logs.py`: one rotating JSON-lines file per app, each record with `app` and `pkg`, secrets
  masked, and the startup line; `core:store/feed_events.py` (`EventKind`, declared by the package
  that writes it); `core:api/logs.py`; `LogsDrawer` (spec §12.1).
- `core:metrics/latency.py` and `core:api/metrics.py`: the hops, their budget and per-minute
  summaries; `core/lib/latency.ts`, `core/lib/latencyHops.ts`, `LatencyDrawer` and the `?debug=1`
  overlay (`DebugOverlay`) (spec §12.2, §12.5).
- `core:api/raw.py:RawTap` on `/ws/raw`, a socket open only while its tab shows (spec §9.3);
  `core/api/rawFeed.ts`, `core/lib/frameLog.ts`, `core/components/LiveFeeds/` and the page `#feeds`.
- **Tests.** In `core:tests/` `test_logs.py`, `test_feed_events.py`, `test_latency.py`,
  `test_raw.py`, `apps/full/tests/test_startup.py`; `core/lib/latency.test.ts`,
  `core/lib/frameLog.test.ts`, the drawers' own tests.
- **Demo.** Admin → Logs shows the line `starting app=...` and filters by package; Admin → Latency
  shows each hop's p50, p95 and p99 against its budget; Admin → Live Feeds shows raw ticks.

## Phase 2. NIFTY on the synthetic feed

### Milestone 7. Parameters in versions and the Config drawer

**Goal.** Everything that will shape a bias or a signal is edited in the app and kept as versions.

- `core:parameters/model.py` (`ParameterSet`, `CoreParams`), `core:parameters/service.py`,
  `core:store/config_versions.py`: numbered, tagged versions with every section by name; the highest
  is in force, none is rewritten, and a revert is a new version (spec §3.2).
- A section per module (`AppModule.params`, a `ParamSection`): `nse:parameters.py:NseParams` with
  its guide, begun with the groups the next two milestones read. `config/<section>/params.toml` only
  seeds it.
- `core:parameters/schema.py:describe()` and `core:parameters/guide.py`: the editor's fields, each
  with its help; the `/api/parameters` routes in `core:api/analysis.py`.
- `ConfigDrawer`, `ConfigVersionChip`; the `parameters` frame. Components take their section as a
  callable, so a save applies without a restart.
- **Tests.** `core:tests/test_parameters.py`, `nse:tests/test_parameters.py`,
  `apps/nse/tests/test_config_api.py`, `apps/full/tests/test_param_sections.py` (every field has a
  guide entry, and each TOML holds the defaults); `ConfigDrawer.test.tsx`.
- **Demo.** Admin → Config: change the strikes each side of the money, save with a tag, see a new
  version in force, then revert and see a third. A value out of range is refused at its field.

### Milestone 8. The option chain

**Goal.** NIFTY's option chain on screen, re-centring as the index moves.

- The nearest expiry and the strike window in `nse:instruments/resolve.py` (spec §16.2).
- `nse:market/chain_manager.py:ChainManager`: the strike at the money, the window, `WindowChanged`,
  queued subscription changes (spec §17.1, §17.2).
- `nse:market/chain.py:ChainState` with PCR, max pain and build-up classes (spec §18.1);
  `nse:store/chain.py` writes `chain_minutes`.
- `core:indicators/greeks.py`: delta worked out when the feed has none (spec §18.2).
- `nse:api/chain.py` and the `chain` frame; `OptionChain` with its OI and Greeks views (spec §21.1,
  §21.2).
- **Tests.** In `nse:tests/market/` `test_chain.py` (hand-checked PCR and max pain),
  `test_chain_manager.py`, `core:tests/indicators/test_greeks.py`; `OptionChain.test.tsx`.
- **Demo.** The right column shows the chain with the strike at the money marked, OI, its change, IV
  and last prices. With `TRADEDISHA_SYNTHETIC_TREND_PER_TICK` set, the window re-centres as the
  index walks; a wider window saved in Config shows at the next tick.

### Milestone 9. Candles, the price chart and the day's statistics

**Goal.** One-minute candles built from ticks, charted with their lines at four intervals.

- `core:market/candles.py:CandleBuilder`: a minute's bar closed by the exchange's timestamp with a
  wall-clock fallback, carried forward through a quiet minute, with buyers' and sellers' volume
  (spec §5.2).
- `core:indicators/series.py` (EMA, VWAP, supertrend) and `core:indicators/chart.py`
  (`overlay_series`); `core:market/chart_bars.py:ChartBars`, the 10 s, 30 s and 5 m bars and the
  open bar.
- `nse:market/stats.py:IndexStats` (spec §18.3).
- `nse:api/candles.py`, `nse:api/stats.py`, `/api/chart` in `core:api/analysis.py`; the frames
  `candle`, `stats`, `chart_bar`, `chart_forming`.
- `PriceChart`, `ChartSide`, `ChartIntervals`, `core/lib/chartSeries.ts`, `core/lib/netVolume.ts`;
  the Details block of `IndexTiles`.
- **Tests.** In `core:tests/market/` `test_candles.py` (gaps, late ticks, minute boundaries),
  `test_chart_bars.py`, `core:tests/indicators/test_series.py`, `nse:tests/market/test_stats.py`, in
  `apps/nse/tests/` `test_chart_api.py`, `test_net_volume.py`; `PriceChart.test.tsx`.
- **Demo.** The chart draws candles with their lines and net volume, moves with the price, and
  switches between 10 s, 30 s, 1 m and 5 m. Details shows the day's figures.

### Milestone 10. Indicators and the bias

**Goal.** A bullish or bearish bias at each minute close, with every vote shown.

- The foundations: `core:engine/evidence.py` (`IndicatorResult`, clamped to -1 to +1, with its
  quality and note; spec §7.1), `core:engine/aggregator.py` (group means, weights, strength, label;
  spec §7.2), `core:engine/bias_common.py`.
- Pure indicators: the trend group in `core:indicators/trend.py` (spec §19.1), the OI group in
  `nse:indicators/oi.py` (spec §19.2), the premium group in `nse:indicators/premium.py`
  (spec §19.3).
- `nse:engine/bias.py:BiasEngine` and `nse:engine/evidence.py`: run at each minute close, the OI
  group halved on expiry day, each bias stored with its breakdown in `bias_minutes`.
- Factor switches: each section's `factors`, flipped one at a time through
  `ParameterService.set_factor`, each flip its own version.
- `BiasMeter`, `BiasBar`, `ChartBias`, `EvidenceTable`, `FactorSwitch`, `core/lib/factors.ts`; the
  `bias` frame.
- **Tests.** Written first. `nse:tests/indicators/test_indicators.py` (known answers on built
  series, property tests for the bounds), `nse:tests/test_bias_engine.py`, in `apps/nse/tests/`
  `test_factors.py`, `test_bias_points.py`, `apps/full/tests/market/test_session_order.py` (a
  minute's bias reads that minute's chain); `EvidenceTable.test.tsx`.
- **Demo.** Market view shows the meter and the evidence by group. Switch a factor off in Config →
  Factors: the next minute's bias leaves it out.

### Milestone 11. The signal engine

**Goal.** Buy-call and buy-put signals with entry, target and stop, and a clear life.

- `core:engine/signal_common.py`: the `Signal`, its states and the `signals` table (spec §7.3); the
  entry range (spec §7.4).
- `nse:engine/signals.py:SignalEngine`: the state machine per index, its gates, hours and
  hysteresis, one active signal at a time (spec §20.1). Each signal stores the `config_version` it
  fired under.
- Target and stop: `core:indicators/levels.py` (the ATR), turned into premium through delta, the
  expiry-day rule, the exchange's tick, and a waiting signal's live levels in the `signal_live`
  frame (spec §20.2).
- `core:api/signals.py`, `nse:api/signals.py`; `SignalCard`, `SignalHistory`,
  `core/lib/signalBias.ts`.
- **Tests.** Written first. `nse:tests/test_signals.py` (table-driven: fire, lapse, reversal,
  hysteresis, cut-offs, expiry day), `core:tests/test_signal_common.py`,
  `core:tests/indicators/test_levels.py`, `nse:tests/test_live_levels.py`,
  `apps/nse/tests/test_level_rounding.py`; `SignalCard.test.tsx` for each state.
- **Demo.** With a synthetic trend set, a signal appears on the card with its option, levels and
  reasons, then lapses or reverses; Signals today lists it with how it ended.

### Milestone 12. Order flow, outcomes and the shadow engine

**Goal.** Every signal is scored by what its option did next, under both entry rules.

- `nse:market/flow.py:FlowTracker`: the futures' book, their trades and the options' flow, each from
  -1 to +1 (spec §18.4); the `flow` frame and `FlowLine`.
- `nse:engine/outcomes.py:OutcomeTracker`: target, stop, neither or open over the outcome horizon,
  for every signal whatever became of it; `/api/signals/scorecard` (spec §20.3).
- The second entry rule, `trigger`, and the shadow `SignalEngine` that runs the rule not in force
  (spec §20.4); signals above the entry ceiling, recorded and never offered (spec §7.4).
- Gamma and time decay in the rules, both switched off by default (spec §20.5).
- **Tests.** `nse:tests/market/test_flow.py`, in `nse:tests/` `test_outcomes.py`,
  `test_greek_levels.py`, the trigger and shadow cases in `test_signals.py`,
  `apps/nse/tests/test_scorecard_api.py`; `SignalHistory.test.tsx`.
- **Demo.** After a stretch on the synthetic feed, Signals today shows how many signals reached
  target or stop first, for the live rule and for the shadow rule.

### Milestone 13. Replay and degraded mode

**Goal.** A recorded day runs again as it did, and a silent feed stops signals safely.

- `core:feed/replay.py`: the day's ticks in order at `replay_speed`, the driven clock set from each,
  `replay_from`, and `replay_drop` to withhold ranges (spec §6.3). A replay records none.
- `core:market/gap_watch.py:GapWatch`: each market judged on its own ticks against its own hours, an
  outage's start and end written as feed events (spec §4.2).
- Degraded mode (spec §4): no signal fires, and `StatusBanner` and `core/lib/liveness.ts` say why.
  The minutes a gap left fire nothing (spec §20.1).
- **Tests.** In `core:tests/market/` `test_gap_watch.py`, `test_drop_ranges.py`, in
  `apps/nse/tests/market/` `test_session_faults.py` (an outage and a re-centre),
  `test_session_hours.py`.
- **Demo.** Record an hour on the synthetic feed, then start on it with
  `TRADEDISHA_FEED_PROVIDER=replay`, `TRADEDISHA_REPLAY_SPEED=20` and
  `TRADEDISHA_ENFORCE_SIGNAL_HOURS=false` (the hour may be outside NSE's): the page shows the
  recorded clock, and the bias and the signals come round again. With `TRADEDISHA_REPLAY_DROP` set
  to a range, the banner says prices are not updating in it and no signal fires.

## Phase 3. Paper trading

### Milestone 14. Paper trades behind the seam

**Goal.** A signal can be paper-traded, and followed tick by tick to its exit.

- The seam in core (`core:engine/trading.py`): `Trading`, `BookSpec`, `TradeRules`, `TradeBook`, and
  `NoTrades` for an app without the feature (spec §28). NIFTY's rules, `nse:engine/trade_rules.py`.
- The `trade` package, listed in an app's `features` (`trade:module.py`): `trade:desk.py`,
  `trade:trades.py:PaperTradeManager`, `trade:paper_trade.py`, `trade:trade_store.py`,
  `trade:api/trades.py`, `trade:api/frames.py`.
- The lifecycle (spec §28.1): opened by the trader only, at the ask; closed at target, stop, the
  square-off or by hand, at the bid; opened by hand too; restored after a restart; the contract kept
  on the feed. P&L (spec §28.2). Open trades never block signals (spec §28.4).
- `modules/trade/module.ts` with its `TradingContribution`, `modules/trade/store.ts`,
  `modules/trade/api.ts`, `OpenTrades`, `SignalActions`, `TradeTicket`, `LevelsEditor`, `TradeLive`;
  core and the markets reach them only through `useTrading()` and `useTicket()` (spec §10.4).
- **Tests.** Written first. In `trade:tests/` `test_trades.py` and `test_book.py` on signals made by
  hand (`testsupport:trade_book.py:BookHarness`): every exit path, a restart, a write that fails. In
  `apps/nse/tests/` `test_paper.py`, `test_manual_trades.py`, `test_trade_seam.py` (without `trade`
  the signals still fire); `modules/trade/module.test.ts`.
- **Demo.** Take a signal from the card, watch the open trade's P&L move, and see it close at its
  target or stop. Open one by hand from the chain, move its stop, close it.

### Milestone 15. The paper bank, charges and payments

**Goal.** One paper bank account funds every trade, with the charges a real order would pay.

- `trade:bank.py:PaperBank` and `trade:statement.py`: the balance, what is held and free, and a
  statement with running figures (spec §29.1).
- `trade:charges.py` (spec §29.2) and `trade:parameters.py:TradeParams`; `trade:payments.py`: when
  money leaves and arrives (spec §29.3); `trade:trade_stats.py` (spec §28.3).
- `Bank`, `BankStatement` (`#bank`), `Charges`, `LevelPnl`, `TradeSummary`; the `bank` frame.
- **Tests.** In `trade:tests/` `test_bank.py`, `test_charges.py`, `test_payments.py`,
  `test_trade_summary.py`, in `apps/nse/tests/` `test_bank.py`, `test_trade_charges.py`;
  `BankStatement.test.tsx`.
- **Demo.** Raise the opening balance in Config: the statement shows a deposit. Take a trade and
  close it: the premium and charges leave at once, the sale money is due the next working day.

### Milestone 16. Hints, carried trades and the Trade page

**Goal.** Advice on each open trade, trades held overnight, and a page to study them all.

- `trade:hints.py:trade_hint`, a pure function: Book profit, Cut loss or Hold, with its reason
  (spec §28.5); `TradeHint`.
- Carried trades (spec §28.7): the product, `INTRADAY` or `CARRY`, switched while open (`Product`);
  an option's expiry; `trade:settlement.py` and `PaperTradeManager._settle_up`, which does what
  falls due day by day, once, and at a start for the days missed.
- A trade's chart (spec §28.6): `trade:api/trade_path.py`, `TradeChart`, `TradeChartButton`.
- One day's trades and cash (spec §28.8) and the Trade page (`#trades`, `#analytics`): `TradePage`,
  `TradeLog`, `TradeFilters`, `TradeAnalytics`, `TradeDay`.
- **Tests.** In `trade:tests/` `test_hints.py`, `test_settlement.py`, `test_trade_path.py`, in
  `apps/nse/tests/` `test_carry_options.py`, `test_trade_hints.py`, `test_trade_day.py`;
  `TradePage.test.tsx`, `modules/trade/lib/tradeStats.test.ts`.
- **Demo.** Each open trade shows its hint. Open two, switch one to Carry and start the app again
  the next day: the carried one is still open, the other was squared off on its own day, and the
  Trade page shows both with their charts.

## Phase 4. The live market

From here a demo may need a broker account. No test does: they fake Upstox's REST with
`testsupport:upstox.py:upstox_rest`.

### Milestone 17. Upstox: the login, the instruments and the live socket

**Goal.** NIFTY's real prices on the page, after one token is pasted.

- The `upstox` connector with its `ConnectorDeclaration` (`upstox:connector.py`,
  `upstox:connection.py`, `upstox:rest.py`, `upstox:config.py`), bound to `exchange_feed`
  (spec §13).
- Two logins (`upstox:auth.py`): the year-long, read-only Analytics Token, the default, and the
  daily OAuth login (spec §13.1, §13.4). A start with no valid token comes up without a feed, and
  the login starts the session (`AppState.start_session`).
- `upstox:instruments/master.py`: the day's public instrument files, kept for a replay (spec §16.1).
- `upstox:feed/client.py`: the socket in `full` mode, protobuf decoded to `Tick`
  (`upstox:feed/proto/` is generated), reconnect and re-subscribe, the two-socket limit reported as
  `limited` (spec §13.2).
- `upstox:api/auth.py`, `upstox:api/admin.py` (spec §13.3); `connectors/upstox/index.ts`,
  `UpstoxAccount`, `UpstoxDrawer`.
- **Tests.** In `upstox:tests/auth/` `test_auth.py`, `test_login_method.py`,
  `upstox:tests/test_rest.py`, `upstox:tests/feed/test_upstox.py`,
  `nse:tests/instruments/test_upstox_master.py`, `apps/nse/tests/test_upstox_login.py`;
  `UpstoxDrawer.test.tsx`.
- **Demo.** In market hours, with `TRADEDISHA_FEED_PROVIDER=upstox`, paste an Analytics Token in
  Admin → Upstox: the drawer shows it masked, and NIFTY's spot, future and chain start to tick.

### Milestone 18. A late start, an outage and a new day

**Goal.** A full trading day on the live feed, started at any hour, across a gap, day after day.

- Late start (spec §5.3): `upstox:market/backfill.py` gives today's candles, the year's range and
  the chain's opening OI before the feed connects.
- `core:market/gap_backfill.py` puts back the minutes a gap missed.
- A new day: `core:main.py:watch_new_day` starts the day's session from 08:45 IST on the Analytics
  Token, a login on a later day does the same, and the page's hub follows (`SessionReplaced`).
- **Tests.** `nse:tests/market/test_backfill.py`, `core:tests/market/test_gap_backfill.py`,
  `apps/nse/tests/market/test_session_gap_backfill.py`, `apps/nse/tests/test_session_renewal.py`,
  `apps/nse/tests/market/test_session_replay_live.py` (a recorded live day).
- **Demo.** Start in the middle of a session: the chart has the morning's candles and the bias is
  not warming. Pull the network for a minute: the banner shows the outage, then its minutes are
  filled.

### Milestone 19. Holidays and the pre-open

**Goal.** The clock follows the exchange's calendar, and a price before the open says what it is.

- The broker's holiday list (`MarketDaySource`, `upstox:market/holidays.py`) into `market_days`,
  asked for before each start and then hourly (`AppState.refresh_market_days`, spec §4.1).
- The pre-open (spec §18.7): `nse:market/pre_open.py:PreOpen` and `PreOpenNote`.
- **Tests.** `upstox:tests/market/test_market_days.py`, `nse:tests/market/test_pre_open.py`,
  `apps/nse/tests/market/test_session_pre_open.py`; `PreOpenNote.test.tsx`.
- **Demo.** Between 09:00 and 09:15 the spot's card says its price is an estimate of the open and
  shows the gap on the previous close; for half an hour after the open it says how the day opened.

### Milestone 20. Headlines and the market-wide quotes

**Goal.** What is moving the market, beside NIFTY's sectors, SENSEX and India VIX.

- Headlines (spec §11): `core:market/news.py:NewsService` polls the exchange connection's
  `NewsSource` while the login is valid; `core:api/news.py`; the `news` frame; `Headlines`; the
  stocks from `config/core/news-stocks.txt`. Display only, nothing stored.
- India VIX, SENSEX and the sector indices of `nse:config.py` on the feed (spec §18.3); each
  module's quotes in the `quotes` frame and `core:api/quotes.py`.
- `RatesStrip` and `TabTickers` (`core/lib/rates.ts`, `core/lib/tickers.ts`); the Sectors block of
  `IndexTiles` (spec §10.2, §21.2).
- **Tests.** `core:tests/market/test_news.py`, `upstox:tests/feed/test_news.py`,
  `apps/nse/tests/market/test_quotes.py`; `Headlines.test.tsx`, `core/lib/rates.test.ts`,
  `TabTickers.test.tsx`.
- **Demo.** The strip under the top bar shows NIFTY and SENSEX with their change, the index's card
  its ten sectors, and the Headlines panel fills and marks what arrived since it was last read.

### Milestone 21. The chain's other expiries

**Goal.** The next expiry live, an expiry's week charted, and a past expiry as it closed.

- A page's own socket (spec §9.4): `core:api/sockets.py:serve_while_open` and
  `core/api/ownSocket.ts`.
- The next expiry's chain on `/ws/next-chain/{index}` (spec §17.3): `nse:market/next_expiry.py`,
  `nse:api/next_chain.py`, `modules/nse/nextChainFeed.ts`, `ExpirySelect`.
- The expiry week's chart, fetched only when asked (spec §17.4):
  `nse:market/option_chart.py:OptionCharts`, `nse:store/option_chart.py`, `nse:api/option_chart.py`,
  `OptionWeek`.
- A past expiry's closing chain (spec §17.5): `nse:market/past_chain.py:PastChains`,
  `nse:store/past_chain.py`, `nse:api/past_chain.py`, `modules/nse/usePastChain.ts`.
- **Tests.** In `nse:tests/market/` `test_option_chart.py`, `test_past_chain.py`,
  `upstox:tests/market/test_expired_options.py`, in `apps/nse/tests/` `test_next_chain.py`,
  `test_option_chart_api.py`, `test_past_chain_api.py`; `modules/nse/nextChainFeed.test.ts`,
  `OptionWeek.test.tsx`.
- **Demo.** Pick the next expiry in the option chain: it ticks while shown, and its keys leave the
  feed when the panel goes back. With a login, pick a past one: the chain shows as it closed, and
  the chart button draws its week.

## Phase 5. Macro and bullion

### Milestone 22. Macro

**Goal.** The rupee, crude and gold vote in the bias with a small weight.

- `macro:market/part.py:MacroMarket`, `macro:market/tracker.py:MacroTracker` (USD/INR, MCX crude,
  the MCX gold and silver near futures, with candles of its own), `macro:config.py` (MCX's hours and
  `config/macro/mcx-holidays.txt`, for `mcx_clock`), `macro:instruments/synthetic_master.py`
  (spec §15.1).
- `macro:indicators/votes.py`: each reading the instrument's move over a window, `warming` with too
  few closes or an old price (spec §15.2); `macro:parameters.py` and a `macro` group in NIFTY's
  section, carved out of the other three's weights.
- Side markets: their keys go to `bullion_ticks`, never to the index's candles, its liveness or
  `ticks` (`Session.is_side_market`, spec §5.1).
- **Tests.** `macro:tests/indicators/test_macro.py`, `macro:tests/market/test_tracker.py`,
  `macro:tests/test_evidence_info.py`, `apps/nse/tests/market/test_macro.py`.
- **Demo.** NIFTY's evidence has a Macro group with the rupee, crude and gold rows, each with its
  move and its vote, and silver shown without one.

### Milestone 23. GIFT Nifty and the institutions

**Goal.** The bias reads what happened while NSE was shut.

- GIFT Nifty (spec §18.5, §19.4): `nse:market/gift.py:GiftNifty` over REST once NSE is open, stored
  per day (`nse:store/gift.py`); `nse:indicators/gift.py:gift_gap`, a vote that fades after the
  open; its move beside the spot's in the pre-open.
- FII and DII figures (spec §18.6, §19.5): `core:market/institutions.py`,
  `upstox:market/institutions.py`, `nse:market/institutions.py`, `nse:store/institutions.py`,
  `nse:indicators/institutions.py`. Both votes start switched off.
- **Tests.** `nse:tests/market/test_gift.py`, `nse:tests/indicators/test_gift.py`,
  `upstox:tests/market/test_institutions.py`, `nse:tests/market/test_institutions.py`,
  `nse:tests/indicators/test_institutions.py`.
- **Demo.** On a trading day the Macro group gains the GIFT Nifty gap, whose vote is gone half an
  hour after the open, and the two institution rows with the figures of the trading day before.

### Milestone 24. Bullion: the contracts, the tracker and the MCX tabs

**Goal.** GOLD, GOLDM, SILVER and SILVERM live on tabs of their own, on MCX's hours.

- The `bullion` package with its `AppModule` (`bullion:module.py`) and settings
  (`bullion:config.py`; it has no tables of its own); the lean app `backend/apps/bullion/` and
  `apps/bullion.ts`.
- `bullion:market/tracker.py:BullionTracker`: the four contracts (`MARKETS`), each with its own
  candles, order book by the minute and year's range, rebuilt after a restart (spec §22.1);
  `bullion:instruments/synthetic_master.py`.
- `bullion:market/part.py:BullionMarket`: loading that fails soft beside the index, MCX's liveness
  and gap watch, recording and replay (spec §22.2).
- `bullion:api/snapshot.py`, `bullion:api/frames.py` (spec §26.1); `modules/bullion/module.ts`,
  `modules/bullion/store.ts` (`METAL_TABS`), `BullionLive`, `BullionView`, `ChartSessions`, the
  banner and pill of an MCX tab (spec §26.2).
- **Tests.** In `bullion:tests/market/` `test_tracker.py`, `test_restore.py`,
  `upstox:tests/instruments/test_mcx_futures.py`, in `apps/bullion/tests/market/` `test_bullion.py`,
  `test_synthetic_mcx.py`, `apps/bullion/tests/test_bullion_api.py`,
  `apps/full/tests/market/test_side_markets.py`; `BullionView.test.tsx`, `apps/bullion.test.tsx`.
- **Demo.** The MCX group has four tabs, each with its card and chart ticking. With
  `TRADEDISHA_ENFORCE_SIGNAL_HOURS=true`, after 15:30 NIFTY's tab says its market is closed while
  the MCX tabs go on.

### Milestone 25. Bullion's bias, signals and trades

**Goal.** Each contract has its own bias, long and short signals and paper trades.

- `bullion:engine/bias.py:BullionBiasEngine` and `bullion:parameters.py:BullionParams`: the trend,
  futures OI, order flow and macro groups (`bullion:indicators/futures.py`; the other metal's trend
  in `bullion:indicators/metals.py`) (spec §24).
- `bullion:engine/desk.py:BullionDesk`: each minute close queued and worked out
  `eval_offset_seconds` later on the MCX clock; `bullion:engine/signals.py` raises `BUY_FUT` and
  `SELL_FUT` on the near future, with ATR levels (spec §25).
- The pause around US data releases: `bullion:market/us_events.py`, from
  `config/bullion/us-events.txt`.
- A book of its own, `bullion:engine/trade_rules.py`: margin per metal, short P&L, MCX's square-off,
  carried futures settled each evening, the margin call and the delivery period (spec §28.7, §29.3).
- `bullion:api/signals.py`; the Signal, Market view, trades and history panels on the MCX tabs.
- **Tests.** Written first. In `bullion:tests/` `test_bias.py`, `test_signals.py`,
  `test_bullion_atr_levels.py`, `bullion:tests/indicators/test_futures.py`,
  `bullion:tests/market/test_us_events.py`, in `apps/bullion/tests/` `test_bullion_trades.py`,
  `test_bullion_minis.py`, `test_carry_futures.py`,
  `apps/bullion/tests/market/test_replay_minutes.py`, `apps/full/tests/test_bullion_trades.py` .
- **Demo.** A GOLD tab shows its bias and evidence, then a sell signal on the future; taken, its P&L
  rises as the price falls. Put a release a few minutes ahead in the US events file and start again:
  signals pause around it and the card says why.

### Milestone 26. MCX options

**Goal.** Gold's and silver's option chains, shown and read as evidence.

- `bullion:market/chain.py`: each metal's chain on its own underlying future and expiry, re-centred
  on that future; the minis read their metal's (spec §23.1).
- `bullion:indicators/options.py`: the options group of the bullion bias (spec §24).
- `bullion:api/chain.py`, the `bullion_chain` frame, `BullionOptions`.
- **Tests.** `bullion:tests/market/test_bullion_chain.py`,
  `bullion:tests/indicators/test_bullion_options.py`, `bullion:tests/test_options_bias.py`,
  `upstox:tests/instruments/test_mcx_options.py`, `apps/bullion/tests/test_bullion_options.py`,
  `apps/bullion/tests/market/test_bullion_options_session.py`; `BullionOptions.test.tsx`.
- **Demo.** On a GOLD tab the right column shows the MCX options with PCR, skew and the two walls,
  and the evidence has an options group that votes once it has half an hour of minutes.

### Milestone 27. World prices: cTrader's spot and Coinbase's futures

**Goal.** The metals' world prices beside MCX's, and a vote of their own in the bullion bias.

- The `ctrader` connector on `spot_metals` (spec §14): `ctrader:auth.py` keeps the credentials
  entered in Admin → cTrader (spec §14.1); `ctrader:connection.py` and `ctrader:feed/stream.py`,
  sending only the messages in `SENDABLE` (spec §14.2); `ctrader:api/routes.py` and `CtraderDrawer`
  (spec §14.3). New credentials reopen the stream without a restart (`Session.restart_role`).
- `bullion:market/world.py:WorldTracker`: spot gold and silver as `CT|` keys, with candles and a
  chart of their own (`ChartSource`), and the `world_metal` vote (spec §23.2).
- MCX against the world price in rupees with the import duty: `bullion:indicators/parity.py`
  (spec §23.3).
- The `coinbase` connector on `metal_futures`: `coinbase:rest.py`, `coinbase:connection.py`,
  `coinbase:feed/stream.py`, public channels only; a second `WorldTracker` on `CB|` keys
  (spec §23.4).
- **Tests.** In `ctrader:tests/` `test_connection.py`, `test_ctrader_credentials.py`,
  `ctrader:tests/feed/test_ctrader.py`, in `coinbase:tests/` `test_coinbase_connection.py`,
  `test_coinbase_rest.py`, `coinbase:tests/feed/test_coinbase_stream.py`,
  `bullion:tests/market/test_world_tracker.py`, `bullion:tests/indicators/test_parity.py`, in
  `apps/bullion/tests/market/` `test_world.py`, `test_world_futures.py`.
- **Demo.** On the live feed, enter cTrader's credentials in Admin → cTrader: spot gold and silver
  appear on the strip without a restart. Each MCX card compares its price with the world's.

### Milestone 28. The scoring and research tools

**Goal.** A change to the signal rules is judged on recorded days before it is trusted.

- `nse:tools/score.py`: recorded days replayed through the real pipeline under a trial parameter
  file; the recordings are opened read-only (spec §20.3).
- `nse:tools/research.py` (`pull`, `rebuild`, `factors`, `fit`, `score`, `signals`) over
  `nse:research/` and the `HistorySource` of `core:feed/history.py` (`upstox:feed/history.py`):
  NIFTY's history from the broker, and each market's own record. See [research.md](research.md).
- **Tests.** In `nse:tests/tools/` `test_score.py`, `test_research_signals.py`, in
  `nse:tests/research/` `test_scoring.py`, `test_rebuild.py`,
  `upstox:tests/feed/test_upstox_history.py`.
- **Demo.** In `backend/`,
  `uv run python -m tradedisha.nse.tools.score --days 2026-11-12 2026-11-13 --params trial.toml`
  prints the scorecard of those recorded days under the trial parameters.

## Phase 6. Shares

### Milestone 29. The shares market

**Goal.** NSE's shares on the Equity tab: a live list, and one share open with its book.

- The `shares` package with its `AppModule` (`shares:module.py`), settings and schema
  (`share_ticks`; spec §27.4); the lean app `backend/apps/shares/` and `apps/shares.ts`.
- The list (spec §27.1): `shares:instruments/universe.py:Universe`, every F&O stock of the day's NSE
  file; `shares:instruments/synthetic_master.py`.
- Prices (spec §27.2): `shares:market/part.py:SharesMarket`, `shares:market/tracker.py:ShareTracker`
  with candles of its own, the book's five levels in each tick, circuit limits by quote.
- Two ways to the page (spec §27.3): the list's prices once a second in the `shares` frame, and the
  open share's every move on `/ws/share/{symbol}` (`shares:api/watch.py`,
  `modules/shares/shareFeed.ts`).
- `modules/shares/module.ts`, `SharesLive`, `ShareList`, `ShareView`, `ShareDepth`; no signal
  panels. The REST calls are in `shares:api/shares.py`.
- **Tests.** In `shares:tests/` `test_universe.py`, `test_tracker.py`,
  `upstox:tests/instruments/test_shares.py`, `apps/shares/tests/market/test_shares.py`,
  `apps/shares/tests/test_shares_app.py`, `apps/full/tests/market/test_shares.py`;
  `modules/shares/store.test.ts`, `apps/shares.test.tsx`.
- **Demo.** The Equity tab lists the shares with live prices. Open one: its day, circuit limits,
  five buyers and sellers and its chart move with every tick.

### Milestone 30. A share's year, its chart lines, watchlists and news

**Goal.** Each share in the context of its year, in lists the trader keeps.

- The year and the list ranked (spec §27.6): `shares:market/year.py:ShareYear`,
  `shares:store/days.py`, `modules/shares/views.ts`.
- The lines on a share's chart (spec §27.7): `shares:indicators/lines.py`, on the `chart` group of
  `shares:parameters.py:SharesParams`.
- Watchlists (spec §27.8): `shares:store/watchlists.py`; a share on any watchlist is streamed and
  recorded. `Watchlists`, `WatchlistTabs`, `WatchlistsDrawer`, `SharePicker`.
- The open share's headlines and company events (spec §27.9): `upstox:market/company.py`,
  `ShareNews`.
- A module's menus on the top bar (spec §10.5): `ModuleMenus`, and the Equity menu.
- **Tests.** In `shares:tests/` `test_year.py`, `test_lines.py`, `test_watchlists.py`, in
  `upstox:tests/market/` `test_company.py`, `test_daily.py`; `modules/shares/views.test.ts`,
  `Watchlists.test.tsx`, `ModuleMenus.test.tsx`.
- **Demo.** Rank the list by the day's change or by nearness to the 52-week high. Put a share that
  is no F&O stock on a watchlist: it starts ticking at once.

### Milestone 31. Share orders and lots

**Goal.** Shares bought and sold on paper through orders that wait and fill in parts.

- The seam (spec §27.5): `core:engine/share_book.py` (`ShareBookSpec`, `ShareBook`, `ShareTerms`,
  `NoShareBook`); the margin of an intraday order in each share, `upstox:instruments/margins.py`.
- `trade:shares/` (spec §30.1): `trade:shares/orders.py`, `trade:shares/fills.py` (against the five
  levels, or at the order's own limit when others trade past it, never at the last price),
  `trade:shares/lots.py`, `trade:shares/ledger.py` (a fill's order, lots and bank move in one
  transaction), `trade:shares/book.py:ShareOrders`, `trade:shares/refusals.py`,
  `trade:shares/charges.py`. Holdings and positions are the open lots added up, never stored.
- Delivery and intraday, the square-off, a target and a stop on what is held, trade-to-trade shares.
- `trade:api/share_book.py`, the `share_book` frame; `ShareActions`, `ShareTicket`, `ShareOrders`,
  `SoldShares` and `ShareBook` on the page `#shares`; `ShareAnalytics`.
- **Tests.** Written first. In `trade:tests/shares/` `test_fills.py` (with property tests),
  `test_lots.py`, `test_ledger.py`, `test_book.py`, `test_charges.py`,
  `apps/shares/tests/test_share_trades.py`, `apps/full/tests/test_share_book.py` (one bank);
  `ShareTicket.test.tsx`.
- **Demo.** Place a limit order below the market: it waits, then fills as sellers come down to it.
  The holding shows its average and P&L, and the bank statement the purchase.

### Milestone 32. The auctions and the hours around them

**Goal.** Orders placed at night, waiting in the two auctions, and trading after the close
(spec §30.5).

- `core:engine/share_sessions.py:ShareDay`: the day's sessions, the day an order placed now is for,
  and when the evening's work is due; their times in the shares' parameters.
- `trade:shares/auctions.py:AuctionWatch` reads how an auction ended from the feed's figures; what
  the auction gives each order; the session at the closing price.
- The synthetic feed acts the sessions out when its hours are enforced.
- **Tests.** `core:tests/engine/test_share_sessions.py`, `trade:tests/shares/test_auctions.py`.
- **Demo.** On the synthetic feed with `TRADEDISHA_ENFORCE_SIGNAL_HOURS=true`, place an order after
  16:00: the ticket says which day it is for. Start again before 09:00 the next morning: it waits
  through the opening auction and fills at its price.

### Milestone 33. Company events, short sales and margin funding

**Goal.** A holding lives through what a real one would.

- Company events (spec §30.2): `trade:shares/events.py:EventDesk` and `trade:shares/actions.py`:
  dividends, bonuses and splits on the ex-date, a holding corrected by hand; `ShareEvents`.
- Short sales (spec §30.3): lots opened by their sale; one nobody sells back goes to the exchange's
  auction (`SharesMarket.ask_auctions`).
- Margin funding (spec §30.4): `trade:shares/loans.py:LoanDesk` and `trade:shares/funding.py`: the
  interest, the evening's margin, the calls, paying off.
- **Tests.** In `trade:tests/shares/` `test_actions.py`, `test_events.py`, `test_shorts.py`,
  `test_funding.py` (the evening's work is done once however often it runs),
  `apps/shares/tests/test_share_events.py`; `ShareEvents.test.tsx`.
- **Demo.** Sell a share short and buy it back lower: the difference is a profit. Buy one with
  margin funding: the holding shows what is borrowed and what it costs a day; pay the loan off and
  it is a plain holding. The synthetic HDFCBANK pays a dividend each month: held on its ex-date, it
  is in the statement.

### Milestone 34. The portfolio, its performance and the tax report

**Goal.** What the trader reads of the shares afterwards.

- The Portfolio pane (spec §30.6): `SharePortfolio`, `modules/trade/lib/portfolio.ts`.
- Performance (spec §30.7): `trade:shares/portfolio.py`, one row an evening, written once;
  `trade:shares/performance.py`; `SharePerformance`, `modules/trade/lib/returnChart.ts`.
- The tax report (spec §30.8): `trade:shares/tax.py`, pure; `ShareTax`.
- The Equity menu's three entries, shown only in an app that has the shares.
- **Tests.** In `trade:tests/shares/` `test_portfolio.py`, `test_performance.py`, `test_tax.py`;
  `modules/trade/lib/portfolio.test.ts`, `modules/trade/lib/performance.test.ts`,
  `modules/trade/lib/tax.test.ts`.
- **Demo.** Equity → Portfolio shows each holding's worth, today's move and net P&L with totals;
  Performance, after a few evenings, the return beside the index's; Tax report the year's sales by
  group, and saves them as a CSV file.

## Phase 7. Storage

### Milestone 35. Tick pruning and the Storage drawer

**Goal.** The trader sees what is on disk, and deletes old ticks that no other market needs.

- Tick stores (spec §8.2): `AppModule.tick_stores` and `core:store/owners.py`; a side market's key
  has its owners recorded each day, and a row goes only when every owner has let go of it.
- What is on disk (spec §8.5): `core:store/disk_use.py`, every file in exactly one line.
- `core:api/data.py`; `core/components/StorageDrawer/`.
- The one-off tools (spec §8.1, §8.2): `core:tools/compact.py` (`make compact`) gives deleted space
  back to the disk, and `core:tools/split.py` (`make split`) divides a one-file database.
- **Tests.** In `core:tests/store/` `test_prune.py` (the preview matches the deletion),
  `test_owners.py`, `test_disk_use.py`, in `core:tests/tools/` `test_compact.py`, `test_split.py`,
  `apps/full/tests/test_data_cleanup.py`; `StorageDrawer.test.tsx`.
- **Demo.** Admin → Storage shows sizes that add up to the total. Preview a delete of NSE ticks up
  to a date, confirm it, and see the count fall by what the preview said.

### Milestone 36. The books' backup

**Goal.** A lost database costs an hour of trades at most (spec §8.3).

- `core:store/backup.py`: the books copied into `backup_dir`, one file per IST day, at the start and
  every `backup_minutes`; `core:tools/backup.py` (`make backup`).
- **Tests.** `core:tests/store/test_backup.py`, `core:tests/tools/test_backup_tool.py`,
  `apps/nse/tests/test_books_backup.py`.
- **Demo.** Start the app: `data/backups/` holds today's file. Stop it, put that file in the place
  of the books and start again: the trades and the bank are as they were.

### Milestone 37. Earlier days in day files

**Goal.** Earlier days leave SQLite for day files, take less space and read as before (spec §8.4).

- `core:store/day_files.py` and `core:store/move.py`: a finished day of `ticks`, `bullion_ticks`,
  `share_ticks` and `bias_minutes` is moved into a Parquet file of its own, through DuckDB. The copy
  runs in a process of its own that only reads; the app deletes.
- These tables are read only through `TickStore`, `BiasStore` and `stored_rows`, which know where a
  day is. A migration that changes their stored rows brings a step for the day files.
- The app moves once a day (`core:main.py:move_earlier_days`), or `make move-market-data` with the
  app stopped (`core:tools/move_market_data.py`).
- `core:ops_alerts.py` and `OpsDrawer`: a move that failed is an alert until one succeeds.
- **Tests.** In `core:tests/store/` `test_day_files.py`, `test_move.py`,
  `test_day_file_migrations.py`, in `core:tests/` `test_move_time.py`, `test_ops_alerts.py`,
  `core:tests/tools/test_move_market_data.py`, `apps/nse/tests/test_move_market_data.py`.
- **Demo.** After `make move-market-data` the recorded file is small and the day files are beside
  it; a replay of a moved day runs as before, and Admin → Storage shows both.

## Phase 8. Apps, bundles and releases

### Milestone 38. Lean apps, lists of apps and the app gates

**Goal.** Each market runs as an app of its own, and nothing it leaves out can leak in.

- Apps in a list run as one, `TRADEDISHA_APP=nse,shares` (spec §2.2): `core:apps.py:find_app` joins
  their declarations, `core:tools/app_name.py` names them for the scripts, `apps/join.ts` and
  `apps/choose.ts` do the same for the page. `APP=` on the `make` targets.
- The app gates (spec §32): `scripts/app-gate.sh`, `testsupport:gate.py` and `make gate APP=...`.
  Each of `nse`, `shares`, `bullion` and `nse,shares` is checked in an environment of its own
  packages only: mypy, test collection, a smoke test, and the page built through `appGuard`
  (`frontend/vite.config.ts`). `make check` runs them all.
- **Tests.** `core:tests/test_app_lists.py`, `apps/nse/tests/test_nse_smoke.py`,
  `apps/shares/tests/test_shares_smoke.py`, `apps/bullion/tests/test_bullion_smoke.py`,
  `apps/full/tests/test_app_gates.py`; `apps/choose.test.ts`, `apps/nse.test.tsx`.
- **Demo.** `make dev APP=bullion` serves a page with the MCX tabs alone, on MCX's clock;
  `make dev APP=nse,shares` one with NIFTY and Equity. `make gate APP=nse` passes.

### Milestone 39. Bundles and the home folder

**Goal.** An app is built once and runs anywhere from a home folder that holds its state.

- `scripts/build.sh` writes the bundle, code only (spec §2.3): wheels, page, default config files
  (`core:tools/config_files.py`), pinned libraries and `dist/<app>/run.sh`, which installs and
  starts it on `TRADEDISHA_HOME`. `make build`, `make start`.
- The app does not know where it runs (spec §2.4): no deployment is named in its code, and `/api/up`
  (`core:api/session.py`) lists every open market, so a deployment keeps no hours of its own.
- **Tests.** In `apps/full/tests/` `test_config_files.py`, `test_open_markets.py`,
  `apps/nse/tests/test_reached_through.py`, the deployment scan in `core:tests/test_boundaries.py`.
- **Demo.** `make build APP=nse`, then run the bundle's start script with `TRADEDISHA_HOME` set to
  an empty folder: the app starts, with its config and database in that folder.

### Milestone 40. Releases, updates from the page and trials

**Goal.** A commit goes live with one restart, can be rolled back, and can be tried first.

- What the app gives a release (spec §2.5): its `build` in `/api/health` and `hello`, so a page of
  another build reloads itself; a database newer than the build refused.
- Updates from the page (spec §2.6): `core:updates.py` reads the home's updates file and leaves a
  request; `core:api/app_info.py`; `AppDrawer`. The app runs no command.
- The Mac deployment, outside the app ([deploy.md](deploy.md), Part 5): `deploy/mac/live.sh`,
  `deploy/mac/updates.py`, the two launchd agents, `deploy/mac/move-home.sh`; `make release`,
  `make rollback`, `make releases`, `make live-app` and the other `live-` targets. `CHANGELOG.md`.
- Trials: `scripts/try.sh` (`make try`) runs the working folder from source in a throwaway home, on
  the synthetic feed, on a recorded day, with a copy of the books (`core:tools/copy_books.py`), or
  beside the live app on its prices (`replay_follow`, spec §6.3). The live home is only read.
- **Tests.** In `core:tests/` `test_updates.py`, `test_deploy_updates.py` (the updater's file read
  by the app), `core:tests/tools/test_copy_books.py`, `apps/nse/tests/test_app_info.py`,
  `apps/nse/tests/market/test_follow.py`; `AppDrawer.test.tsx`.
- **Demo.** `make release` puts HEAD on the live app and an open page reloads on the new build;
  `make rollback` brings the one before back. `make try DAY=2026-12-24 SPEED=20` replays that
  recorded day on http://localhost:5174 and removes its home on Ctrl-C.

## Phase 9. Safety

### Milestone 41. The day's disclaimer

**Goal.** Nothing can be changed until the day's disclaimer is accepted (spec §9.5).

- `core:disclaimer.py`, `core:api/disclaimer.py` and `require_disclaimer` in `core:api/deps.py`, put
  on every router by `create_app`: anything but a GET answers 403 until the IST day is accepted.
- `core:tools/accept_disclaimer.py` (`make accept`); `make try` accepts it by itself.
- `Disclaimer`. In tests the `client` fixtures accept it (`testsupport:app.py:accept_disclaimer`).
- **Tests.** `core:tests/test_disclaimer.py`, `core:tests/tools/test_accept_disclaimer.py`,
  `apps/nse/tests/test_disclaimer.py`; `Disclaimer.test.tsx`.
- **Demo.** On a new day the page shows the disclaimer over the dashboard; prices move behind it,
  and a trade sent to the API is refused until it is accepted.

### Milestone 42. Signing in, and other websites

**Goal.** An app a stranger can reach is closed to them, and no other website can drive it.

- Signing in (spec §9.6, §33), off unless `sign_in` is set: `core:users.py`, `core:store/users.py`,
  `core:codes.py` (TOTP), and `core:api/signed_in.py`, which closes every `/api` route and socket
  but the declared ones. The disclaimer is then per user.
- Users are made on the command line alone: `core:tools/users.py`; `make user-new`, `make user-add`,
  `make user-list`, `make user-reset`, `make user-remove`.
- Other websites (spec §9.7): `OwnSite` refuses another site's page in every app, and
  `core:main.py:refuse_open_bind` a start that other machines could reach with nobody signed in.
- `Gate`, `SignIn`, `UserMenu`, `core/lib/session.ts`.
- **Tests.** In `core:tests/` `test_users.py`, `test_own_site.py`,
  `core:tests/tools/test_users_tool.py`, in `apps/nse/tests/` `test_sign_in.py`,
  `test_other_sites.py`, `apps/full/tests/test_closed_to_strangers.py` (every route and socket).
- **Demo.** `make user-add NAME=...` draws a QR code; with `TRADEDISHA_SIGN_IN=true` the page asks
  for the name and the authenticator's code, and `curl` on `/api/health` answers 401.

## Phase 10. Quality

### Milestone 43. Performance

**Goal.** Ingest to painted under 250 ms p95, and a tick's work that does not grow with the day.

- Backend (spec §12.3): chart lines carried on from the bar before
  (`core:indicators/chart.py:LineRun`); the day's chart bars read in a thread at a start
  (`Session.seed_chart`), and a large answer put together in one; a smaller `hello`; the page's
  files compressed (`core:api/page.py`).
- Page (spec §12.4): an unchanged row keeps its object (`core/lib/keep.ts`); live slices are read in
  the component that shows them (`core/components/Live/Live.tsx`), never in `App`; drawers load when
  opened, and the Trade page, the ticket and a trade's chart are `later` parts
  (`core/lib/later.tsx`); one shared timer per interval (`core/lib/useNow.ts`).
- The hops of each market and connector (spec §12.5).
- **Tests.** `core:tests/indicators/test_chart.py` (a property test holds `LineRun` equal to
  `overlay_series`), `apps/nse/tests/market/test_chart_seed.py`,
  `apps/full/tests/test_api_threads.py`, `apps/bullion/tests/test_hello_brief.py`,
  `apps/full/tests/test_latency_markets.py`; `apps/full.test.tsx` (a frame does not re-render the
  whole page), `core/lib/keep.test.ts`, `core/lib/later.test.tsx`.
- **Demo.** `make try DAY=... FROM=14:30 SPEED=1` on a recorded day: Admin → Latency shows every
  measured hop's p95 within its budget with the day almost over.

### Milestone 44. The tests a change needs

**Goal.** While working, a change runs only the tests that can catch it (spec §32.1).

- `testsupport:affected.py` (`make test`): pytest-testmon's record of what each test runs, with
  `testsupport:definitions.py`, `testsupport:imports.py` and `testsupport:also.py` for what testmon
  does not see.
- The page's: `vitest run --changed`, with `forceRerunTriggers` in `frontend/vite.config.ts`.
- **Tests.** In `core:tests/` `test_affected.py`, `test_imports.py`, `test_reads.py` (tests that
  read the repository's files are listed with what they read).
- **Demo.** On a committed tree, run `make test` twice: the second time nothing runs. Change one
  line of `nse:indicators/oi.py` and run it again: only the tests that reach it run.

### Milestone 45. The benchmark

**Goal.** What each app costs to run, measured on the same recorded market (spec §12.6).

- `testsupport:bench.py` and `testsupport:bench_usage.py`: `make bench-fixture` copies a recorded
  stretch, `make bench` replays it through each app's bundle, `make bench-attach` measures the app
  running on port 8000, and `make bench-docker` finds the smallest server that passes
  (`scripts/bench.Dockerfile`).
- The README's system requirements come from the results.
- **Tests.** `core:tests/test_bench.py`.
- **Demo.** `make bench` prints a column per app and mode: CPU, memory, disk, the hops' p95 and how
  fast it replays flat out.

### Milestone 46. The documents and the version 1 checks

**Goal.** The documents agree with the code, and version 1 is checked against a live market.

- [intent.md](intent.md), [spec.md](spec.md), this plan, [signal.md](signal.md), [dd.md](dd.md),
  [developer.md](developer.md), [deploy.md](deploy.md), [research.md](research.md), `README.md` and
  `CLAUDE.md`. Requests made after version 1 go in [enhancements.md](enhancements.md),
  with the known bugs and the recommendations.
- The checklist below, worked through on trading days.
- **Tests.** In `core:tests/` `test_spec_citations.py` (every `§` cited names a heading),
  `test_doc_paths.py` (every path cited exists), in `apps/full/tests/` `test_param_sections.py` (the
  parameters' guides point at headings that exist), `test_page_types.py` (the page's types against
  the API's).
- **Demo.** A full trading day on the live app with nothing restarted by hand: signals with their
  evidence, paper trades in the bank statement, and the day moved into day files the next morning.

## Version 1 is done when

**The gates**

- [ ] `make check` is green, with the app gates for `nse`, `shares`, `bullion` and `nse,shares`.
- [ ] `core:tests/test_no_orders.py` and `core:tests/test_boundaries.py` pass with every connector
      installed, and core's list of known crossings is empty.
- [ ] `make build` builds each app's bundle, and each starts in an empty home on the synthetic feed.
- [ ] A recorded day replays flat out with the signals it had live, or the reason for each
      difference is known (a restart, an outage, parameters changed during the day).

**The quality bar**

- [ ] Each measured hop is within its budget on a live day, and painted under 250 ms p95
      (spec §12.2).
- [ ] `make bench` runs every app, and the README's system requirements are its figures
      (spec §12.6).
- [ ] The page and the log show no secret (spec §33), and with `sign_in` set a stranger reaches only
      the open routes (spec §9.6).

**A day of use, on the live feed**

- [ ] The app left running overnight on the Analytics Token starts the new day at 08:45 without a
      login, the chain resolves, and the pre-open shows.
- [ ] A start in the middle of the session: candles, the bias and the chain's opening OI come from
      the backfill, and open trades from the database; a signal that was waiting has lapsed.
- [ ] A feed outage in market hours: the banner, no signals, entry refused, the gap in the log, its
      minutes filled after.
- [ ] NIFTY's close and MCX's evening: intraday trades squared off, carried ones settled once.
- [ ] The next morning: the books backed up, the day before moved into day files, and that day
      replayed from them with `make try DAY=...`.
- [ ] `make release` and `make rollback` each with one restart, and an open page reloading.

**The checks against a live market**

Each is built and tested, and left to be watched live or measured over recorded days. spec §34 has
the whole list, with the fallback for each.

- [ ] The indicator constants, the `trigger` rule (spec §20.4), the greeks (spec §20.5) and which
      world price votes (spec §23.4), each judged on recorded days with the tools of milestone 28.
- [ ] The growth of the recorded ticks over live days, in the Storage pane (spec §27.4).
- [ ] A trading day on the Analytics Token, the hourly holiday lists, Refresh on the expiry week's
      chart, a start with all three connectors, and the morning's FII and DII figures.
- [ ] Shares in the opening and closing auctions on Upstox's feed (spec §30.5); their charges,
      interest and pledge fees against a real contract note (spec §30.1, §30.4); the price of a
      short sale nobody bought back, against NSE's own text (spec §30.3).

## After version 1

### Milestone 47. A failed release goes back with its data

**Goal.** A release that does not start leaves the app running on the release before, with the data as
it was, whatever its migrations did (enhancements.md, request 1; spec §2.5).

- `deploy/mac/live.sh`: `stop` waits for every process of the app; `set_aside` clones the books, the
  recorded file and the day files into a folder of the home; `go_back` stops a release that did not
  answer, puts them back and starts the one before; `switch` keeps them after a change to the schema,
  until the next release that starts. `restore` (`make rollback RESTORE=1`) goes back to them by hand.
  A build that fails leaves no release folder.
- **Tests.** `core:tests/test_deploy_release.py` (on a Mac): the real script on a throwaway home, with a
  stand-in app that changes rows, tables and day files and then dies, hangs or cannot be stopped.
- **Demo.** In a throwaway home, release a commit whose migration changes rows and whose app does not
  start: the release before answers again and the rows are as they were. Release a good migration, then
  `make rollback RESTORE=1`.

### Milestone 48. A signal left waiting by a restart has lapsed

**Goal.** No signal stays "active" after the app that offered it has stopped (enhancements.md,
request 2; spec §20.1).

- `core:engine/signal_common.py:SignalStore.lapse_left_waiting`, called by `core:main.py` as the app
  starts, before the feed. The rows of earlier runs are ended by the same call.
- **Tests.** `core:tests/test_signal_common.py` (when each ends, and that an ended one is left alone);
  `apps/nse/tests/test_health.py` (the app stopped with a live and a shadow signal waiting, and
  started again) and `test_upstox_app.py` (started with nobody logged in).
- **Demo.** Stop the app while a signal waits and start it: the history lists it as lapsed, and the
  log says how many were.

### Milestone 49. Bonus shares cost nothing in the tax report

**Goal.** The tax report's rows are what a return asks for after a bonus: nothing paid for the shares
given, the whole purchase on those they came from (enhancements.md, request 2; spec §30.8).

- `trade:shares/lots.py:Lot.tax_price` and `tax_cost`, a column of `share_lots` (`trade` migration
  009). `rescale` sets it at a bonus and leaves the purchase's charges on the shares bought; `restate`
  moves it with the price; `trade:shares/ledger.py:_joined` keeps the two lots of one sale apart.
- `trade:shares/tax.py` and the purchase's transaction tax (`trade:api/share_book.py`) read it.
- **Tests.** `trade:tests/shares/test_actions.py` (one bonus, a split and a second bonus after it, a
  part sale, a bonus heard of after the sale, a correction; no rupee lost, on any lots),
  `test_events.py` (one order sells both), `test_tax.py` (lots made by a real bonus, one long-term and
  one short-term); `apps/shares/tests/test_share_events.py` (the report through the API).
- **Demo.** Ten shares bought, a 1:1 bonus, all twenty sold by one order: Equity → Tax report lists ten
  with the whole cost and ten marked "bonus" that cost nothing.

### Milestone 50. A sale takes shares in the order they came into the account

**Goal.** After a bonus, a sale gives up the lots a real account would, so the tax report has each cost
in its year (enhancements.md, request 2; spec §30.1).

- `trade:shares/lots.py:arrival` orders the lots, by the day each is in the account; `take` sells by it
  and `trade:shares/positions.py` lists by it.
- **Tests.** `trade:tests/shares/test_lots.py` (a bonus between purchases, and one listed the day a
  purchase settles); `test_events.py` (shares bought on the ex-date are sold, and listed, before the
  bonus).
- **Demo.** Hold a share, buy more on the ex-date of its bonus, and sell once the bonus is listed: the
  Tax report has both purchases, and the bonus shares are still held.

### Milestone 51. A failed backup of the books is an alert

**Goal.** Backups cannot stop without the trader knowing (enhancements.md, request 2; spec §8.3).

- `core:store/backup.py:keep_backing_up` tells how each backup ended; `core:main.py:back_up_books` keeps
  the failure (`core:ops_alerts.py:backup_failed`) and tells the pages. `back_up` makes its file before
  SQLite does, so that a folder it may not write to is named as such.
- The page: `OpsDrawer` and the number on the Admin button.
- **Tests.** `core:tests/store/test_backup.py` (damaged books, a folder closed to the app, how each try
  ended); `core:tests/test_ops_alerts.py` (each reason, the newest backup's time);
  `apps/nse/tests/test_books_backup.py` (the running app raises it, a move leaves it, a good backup
  takes it away and the page is told); `OpsDrawer.test.tsx`, `AdminMenu.test.tsx`.
- **Demo.** Take away the app's right to write to its backups folder and start it: Admin shows 1, and
  Ops says why and how old the newest backup is. Give the right back: the alert goes at the next try.

### Milestone 52. The portfolio's return counts corrections and late dividends

**Goal.** No money is missing from the Performance pane, and a part of a share is paid at the right
price (enhancements.md, request 2; spec §30.7, §30.2).

- `trade` migration 010: `share_events.evening`, the evening that counted an event's money, and
  `bought`, what shares corrected on the day they were bought had cost. Evenings already written stay.
- `trade:shares/portfolio.py:PortfolioDesk` gives each evening the events no evening has counted, and
  writes the row and their mark in one transaction; `trade:shares/performance.py:day_of` counts a
  correction's cash as a purchase's or a sale's, and its profit as realised.
- `trade:shares/events.py:EventDesk._close_before` takes a part of a share's price from before the
  ex-date.
- **Tests.** `trade:tests/shares/test_portfolio.py` (cash brought and paid, shares bought and corrected
  the same day, a dividend listed late, an evening that waited for a correction, the figures adding up
  with the bank's, books from before), `test_performance.py`, `test_events.py` (a bonus listed late, a
  split done in between, a new ISIN, a close not recorded).
- **Demo.** Hold a share overnight and correct the holding to a fifth with the rest in cash: Equity →
  Performance stays where it was, where it had fallen by 80 %.

### Milestone 53. The research tools work on the live record as it lies

**Goal.** Every command of `nse:tools/research.py` runs, and it and `nse:tools/score.py` read another
home's record with nothing copied first (enhancements.md, request 2; spec §20.3).

- `fit` reads the bias parameters through the stored set's sections, says when no day is rebuilt, and
  prints how often its threshold and the app's are reached.
- `nse:tools/instrument_files.py`: the folders an instrument file is looked for in. `find_master`,
  `plan_for` and `pull` take them in order; `score` copies the day's file into its scratch folder.
- `nse:research/signal_report.py:read_signals` takes the days asked for, so what could not be scored is
  counted in them alone.
- **Tests.** `nse:tests/tools/test_research_fit.py`, `test_instrument_files.py`,
  `test_research_signals.py`; `nse:tests/research/test_pull.py`, `test_signal_report.py`.
- **Demo.** `score --db ~/apps/tradedisha/data/live.sqlite --days 2026-12-24` prints that day's
  scorecard, where it said "no signals"; `research fit --train-until 2026-12-05` prints the weights.

### Milestone 54. A replay says when it does not know its contracts

**Goal.** A day is replayed on its own contracts, or the trader is told that they are not known
(enhancements.md, request 2; spec §6.3).

- `nse:market/part.py:_load_instruments`: the day's file whenever there is one, whatever index price is
  known; without one the synthetic feed's contracts of the recorded day, and `contracts_unknown` with a
  warning unless they are what was recorded.
- `shares:market/part.py:_recorded_shares`: no share for a live day whose file is gone.
- The banner's code `no_instruments`, in NIFTY's words (`banner.ts`) and the shares'
  (`modules/shares/status.ts`). With no tab open the page takes the words and the panels of the app's
  first market (`core/App.tsx`).
- **Tests.** `apps/nse/tests/market/test_session_replay_live.py` (no file, a day without an index tick,
  an earlier synthetic day, the banner beside the hours and an outage),
  `apps/shares/tests/market/test_shares.py`, `nse:tests/tools/test_score.py`; `StatusBanner.test.tsx`,
  the shares' `status.test.ts`, `shares.test.tsx` (the whole page without a share).
- **Demo.** Replay a recorded day with its `instruments-<day>.json.gz` taken away: the page says "No
  instrument file", NIFTY's index moves, and no share is listed.

### Milestone 55. The opening OI of strikes that enter late is asked for again

**Goal.** A read that fails once does not leave a strike's OI change wrong for the day (enhancements.md,
request 2; spec §5.3, §18.1).

- `nse:market/part.py:_baseline_new_strikes`: a failed read, or no login to ask with, marks the chain
  `partial` and the opening OI as due; `_opening_oi_poll` marks the day as read before it reads, so
  that what fails meanwhile makes it due again.
- **Tests.** `apps/nse/tests/test_upstox_login.py`: a failed read tried again and then left alone, a
  re-centre without a login, one that fails while the poll reads the next expiry's chain.
- **Demo.** On the live feed with the option chain's address blocked, let the index move two strikes: the
  chain says that the OI change is not from the open. Unblock it, and within 5 seconds the line goes.

### Milestone 56. Nothing is signalled or traded past its expiry

**Goal.** A session left running overnight cannot offer or open yesterday's contract (enhancements.md,
request 2; spec §20.1, §28.1).

- `nse:engine/signals.py:_common_gate`: the gate `expired`, for both entry rules, after the hours.
- `trade:trades.py:_entry_gate` refuses a contract past its expiry first of all, on every market; the
  hours' own refusals are in `_hours_refusal`.
- The words under the signal card (`SignalCard.tsx`).
- `testsupport:bullion.py`: the futures traded in a running app expire ahead of its clock.
- **Tests.** `nse:tests/test_signals.py` (both rules, with and without hours, and the expiry day
  itself), `trade:tests/test_book.py` (from a signal, by hand, on the ticket, both products),
  `SignalCard.test.tsx`.
- **Demo.** On the synthetic feed past midnight of an expiry day: the signal card says that the options
  on the chain have expired, and a ticket on one says that the contract has stopped trading.

### Milestone 57. A trial of several apps as one

**Goal.** `make try` runs a list of apps as the app itself does (enhancements.md, request 2; spec §2.1,
§2.2).

- `scripts/try.sh`: the app's name and its name in files come from `core:tools/app_name.py`, as in
  `scripts/build.sh`; the recorded MCX ticks play when the app is the full one or its list has bullion,
  in a replayed day and with `LIVE=1`.
- **Tests.** `apps/full/tests/test_try_script.py`: the real script on a made-up recording, with
  stand-ins for the programs it starts, which write down the settings they were given.
- **Demo.** `make try APP=nse,bullion DAY=2026-12-24`: the GOLD tab has its prices and chart.

### Milestone 58. A rollback from the page goes back to the app that ran before

**Goal.** Roll back works after the live app was changed to another (enhancements.md, request 2; spec
§2.6).

- `deploy/mac/live.sh`: `ran_as` reads from a release's record the bundle it last ran. The page's rollback
  goes to it; a release named by hand keeps the app that runs where it has it, else goes to it too.
- **Tests.** `core:tests/test_deploy_release.py`: from the page and by name after a change of app, a
  release that holds both apps, and one that is not there.
- **Demo.** In a throwaway home: release the full app, then `make release APP=nse`, and press Roll back in
  Admin → App: the full app runs again.

### Milestone 59. The smaller faults

**Goal.** Fourteen small faults put right together (enhancements.md, request 2).

- NIFTY: `HISTORY_MINUTES` in `nse:market/chain.py` is the longest window a vote may have and the minute it
  starts from (spec §17); `rearm_hysteresis` is checked against the thresholds in both markets' models (spec §20.1).
- Core: `MarketDays.look_again` (spec §4.1), called by `watch_new_day`; `disk_use` is told whether the database is
  divided (spec §8.5); `RawTickOut` has the auction's fields (spec §9.3); `core:logs.py:_LostLookups` (spec §12.1).
- cTrader: `refused` as an `AuthState` of the connection, told to the pages when a refusal stands (spec §14.1).
- Shares: `ShareOut.added` is for one on a watchlist, not for one only held (spec §27.3).
- Bullion: `contracts_unknown`, and the page's own words for it (spec §6.3, §10.2).
- The page: why a trade cannot be closed comes from its market (`TradesPanelProps.closeBlock`); `BonusMark`; R
  with two decimals; what a save in Config applies to, and when.
- `scripts/try.sh`: the MCX ticks play for every app but the shares alone (spec §2.1).
- **Tests.** Beside each part; `apps/nse/tests/test_holiday_files.py` for the files in a running app.
- **Demo.** `make try APP=nse DAY=2026-12-24`: NIFTY's view has the votes of USD/INR, crude and gold.

### Milestone 60. An updater restarts its own app

**Goal.** Two live homes on one Mac, each with its updater (enhancements.md, request 2; deploy.md, Part 5).

- `deploy/mac/updates.plist.template`: the updater's agent is given the service's name with the home.
- **Tests.** `core:tests/test_deploy_release.py`: the agent `install` writes, and its own command run with
  what launchd gives it.
- **Demo.** In a throwaway home with a service name of its own: `live.sh install`, then an upgrade from the
  page: that home's app restarts and the live one does not.

### Milestone 61. The live app by a friendly name

**Goal.** The live app at `https://tradedisha.local`, behind the proxy a server would have
(enhancements.md, request 3; deploy.md, Parts 3 and 5).

- `deploy/proxy/Caddyfile`: the proxy's configuration, for the Mac and a server alike.
- `deploy/mac/proxy.sh`: puts the proxy and the name in as launchd agents, says how they are, takes them
  out. `deploy/mac/announce.sh`: the name on the home network. `make live-proxy`, `live-proxy-status`,
  `live-proxy-remove`.
- **Tests.** `core:tests/test_deploy_proxy.py`: refused without the sign-in, the agents, the name after a
  change of address, and the real proxy in front of a stand-in for the app where Caddy is installed.
- **Demo.** In a throwaway home with a service name of its own: the app on the synthetic feed at
  `https://tradedisha-try.local:8443`, signed in to from the Mac; then taken out, with the app still running.
