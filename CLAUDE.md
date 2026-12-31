# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this
repository.

## What this is

TradeDisha is a single-user, localhost trading assistant for NSE index options
(NIFTY). It takes a live broker feed, computes a bullish/bearish bias at each
1-minute close, raises buy-call / buy-put signals with the evidence shown, and tracks
paper trades. It does the same for MCX gold and silver futures (buy or sell the near-month
future, MCX tabs), and shows NSE's shares live on a tab of their own, paper-traded by hand
(no signals). One Python process (FastAPI + asyncio + one SQLite database, in two files) and one React page.

**Hard rule: there is no real-order code path, and none is ever added, not even behind a
flag.** The Upstox code covers auth, market data, instruments and candles only.

## Commands

Python is managed with uv and lives in `backend/`, a uv workspace; run every `uv` command
from there (a plain `uv sync` installs every package through the root's `dev` group). Never use
pip, `python -m venv`, poetry or conda: add and remove dependencies with `uv add` (`--dev` for a
development tool) and `uv remove`, and never edit `uv.lock` by hand.
The frontend uses npm in `frontend/`.

```bash
make setup      # uv sync, npm install, install the pre-commit hook
make backend    # API with reload, on the repo .env's TRADEDISHA_BIND_PORT (8001 here: the live app has 8000)
make frontend   # Vite on http://localhost:5173, proxies /api and /ws to the backend
make dev        # both at once (the backend stops when the frontend does, or on Ctrl-C)
make try        # see a change in the browser: the app from source in a throwaway home, the page
                # on :5174, nothing built. DAY=2026-12-24 replays that day, cloned from the live
                # home (read only); APP=, SPEED=, FROM=11:00 (the hours before it flat
                # out), BOOKS=1 (the live trades, bank and parameters, no login; in a replay the
                # last backup before its day). LIVE=1: beside the live app on its prices, today
                # replayed and going on from its recording, which is only read. REPLAY_SHARES=0
                # leaves the shares (and the Equity tab) out of a replay. Ctrl-C removes the home
                # (uncommitted code runs with try, dev and start; only a release needs a commit)
make release    # put HEAD on the owner's live app (COMMIT=, APP= to change the app): built from the
                # commit in a clone of its own, backed up, switched, restarted; one that does not
                # start is taken back and its data put back as it was (spec §2.5); rollback
                # (RESTORE=1: past a database change, losing what was done since), releases,
                # live-app APP=, live-status, live-logs, live-stop, live-start, live-check
                # (deploy.md, Part 5); a pushed commit can also go live from Admin → App
make live-proxy # the live app at https://tradedisha.local behind Caddy (deploy/proxy/Caddyfile, for a
                # server too); refused with the sign-in off. live-proxy-status, live-proxy-remove
make start      # build the working folder's bundle (dist/<app>/) and run it on the .env's port, the repo as home
make start APP=nse      # the NSE-only app; APP=shares, APP=bullion the other lean ones (also on
make dev APP=bullion    # backend, build and dev); unset, TRADEDISHA_APP in .env, else full
make start APP=nse,shares   # apps in a list run as one (spec §2.2); full is never in a list
make build APP=bullion  # the bundle alone: wheels, page, config, pinned pyproject, run.sh
make accept     # accept the day's disclaimer without the page (YES=1: without asking; spec §9.5)
make user-new NAME=...  # a user for a server, before it is deployed: into deploy/home.env; user-add,
                # user-list, user-reset, user-remove: this home's database (spec §9.6)
make env-example        # regenerate .env.example from the settings models
make test       # while working: only the tests the changes need, backend and page (spec §32.1)
make check      # every gate: ruff check, ruff format --check, mypy, every test (in parallel), the
                # app gates, then frontend check
make gate APP=bullion   # one app gate: in backend/.venv-<app> (that app's packages only),
                        # mypy, test collection, the smoke test and the page's bundle (spec §32)
make bench      # what each app costs to run (spec §12.6): CPU, memory, disk, latency, on a
                # recorded stretch; first make bench-fixture. bench-attach measures the app
                # running on :8000 (reads only), bench-docker finds the smallest server
make compact    # one-off: shrink a database an earlier build made (stop the app first)
make split      # one-off: divide a one-file database into the books and the recorded data
                # (stop the app first; spec §8.1)
make backup     # back the books up now; the running app does it at its start and every hour (spec §8.3)
make move-market-data   # move every day before today into day files (stop the app first; the running
                # app moves each new day by itself; spec §8.4)
```

Individual gates and single tests:

```bash
cd backend
uv run pytest packages/bullion                                 # one package's tests
uv run pytest apps/bullion/tests                               # one app's (full: two markets at once)
uv run pytest -n auto --maxprocesses 8                         # every test, in parallel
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
`shares:config.py`, `macro:config.py`, `bullion:config.py`, `upstox:config.py`,
`ctrader:config.py`), named by its module or connector (`settings_model`); the app's settings are
one object of a class composed from its packages' models (`core:appsettings.py`), and a package
reads its keys through `settings_as(settings, NseSettings)` (the parts' `settings` property does
it). They come from the home folder's `.env`, then `.env.<app>`, then the real environment; the
home folder is `TRADEDISHA_HOME` (real environment only; the repo by default) and relative paths
are its. A new key goes in its package's model with a docstring (the help in `.env.example`),
then `make env-example` (a test checks the file is current). Tests build the full app's settings
with `testsupport:settings.py:FullSettings`, and a package's own tests its own model. The feeds:

- `synthetic` (default): random-walk market, ticks around the clock, ignores market hours. NIFTY,
  `TRADEDISHA_SYNTHETIC_SHARES` F&O stocks (20; `shares:instruments/synthetic_master.py`), and
  (`TRADEDISHA_SYNTHETIC_MCX`, on by default) MCX bullion and the macro contracts from generated
  instruments (`macro:instruments/synthetic_master.py`,
  `bullion:instruments/synthetic_master.py`); the test fixtures turn MCX off. Tests use this
  through the `settings` / `client` fixtures in `testsupport:plugin.py`.
- `replay`: replays a recorded day from SQLite and drives the app clock from tick timestamps.
  `TRADEDISHA_REPLAY_SPEED=0` runs flat out; `TRADEDISHA_REPLAY_DROP` withholds time ranges for
  fault injection; `TRADEDISHA_REPLAY_BULLION=true` also replays the day's `bullion_ticks`, the
  recorded cTrader spot prices included (contracts from the cached MCX file, no network);
  `TRADEDISHA_REPLAY_SHARES=true` replays its `share_ticks`. Each app replays its own markets'
  tables (`MarketPart.table`): the bullion app plays `bullion_ticks` alone and the shares app
  `share_ticks`, without the flag, and each takes the latest day from its own. Replay does not
  re-record ticks.
- `upstox`: live feed; on Upstox's year-long Analytics Token (the default, saved in Admin →
  Upstox, spec §13.4), or a daily login through the app, which needs the API key/secret. MCX hours
  are `TRADEDISHA_MCX_OPEN` / `TRADEDISHA_MCX_CLOSE` (23:30, or 23:55 while the US is on
  standard time; changed by hand). Holidays of both exchanges are fetched from Upstox into
  `market_days`; a line in `config/nse/nse-holidays.txt` or
  `config/macro/mcx-holidays.txt` wins for its day (spec §4.1). US data releases that
  pause bullion signals are hand-kept in `config/bullion/us-events.txt` (IST; spec §25).

Live recordings are kept in a separate file (`TRADEDISHA_DB_PATH=data/live.sqlite`)
because synthetic and live data use the same instrument keys. `data/` is gitignored.

**The owner's live app is not in the repository** (deploy.md, Part 5): its home is
`~/apps/tradedisha` (`.env` with the credentials, `config/`, `data/live.sqlite` and its day files,
logs in `data/logs/`, its releases and the link to the one that runs). The repository's `.env` is a development one. Read the
live home, never write to it: a tool that needs the recordings takes
`--db ~/apps/tradedisha/data/live.sqlite` (and finds a day's instrument file beside it,
`nse:tools/instrument_files.py`), and only `make release` and its companions change what
runs. A restart while a market is open is the owner's decision.

## Backend architecture (`backend/packages/`)

The backend is a uv workspace of packages, each `packages/<name>/src/tradedisha/<name>/`
(`tradedisha` is a PEP 420 namespace, with no `__init__.py` of its own) with its tests beside it
in `packages/<name>/tests/`: `core`, the connectors `upstox`, `ctrader` and `coinbase`, the
markets `macro`, `nse`, `shares` and `bullion`, the feature `trade` (paper trades, the bank, the
hints), and `testsupport` (development only). `apps/full`, `apps/nse`, `apps/shares` and
`apps/bullion` each hold one declaration (`core:apps.py:AppDeclaration`); tests that start
an app are in its `tests/` (`apps/full/tests/` for two markets at once). Paths below are written `<package>:<path in the
package>`. The layering is checked by `backend/packages/core/tests/test_boundaries.py`: core ←
connectors, core ← trade, core ← shares, core ← macro ← {nse, bullion}; markets never import a
connector nor each other, nothing imports `trade`, and core imports no market (its list of known
crossings is empty and stays so). `backend/packages/core/tests/test_no_orders.py` scans every
installed connector, and `trade`, for an order, position or trade call; `trade` may import
nothing that reaches a network.

Where a new thing goes (docs/developer.md section 2 has the checklists):

- **Core**: what every market uses (the clock, the bus, candles, chart bars,
  the database, the API and WS frame, logs), never naming a market. A market
  reaches core only through the seams (`AppModule`, `MarketPart`, `FrameSource`,
  `ParamSection`, `EventKind`, `TickStoreKind`).
- **A market package** (`nse`, `shares`, `bullion`): its instruments, indicators, engines, tables,
  routes, frames, parameter section and page module. A new market is a new package with
  its `AppModule` entry point, added to the apps that carry it.
- **macro**: data both markets' votes read (USD/INR, crude, the MCX gold and silver near
  futures, MCX's clock); a market may import macro, never the other market.
- **A connector** (`upstox`, `ctrader`, `coinbase`): everything that talks to a broker, served to the
  markets only as capabilities on a role. A new broker is a new connector package with a
  `ConnectorDeclaration`; it never gains an order, position or trade call.
- **A feature** (`trade`): a module that is no market, listed in an app's `features` and
  after its markets in the module order. An app without `trade` has signals and no trades.
- **An app**: `backend/apps/<app>` (its `AppDeclaration`) and `frontend/src/apps/<app>.ts`,
  listing the same markets and connectors in the same order (a test checks).

**Connections** (`core:connections/`, spec §6.1): each connector package (`upstox`,
`ctrader`, `coinbase`) declares a `ConnectorDeclaration` in the `tradedisha.connectors` entry-point
group, and `build_state` opens one connection per connector (`AppState.connections`).
Markets never call a broker: they take capability objects (`InstrumentSource`,
`CandleSource`, `DailyCandleSource`, `QuoteSource`, `OptionChainSource`,
`ExpiredOptionSource`, `NewsSource`, `LoginState`, `MarketDaySource`; core types only) from the session. The session's `ConnectionHub` binds roles to connections
(`exchange_feed`, `spot_metals`, `metal_futures`, from the settings of those names; replay and
synthetic are one `StandIn` on `exchange_feed`), counts each market's keys per connection (owners
`nse`, `nse_next`, `shares`, `bullion`, `bullion_options`, `macro`, `world`, `world_futures`, and
`nse_held` / `bullion_held` for open trades' contracts), pumps every stream onto the tick bus and
reports health per connection (`limited`: Upstox's two-socket limit). Tests fake Upstox's REST with `testsupport:upstox.py:upstox_rest`.

`core:main.py:build_state` constructs every long-lived object once and hangs it on `app.state.td`
as an `AppState`; routers reach it through the `State` dependency in `core:api/deps.py`.
`TRADEDISHA_APP` (`full`, `nse`, `shares`, `bullion`, or a list: `nse,shares`) picks the app
(`core:modules.py:select_app`): an ordered list of market modules. Each market package declares
an `AppModule` (`nse:module.py`, `shares:module.py`, `bullion:module.py`, `macro:module.py`; the
`tradedisha.modules` entry-point group) giving its routers, its frame source
(`core:api/frames.py:FrameSource`), its signal part, its quotes and its **market part**
(`MarketPart`: `nse:market/part.py:NseMarket`, `shares:market/part.py:SharesMarket`,
`bullion:market/part.py:BullionMarket`, `macro:market/part.py:MacroMarket`). The first market in
the app gives its clock, liveness and banner (MCX's in the bullion app). The centre of the
runtime is `core:market/session.py:Session`, which owns the connection hub, builds the parts and
drives them in the app's order; each part's `load()` wires its piece of the pipeline:

```
ConnectionHub (core:connections/hub.py): one pump per MarketDataProvider stream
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
       -> RawTap (core:api/raw.py; the Live Feeds drawer's /ws/raw: every tick, display only)
       -> ChartBars (core:market/chart_bars.py; the chart's 10 s / 30 s / 5 m bars and the bars
          still open, display only; never the bias)
       -> ShareTracker (shares:market/tracker.py; every share on the list, own CandleBuilder)
            -> share_tick_store (share_ticks; skipped in replay)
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

Bullion is loaded with the `upstox` provider, on the synthetic feed with `synthetic_mcx`, or in a
replay that plays `bullion_ticks` (`replay_bullion`, or the bullion app).
`macro:market/tracker.py:MacroTracker` is loaded the same way: NSE's USD/INR future, MCX crude
and the MCX gold and silver near futures (its own copy, so NIFTY's gold vote never reads the
bullion tracker; the shared key is subscribed once), read by the macro group of both biases
(`macro:indicators/votes.py`; the metals' `peer_metal` and `world_metal` are in
`bullion:indicators/metals.py`). Spot gold and silver (`bullion:market/world.py:WorldTracker`,
spec §23.2) come from cTrader's Open API on a socket of their own, the `spot_metals` connection
(`ctrader:connection.py`, `ctrader:feed/stream.py`; it can send only the messages in `SENDABLE`,
never a trading one), published on the same tick bus as `CT|<symbol>` keys
(`core:connections/sources.py:spot_key`), for the bullion `world_metal` vote; the credentials are entered
in Admin → cTrader (`ctrader:auth.py`, `ctrader_credentials`) and
`Session.restart_role(SPOT_METALS)` reopens the stream on them (`ConnectionHub.restart`) without
a restart. The world's gold and silver futures (spec §23.4) are a second `WorldTracker`
(`BullionMarket.futures`) on Coinbase's public quotes (`coinbase:connection.py`, no login), the
`metal_futures` connection, as `CB|<contract>` keys; `BullionMarket.find_futures` picks the most
traded contracts in the background after the start, and `world_metal` reads them only with
`bullion.world_price = "future"`. A replay that plays `bullion_ticks` plays the recorded `CT|`
and `CB|` ticks on its one stream, so the world vote reads as it did live. Every `MCX_FO|` /
`NCD_FO|` / `CT|` / `CB|` key is a side market (`Session.is_side_market`): never the index
candles or liveness, recorded in `bullion_ticks`. So is every `NSE_EQ|` key (a share), recorded
in `share_ticks` (`core:store/ticks.py:table_for`). (`US|` is too: a recorded day may
hold such ticks, and nothing reads them.) `nse:market/gift.py:GiftNifty` is
not on the socket: Upstox has GIFT Nifty only as `GLOBAL_INDEX|SGX NIFTY`, refreshed every 120 s,
so it is fetched over REST once NSE is open, stored per day in `gift_nifty` (replay and
`nse:tools/score.py` read that row) and used only as NIFTY's opening-gap vote in the macro group.

Headlines (spec §11) sit outside this pipeline: `core:market/news.py:NewsService` hangs on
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
  `shares:parameters.py:SharesParams`, the orders' times;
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
- **Paper trades are behind a seam** (`core:engine/trading.py`, spec §28). A market opens its
  book with `session.trading.open_book(BookSpec(...))` and calls it after its signals;
  `trade:module.py` gives the session its `Trading` (`NoTrades` without it). Core and the
  markets never import `trade`; its older tables stay in
  core's shipped migrations, and a new one goes in its own (`trade:store/migrations/`).
  A trade is `INTRADAY` or `CARRY` (spec §28.7). `PaperTradeManager._settle_up` does what falls
  due day by day, and start-up runs it for the days missed, so a new end-of-day step goes there
  and must do nothing the second time.
- **Shares have a book of their own** (`trade:shares/`, spec §30.1), not `PaperTradeManager`: orders
  that wait and fill in parts, and lots. The shares market opens it with
  `session.trading.open_share_book(ShareBookSpec(...))` (`core:engine/share_book.py`). Holdings and
  positions are the open lots added up, never stored, and each fill writes its order, lots and one
  `bank_moves` row in one transaction. `PaperBank` adds those moves to the trades'. Company events
  (`trade:shares/events.py`, `share_events`, spec §30.2) change the lots on the ex-date; a share in
  doubt sells nothing. Upstox lists a changed share's events under its new ISIN alone, and not
  always beforehand.
- **Schema.** Each package owns its tables (spec §8.1): `<package>:store/migrations/NNN_*.sql`,
  registered in the `tradedisha.schemas` entry points (core's always run first) and tracked
  per package in `schema_versions`. `core:store/db.py:connect` applies them; the app passes
  its own packages' schemas, tools and tests get every installed one. A new table goes in a
  new numbered file of the package that owns it; never edit one that has shipped (the
  `001_baseline.sql` files included). `PRAGMA user_version` stays at 18 (the last of the
  numbering before each package had its own), and an unversioned file at any other version is refused.
- **Two files, one connection** (spec §8.1). The books (`db_path`: trades, the bank, signals,
  parameters, users, logins) and, attached as `recorded`, `<name>.recorded.sqlite` (ticks,
  candles, chain and bias minutes, feed events, latency: each package's `Schema.recorded`). A
  query names a table plainly; a PRAGMA of one file names it (`schema_of`). Never write to both
  in one transaction (each file commits alone), never open the file with `sqlite3.connect`
  (use `connect`, or `read_only` for a reader), and remove or list databases with
  `database_files` / `is_books`. A copy of the live database is both files and its day files. A file from before
  the two runs as it is until `make split`. Only the books are backed up (`core:store/backup.py`,
  spec §8.3; off in the tests' settings).
- **Earlier days are in day files** (spec §8.4): a finished day of `ticks`, `bullion_ticks`,
  `share_ticks` and `bias_minutes` is moved out of SQLite into `<name>.days/<table>/<day>.parquet`
  beside the database, read through DuckDB (`core:store/day_files.py`). Read these tables through
  `TickStore`, `BiasStore` or `stored_rows`, never with SQL of your own: it would see only the days
  still in SQLite. The copy runs in a child process and never lets DuckDB open the SQLite file
  (`core:store/move.py`); the app deletes. A migration that changes rows of a moved table already
  stored needs a step that rewrites the day files (`VERSIONS`, `STEPS`, `ROW_CHANGES`; a test
  checks). A copy of the live database is both files and that folder. Say "moved" and "day file",
  not "archive". The app moves once a day from `move_time` on (`storage.move_time` in core's
  parameters, a time that may be empty and is not stored while it is; else the
  `move_market_data_time` setting, 08:00 IST). Off in the tests' settings.
  The connection is a single shared `sqlite3` connection in autocommit mode with WAL.
  Several statements that belong together go in `core:store/db.py:transaction`, never
  `with conn:` (in autocommit mode it opens nothing and commits an enclosing transaction).
- **Write, then adopt** (spec §31): a change is written to the database first and put in memory
  and on the page after, so a write that fails leaves them agreeing (`PaperTradeManager._save`;
  a share fill is written by `trade:shares/ledger.py`, which reads the database alone, and the
  book takes what it wrote after the commit).
  Raw ticks are pruned per **tick store** (`AppModule.tick_stores`, `core:store/owners.py`;
  spec §8.2): a side-market key's owners are recorded per day in `tick_owners` from the
  hub (each part's `owners` names its hub owners; a new owner name goes there), and a row
  goes only when every owner's store has a `prune_marks` mark past its day.
- **One app per home at a time.** The apps on a machine share its home's database, one
  after another; nothing enforces it (owner's call). Two at once would record the shared
  macro ticks in `bullion_ticks` twice and could undo each other's parameter saves (a
  version carries every section as the saving app loaded it). A bundle
  (`scripts/build.sh`, `dist/<app>/run.sh`) is code only; its home is `TRADEDISHA_HOME`,
  else `~/tradedisha`, and the config files it reads are listed by
  `core:tools/config_files.py`.
- **The app does not know where it runs** (spec §2.4): the same bundle on the Mac, a server or behind a
  tunnel. Never branch on a deployment or name one in `backend/`, `frontend/` or
  `scripts/build.sh` (a test scans); a difference is a setting, and a deployment's own files go in a
  deploy folder at the root. `/api/up` lists every open
  market, so a deploy asks the app and keeps no hours of its own.
- **Updates from the page** (spec §2.6, Admin → App): the app runs no command. It reads
  updates.json in the home (`core:updates.py`; any broken file is "nothing known") and leaves a
  request in the home's requests folder; the deployment's updater (`deploy/mac/updates.py`, `live.sh tick`) writes
  the one and acts on the other. Change the file's shape on both sides together
  (`core:tests/test_deploy_updates.py` reads the updater's file through the app's reader).
- **The day's disclaimer** (`core:disclaimer.py`, spec §9.5). `create_app` puts
  `require_disclaimer` on every `/api` router: until it is accepted for the IST day (wall clock, in
  a replay too), anything but a GET answers 403. Never cache whether it is accepted, as
  `make accept` and the other apps write the row themselves. The `client` fixtures accept it; a test
  that starts its own app calls `testsupport:app.py:accept_disclaimer` before changing anything.
- **Signing in** (`core:users.py`, spec §9.6) is off unless `sign_in` is set (a server). On,
  `core:api/signed_in.py` closes every `/api` route and socket, so a new one is covered; one that must
  answer a stranger goes in `OPEN_PATHS` or a connector's `open_paths`, and in
  `apps/full/tests/test_closed_to_strangers.py`. Who is asking is `core:api/deps.py:SignedInUser`, None with
  the sign-in off; the disclaimer is per user, so a frame that says it goes to that user's pages
  only. `OwnSite`, in the same file, refuses other websites' pages in every app, signed in to or not
  (spec §9.7). The app does not start on a `bind_host` other machines can reach with the sign-in
  off, unless `open_bind` says so (the benchmark's container). On the page every call to the API goes through `core/api/client.ts:send`, which finds a 401.
  Users are made on the command line alone. Tests: `testsupport:users.py`.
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
  read-only; a test that needs a connected feed calls `testsupport:app.py:connected(session)`.
- **The day's chart bars are read in a thread** (spec §12.3): `Session.seed_chart` holds the
  keys (`ChartBars.hold`), fills builders of their own on a read-only connection of its own and
  `release`s them on the loop. A thread never touches the shared connection or a live builder, and
  reads a few thousand ticks at a time (`TickStore.iter_key`). What a bias reads back at a start
  (the bullion book, the options) stays before the start goes on.
- **A tick's work does not grow with the day** (spec §12.3). A closed chart bar's lines carry on
  from the bar before (`core:indicators/chart.py:LineRun`); change `overlay_series` and it
  together (a property test holds them equal). The clock keeps a day's hours and the bullion
  chains their keys until they change: nothing at every tick walks the day or builds a list anew.
  A large answer (`/api/chart`) is put together in `asyncio.to_thread`.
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

- **Bullion has its own pipeline** (spec §22, §25). The MCX gold and silver futures come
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

**Shares** (spec §27):

- **Traded by hand**: no bias and no signals; the market gives the share book each share's terms and
  price (`ShareBookSpec`, spec §27.5). An order fills against the five levels, or at its own limit
  when others trade past it; never at the last price.
- The list is every F&O stock (the shares with a stock future in the day's NSE file) and those on
  a watchlist (`share_watchlists`, spec §27.8; no code reads `share_picks`); all of it is
  streamed and recorded, the five book levels included (`Tick.depth`,
  packed into `share_ticks.depth`; the best bid and ask are read back from it).
- **Two ways to the page.** The list's prices go once a second in the `shares` frame; the open
  share's every move goes on its own socket, `/ws/share/{symbol}` (`core:api/sockets.py`,
  `core/api/ownSocket.ts`, spec §9.4). Never put per-tick share frames on `/ws`.
- **A share's key is its ISIN** (`NSE_EQ|INE...`), which a split changes: find a kept share by its
  symbol when the key is gone. Funds (`INF`) are not shares and are left out.
- **A short sale** (spec §30.3) is a lot with `short` set: its sale opens it, so `day`, `price` and
  `order_id` are the sale's and the `sold_`/`sale_` fields the purchase's. Ask `Order.opens`, never
  `side`, whether an order opens or closes. One nobody sells back gets the product `AUCTION`, which
  only the book gives, and waits for `SharesMarket.ask_auctions`.
- **Margin funding** (spec §30.4) is the product `MTF`: a kept lot with `borrowed` and a
  `margin`. Use `lots.py:KEPT` for what is held from day to day (`DELIVERY` and `MTF`), never
  `DELIVERY` alone. `trade:shares/loans.py` does the interest, the evening's margin and the calls
  from `ShareOrders._look_after`, before company events for a closing price and after them for a
  late one.
- **Sessions** (spec §30.5): ask `ShareDay.phase` (`core:engine/share_sessions.py`) what a share is
  doing, never `in_session` alone: orders are placed at night for `order_day`, wait in the opening
  and closing auctions (`Order.entered` False until the opening one is over) and trade at the closing
  price until 16:00. While an auction gathers orders the last price is old and the morning's volume
  is only what would trade; `trade:shares/auctions.py:AuctionWatch` reads how it ended. The day's
  evening work is due at `ShareDay.over`, not at the close.
- **The portfolio's evenings** (spec §30.7): `trade:shares/portfolio.py` writes one row of
  `share_portfolio_days` a trading day from `ShareOrders._look_after`, before `events.due()`, and
  never twice. An event's money goes in the first evening written once it is done, which the event
  keeps (`share_events.evening`): never pick events by their ex-date alone. A lot changed by a split
  or bonus since is priced at the daily close alone (`ShareBookSpec.close`, which the broker
  restates), any other at the day's tick first.
- **Company events** are asked for by `SharesMarket.ask_events`, for the shares held only; the book
  does them.
- **Circuit limits come by quote**, once a minute for the whole list; the socket has none.
- Its load fails soft beside other markets and raises when shares are the app's first market.

**Connectors:**

- **Two Upstox logins** (`upstox:auth.py`, spec §13.4): the daily one and the Analytics
  Token. Read the token through `valid_token` / `AuthService.token`, which follow the choice,
  and never send Upstox's logout with the Analytics Token: it would end it for good.
- **Upstox's quirks.** Its full quote returns the live price in `ohlc.close`, and an
  untraded future's daily candles carry placeholder prices
  (`upstox:market/backfill.py:parse_range(..., traded_only=True)`). It stamps ticks with its
  send time (above), and its socket limit is two per account (`limited` health).
- **Prices only.** cTrader's stream can send only the messages in `SENDABLE`
  (`ctrader:feed/stream.py`), never a trading one, Coinbase's only subscribe to the public
  `CHANNELS` (`coinbase:feed/stream.py`), and `core:tests/test_no_orders.py` scans
  every installed connector.
- **Generated code.** `upstox:feed/proto/` is protoc output and is excluded from ruff and
  mypy; do not edit it by hand.

## Frontend architecture (`frontend/src/`)

- **Layout and boundaries** (spec §10.4): `core/` (the page's frame:
  `App.tsx`, the socket, client, core's store and shared components and lib),
  `modules/<market>/` (`nse`, `shares`, `bullion`, `macro`: each a `FrontendModule` in `module.ts`,
  its own store, types, components and test fixtures), `modules/trade/` (the feature: paper
  trades and the bank, the same shape), `connectors/<name>/` (`upstox`,
  `ctrader`, `coinbase`: each a `FrontendConnector` in `index.ts`, its REST calls in `api.ts`), and
  `apps/<app>.ts` (`full`, `nse`, `shares`, `bullion`: an `AppDefinition` listing the backend app's
  markets, features and connectors in its order; `apps/apps.test.ts` checks them against
  `backend/apps`). `main.tsx` alone imports `@app/modules` (`vite.config.ts` points it at
  the app file `TRADEDISHA_APP` names, or a module that joins a list's files, else the `.env`'s,
  else full) and renders `<App app={APP}/>`,
  so `make dev APP=bullion` serves the bullion page. ESLint's local `boundaries/folders`
  rule (`eslint.config.js`, by resolved path, type imports included): core imports no
  module, connector or app (its tests, and a feature's, may use `apps/full` and
  `apps/test`); a module imports core, macro and itself, so a market never imports `trade`; a connector core and itself. `appGuard` fails a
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
- **A module's menus** (spec §10.5): `FrontendModule.menus` puts entries in a menu on the top bar
  (`core/components/ModuleMenus/`), each a `later` drawer; the shares and `trade` share "Equity"
  (Watchlists; Portfolio, Performance and Tax report, with `needs: 'shares'`). A pane opens a
  share on its tab through `core/lib/showInMarket.ts` (`MarketContribution.show`), never by
  importing the shares module.
- **Trades on the page** (spec §10.4): `modules/trade/module.ts` has a `TradingContribution`
  (its page, the open trades panel, an overlay, `SignalActions` under a signal, `ShareActions`
  under a share, the ticket).
  Core and the markets reach it only through `useTrading()` / `useTicket()`, and must work when
  it is absent: no trade buttons, panel or pages, and `#bank` / `#trades` open the dashboard.
  Market tests use the stub in `core/test/trading.tsx`.
- `core/api/ws.ts:MarketSocket` keeps one WebSocket with exponential reconnect. One Zustand store
  per module: core's `core/state/store.ts` (bias, signals, charts, quotes, news, `selectedIndex`
  and each module's `tabs`), `modules/nse/store.ts`, `modules/shares/store.ts`,
  `modules/bullion/store.ts` and `modules/trade/store.ts` (`trades`, `bank`, `shareBook`,
  `chartTradeId`). The `hello` frame replaces all live state (core's part, each module's, then `settleTab`: an open
  tab no market offers moves to the first offered). Core's frames (`bias`, `signal`,
  `signal_live`, `chart_bar`, `chart_forming`, `quotes`, `health`, `parameters`, `news`) are
  handled in the client; a module's (`tick`, `chain`, `candle`, `stats`, `flow`; `bullion`,
  `bullion_candle`, `bullion_chain`; `shares`, `share_list`; `paper_trade`, `bank`,
  `share_book`) go to the module that declares them (`frameRoutes`). `pong` answers the client's ping. Live data is never
  polled.
- Admin → Logs reads the server's log, one file per app, `data/logs/tradedisha-<app>.log`
  (rotating JSON lines with `app` and `pkg`; a `tradedisha.log` beside it is read as the
  full app's; `core:logs.py`, set up by `create_app` only when it builds its own settings, so
  tests leave logging alone; `testsupport:logs.py` sets it up and puts it back), and
  `feed_events` (`core:api/logs.py`; each row's `source` package and `app`, its kind
  declared by that package: `EventKind` in `core:store/feed_events.py`, on its `AppModule`
  or `ConnectorDeclaration`). The drawer filters the log by package and has an "All apps"
  switch for every app's log and events. Check the log file first when asked about
  errors; its first line at each start (`starting app=...`) says what ran. Secrets are
  masked (`hide_in_log`): a connector hands over each credential it reads.
- The Live Feeds drawer (Admin → Live Feeds) shows raw broker ticks from a socket of its own,
  `/ws/raw` (`core:api/raw.py`, `core/api/rawFeed.ts`), open only while its tab shows, so its load
  never touches `/ws`. `MarketSocket` records each frame in `core/lib/frameLog.ts` (outside the
  store) for the drawer's Sent to browser tab. The drawer and the page `#feeds` (core's own,
  `core/components/LiveFeeds/liveFeedsEntry.ts`, which `#data` opens too; opened in a new tab from the drawer) both show
  `LiveFeedsView`. What is stored, and deleting old ticks, is the Storage drawer (Admin → Storage,
  `core/components/StorageDrawer/`): sizes from `/data/disk` (`core:store/disk_use.py`: each file in
  one line, so the lines add up to the total; a connector names the files it downloads in
  `ConnectorDeclaration.data_files`), tick counts from `/data/usage`.
- **Frames are applied once per screen refresh** (spec §12.4): a socket puts each frame in a
  `FrameBatch` (`core/lib/frameBatch.ts`), applied in order at the next animation frame. In a
  test `FakeSocket.message` applies at once and `arrive` leaves the frame waiting. A store takes
  a frame through `keepSame` / `keptIn` (`core/lib/keep.ts`) so an unchanged row keeps its object
  (the rows' `memo` depends on it), and its `set` returns the state itself when nothing changed.
- **Later parts.** The drawers are `lazy`; the Trade page, the ticket and a trade's chart are
  `later(...)` parts (`core/lib/later.tsx`), in files of their own. Keep what the dashboard draws
  from importing them (`modules/trade/components/TradeLive/hooks.ts` and
  `modules/trade/components/TradePage/TradePageLive.tsx` hold what both need).
- Read a store slice that changes with the frames (prices, chains, bullion, flow, stats,
  the live signal or trades) in the component that shows it (`core/components/Live/Live.tsx`,
  `modules/trade/components/TradeLive/TradeLive.tsx`),
  never in `App`: read there, every frame re-renders the whole page (`apps/full.test.tsx`
  checks). `App` selects small values (`useShallow`). `useNow` is
  one shared timer per interval.
- The tabs are grouped by exchange (`core/lib/tabs.ts`): NSE has the indices (NIFTY) and the
  shares' one tab (`SHARES`, shown as "Equity": `tabLabels`); markets that name the same
  `exchange` share a group; MCX has one tab per contract (`GOLD`, `GOLDM`, `SILVER`, `SILVERM`,
  `METAL_TABS` in `modules/bullion/store.ts`). Each exchange's label hides or shows its tabs
  (`tradedisha.hiddenExchanges`, display only). The shares' tab is without the signal, bias,
  trades and history panels (`MarketContribution.absent`). `selectedIndex` is any of those ids,
  and the metals are not in `instruments`; code keyed by the selected index must allow for it.
  A bullion tab shows only while its data exists. The main-column panels show the **focus**
  (`core/App.tsx`): the selected tab's index or metal; bias, signals and gates are keyed by
  that name.
- A waiting signal carries `live` levels (entry, target, stop at the current price); the
  `signal_live` frame refreshes them once a second and never revives an ended signal.
- `core/api/client.ts` is plain `fetch` for history and mutations; the trades' and the bank's
  calls are in `modules/trade/api.ts`.
  Paper-trade actions wait for the server (no optimistic UI) because the fill price comes
  from it.
- `core/api/types.ts` (core's) and the `types.ts` of `modules/nse`, `modules/shares`,
  `modules/bullion` and `modules/trade` are a hand-written mirror of `core:api/schemas.py` and
  the WS frames, split by the module that reads them. Change both sides together.
- Every frame carries `t_src`, `t_in`, `t_out`; `core/lib/latency.ts` adds receive and paint
  times and posts a per-minute summary. Admin → Latency is the pane (`LatencyDrawer`; the sums in
  `core/lib/latencyHops.ts`), `?debug=1` the small overlay. Budget: ingest to
  painted under 250 ms p95.
- Time on the page: anything compared with market timestamps (signal expiry, trade entry,
  ticks, minutes) uses `useMarketNow` (`core/lib/marketClock.ts`, re-based on each frame's
  `t_mkt`), so a replay reads as the recorded day. `useNow` is the wall clock, for
  headlines and latency only.
- Routing is the URL hash (`core/lib/view.ts`): `#trades` is the Trade page, `#analytics`
  its analytics, `#shares` its shares, `#bank` the same page on its bank statement
  (`PageEntry.also`, `useHash`), `#feeds` the live feeds, in every app, with no button in the
  top bar. Browser preferences
  (panel sizes, minimised panels, details open) go through `core/lib/usePref.ts` to
  `localStorage`.
- Dates are shown as DD/MM/YYYY; the API, config and file names stay ISO.
- Components live in `components/<Name>/<Name>.tsx` with the test beside them.

## Documents and how work is organised

- The documents describe **version 1**: `docs/intent.md` requirements, `docs/spec.md` design
  (section numbers are cited in code comments), `docs/plan.md` the implementation plan. The guides:
  `docs/signal.md` how a signal is worked out (section 1 what the markets share, Part A NIFTY,
  Part B gold and silver), `docs/developer.md` a guided reading of the code (section 0 how the
  suite is put together, section 1 the signal from tick to screen, section 2 the checklists for
  adding a market or a connector), `docs/dd.md` data dictionary (with each table's owning
  package), `docs/deploy.md` where the app can run (its Part 3, a cloud server, and Part 4, the Mac
  over Tailscale, are written and not yet tried). `docs/research.md` holds the measurements behind
  the design: NIFTY's factors (Part 1), how the recorded signals turned out and what to change
  (Part 2; the base for the next analysis, rerun with `nse:tools/research.py signals`), the strike
  ladder, not built (Part 3), and what a change costs to test (Part 4). `docs/enhancements.md`
  takes the requests after version 1, what is open, the known bugs, and what is deferred, the
  builder's recommendations included.
- **Enhancements are documented in enhancements.md, as a companion to intent.md.** A new
  request gets its own numbered item there (the numbers start at 1 after version 1): what was
  asked, what was decided (with the owner, and the builder's calls) and where it is built. Do not
  edit intent.md for it. From time to time the owner compacts by hand, merging the enhancements
  into intent.md as if they had always been requirements and taking the merged items out of
  enhancements.md (git keeps them; the numbers carry on); until then intent.md plus
  enhancements.md together are the requirements. Only change intent.md when the owner
  asks for that.
- CHANGELOG.md describes version 1 for the user, and what changes after it goes under "Unreleased"
  (Admin → App shows that section and the newest dated one, 8,000 characters of each). The git tags
  carry on from `release-2.1.1`; those before mark steps in the building of version 1.
- A defect or an improvement noticed along the way and not asked for goes in enhancements.md: a
  defect under "Bugs" with the next D number (none is used twice), an improvement under "Deferred".
  One that is fixed or built is taken out.
- intent.md, spec.md and the guides describe the app as it is, as one design: no milestone tags,
  dates or "added later" wording. spec.md is in nine parts (the suite, core, connectors, macro,
  NSE, bullion, shares, paper trading, quality; spec §1 to §34), each section opening with the
  package that owns it. Its section numbers stay fixed (code and the docs cite them, `spec §18.4`):
  a new topic is a new subsection at the end of the section it belongs to, never a renumbering.
  `core:tests/test_spec_citations.py` checks that every `§` in code, tests, the page and
  the living docs names a heading of spec.md (or of signal.md, written `signal.md §…`). It does
  not read SQL, TOML or the files in `config/`: check a citation there by hand.
- A feature's design goes in spec.md, its milestone at the end of plan.md and the request in
  enhancements.md. Never make design or plan files of their own, such as a `superpowers` folder in
  `docs/`, even when a skill says to.
- The `user-login` branch is a stand-alone proof of concept. Never merge it or plan around it, and
  never run it on a live database: it upgrades the file in a way `main` does not expect.
- Work is done in milestones; each ends with a runnable demo, one commit
  (`Milestone N: ...`) and the README's "What it does" summary kept current. A behaviour
  change is reflected in enhancements.md, spec and plan as well as the code.
- **Finishing a piece of work (the owner's rule):**
  1. Once the implementation is done and `make check` is green, stop and ask the owner
     whether to run an end-to-end test of it in the running app. Do not skip the
     question, even if a test copy was already checked. Run it with `make try` (from source, a
     throwaway home, the page on :5174), never against the live home.
  1a. A commit reaches the live app only by `make release`, and only when the owner asks for it.
  2. **Never commit without the owner's explicit confirmation**, even when a plan
     includes a commit step and even for small doc changes such as this file. Show what
     would be committed and wait for a yes.
- Trading logic (indicators, signal rules, paper-trade exits) is written test-first, with
  table-driven lifecycle tests and hypothesis property tests for score bounds.

For the stack, trust `pyproject.toml` and `package.json`: there is no SQLAlchemy, numpy, orjson,
import-linter, TanStack Query, TanStack Virtual, Playwright test suite or OpenAPI type
generation. Within a package the layering holds by convention: `api` depends on `engine` /
`market`, which depend on `store`; between packages the boundary test enforces it (above).

## Code standards enforced by the gates

- Comments say what the code does and why, in intent.md's and dd.md's words, and cite the spec
  (`spec §29.1`), never an enhancement or milestone number: those are in enhancements.md, plan.md
  and git.

- Python 3.12, ruff with a broad rule set including `ANN` (annotate everything), `T20`
  (no `print`), `DTZ` (no date or time without its zone) and `PL` with at most 8 arguments, line
  length 100, mypy strict with the pydantic plugin over every package's `src` and `tests`. No
  `type: ignore` in a test or in testsupport (`core:tests/test_typed_tests.py`): give a helper
  real parameters, a `TypedDict`, or change a whole object with `dataclasses.replace`. A package's
  `pyproject.toml` lists the libraries its code imports and no other (the boundary test checks):
  `uv add --package tradedisha-<name> <library>`, then `uv sync`. pytest uses
  `--import-mode=importlib`, so a test folder has no `__init__.py` and test modules import
  only from `tradedisha.*`.
- pytest runs with `asyncio_mode = "auto"`; async tests need no marker.
- **A test lives in the lowest place that can run it** (spec §32.2): its package, then its market's
  lean app (`apps/<app>/tests`), and `apps/full/tests` only for two markets at once or the whole
  suite. A book of paper trades is tested in `trade` on signals made by hand
  (`testsupport:trade_book.py:BookHarness`); a market's tests keep what the trade takes from that
  market. The `client` and `settings` fixtures start the app whose folder the test is in.
- `make test` (`testsupport:affected.py`, spec §32.1) picks tests by the code they run (testmon) and
  the definitions they import. A test that reads the repository's files as text goes in its
  `READS` table with what it reads (`core:tests/test_reads.py` checks). Never pass testmon
  `--tmnet`: it sends its record to a server.
- Helpers two test modules share live in `backend/packages/testsupport/` (imported as
  `tradedisha.testsupport`), under public names; a test module never imports from another.
  testsupport depends on core alone, so the app gates can load it: `testsupport:app.py` (core
  only) gives the `client` fixture's typed state (`app_state`, `feed_session`), `publish`,
  `on_loop` (every write to a running app's database goes through it: from the test's own thread
  it can land inside the feed's transaction), `stand_in` (one thing in place of another on an
  object made for the test), and `wait_until` / `eventually`: wait for a
  condition, never sleep for a guess. A market's or connector's helpers go in its own module,
  which imports it (`testsupport:nse.py`: `nse_of`, `wait_for_chain`, `hold_option_prices`, ...;
  `shares.py`: `shares_of`; `bullion.py`: `bullion_of`; `macro.py`: `macro_of`), never in
  `app.py`. `FullSettings` (`settings.py`) is for the full app's tests; a
  lean app's tests build theirs with `testsupport:apps.py:app_settings`. A test that opens a paper
  trade on the synthetic feed calls `hold_option_prices` first, or the random walk can hit its
  target or stop mid-test.
- Frontend tests build API objects with the fixtures, whole and typed, not partial `as
  unknown as` casts: core's in `src/core/test/fixtures.ts` (`makeSignal`,
  `makeHello`, ...), a module's in its own `modules/<name>/test/fixtures.ts` (`makeIndex`,
  `makeMetal`, `trade`, `makeBank`). A
  test loads the markets as the socket does (`applyHello(makeHello({...}), APP.modules)`),
  resets every store with `apps/test/modules.ts:resetStores`, and renders a component that
  reads the modules inside `apps/test/WithModules.tsx`.
- TypeScript strict, typescript-eslint strict with zero warnings allowed, Prettier.
