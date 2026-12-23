# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this
repository.

## What this is

TradeDisha is a localhost trading assistant for NSE index options
(NIFTY). It takes a live broker feed, computes a bullish/bearish bias at each
1-minute close, raises buy-call / buy-put signals with the evidence shown, and tracks
paper trades. It does the same for MCX gold and silver futures (buy or sell the near-month
future, MCX tabs). One Python process (FastAPI + asyncio + one SQLite file) and one React
page. On the owner's machine it has one user and no sign-in; on a server the owner can
invite others (spec §14.6, `TRADEDISHA_ACCOUNTS`, off by default).

**Hard rule: there is no real-order code path, and none is ever added, not even behind a
flag.** The Upstox code covers auth, market data, instruments and candles only.

## Commands

Python is managed with uv and lives in `backend/`, a uv workspace; run every `uv` command
from there (a plain `uv sync` installs every package through the root's `dev` group).
The frontend uses npm in `frontend/`.

```bash
make setup      # uv sync, npm install, install the pre-commit hook
make backend    # API on http://127.0.0.1:8000, reload on change
make frontend   # Vite on http://localhost:5173, proxies /api and /ws to the backend
make dev        # both at once (backend in the background; Ctrl-C stops the frontend)
make start      # build the app's bundle (dist/<app>/) and run it on :8000, the repo as home
make start APP=nse      # the NSE-only app; APP=bullion the bullion-only one (also on
make dev APP=bullion    # backend, build and dev); unset, TRADEDISHA_APP in .env, else full
make build APP=bullion  # the bundle alone: wheels, page, config, pinned pyproject, run.sh
make env-example        # regenerate .env.example from the settings models
make check      # every gate: ruff check, ruff format --check, mypy, pytest, the app gates,
                # then frontend check
make gate APP=bullion   # one app gate: in backend/.venv-<app> (that app's packages only),
                        # mypy, test collection and the app's tests (spec §29)
make bench      # what each app costs to run (spec §13.6): CPU, memory, disk, latency, on a
                # recorded stretch; first make bench-fixture. bench-attach measures the app
                # running on :8000 (reads only), bench-docker finds the smallest server
make admin-key NAME="My phone"  # lock Admin: a QR code for an authenticator app (spec §14.5);
                # also admin-keys, admin-key-remove, admin-lock-off / -on (the .env's
                # database), and admin-keys-new (keys to deploy to a server)
make owner-new NAME="Me" PHONE=98...  # the owner's sign-in for a server with accounts (spec §14.6)
make compact    # one-off: shrink a database made before 25/11/2026 (stop the app first)
```

Individual gates and single tests:

```bash
cd backend
uv run pytest packages/bullion                                 # one package's tests
uv run pytest apps/full/tests                                  # the whole-app tests
uv run pytest packages/nse/tests/test_signals.py               # one file
uv run pytest packages/nse/tests/test_signals.py::test_name    # one test
uv run pytest -k "reversal"                                    # by keyword
uv run ruff check . && uv run ruff format --check . && uv run mypy

# replay recorded days through the real pipeline and print how the signals turned out;
# the recorded database is read-only, so a trial parameter file costs nothing
uv run python -m tradedisha.nse.tools.score --days 2026-11-12 2026-11-13 \
    --params /path/to/trial.toml

cd frontend
npx vitest run src/core/components/SignalCard/SignalCard.test.tsx   # one file
npx vitest run -t "name of the test"                           # by name
npm run typecheck && npm run lint && npm run format:check      # eslint runs with --max-warnings 0
```

A milestone is not done while `make check` is red. The pre-commit hook runs ruff (with
`--fix`), ruff format, mypy and the frontend lint gates, but not the tests.

## Running without the market

`TRADEDISHA_FEED_PROVIDER` in `.env` selects the feed. Settings (spec §3.1) are per package:
`core:config.py:CoreSettings` and a model on it in each package (`nse:config.py`,
`macro:config.py`, `bullion:config.py`, `upstox:config.py`, `ctrader:config.py`), named by
its module or connector (`settings_model`); the app's settings are one object of a class
composed from its packages' models (`core:appsettings.py`), and a package reads its keys
through `settings_as(settings, NseSettings)` (the parts' `settings` property does it).
They come from the home folder's `.env`, then `.env.<app>`, then the real environment; the
home folder is `TRADEDISHA_HOME` (real environment only; the repo by default) and relative
paths are its. A new key goes in its package's model with a docstring (the help in
`.env.example`), then `make env-example` (a test checks the file is current). Tests build
the full app's settings with `testsupport:settings.py:FullSettings`, and a package's own
tests its own model. The feeds:

- `synthetic` (default): random-walk market, ticks around the clock, ignores market hours.
  NIFTY, and (`TRADEDISHA_SYNTHETIC_MCX`, on by default) MCX bullion and the macro
  contracts from generated instruments (`macro:instruments/synthetic_master.py`,
  `bullion:instruments/synthetic_master.py`); the test fixtures turn MCX off.
  Tests use this through the `settings` / `client` fixtures in `testsupport:plugin.py`.
- `replay`: replays a recorded day from SQLite and drives the app clock from tick
  timestamps. `TRADEDISHA_REPLAY_SPEED=0` runs flat out; `TRADEDISHA_REPLAY_DROP` withholds
  time ranges for fault injection; `TRADEDISHA_REPLAY_BULLION=true` also replays the day's
  `bullion_ticks`, the recorded cTrader spot prices included (contracts from the cached
  MCX file, no network). Each app replays its own markets' tables (`MarketPart.table`):
  the bullion app plays `bullion_ticks` alone, without the flag, and takes the latest day
  from them. Replay does not re-record ticks.
- `upstox`: live feed; on Upstox's year-long Analytics Token (the default, saved in Admin →
  Upstox, spec §14.4), or a daily login through the app, which needs the API key/secret. MCX hours
  are `TRADEDISHA_MCX_OPEN` / `TRADEDISHA_MCX_CLOSE` (23:30, or 23:55 while the US is on
  standard time; changed by hand). Holidays of both exchanges are fetched from Upstox into
  `market_days`; a line in `config/nse/nse-holidays.txt` or
  `config/macro/mcx-holidays.txt` wins for its day (spec §4.1). US data releases that
  pause bullion signals are hand-kept in `config/bullion/us-events.txt` (IST; spec §26).

Live recordings are kept in a separate file (`TRADEDISHA_DB_PATH=data/live.sqlite`)
because synthetic and live data use the same instrument keys. `data/` is gitignored.

## Backend architecture (`backend/packages/`)

The backend is a uv workspace of packages, each `packages/<name>/src/tradedisha/<name>/`
(`tradedisha` is a PEP 420 namespace, with no `__init__.py` of its own) with its tests beside it in
`packages/<name>/tests/`: `core`, the connectors `upstox` and `ctrader`, the markets
`macro`, `nse` and `bullion`, the feature `trade` (paper trades, the bank, the hints), and
`testsupport` (development only). `apps/full`, `apps/nse`
and `apps/bullion` each hold one declaration (`core:apps.py:AppDeclaration`); tests that need
the whole app are in `backend/apps/full/tests/`. Paths below are written
`<package>:<path in the package>`. The layering is checked by
`backend/packages/core/tests/test_boundaries.py`: core ← connectors, core ← trade, core ← macro ←
{nse, bullion}; markets never import a connector nor each other, nothing imports `trade`, and
core imports no market (its list of known crossings is empty and stays so).
`backend/packages/core/tests/test_no_orders.py` scans every installed connector, and `trade`,
for an order, position or trade call; `trade` may import nothing that reaches a network.

Where a new thing goes (docs/developer.md section 2 has the checklists):

- **Core**: what every market uses (the clock, the bus, candles, chart bars,
  the database, the API and WS frame, logs), never naming a market. A market
  reaches core only through the seams (`AppModule`, `MarketPart`, `FrameSource`,
  `ParamSection`, `EventKind`, `TickStoreKind`).
- **A market package** (`nse`, `bullion`): its instruments, indicators, engines, tables,
  routes, frames, parameter section and page module. A new market is a new package with
  its `AppModule` entry point, added to the apps that carry it.
- **macro**: data both markets' votes read (USD/INR, crude, the MCX gold and silver near
  futures, MCX's clock); a market may import macro, never the other market.
- **A connector** (`upstox`, `ctrader`): everything that talks to a broker, served to the
  markets only as capabilities on a role. A new broker is a new connector package with a
  `ConnectorDeclaration`; it never gains an order, position or trade call.
- **A feature** (`trade`): a module that is no market, listed in an app's `features` and
  after its markets in the module order. An app without `trade` has signals and no trades.
- **An app**: `backend/apps/<app>` (its `AppDeclaration`) and `frontend/src/apps/<app>.ts`,
  listing the same markets and connectors in the same order (a test checks).

**Connections** (`core:connections.py`, spec §6.1): each connector package (`upstox`,
`ctrader`) declares a `ConnectorDeclaration` in the `tradedisha.connectors` entry-point
group, and `build_state` opens one connection per connector (`AppState.connections`).
Markets never call a broker: they take capability objects (`InstrumentSource`,
`CandleSource`, `QuoteSource`, `OptionChainSource`, `NewsSource`, `LoginState`,
`MarketDaySource`; core types only) from the session. The session's `ConnectionHub` binds roles to connections
(`exchange_feed`, `spot_metals`, from the settings of those names; replay and synthetic
are one `StandIn` on `exchange_feed`), counts each market's keys per connection (owners
`nse`, `nse_next`, `bullion`, `bullion_options`, `macro`, `world`, and `nse_held` /
`bullion_held` for open trades' contracts), pumps every
stream onto the tick bus and reports health per connection (`limited`: Upstox's
two-socket limit). Tests fake Upstox's REST with `testsupport:upstox.py:upstox_rest`.

`core:main.py:build_state` constructs every long-lived object once and hangs it on
`app.state.td` as an `AppState`; routers reach it through the `State` dependency in
`core:api/deps.py`. `TRADEDISHA_APP` (`full`, `nse` or `bullion`) picks the app
(`core:modules.py:select_app`): an ordered list of market modules. Each market package
declares an `AppModule` (`nse:module.py`, `bullion:module.py`, `macro:module.py`; the
`tradedisha.modules` entry-point group) giving its routers, its frame source
(`core:api/frames.py:FrameSource`), its signal part, its quotes and its **market part**
(`MarketPart`: `nse:market/part.py:NseMarket`, `bullion:market/part.py:BullionMarket`,
`macro:market/part.py:MacroMarket`). The first market in the app gives its clock,
liveness and banner (MCX's in the bullion app). The centre of the runtime is
`core:market/session.py:Session`, which owns the connection hub, builds the parts and
drives them in the app's order; each part's `load()` wires its piece of the pipeline:

```
ConnectionHub (core:connections.py): one pump per MarketDataProvider stream
  (core:feed/synthetic | core:feed/replay | upstox:feed/client; ctrader:connection on spot_metals)
  -> TickBus (core:feed/bus.py, sync fan-out of StampedTick)
       -> TickStore (batched SQLite writes; skipped in replay)
       -> CandleBuilder (spot and future keys only)
            -> on 1-minute close -> BiasEngine -> SignalEngine (live entry rule)
                                                  + shadow SignalEngine (the other rule)
                                               -> PaperTradeManager
       -> ChainManager / ChainState (option chain, re-centring, subscription changes)
       -> FlowTracker (nse:market/flow.py; order-flow score) -> SignalEngine.on_flow (trigger)
       -> OutcomeTracker (nse:engine/outcomes.py; what each signal's option did next)
       -> PaperTradeManager.on_tick (target / stop)
       -> MacroTracker (macro:market/tracker.py; currency futures, MCX crude, gold, silver)
       -> WorldTracker (bullion:market/world.py; spot XAUUSD, XAGUSD from
          the spot_metals connection, ctrader:feed/stream.py, own socket)
       -> RawTap (core:api/raw.py; the Data drawer's /ws/raw: every tick, display only)
       -> ChartBars (core:market/chart_bars.py; the chart's 10 s / 30 s / 5 m bars and the bars
          still open, display only; never the bias)
       -> BullionTracker (bullion:market/tracker.py; MCX gold/silver and their minis, own
          CandleBuilder)
            -> bullion_tick_store (bullion_ticks; skipped in replay)
            -> BullionDesk (bullion:engine/desk.py), on mcx_clock:
                 candle close queued -> eval_offset_seconds later
                 -> BullionBiasEngine -> BullionSignalEngine -> its own PaperTradeManager
  -> listener lists on Session (bias, signal, trade, chart bar) and on the parts
     (NseMarket: candle, flow; BullionMarket: bullion candle)
       -> core:api/ws.py:WsHub + each module's FrameSource -> browser
```

Bullion is loaded with the `upstox` provider, on the synthetic feed with `synthetic_mcx`,
or in a replay that plays `bullion_ticks` (`replay_bullion`, or the bullion app).
`macro:market/tracker.py:MacroTracker` is loaded the same way: NSE's USD/INR
future, MCX crude and the MCX gold and silver near
futures (its own copy, so NIFTY's gold vote never reads the bullion tracker; the shared
key is subscribed once), read by the macro group of both biases (`macro:indicators/votes.py`;
the metals' `peer_metal` and `world_metal` are in `bullion:indicators/metals.py`). Spot gold and silver (`bullion:market/world.py:WorldTracker`, E65)
come from cTrader's Open API on a socket of their own, the `spot_metals` connection
(`ctrader:connection.py`, `ctrader:feed/stream.py`; it can send only the messages in
`SENDABLE`, never a trading one), published on the same tick bus as `CT|<symbol>` keys
(`core:connections.py:spot_key`), for the bullion `world_metal` vote; the credentials are
entered in Admin → cTrader (`ctrader:auth.py`, `ctrader_credentials`) and
`Session.restart_role(SPOT_METALS)` reopens the stream on them (`ConnectionHub.restart`)
without a restart. A replay that plays `bullion_ticks` plays the recorded `CT|` ticks on
its one stream, so the world vote reads as it did live. Every `MCX_FO|` / `NCD_FO|` / `CT|` key is a side market
(`Session.is_side_market`): never the index candles or liveness, recorded in
`bullion_ticks`. (`US|` is too: the Alpaca US ETFs were removed in E66, but older recorded
days still hold such ticks.)
`nse:market/gift.py:GiftNifty` is not on the socket: Upstox has GIFT Nifty only as
`GLOBAL_INDEX|SGX NIFTY`, refreshed every 120 s, so it is fetched over REST once NSE is
open, stored per day in `gift_nifty` (replay and `nse:tools/score.py` read that row) and used
only as NIFTY's opening-gap vote in the macro group.

Headlines (spec §12) sit outside this pipeline: `core:market/news.py:NewsService` hangs on
`AppState.news`, polls the exchange connection's headlines (Upstox's news API) while the
login is valid, and publishes
`NewsChanged` on the `EventBus`; `WsHub` sends a `news` frame. Display only, nothing stored,
and it never touches the `Session`. Upstox has news for `NSE_EQ` stocks only, so the stocks
come from `config/core/news-stocks.txt` (at most 30).

Things that are easy to get wrong, by package.

**Core (every app):**

- **Two fan-out mechanisms.** Hot-path data (ticks, candles, bias, signals, trades) goes
  through synchronous callback lists on the `Session` and its parts. `core:events.py:EventBus` is only for
  low-rate state changes (feed health, auth, strike-window change, parameters reloaded,
  headlines changed).
- **Time.** Nothing reads the wall clock directly. Use the injected `MarketClock`
  (`core:clock.py`) for market time, which in replay is a `DrivenClock` advanced by tick
  timestamps, so cut-offs and the square-off behave as they did live.
  `epoch_ms_now()` is for wall-clock stamps (latency, log rows). Timestamps are epoch
  milliseconds; market times are IST.
- **Parameters vs settings.** The settings (`core:config.py`, per package) are process
  configuration and need a restart. Everything that shapes the bias and signals is a
  parameter, in **sections**: core's (`core:parameters/model.py:CoreParams`: news)
  and each module's (`AppModule.params`, a `ParamSection`: `nse:parameters.py:NseParams`,
  `bullion:parameters.py:BullionParams`, each with its own `trend` and `macro` groups;
  `trade:parameters.py:TradeParams`, the hints, settlement, charges and the bank). The set in force is a `ParameterSet`, edited in the UI and
  stored as numbered, tagged versions in the `config_versions` table, every section by name;
  an app validates its own sections and keeps the others as stored. The highest version is
  in force and `core:parameters/service.py` never rewrites one (a revert is a new version, and
  restores only the app's own markets, the shared sections, core's and `trade`'s, when asked).
  `config/<section>/params.toml` only seeds a section a database lacks; a version saved
  before the sections (one flat set) is converted through each section's `from_flat` and
  saved split, and one with the hints and the bank still in core's section is saved with them
  in `trade`'s (`MOVED_FROM_CORE`). Components take their section as a callable (the part's `params()`, which is
  `session.params().section(NseParams)`) so a save applies at the next minute close, and
  each signal stores the `config_version` it fired under. A new tunable goes in its
  section's model (with a `description`, which is the editor's help text), the section's
  guide (raise/lower text and its doc section; a test checks) and its TOML, not in the
  settings. The factor switches (each section's `factors`) are parameters that the typed
  editor skips (`core:parameters/schema.py:describe()`): each flip in the Config drawer's
  Factors tab is its own version via `ParameterService.set_factor` (the scope's path is the
  section's `factor_scopes`), and a new indicator needs a switch field (a test checks).
- **Pure maths.** Each package's `indicators/` folder holds pure functions over candle and
  chain series (no api, feed or store module, no connector; the boundary test checks). The
  engines in its `engine/` folder orchestrate them and do the persistence. Each bias and signal is
  stored with its full evidence breakdown.
- **Paper trades are behind a seam** (`core:engine/trading.py`, spec §8). A market opens its
  book with `session.trading.open_book(BookSpec(...))` and calls it after its signals;
  `trade:module.py` gives the session its `Trading` (`NoTrades` without it). Core and the
  markets never import `trade`; its older tables stay in
  core's shipped migrations, and a new one goes in its own (`trade:store/migrations/`).
  A trade is `INTRADAY` or `CARRY` (spec §8.10). `PaperTradeManager._settle_up` does what falls
  due day by day, and start-up runs it for the days missed, so a new end-of-day step goes there
  and must do nothing the second time.
- **Every trade and bank row has a trader** (`user_id`, spec §8.11). `PaperTradeStore`, `PaperTradeManager`
  and `PaperBank` are each made for one user, and a market's one `TradeBook` is a `TradersBook`
  (`trade:book.py`) over a manager per trader: a new query filters by the user, a new route takes
  `CurrentUser`, and another's trade is a 404. With accounts on, taking a signal ends it for that
  trader alone, so a signal sent to a page goes through `Trading.seen`.
- **Schema.** Each package owns its tables (spec §9.1): `<package>:store/migrations/NNN_*.sql`,
  registered in the `tradedisha.schemas` entry points (core's always run first) and tracked
  per package in `schema_versions`. `core:store/db.py:connect` applies them; the app passes
  its own packages' schemas, tools and tests get every installed one. A new table goes in a
  new numbered file of the package that owns it; never edit one that has shipped (the
  `001_baseline.sql` files included). `PRAGMA user_version` stays at 18 (the retired legacy
  chain's last), and an unversioned file at any other version is refused.
  The connection is a single shared `sqlite3` connection in autocommit mode with WAL.
  Raw ticks are pruned per **tick store** (`AppModule.tick_stores`, `core:store/owners.py`;
  spec §9.2): a side-market key's owners are recorded per day in `tick_owners` from the
  hub (each part's `owners` names its hub owners; a new owner name goes there), and a row
  goes only when every owner's store has a `prune_marks` mark past its day.
- **Admin's lock** (`core:admin_lock.py`, spec §14.5). Everything behind the Admin menu takes
  `dependencies=[AdminOnly]` (`core:api/deps.py`), and on the page goes through `adminFetch`
  (`getJson` and `postJson` do). A new route must be put in the locked or open list of
  `apps/full/tests/test_admin_api.py`. It runs on the wall clock, never `MarketClock`.
- **Accounts** (`core:accounts.py`, spec §14.6), on a server only. With them on, `core:api/signed_in.py`
  refuses every `/api` route and socket to anyone not signed in, so a new route is closed until it
  is named there; put what a viewer must not reach behind `TraderOnly` or `AdminOnly`, and class it in
  `apps/full/tests/test_accounts_api.py`. A frame with anyone's trades or money goes to the hub with
  `to=`. With them off everyone is `OWNER` (user 1): code asks `user.can_trade`, never whether
  accounts are on. `testsupport:accounts.py` signs test users in. Never say in the app or terms that SEBI or Upstox approved it.
- **One app per home at a time.** The apps on a machine share its home's database, one
  after another; nothing enforces it (owner's call). Two at once would record the shared
  macro ticks in `bullion_ticks` twice and could undo each other's parameter saves (a
  version carries every section as the saving app loaded it). A bundle
  (`scripts/build.sh`, `dist/<app>/run.sh`) is code only; its home is `TRADEDISHA_HOME`,
  else `~/tradedisha`, and the config files it reads are listed by
  `core:tools/config_files.py`.
- **Starting can be deferred.** With `upstox` and no valid token the app comes up without
  a feed and `Session.start()` is called from the login callback (`upstox:api/auth.py`,
  through `AppState.start_session`); it is idempotent within a day, and `_start()` does
  all network work before wiring anything. A login on a later day replaces the session
  with `Session.fresh()` and the WS hub follows it (`SessionReplaced`); on the Analytics
  Token nobody logs in, so `core:main.py:watch_new_day` does this from 08:45 IST. Hold no
  reference to `state.session` across requests. A market's part is reached with
  `NseMarket.of(session)` / `BullionMarket.of(session)` / `MacroMarket.of(session)` (None
  when the app has no such market; tests use `testsupport:nse.py:nse_of` and friends), and
  its pieces (`chains`, `bias`, `signals`, `shadow_signals`, `flow`, `outcomes`, `paper`,
  `gift`; bullion's `tracker`, `desk`, `world`; macro's `tracker`) are `None` until
  then, as are the session's `provider` and `hub`. `provider` is the hub's `exchange_feed` stream,
  read-only; a test that needs a connected feed patches `session.health`.
- **Degraded mode.** When the feed is silent during market hours, signals stop,
  paper-trade entry and manual close are refused, and fills after the gap are marked. See
  `Session.feed_live()`, each part's `track_gaps()` and spec §4. The app's first market
  gives its liveness and banner, and each market is judged on its own ticks against its own
  hours.

**NSE:**

- **Index liveness.** Liveness means NSE ticks arriving (`NseMarket.track_gaps()`): bullion
  ticks share the socket but are judged separately against MCX hours
  (`BullionMarket.mcx_clock`, `BullionMarket.status()`), and only gate bullion signals and
  trades. A price frozen at the source (seen on 2026-11-16: index spot stuck from 15:15
  while futures traded) still counts as live, because Upstox stamps ticks with its send
  time. Check the `ticks` table for distinct `ltp` per minute before blaming the app.

**Bullion:**

- **Bullion has its own pipeline** (spec §23, §26). The MCX gold and silver futures come
  from the same Upstox socket but must never reach the shared `CandleBuilder` (it drives
  the index bias engine) or the `ticks` table (MCX trades until 23:30 and would stretch
  replays); they go to `BullionTracker`'s own builder and `bullion_ticks`.
  `bullion:engine/desk.py` runs bullion bias -> signals -> paper trades on `mcx_clock`,
  `eval_offset_seconds` after each minute close. Bullion signals are futures, long or short
  (`BUY_FUT` / `SELL_FUT`); paper P&L is side-aware and each `PaperTradeManager` owns only
  its market's trades (`TradeRules`). "overall" in the trades summary is index options
  only. Every bullion load step fails soft so the index feed always starts. The four contracts
  GOLD, GOLDM, SILVER and SILVERM (`bullion:market/tracker.py:MARKETS`) are each a market of their
  own: own candles, book, bias, signals and MCX tab. A mini shares its metal's margin rate
  and unit (`family`), and each contract's peer is the other metal's full future. A
  bullion signal's paper trade opens its own contract with that contract's lots.

**Connectors:**

- **Two Upstox logins** (`upstox:auth.py`, spec §14.4): the daily one and the Analytics
  Token. Read the token through `valid_token` / `AuthService.token`, which follow the choice,
  and never send Upstox's logout with the Analytics Token: it would end it for good.
- **Upstox's quirks.** Its full quote returns the live price in `ohlc.close`, and an
  untraded future's daily candles carry placeholder prices
  (`upstox:market/backfill.py:parse_range(..., traded_only=True)`). It stamps ticks with its
  send time (above), and its socket limit is two per account (`limited` health).
- **Prices only.** cTrader's stream can send only the messages in `SENDABLE`
  (`ctrader:feed/stream.py`), never a trading one, and `core:tests/test_no_orders.py` scans
  every installed connector.
- **Generated code.** `upstox:feed/proto/` is protoc output and is excluded from ruff and
  mypy; do not edit it by hand.

## Frontend architecture (`frontend/src/`)

- **Layout and boundaries** (spec §11.4; tdv2 E77.9): `core/` (the page's frame:
  `App.tsx`, the socket, client, core's store and shared components and lib),
  `modules/<market>/` (`nse`, `bullion`, `macro`: each a `FrontendModule` in `module.ts`,
  its own store, types, components and test fixtures), `modules/trade/` (the feature: paper
  trades and the bank, the same shape), `connectors/<name>/` (`upstox`,
  `ctrader`: each a `FrontendConnector` in `index.ts`, its REST calls in `api.ts`), and
  `apps/<app>.ts` (`full`, `nse`, `bullion`: an `AppDefinition` listing the backend app's
  markets, features and connectors in its order; `apps/apps.test.ts` checks them against
  `backend/apps`). `main.tsx` alone imports `@app/modules` (`vite.config.ts` points it at
  the app file `TRADEDISHA_APP` names, else the `.env`'s, else full) and renders `<App app={APP}/>`,
  so `make dev APP=bullion` serves the bullion page. ESLint's local `boundaries/folders`
  rule (`eslint.config.js`, by resolved path, type imports included): core imports no
  module, connector or app (its tests, and a feature's, may use `apps/full` and
  `apps/test`); a module imports core, macro and itself, so a market never imports `trade`; a connector core and itself. `flavourGuard` fails a
  build whose bundle holds a module or connector its app file does not import. A test of
  one module lives in it; a test across markets (the whole page, the hello) in `apps/`.
- **Modules**: a market's `MarketContribution` (`core/lib/modules.ts`) gives core what it
  shows for the focus: components (tiles, chart, chain, tickers, rates part;
  `modules/nse/components/NseLive/NseLive.tsx`, `BullionLive.tsx`), pure functions
  (liveness, pill, banner) and `Reader`s over its store (`core/lib/reader.ts`). Core and
  `App` never branch on a market's names: they ask `moduleFor(modules, name)` (the market
  claiming the name, else NSE) and never call a module's hook in a loop. The list is
  filtered at run time by `health.modules` (`useModules()`), so a page against a backend
  running fewer markets shows only those.
- **Trades on the page** (spec §11.4): `modules/trade/module.ts` has a `TradingContribution`
  (its page, the open trades panel, an overlay, `SignalActions` under a signal, the ticket).
  Core and the markets reach it only through `useTrading()` / `useTicket()`, and must work when
  it is absent: no trade buttons, panel or pages, and `#bank` / `#trades` open the dashboard.
  Market tests use the stub in `core/test/trading.tsx`.
- `core/api/ws.ts:MarketSocket` keeps one WebSocket with exponential reconnect. One Zustand
  store per module: core's `core/state/store.ts` (bias, signals, charts, quotes, news,
  `selectedIndex` and each module's `tabs`), `modules/nse/store.ts`,
  `modules/bullion/store.ts` and `modules/trade/store.ts` (`trades`, `bank`, `chartTradeId`). The `hello` frame replaces all live state (core's part, each
  module's, then `settleTab`: an open tab no market offers moves to the first offered).
  Core's frames (`bias`, `signal`, `signal_live`, `chart_bar`,
  `chart_forming`, `quotes`, `health`, `parameters`, `news`) are handled in the client; a
  module's (`tick`, `chain`, `candle`, `stats`, `flow`; `bullion`, `bullion_candle`,
  `bullion_chain`; `paper_trade`, `bank`) go to the module that declares them (`frameRoutes`). `pong` answers the
  client's ping. Live data is never polled.
- Admin → Logs reads the server's log, one file per app, `data/logs/tradedisha-<app>.log`
  (rotating JSON lines with `app` and `pkg`; the older `tradedisha.log` is the full app's
  history; `core:logs.py`, set up by `create_app` only when it builds its own settings, so
  tests leave logging alone; `testsupport:logs.py` sets it up and puts it back), and
  `feed_events` (`core:api/logs.py`; each row's `source` package and `app`, its kind
  declared by that package: `EventKind` in `core:store/feed_events.py`, on its `AppModule`
  or `ConnectorDeclaration`). The drawer filters the log by package and has an "All apps"
  switch for every app's log and events. Check the log file first when asked about
  errors; its first line at each start (`starting app=...`) says what ran. Secrets are
  masked (`hide_in_log`): a connector hands over each credential it reads.
- The Data drawer (Admin → Data) shows raw broker ticks from a socket of its own,
  `/ws/raw` (`core:api/raw.py`, `core/api/rawFeed.ts`), open only while its tab shows, so its load
  never touches `/ws`. `MarketSocket` records each frame in `core/lib/frameLog.ts` (outside the
  store) for the drawer's Sent to browser tab.
- Read a store slice that changes with the frames (prices, chains, bullion, flow, stats,
  the live signal or trades) in the component that shows it (`core/components/Live/Live.tsx`,
  `modules/trade/components/TradeLive/TradeLive.tsx`),
  never in `App`: read there, every frame re-renders the whole page (`apps/full.test.tsx`
  checks). `App` selects small values (`useShallow`). `useNow` is
  one shared timer per interval.
- The tabs are grouped by exchange (`core/lib/tabs.ts`): NSE has the indices (NIFTY);
  MCX has one tab per contract (`GOLD`,
  `GOLDM`, `SILVER`, `SILVERM`, `METAL_TABS` in `modules/bullion/store.ts`). Each exchange's label
  hides or shows its tabs (`tradedisha.hiddenExchanges`, display only). `selectedIndex`
  is any of those ids, and the metals are not in `instruments`; code keyed by the selected
  index must allow for it. A bullion tab shows only while its data exists. The main-column
  panels show the **focus** (`core/App.tsx`): the selected tab's index or metal; bias, signals
  and gates are keyed by that name.
- A waiting signal carries `live` levels (entry, target, stop at the current price); the
  `signal_live` frame refreshes them once a second and never revives an ended signal.
- `core/api/client.ts` is plain `fetch` for history and mutations; the trades' and the bank's
  calls are in `modules/trade/api.ts`.
  Paper-trade actions wait for the server (no optimistic UI) because the fill price comes
  from it.
- `core/api/types.ts` (core's) and the `types.ts` of `modules/nse`, `modules/bullion` and
  `modules/trade` are a hand-written mirror of `core:api/schemas.py` and the WS frames, split by the module that reads them.
  Change both sides together.
- Every frame carries `t_src`, `t_in`, `t_out`; `core/lib/latency.ts` adds receive and paint
  times and posts a per-minute summary. `?debug=1` shows the overlay. Budget: ingest to
  painted under 250 ms p95.
- Time on the page: anything compared with market timestamps (signal expiry, trade entry,
  ticks, minutes) uses `useMarketNow` (`core/lib/marketClock.ts`, re-based on each frame's
  `t_mkt`), so a replay reads as the recorded day. `useNow` is the wall clock, for
  headlines and latency only.
- Routing is the URL hash (`core/lib/view.ts`): `#trades` is the Trade page, `#analytics`
  its analytics, `#bank` (and the old
  `#journal`) the same page on its bank statement (`PageEntry.also`, `useHash`). Browser preferences
  (panel sizes, minimised panels, details open) go through `core/lib/usePref.ts` to
  `localStorage`.
- Dates are shown as DD/MM/YYYY; the API, config and file names stay ISO.
- Components live in `components/<Name>/<Name>.tsx` with the test beside them.

## Documents and how work is organised

- `docs/intent.md` requirements, `docs/spec.md` design (section numbers are cited in code
  comments), `docs/plan.md` milestones, `docs/signal.md` how a signal is worked out
  (section 1 what the markets share, Part A NIFTY, Part B gold and silver),
  `docs/developer.md` a guided reading of the code (section 0 how the suite is put
  together, section 1 the signal from tick to screen, section 2 the checklists for adding
  a market or a connector), `docs/dd.md` data dictionary (with each table's owning
  package), `docs/enhancements.md` enhancements (the companion to intent.md),
  `docs/bias_research.md` the research on NIFTY's factors, `docs/strike_ladder_analysis.md`
  an analysis of ATM ±3 signals (not built), `docs/deploy.md` the plan for running an app
  on a cloud server (enhancement 86; its Part 3, the server, is not built), `docs/tdv2.md`
  the plan for enhancement 77 (the full, NSE-only and bullion-only apps; built, kept as a
  record).
- **Enhancements are documented in enhancements.md, as a companion to intent.md.** A new
  request gets its own numbered item there: what was asked, what was decided (with the
  owner, and the builder's calls) and where it is built. Do not edit intent.md for it.
  From time to time the owner compacts by hand, merging the enhancements into intent.md
  as if they had always been requirements and taking the merged items out of
  enhancements.md (git keeps them; the numbers carry on); until then intent.md plus
  enhancements.md together are the requirements. Only change intent.md when the owner
  asks for that.
- spec.md describes the design as it is, as one design: no milestone tags, dates or
  "added later" wording. It is in seven parts (the suite, core, connectors, macro, NSE,
  bullion, quality; spec §1 to §31), each section opening with the package that owns
  it. Its section numbers stay fixed (code and the docs cite them, `spec §19.4`): a new
  topic is a new subsection at the end of the section it belongs to, never a renumbering.
  `core:tests/test_spec_citations.py` checks that every `§` in code, tests, the page and
  the living docs names a heading of spec.md (or of signal.md, written `signal.md §…`).
- Work is done in milestones; each ends with a runnable demo, one commit
  (`Milestone N: ...`) and the README's "What it does" summary kept current. A behaviour
  change is reflected in enhancements.md, spec and plan as well as the code; plan.md is
  the build history.
- **Finishing a piece of work (the owner's rule):**
  1. Once the implementation is done and `make check` is green, stop and ask the owner
     whether to run an end-to-end test of it in the running app. Do not skip the
     question, even if a test copy was already checked.
  2. **Never commit without the owner's explicit confirmation**, even when a plan
     includes a commit step and even for small doc changes such as this file. Show what
     would be committed and wait for a yes.
- Trading logic (indicators, signal rules, paper-trade exits) is written test-first, with
  table-driven lifecycle tests and hypothesis property tests for score bounds.

The original plan named some tools that were not adopted (plan.md "Stack" lists them).
Trust `pyproject.toml` and `package.json`: there is no SQLAlchemy, numpy, orjson,
import-linter, TanStack Query, TanStack Virtual, Playwright test suite or OpenAPI type
generation. Within a package the layering holds by convention: `api` depends on `engine` /
`market`, which depend on `store`; between packages the boundary test enforces it (above).

## Code standards enforced by the gates

- Python 3.12, ruff with a broad rule set including `ANN` (annotate everything), `T20`
  (no `print`) and `PL` with at most 8 arguments, line length 100, mypy strict with the
  pydantic plugin over every package's `src` and `tests`. pytest uses
  `--import-mode=importlib`, so a test folder has no `__init__.py` and test modules import
  only from `tradedisha.*`.
- pytest runs with `asyncio_mode = "auto"`; async tests need no marker.
- Helpers two test modules share live in `backend/packages/testsupport/` (imported as
  `tradedisha.testsupport`), under public names; a
  test module never imports from another. testsupport depends on core alone, so the app
  gates can load it: `testsupport:app.py` (core only) gives the `client` fixture's typed
  state (`app_state`, `feed_session`), `publish`, and `wait_until` / `eventually`:
  wait for a condition, never sleep for a guess. A market's or connector's helpers go in
  its own module, which imports it (`testsupport:nse.py`: `nse_of`, `wait_for_chain`,
  `hold_option_prices`, ...; `bullion.py`: `bullion_of`; `macro.py`: `macro_of`), never in
  `app.py`. `FullSettings` (`settings.py`, the `settings` fixture) is for the full app's
  tests; a lean app's tests build theirs with `testsupport:apps.py:app_settings`.
  A test that opens a paper trade on the
  synthetic feed calls `hold_option_prices` first, or the random walk can hit its target
  or stop mid-test.
- Frontend tests build API objects with the fixtures, whole and typed, not partial `as
  unknown as` casts: core's in `src/core/test/fixtures.ts` (`makeSignal`,
  `makeHello`, ...), a module's in its own `modules/<name>/test/fixtures.ts` (`makeIndex`,
  `makeMetal`, `trade`, `makeBank`). A
  test loads the markets as the socket does (`applyHello(makeHello({...}), APP.modules)`),
  resets every store with `apps/test/modules.ts:resetStores`, and renders a component that
  reads the modules inside `apps/test/WithModules.tsx`.
- TypeScript strict, typescript-eslint strict with zero warnings allowed, Prettier.
