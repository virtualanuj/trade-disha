# Developer guide

A guided reading of the code. Section 0 is how the suite is put together: its packages,
apps, seams, start-up and database, and how a change is run and tested. Section 1 follows a
signal from the broker's tick to the screen, in the order the data flows, so you can open the
files one after another; it opens with a plain explanation of what a signal is, for anyone who
needs the idea without the code. Section 2 holds the checklists for adding a market, a
connector or a feature.

This is a guide: how to read the code and where to extend it. The design itself, with every
rule and number, is in spec.md, and the guide points to its sections.

Companion documents:

- [signal.md](signal.md): every vote, rule and parameter explained in depth for a
  non-developer.
- [spec.md](spec.md): the design: the suite (spec §1 to §4), core (spec §5 to §12), the
  connectors (spec §13, §14), macro (spec §15), NSE (spec §16 to §21), bullion (spec §22 to
  §26), shares (spec §27), paper trading (spec §28 to §30) and quality (spec §31 to §34).
- [dd.md](dd.md): the data dictionary, with the package that owns each table.
- [deploy.md](deploy.md): where the app runs, and how a commit reaches the live app.

Paths are relative to `backend/packages/` unless they start with `backend/`, `frontend/`,
`config/`, `docs/`, `scripts/` or `deploy/`. Numbers quoted are the defaults in the seed files
(`config/<section>/params.toml`: `nse` for NIFTY, `bullion` for the metals, `shares` for the
shares' orders, `trade` for the hints, settlement, the charges and the paper bank, `core` for
the headlines). Those only seed a new database, so the values in force are whatever the Config
drawer last saved.

---

## 0. How the suite is put together

TradeDisha is a set of Python packages and one React page, put together into four **apps**:
`full` (NIFTY options, NSE's shares and MCX gold and silver), `nse` (NIFTY alone), `shares`
(NSE's shares alone) and `bullion` (gold and silver alone). An app is one process (FastAPI,
asyncio, one SQLite database in two files) and its own page; the apps on one machine use one
database, one at a time (spec §2.3).

**There is no real-order code path.** The connectors read prices, instruments and candles;
every trade is a paper trade, in the app's own database.

### The packages

Each is `backend/packages/<name>/`, its code in `src/tradedisha/<name>/` (`tradedisha` is
a namespace with no `__init__.py`) and its tests in `tests/`. Paths below are written
`<package>:<path in the package>`.

| Package | Kind | What it holds | Imports |
|---|---|---|---|
| `core` | the frame | the clock, settings, the session and the tick bus, candles and chart bars, the bias and signal foundations, the database, the API and the WebSocket hub, logs and latency | no other package of ours |
| `upstox` | connector | the login (the Analytics Token or the daily one), the market-data socket, the REST calls as capabilities, the instrument files | core |
| `ctrader` | connector | spot gold and silver on a socket of its own, its credentials | core |
| `coinbase` | connector | the world's gold and silver futures, public prices with no login | core |
| `macro` | market | USD/INR, crude and the MCX gold and silver near futures, for both biases' macro votes; MCX's clock | core |
| `nse` | market | NIFTY: the option chain, bias, signals, order flow, outcomes, GIFT Nifty, FII and DII figures, the expiry week's chart | core, macro |
| `shares` | market | NSE's shares: which there are, the watchlists, prices, circuit limits, the five-level book, minutes and days, and each share's terms for the orders; no bias and no signals | core |
| `bullion` | market | GOLD, GOLDM, SILVER, SILVERM: tracker, MCX options, spot prices, bias, the desk | core, macro |
| `trade` | feature | paper trades, the share book (orders, lots, holdings), the paper bank that funds both, their charges, payments and settlement, the hints on open trades, their routes and frames | core |
| `testsupport` | tests only | the shared fixtures and helpers (a pytest plugin) | core |

`core:tests/test_boundaries.py` holds the table's last column: core imports no market or
connector, a market imports neither a connector nor another market (macro apart, which nse and
bullion reach through `MacroMarket.of(session)`), and nothing imports `trade`. It also holds
each package's `pyproject.toml` to the libraries its code imports. `core:tests/test_no_orders.py`
scans every installed connector, and `trade`, for an order, position or trade call; `trade`
imports nothing that reaches a network.

### Apps

An app is a package in `backend/apps/<app>/` holding one `AppDeclaration`
(`core:apps.py`), registered in the `tradedisha.apps` entry points: its `markets` in the
order the session drives them, its `features` (`trade`, in every one), its `connectors`, its
`bindings` (which connector serves each **role**, a statement: the settings do the binding, see
below) and, for a lean app, its `position` in a list of apps. The app's `pyproject.toml`
depends on exactly core and the packages the declaration names (each app has a test that calls
`testsupport:apps.py:check_declaration`).

| App | Markets | Connectors |
|---|---|---|
| `full` | nse, shares, bullion, macro | upstox, ctrader, coinbase |
| `nse` | nse, macro | upstox |
| `shares` | shares | upstox |
| `bullion` | bullion, macro | upstox, ctrader, coinbase |

`TRADEDISHA_APP` picks one (`core:modules.py:select_app`). It may be a list (`nse,bullion`),
which `core:apps.py:find_app` joins into one app in the order of each declaration's `position`
(spec §2.2). An app whose markets or features are not installed, or whose markets miss one they
require, refuses to start. The first market is the app's: its clock, liveness and status
banner. The rest comes from the packages: the settings class
(`core:appsettings.py:settings_class`, composed from each package's model), the tables, routes,
parameter sections, feed-event kinds, tick stores and latency hops.

### The module seam: what a market adds

A market package declares an `AppModule` (`core:modules.py`) in the `tradedisha.modules`
entry points (`nse:module.py`, `shares:module.py`, `bullion:module.py`, `macro:module.py`).
Every hook is optional:

- what it is: `name`, `requires`, `settings_model`, `params` (its `ParamSection`),
  `event_kinds`, `tick_stores`, `latency_hops`;
- what it serves: `routers()` and `ws_routers()`, `signal_part()` (its fields on core's
  signal routes, `core:api/signals.py:SignalPart`), `frames(hub)` (its WebSocket frames
  and its part of the `hello`, `core:api/frames.py:FrameSource`), `quotes()` (its rates);
- what runs: `clock()` and `market(session)`, its `MarketPart`; or, for a feature,
  `trading(session)` (below);
- for the research tools: `research_names()`, `near_symbol()`, `symbol_keys()`.

The **market part** (`nse:market/part.py:NseMarket`, `shares:market/part.py:SharesMarket`,
`bullion:market/part.py:BullionMarket`, `macro:market/part.py:MacroMarket`) is the market's
runtime. `core:market/session.py:Session` builds one per market and drives them in the app's
order. Its hooks, all optional too, by when they are called:

- **at the start:** `load(today)` wires its piece of the pipeline, `undo()` takes it off when a
  start fails, `stop()` ends it. `starting_keys()` are the keys it wants, on which role, under
  its owner names (`owners`); `tasks()` its background loops; `universes()` what the synthetic
  feed trades for it;
- **at a tick:** `note_tick()`, for index-side ticks only (a side market's consumers take theirs
  from the tick bus). `table`, `side_key()` and `unrecorded()` say where its ticks are
  recorded, and which are not;
- **every half second:** `close_minutes()`, `timers()`, `track_gaps()`. Liveness and outages are
  one rule, `core:market/gap_watch.py:GapWatch` (spec §4.2): nse, shares and bullion each hold one
  as `gaps`, fed by their own ticks and given their own hours, age and event kinds. After a gap,
  `gap_builders()` and `after_repair()`;
- **for the page:** `live()`, `banner()`, `health_part()`, and the charts' `chart_session()` and
  `minute_builder()`;
- **for the trades:** `trading()`, its paper trades, and `share_book()`, the shares' orders.

A part is reached from a route or a test with `NseMarket.of(session)` (None when the app has
no such market). Its pieces are None until the session has started, and the session is
replaced each day (`Session.fresh`), so hold no reference to one across requests.

### The trade feature: paper trades behind a seam

Paper trading is the package `trade`, a **feature**: a module that is no market, listed in an
app's `features` and after its markets in the module order. Core and the markets know only
`core:engine/trading.py`:

- `Trading` is what the session holds as `session.trading`. It asks each module for
  `trading(session)` and takes the first it is given: `trade:module.py` gives a
  `trade:desk.py:TradeDesk`. Without the feature it is `NoTrades`, whose books do nothing: the
  app has signals and no trades.
- `BookSpec` and `TradeRules` are what a market hands over to get a book. After building its
  signal engine it calls `session.trading.open_book(BookSpec(...))` (`NseMarket.load`,
  `bullion:engine/desk.py`) and gets a `TradeBook`: `on_tick` (target and stop), `on_bias`,
  `tick` (the timers), `mark_gap`, `held_keys`.

Behind the seam, `trade:trades.py:PaperTradeManager` is one market's book (spec §28) and
`trade:bank.py:PaperBank` the one bank that funds every book (spec §29). A change is written to
the database first and taken into memory and onto the page after (`PaperTradeManager._save`,
spec §31). What falls due day by day is done by `PaperTradeManager._settle_up`, which a start also
runs for the days missed. A book is tested in `trade`, on signals made by hand
(`testsupport:trade_book.py:BookHarness`).

### The shares and the share book

The shares market (`shares:market/part.py:SharesMarket`, spec §27) has no bias and no
signals: the shares are traded by hand.

- **The list** is every F&O stock, the shares on a watchlist and those held or on order
  (`shares:instruments/universe.py`, `shares:store/watchlists.py`), all of it streamed and
  recorded in `share_ticks`. A share's key is its ISIN (`NSE_EQ|INE...`), which a split changes:
  find a kept share by its symbol when the key is gone.
- **The prices** are in `shares:market/tracker.py:ShareTracker`, with a `CandleBuilder` of its own.
  They go to the page once a second in the `shares` frame (`shares:api/frames.py`); the open
  share's every move goes on a socket of its own, `/ws/share/{symbol}` (`shares:api/watch.py`,
  `core:api/sockets.py`, spec §9.4). Circuit limits come by quote, once a minute.
- **The orders** (spec §30) have a book of their own, not `PaperTradeManager`. `SharesMarket._wire`
  calls `session.trading.open_share_book(ShareBookSpec(...))` (`core:engine/share_book.py`), giving
  it each share's terms, quote and session, and `trade:shares/book.py:ShareOrders` is the book.
  Orders wait and fill in parts against the five levels (`trade:shares/fills.py`); holdings and
  positions are the open lots added up (`trade:shares/lots.py`); each fill is written with its
  order, lots and bank move in one transaction (`trade:shares/ledger.py`).
- **Around the orders**, in `trade:shares/`: company events (`events.py`), margin funding
  (`loans.py`), auctions (`auctions.py`, on the sessions of
  `core:engine/share_sessions.py:ShareDay`), the portfolio's evenings (`portfolio.py`), its
  performance (`performance.py`) and the tax report (`tax.py`).

### Connections and roles: what a connector adds

A connector package declares a `ConnectorDeclaration` (`core:connections/connector.py`) in the
`tradedisha.connectors` entry points (`upstox:connector.py`, `ctrader:connector.py`,
`coinbase:connector.py`): its `name`, `open(ConnectorContext)` returning its `Connection`,
`settings_model`, `routers`, `open_paths`, `event_kinds`, `latency_hops`, `data_files` (the
files it downloads, for Admin → Storage), and offline `history` and `instruments` for the
tools.

A `Connection` says who is logged in, opens its stream (a `MarketDataProvider`), does its own
upkeep, and serves **capabilities**: the protocols of `core:connections/sources.py`
(`InstrumentSource`, `CandleSource`, `QuoteSource`, `OptionChainSource`, ...; spec §6.1 has them
all). They are in core's types, so no broker JSON, URL or token reaches a market.

Markets ask for a **role**, never a broker: `exchange_feed` (NSE, MCX, NCD keys), `spot_metals`
(XAUUSD, XAGUSD) or `metal_futures` (the world's gold and silver futures). On the live feed the
settings of those names say which connector serves each
(`core:connections/connector.py:bindings`). The session's `ConnectionHub`
(`core:connections/hub.py`) counts each market's keys per connection (a key two markets want is
subscribed once and dropped when neither does), pumps every stream onto the one tick bus, and
reports health per connection. Replay and synthetic are one `StandIn` stream on `exchange_feed`
(`core:connections/stand_in.py`).

### Start-up, in order

1. `core:main.py:create_app` reads the settings (the home folder's `.env`, then `.env.<app>`,
   then the environment) and sets up the log.
2. `core:main.py:build_state` builds every long-lived object once and hangs it on
   `app.state.td` (an `AppState`): the app's modules, the database with its packages' schemas,
   the clock, the parameters in force, one connection per connector, the `Session` and the
   `NewsService`. Nothing has touched the network yet. The `WsHub` follows.
3. The holidays are fetched (`refresh_market_days`) and `start_feed` starts the session: at once
   on replay and synthetic, and on the live feed when there is a valid Upstox login. Without one
   the page comes up with no feed, and the login starts it (`upstox:api/auth.py`, through
   `AppState.start_session`). On the Analytics Token `core:main.py:watch_new_day` starts each
   later day's session (spec §13.4). What a session's start does is section 1, step 0.
4. A page connects to `/ws` and gets a `hello` built from core's state and each market's
   frame source, then the frames as they happen.

Each step of a start logs its milliseconds (`core:logs.py:timed`; spec §12.3 has what keeps it
short). The log is one file per app in the home's `data/logs/`; read it first when something
fails, from its last `starting app=...` line on.

Three rules hold everywhere the app runs:

- **Time.** Nothing reads the wall clock for market time: it asks the injected `MarketClock`
  (`core:clock.py`), which a replay drives from its ticks.
- **Two ways to tell others.** The hot path (ticks, candles, bias, signals, trades) goes through
  plain callback lists on the `Session` and its parts; `core:events.py:EventBus` is only for the
  slow changes (feed health, a login, a strike window, parameters saved, headlines).
- **A tick's work does not grow with the day** (spec §12.3). A closed chart bar's lines carry on
  from the bar before (`core:indicators/chart.py:LineRun`, held equal to `overlay_series` by a
  test), and what is asked at every tick is kept until it changes.

### The database: two files and day files

`core:store/db.py:connect` opens one connection to two files (spec §8.1): the **books**
(`db_path`: trades, the bank, signals, parameters, users) and, attached as `recorded`, the
file beside them (ticks, candles, chain and bias minutes, feed events, latency).
[dd.md](dd.md) lists every table.

- A package owns its tables: `<package>:store/migrations/NNN_*.sql` and a `Schema` in the
  `tradedisha.schemas` entry points. A shipped file is never edited. Bullion, macro and coinbase
  have none: the side markets' ticks are in core's `bullion_ticks`.
- The connection is in autocommit mode. Statements that belong together go in
  `core:store/db.py:transaction`, and no transaction writes to both files.
- **Day files** (spec §8.4): a finished day of `ticks`, `bullion_ticks`, `share_ticks` and
  `bias_minutes` is moved out of SQLite into a Parquet file, in the `<name>.days/` folder beside
  the database (`core:store/day_files.py`, `core:store/move.py`). Read these tables through
  `TickStore`, `BiasStore` or `stored_rows`, never with SQL of your own, which would see only the
  days still in SQLite. A copy of a database is both files and that folder.

### Parameters and settings

The settings (`core:config.py:CoreSettings` and a model per package, spec §3.1) are process
configuration from the home's `.env`, and need a restart. Everything that shapes a bias or a
signal is a **parameter** (spec §3.2): each module's `ParamSection`, edited in the Config
drawer and stored as numbered versions in `config_versions`. A component takes its section
as a callable (`NseMarket.params`), so a save applies at the next minute close, and each
signal stores the version it fired under.

### Running a change

- `make dev` runs the backend with reload and Vite's page on :5173, on the repository's
  `.env` (`TRADEDISHA_FEED_PROVIDER`: `synthetic` by default, `replay`, or `upstox`).
- `make try` (`scripts/try.sh`) is the way to see a change working: the app from source in a
  throwaway home, the page on :5174, nothing built. `DAY=2026-12-24` replays that recorded
  day, cloned from the live home, which is only read; `FROM=11:00` plays the hours before
  flat out; `BOOKS=1` brings the live trades, bank and parameters; `LIVE=1` runs beside the
  live app on its prices. Ctrl-C removes the home.
- Never write to the live home, and never test against it.

### Tests, and how they are picked

- `make test` runs only the tests a change needs (`testsupport:affected.py`, spec §32.1):
  those that run the changed code (pytest-testmon), those that import a file whose
  definitions changed, and those listed in its `READS` table for a file they read as text.
  A change to SQL, TOML or a lock file runs everything. The page's are
  `vitest run --changed`.
- `make check` picks nothing: ruff, mypy, every test in parallel, each lean app's gate
  (`make gate APP=…`: that app's packages alone in an environment of its own) and the
  frontend's gates. Work is not done while it is red.
- A test lives in the lowest place that can run it (spec §32.2): its package, then its
  market's lean app (`backend/apps/<app>/tests/`), then `backend/apps/full/tests/` for what
  needs two markets at once. The `client` and `settings` fixtures (`testsupport:plugin.py`)
  start the app whose folder the test is in.
- Shared helpers are in `backend/packages/testsupport/`; a test module never imports from
  another. Wait for a condition with `testsupport:app.py:wait_until`, never sleep.

### Bundles

`make build APP=…` (`scripts/build.sh`) writes `dist/<app>/`: the app's wheels, its page, its
default config files, pinned library versions and `dist/<app>/run.sh`. It is code only: the data
and the edited config are in the home (`TRADEDISHA_HOME`, else `~/tradedisha`), so a newer bundle
replaces the folder and keeps them (spec §2.3). `make start APP=…` builds one and runs it with the
repository as its home.

### Releases, and updates from the page

The owner's live app is such a bundle in a home of its own, outside the repository (spec §2.5,
deploy.md, Part 5). `deploy/mac/live.sh` builds a commit there, backs the books up, stops the app,
sets its data aside, switches and starts the new one; when that does not come up, the data is put back
and the one before runs again.

- **From development,** `make release` puts the last commit live, pushed or not (`COMMIT=`
  another one), built in a clone, so uncommitted code never gets there. `make rollback`,
  `make releases` and `make live-status` are its companions.
- **From the page,** Admin → App does it after a push (spec §2.6). The app runs no command: it reads
  updates.json in its home (`core:updates.py`) and leaves a request in the home's requests folder
  (`core:api/app_info.py`); the deployment's updater (`deploy/mac/updates.py`) writes the one and
  acts on the other. The file's shape belongs to both, so change them in one commit:
  `core:tests/test_deploy_updates.py` reads the updater's file through the app's reader. To see
  the pane without a deployment, write an updates file by hand into `make try`'s throwaway home.

### The page

`frontend/src/` mirrors the backend (spec §10.1): `core/` is the page's frame (`App.tsx`, the
socket, core's store and shared components); `modules/<market>/` each a `FrontendModule` in
`module.ts`, with its store, types, components and the frames it handles; `modules/trade/` the
feature, whose `trading` contribution core and the markets reach through `useTrading()`;
`connectors/<name>/` each a `FrontendConnector` in `index.ts`; and `apps/<app>.ts` an
`AppDefinition`, the app's markets, features and connectors, checked against `backend/apps` by
`apps/apps.test.ts`. `main.tsx` imports `@app/modules`, which `vite.config.ts` points at the app's
file, so each app builds its own page; `appGuard` fails a build that holds a module or connector
its app leaves out, and ESLint's `boundaries/folders` rule keeps core from importing a module.

What new code must keep to, so the page stays quick (spec §12.4):

- A socket puts each frame in a `FrameBatch` (`core/lib/frameBatch.ts`), applied in order at the
  next animation frame. In a test `FakeSocket.message` applies at once; `arrive` leaves it waiting.
- A store takes a frame through `keepSame` / `keptIn` (`core/lib/keep.ts`), so an unchanged row
  keeps its object and is not drawn again, and its `set` returns the state itself when nothing
  changed.
- Live values are read in the component that shows them (`core/components/Live/Live.tsx`), never
  in `App`: read there, every frame would draw the whole page again.
- The drawers are `lazy`; the Trade page, the ticket and a trade's chart are `later(...)` parts
  (`core/lib/later.tsx`), in files that nothing on the dashboard imports.

---

## 1. Signal

### What a signal is, and how one comes about

A **signal** is TradeDisha's suggestion to make one specific trade now. On NIFTY it says *buy
this call* (`BUY_CE`, expecting the index to rise) or *buy this put* (`BUY_PE`, expecting it to
fall). It names the exact option (the strike nearest the market), the price to enter at, a
**target** to take profit and a **stop** to cut a loss. It also says how long the offer stands
(5 minutes, 2 for gold and silver) and shows all the evidence behind it. On the MCX gold and
silver tabs a signal buys or sells the near-month **future** instead. The shares have no
signals: they are paper-traded by hand (section 0).

**A signal never places an order.** It is advice on screen. The trader decides whether to
take it as a **paper trade**, which the app then tracks as if it were real.

**Where the evidence comes from.** The app listens to the broker's live feed (Upstox), a
stream of price updates called **ticks**, and records every one, so a past day can be replayed
through exactly the same code. For the index it follows:

- the index itself (the **spot**) and its near-month **future**, which has real traded volume
  and an order book;
- the **option chain**: the calls and puts at the 8 strikes either side of the at-the-money
  strike, with their prices, open interest, implied volatility and best bid/ask;
- a few **other markets** that move it: the dollar against the rupee, crude oil, gold, GIFT
  Nifty's overnight move and what FIIs and DIIs did the day before.

**The view is a vote, once a minute.** Ticks are rolled up into 1-minute price bars
(**candles**). When a minute closes, nine indicators look at the market from three angles, and
each casts a vote between −1 (bearish) and +1 (bullish):

- **Trend** (50 % of the vote): is the price going up or down? Short against long moving
  averages, price against the day's average traded price (VWAP), and the supertrend line.
- **Open interest** (30 %): what positions are traders building in the options? The
  put-call ratio, which options are seeing new buyers or sellers right now, and where
  "max pain" is drifting.
- **Premium** (20 %): are option prices confirming the move? Are calls outpacing puts? Is
  implied volatility rising with the move (switched off by default)? Did the right side's
  premium actually go up?

A fourth, smaller **macro** group (10 %, taken proportionally from the other three) reads
the other markets. An indicator without enough history yet (a 21-minute average in the
first 20 minutes) is **warming**: it sits out rather than voting zero.

The votes are averaged within each group, and the groups are blended by their weights into
one number, the **bias**, from −1 to +1. Above +0.20 the view reads Bullish, below −0.20
Bearish, and in between Neutral.

**When the view becomes a signal.** Two entry rules exist. One is live and the other runs
in **shadow**: its signals are recorded and scored for comparison but never offered.

- **Minute close** (the default): fire when |bias| reaches 0.65 at a minute's close.
- **Trigger**: a bias of 0.35 sets the trade up. The engine then watches **order flow**
  (who is buying and selling right now, about once a second). It fires as soon as flow has
  agreed with the setup for 5 seconds and the option's bid-ask spread is tight.

Either rule also needs a feed that is delivering ticks, a price for the option, no signal already
active on the index, and signal hours: from the open at 09:15 until the day's intraday trades end
at 15:25 (the signal cut-off itself is 15:30, and expiry day has one of its own).

**The target and stop** are sized from how much the index typically moves in a minute (its
ATR): the stop is 3 ATRs of index movement, converted into option rupees through the
option's delta and kept between 8 % and 25 % of the premium, and the target is 1.5 times the
stop. On expiry day, fixed index points are used instead (40 target, 20 stop). When there isn't
enough data for either, the fallback is +20 % / −15 % of the premium.

**How a signal ends.** It is **traded** (the trader took it), **lapsed** (its time passed),
or **reversed** (the bias went neutral or flipped side before anyone acted). Every signal is
scored, traded or not: for 30 minutes the app follows the option and records whether it touched
the target or the stop first, and its best and worst price. The scorecard is how the rules and
parameters are judged and tuned.

**Gold and silver** run a smaller engine of their own on MCX hours. It uses the same trend
votes, plus the future's open-interest build-up, order flow, the metal's MCX options, and other
markets: the rupee, the other metal and the metal's world price. The threshold is 0.60, and
the evaluation runs 10 seconds after each minute close (step 13).

---

### The steps, in code order

Read the steps in order. Each one names the files and functions to open, what goes in,
what comes out, and the tests that pin the behaviour down.

#### Step 0: start-up, before the first tick

The session decides **what to listen to** before any data flows. The process's own start is in
section 0; by now `build_state` has opened one connection per connector, none of them
connected: `upstox:connection.py:UpstoxConnection` (the login, the socket, the REST calls and the
instrument files), `ctrader:connection.py:CtraderConnection` (the spot stream and its
credentials) and `coinbase:connection.py:CoinbaseConnection` (the world futures' public prices).

1. `core:market/session.py:Session` builds each market's part and drives them in the app's
   order. `Session.start` runs `_start` once per day.
2. `Session._start` calls each part's `load(today)`, in order. `NseMarket.load`:
   - `_load_instruments`: the day's instrument master and each index's spot price, from
     the `exchange_feed` connection's capabilities (`instruments`, `ltp`); a replay
     reads the recorded day's file from the same connector, with no network. Without that file it
     works out the synthetic feed's contracts for that day, and says so unless they are what was
     recorded (spec §6.3).
   - `nse:instruments/resolve.py:resolve_index`: per index, the spot key, the near future, the
     options expiry and the **strike window**. That window is ATM ±
     `chain.strike_window` (8) strikes, where `atm_strike = round(spot / step) * step`.
     The result is a `ResolvedIndex` (`core:instruments/models.py`). The window and the
     re-centring distance are the `chain` parameters, read again at each tick of the index
     (spec §17.1).
   - Each consumer is subscribed to the tick bus **in the order it must see a tick**: the
     chain manager, then the candles (so a minute's chain closes before its bias reads
     it), flow, the pre-open, outcomes and paper trades.
   - The engines are built and chained:
     - `BiasEngine` subscribes itself to the candle builder's closes.
     - Three `SignalEngine`s go on `bias_listeners`: the live one, one with `shadow=True`
       (the other entry rule) and one with `above_ceiling=True` (the readings above the
       entry ceiling, step 12).
     - `FlowTracker` feeds every engine's `on_flow`.
     - The book of paper trades comes from `session.trading.open_book(BookSpec(...))`, after
       the signal engines, and goes on the tick bus and `bias_listeners` last.
   - `_backfill`: today's earlier 1-minute candles, so the indicators are warm after a
     restart, with the day's opening OI and the year's range. Markets call capabilities
     (`CandleSource.intraday`, `QuoteSource.quotes`, ...), never a broker's URL or token.

   The app's first market (`Session.primary`) raises if its load fails, before anything is
   wired. Every other part is loaded by `Session._load_soft`: a failure is logged, what the
   part wired is taken off, and the app runs without it, so the first market's feed always
   starts.
3. `_build_hub`: a `ConnectionHub` with each role bound as the settings say, or one replay or
   synthetic stand-in for the exchange feed. `_want_keys` puts each part's `starting_keys` on it
   under the part's owner names, with the contracts of the trades still open, and `hub.open()`
   connects, subscribes and starts one pump per stream.
4. The background tasks: `_housekeeping` (every 0.5 s: the tick stores are flushed, then every
   part's `close_minutes`, the chart bars, every part's `timers`, then `track_gaps`, each
   connection's upkeep and health), the resubscribe queue (`hub.change(owner, ...)`), and each
   part's `tasks()`.
5. A start that fails after the wiring is undone by `_undo_start`, so a retried login
   wires everything once.

Tests: `backend/packages/core/tests/test_modules.py`,
`backend/packages/core/tests/test_connections.py`,
`backend/apps/full/tests/market/test_session_order.py`,
`backend/apps/nse/tests/test_session_renewal.py`.

#### Step 1: data collection

**In:** a broker socket. **Out:** `Tick` objects on the `TickBus`.

1. **The tick.** `core:feed/provider.py:Tick` is the one shape every source produces:
   - `key` (the instrument), `ts` (exchange time, epoch ms) and `ltp`;
   - when known: cumulative `volume`, `oi`, best `bid` / `ask` with their quantities,
     five-level book totals, `iv`, `delta` and the other greeks, `atp` (the exchange VWAP),
     `ltq`, and for a share the book's five levels (`depth`).
   - `None` means "not sent this time", not zero.
2. **The sources.** Each implements `MarketDataProvider` (`connect`, `subscribe`,
   `unsubscribe`, `ticks`, `close`, `health`); `TRADEDISHA_FEED_PROVIDER` chooses live
   connections or a stand-in:
   - `upstox:feed/client.py:UpstoxProvider`: the live socket, opened by
     `UpstoxConnection.open_stream`. Protobuf messages
     (`upstox:feed/proto/`, generated) are turned into ticks by `decode` → `_tick` →
     `_from_market` / `_from_ltpc`. It reconnects with backoff inside `ticks()`; the wait and
     the closing of the socket left are every stream's (`core:feed/reconnect.py`, spec §6.4).
   - `core:feed/synthetic.py`: a seeded random walk, for development and tests. NIFTY's
     contracts come from `nse:instruments/synthetic_master.py` and the shares, as many as
     `synthetic_shares` says, from `shares:instruments/synthetic_master.py`; with
     `synthetic_mcx` the bullion and macro ones are generated too
     (`macro:instruments/synthetic_master.py`, `bullion:instruments/synthetic_master.py`, on
     `core:instruments/synthetic.py`'s calendar), so every tab works without a login.
   - `core:feed/replay.py`: a recorded day, from SQLite or its day files. It drives the
     `DrivenClock`, so every time rule behaves as it did live.
   - `ctrader:connection.py:CtraderFeed`: spot gold and silver on the live feed, beside
     Upstox's socket (`spot_metals`).
   - `coinbase:connection.py:CoinbaseFeed`: gold and silver futures, the same way
     (`metal_futures`); opened a moment later, once the day's contracts are found.
3. **Onto the bus.** The hub's pump (`ConnectionHub._pump`) reads each stream's `ticks()`,
   stamps each with its arrival time and the connection's name
   (`StampedTick(tick, t_in, source)`) and calls `core:feed/bus.py:TickBus.publish`. That is a
   synchronous fan-out: every consumer runs on that tick before the next one is read. A
   consumer that raises is logged and skipped.
4. **First consumer, `Session._on_tick`:**
   - A **side market's** tick (`Session.is_side_market`: MCX, the currency futures, the
     world prices, a share) updates the latest prices (`prices`) and is recorded in
     `share_ticks` for a share, else `bullion_ticks`, and goes no further here. Its market's
     own consumer takes it from the bus (`BullionTracker`, `MacroTracker`, `ShareTracker`),
     so it never reaches the index candles.
   - An **index-side** tick goes to every part's `note_tick` (`NseMarket.note_tick` feeds
     NSE's `GapWatch`, which gates signals later: `feed_live`, spec §4.2), updates the
     prices and is recorded in `ticks` (`core:store/ticks.py:TickStore`, batched; a key a
     part claims with `unrecorded` is skipped).
   - A replay records nothing: its ticks are the recording.

What is collected, per index:

| Data | Instruments | Read by |
|---|---|---|
| Spot price | the index (`NSE_INDEX`) | candles → trend votes, chain spot, ATM, outcomes |
| Future price, volume, book | near-month future | candles → VWAP vote; order flow |
| Option prices, OI, IV, delta, bid/ask | CE and PE at ATM ± 8 strikes (`chain.strike_window`) | chain → OI and premium votes, the signal's option, its levels |
| USD/INR, crude, gold | NSE currency future, MCX crude, MCX gold near future (all in `macro:market/tracker.py:MacroTracker`) | macro votes |
| GIFT Nifty | REST, once after the open (`nse:market/gift.py`) | NIFTY's gap vote |
| FII and DII figures | REST, each morning until the day before's are out (`nse:market/institutions.py`) | NIFTY's two institution votes (switched off by default) |

Tests: `backend/packages/upstox/tests/feed/test_upstox.py` (decoding),
`backend/packages/nse/tests/feed/test_providers.py`.

#### Step 2: the option chain

**In:** spot and option ticks. **Out:** a live `ChainState` per index and one
`ChainSnapshotMinute` per closed minute.

1. `nse:market/chain_manager.py:ChainManager.on_tick`:
   - **A spot tick:** `_maybe_close_minute`, then `ChainState.set_spot`, then
     `_maybe_recenter`.
   - **An option tick:** `_maybe_close_minute`, then `ChainState.apply`.
   - The minute closes **first**, so a closed minute never carries the next minute's
     first price.
2. `nse:market/chain.py:LegState.apply` keeps each leg's last price, OI, IV, delta and quote.
   `spread_pct` is the bid-ask spread as a % of the mid price.
3. `ChainState.close_minute` (called on the first tick of a later minute):
   - Each leg gets its minute's OI change and its **build-up** (long or short build-up,
     covering, unwinding) from the signs of Δprice and ΔOI.
   - The chain appends a `ChainSnapshotMinute` to `history` (the last 61 minutes): ATM,
     PCR, max pain, spot, the ATM call and put prices, the ATM IV, and every other
     strike's call and put price (`premiums(strike)`: the premium votes follow one strike
     across a re-centre, spec §19.3).
   - Each minute is also written to `chain_minutes` (`nse:store/chain.py`).
4. **Re-centring.** When the ATM moves `chain.recenter_strikes` (2) strikes from the
   window's centre, `_maybe_recenter`:
   - resolves a new window, keeping the state of strikes that stay;
   - queues the subscription change;
   - publishes `WindowChanged`.

   The signal's option is always the window's centre strike (`chain.atm`), so it can be
   one strike from the true nearest.

Tests: `backend/packages/nse/tests/market/test_chain.py`,
`backend/packages/nse/tests/market/test_chain_manager.py`.

#### Step 3: 1-minute candles

**In:** spot and future ticks. **Out:** closed `Candle`s, and a running VWAP.

1. `NseMarket._apply_candles` passes spot and future keys to
   `core:market/candles.py:CandleBuilder.apply`. It is subscribed **after** the chain manager.
2. `CandleBuilder.apply` groups ticks by the minute of their exchange `ts`. The first tick
   of a later minute closes the bar in progress (`_close`). A minute with no ticks is
   carried forward as a flat `synthetic` candle, so indicator windows stay aligned.
   `flush_stale`, run from housekeeping, closes a quiet minute 2 s after it ends.
3. Each close adds to the key's VWAP sums (`Σ close×volume / Σ volume`, read by
   `vwap(key)` for the future) and calls the listeners in order:
   - `NseMarket._on_candle_close` stores the candle (`candles_1m`);
   - then `BiasEngine._on_candle_close` runs.

Tests: `backend/packages/core/tests/market/test_candles.py`.

#### Step 4: the minute close starts an evaluation

`nse:engine/bias.py:BiasEngine._on_candle_close` reacts only to a **spot** key's close.
It calls `evaluate(index, minute_ts)`:

1. `p = self._params()`: the parameters in force **now**. A save in the Config drawer
   applies from the next minute close, never mid-evaluation.
2. It gathers the inputs:
   - the closed spot candles;
   - the future's candles and VWAP **up to this minute** (`CandleBuilder.upto`,
     `vwap(key, upto=...)`): the future closes its candle at its own next tick, often after
     the spot's, so its candle of the minute may still be open (spec §19.1);
   - the index's `ChainState`, with its 60-minute history.
3. `run_indicators(...)` gives the nine votes (step 5). `self._macro(index, minute_ts)`
   (`NseMarket.macro_votes`) adds the macro group.
4. `core:engine/evidence.py:with_info` attaches each reading's source and data span
   (`nse:engine/evidence.py:index_infos`), shown on hover.
5. `switched_off(p.factors)`: the factors switched off in the Config drawer's Factors tab.
6. `core:engine/aggregator.py:aggregate` gives the `Bias` (step 6).
7. The chart lines (`compute_overlays`) are computed, the bias is written to `bias_minutes`
   (`BiasStore`; both shared with bullion in `core:engine/bias_common.py`), and a
   `BiasComputed` goes to `on_bias` → `Session.on_bias` → every `bias_listeners`
   entry: the WebSocket hub (it joined when the app started, and only queues its frame), the
   signal engines, then the paper trades.

`minute_ts` is the **start** of the minute; it is evaluated at its close,
`minute_ts + 60_000`.

Tests: `backend/packages/nse/tests/test_bias_engine.py`.

#### Step 5: the votes

Every indicator is a **pure function** in a package's `indicators/` folder (`core:indicators/`,
`macro:indicators/`, `nse:indicators/`, `bullion:indicators/`): candles or a chain in, an
`core:indicators/__init__.py:IndicatorResult` out. A result has:

- `name` and `group`;
- `score`, clamped to [−1, +1] on construction;
- `note`, the text shown;
- `quality`: `ok` votes; `warming` sits out; `info` is shown but never weighted;
- `value`, the numbers behind the note.

They never touch I/O or the clock, which is what makes them easy to test and replay.

| Group | Vote | Function | Reads | Score (defaults) |
|---|---|---|---|---|
| trend | `ema_cross` | `core:indicators/trend.py:ema_cross` | spot closes | `tanh(8 × (EMA9 − EMA21) / EMA21 × 100)`; warming under 21 bars |
| trend | `vwap_position` | `trend.py:vwap_position` | future close, future VWAP | `clamp(distance% / 0.3)` |
| trend | `supertrend` | `trend.py:supertrend_vote` | spot candles | ±1 by side of the line (20, ×3), ramped over 3 bars after a flip |
| oi | `pcr` | `nse:indicators/oi.py:pcr_vote` | chain OI, ATM ± 5 | `clamp((PCR − 1.0) / 0.5)`; more puts reads bullish |
| oi | `oi_change_atm` | `oi.py:oi_change_atm` | each leg's build-up, ATM ± 2 | (bullish ΔOI − bearish ΔOI) / total |
| oi | `max_pain_drift` | `oi.py:max_pain_drift` | `history`, 15 min | `clamp(steps moved / 2)` |
| premium | `premium_momentum` | `nse:indicators/premium.py:premium_momentum` | `history`, 5 min | `clamp((CE% − PE%) / 20)` |
| premium | `iv_change` | `premium.py:iv_change` | `history`, 15 min | sign(Δspot) × `clamp(ΔIV / 2 pts, 0, 1)` |
| premium | `premium_confirmation` | `premium.py:premium_confirmation` | `history`, 5 min | the move's own leg rising: `clamp(roc / 10)`; lagging: −0.5 against the move |
| macro | `usd_inr`, `crude`, `gold` | `macro:indicators/votes.py:index_macro_indicators` | each market's closes, 30 min | `−clamp(move% / full%)`: a rise reads bearish for the index |
| macro | `silver` | same | silver closes | `info` only, never weighted |
| macro | `gift_nifty` (NIFTY) | `nse:indicators/gift.py` via `NseMarket.macro_votes` | the overnight gap | the gap, fading over 30 min after 09:15 |
| macro | `fii_activity`, `dii_activity` (NIFTY) | `nse:indicators/institutions.py` via `NseMarket.macro_votes` | the day before's figures | net buying, FIIs' of index futures and DIIs' of shares against its usual; both switched off by default |

The helpers are in `core:indicators/series.py` (`ema`, `atr`, `supertrend`, `bars_since_flip`,
`roc_pct`). Each vote's reasoning and its known weaknesses are in
[signal.md](signal.md) §4.

Tests: `backend/packages/nse/tests/indicators/test_indicators.py`,
`backend/packages/macro/tests/indicators/test_macro.py`.

#### Step 6: the votes become one bias

`core:engine/aggregator.py:aggregate(results, weights=..., neutral_band=..., is_expiry_day=...,
off=...)`, with NIFTY's weights and band from its section:

1. **Group weights** (`nse:parameters.py:effective_group_weights`): macro takes `weights.macro`
   (0.10) and the others keep their proportions in the rest, giving trend 0.45, OI 0.27, premium
   0.18 and macro 0.10. On expiry day OI's weight is halved (`expiry_oi_weight_factor` 0.5) and
   the cut is spread over the other groups.
2. **Idle groups give their share back** (`_return_idle`). Two cases:
   - the macro group with no live reading (its markets shut, no data);
   - any group whose every factor is switched off.

   That share is spread over the remaining groups in proportion.
3. **Group score** is the mean of the group's `ok`, switched-on votes. Warming votes are
   left out, not counted as 0.
4. **Bias** = Σ weight × group score, clamped to [−1, 1]. The label is Bullish at
   ≥ `neutral_band` (0.20), Bearish at ≤ −0.20, otherwise Neutral. `strength` =
   round(|bias| × 100).
5. Each vote's `Contribution` (its weight and score × weight) is kept, so the Evidence
   panel and the stored `breakdown_json` show exactly how the number was made.

A worked example (not expiry day):

| Group | Votes | Group score | Weight | Part |
|---|---|---|---|---|
| trend | 0.8, 0.6, 1.0 | 0.80 | 0.45 | 0.360 |
| oi | 0.2, 0.5, warming | 0.35 | 0.27 | 0.095 |
| premium | 0.4, off, 0.5 | 0.45 | 0.18 | 0.081 |
| macro | −0.2, 0.1, warming | −0.05 | 0.10 | −0.005 |
| | | | **bias** | **0.53**: Bullish, strength 53 |

At 0.53 the minute-close rule does not fire (below 0.65), but the trigger rule sets up
(above 0.35).

Tests: `backend/packages/nse/tests/test_bias_engine.py`; factor switches in
`backend/apps/full/tests/test_factors.py`.

#### Step 7: order flow (the trigger rule's input)

`nse:market/flow.py:FlowTracker.on_tick` reads the future and the window's options on every
tick, and at most once per second of tick time (`EVAL_MS`) per index produces a
`FlowReading`. Its score, −1 (selling) to +1 (buying), is a weighted mix over the last
`flow.window_seconds` (15 s) of three parts:

- the future's book imbalance (0.4);
- its signed traded volume (0.3);
- the ATM call's flow minus the ATM put's (0.3).

`NseMarket._on_flow` passes it to every signal engine's `on_flow`. Order flow is not a
vote in the index bias; it only times the trigger rule.

Tests: `backend/packages/nse/tests/market/test_flow.py`.

#### Step 8: the entry rules and their gates

`nse:engine/signals.py:SignalEngine` (the `Signal`, `Gate`, level rounding and `signals` table
it shares with bullion are in `core:engine/signal_common.py`). Each engine runs one rule
(`mode`): the live engine runs `signal.entry_mode`, and the shadow engine the other one.

**At every minute close, `on_bias(b)`:**

1. `now = b.minute_ts + 60_000`. `_expire_lapsed(now)` ends signals past their TTL.
   Then `_missed`: a minute the feed was silent through (evaluated more than the liveness
   age after it closed, or its index candle carried forward) stops here with the gate
   `feed_down`: no reversal, no set-up, no signal (spec §20.1).
2. **Reversal check** (`_reversed`): an active signal ends `reversed` when |bias| falls
   inside the neutral band or the bias changes sign.
3. **Re-arm** (`rearm_hysteresis`, off by default): after a signal ends, the same side
   waits until |bias| dips that far below the threshold.
4. **Minute-close rule:** `_gate` returns the first reason not to fire, or None, and then
   `_fire`. The order is:
   - `below_threshold` (|bias| < 0.65), or `above_ceiling` (|bias| over
     `bias.entry_ceiling`; 1, the default, is no limit), both from `_out_of_range`;
   - `active_exists`;
   - then `_common_gate`: `rearm`, `outside_hours` (`within_hours`: from the market open to
     `last_signal_time`, or `last_signal_time_expiry` on expiry day, both 15:30, and before
     the day's intraday trades end, 15:25, spec §28.1; trading days only), `expired` (the
     chain's options, in a session left running overnight), `feed_down` (`feed_live()`) and, with
     a decay limit set, `decay_fast`.
5. **Trigger rule:** `_set_up` keeps the bias as the setup when |bias| ≥ 0.35 and not over
   the ceiling, otherwise drops it (`no_setup`, `above_ceiling`).

**About once a second, `on_flow(index, now, score)` (trigger rule only):** with a setup
and no active signal, flow must agree with the setup's side at ≥ `trigger_score` (0.25)
for `hold_seconds` (5 s) (`flow_not_confirmed`). Then `_common_gate`, then `_quote_gate`:
the ATM leg needs a two-sided quote no wider than `max_spread_pct`, 1 % (`spread_wide`).
Then `_fire(..., at_ask=True, flow_score=score)`.

Every evaluation leaves a `Gate` in `engine.gates[index]`: fired, or the reason not. This
is what the signal panel shows as "why no signal". The gates are in memory only.

Tests: `backend/packages/nse/tests/test_signals.py` (table-driven lifecycle).

#### Step 9: building the signal

`SignalEngine._fire(index, b, p, now, at_ask=..., flow_score=...)`:

1. **The option:** the chain's centre strike, `chain.atm`. A positive bias gives the call
   (`BUY_CE`) and a negative one the put (`BUY_PE`). The instrument and trading symbol
   come from the `ResolvedIndex` strike pair. No price yet means no signal (`no_price`).
2. **The entry price:** the leg's last price. A trigger signal buys at the ask, falling
   back to the last price when no ask is quoted.
3. **The levels:** `levels_for(index, strike, direction, entry, now, p)`, the same rule a
   hand ticket uses. It returns a `Levels` (`core:engine/signal_common.py`: `basis`,
   `target`, `stop`, `target_points`, `stop_points`, `delta`, and `gamma` and `decay` when
   they were used), from `_delta_levels`:
   - **expiry day:** `points`. The index points (`signal.expiry_points`) are converted
     into option rupees through the option's delta. The delta is the feed's, otherwise
     Black-Scholes (`core:indicators/greeks.py:bs_delta`, using the leg's IV or 15 %).
   - **otherwise, `levels = "atr"`:** `_atr_levels`:
     - the stop distance = |delta| × `atr_stop_mult` (3) × the index's 1-minute ATR
       (`core:indicators/levels.py:atr_now`, 25 bars);
     - that distance is held between 8 % and 25 % of the premium (`clamp_distance`);
     - the target is `reward_risk` (1.5) × the stop distance (`atr_levels`).
   - **no ATR or delta yet:** `pct` (`_pct`): +20 % / −15 % of the premium.
   - Levels are rounded to the exchange's tick (`round_levels`, `OPTION_TICK`).
   - With `signal.level_greeks = "all"`, `_greek_levels` then counts gamma and time decay
     in the same index points (spec §20.5); the default, `"delta"`, stops at the above.
4. **The `Signal`** (a frozen dataclass) is built. It carries:
   - the entry, target and stop, and the basis behind them;
   - the bias, strength and full `breakdown_json`;
   - `expires_at = now + 300 s`;
   - `entry_ask`, `spread_pct`, `entry_mode`, `shadow`, `above_ceiling` and `flow_score`;
   - the `config_version` it fired under.
5. The signal is stored with `SignalStore.upsert` (the `signals` table), held as
   `self.active[index]` and published through `on_signal` → `NseMarket.on_signal` →
   `Session.on_signal`:
   - `OutcomeTracker.on_signal` starts scoring it (step 12);
   - `signal_listeners` passes it on to the WebSocket hub.

Tests: `backend/packages/nse/tests/test_signals.py`,
`backend/packages/nse/tests/test_live_levels.py`,
`backend/apps/nse/tests/test_level_rounding.py`,
`backend/packages/core/tests/test_signal_common.py`.

#### Step 10: to the screen

1. `core:api/ws.py:WsHub._on_signal` queues a `signal` frame, with the gates read at send time.
   `hello` carries the active signals and today's history on (re)connect.
2. While a signal waits, the hub sends `signal_live` once a second
   (`WsHub._push_every_second`). It carries the option's price now, with the target and stop
   recomputed from it (`SignalEngine.live` → `levels_at` → `rescale_levels`).
3. The browser side:
   - `frontend/src/core/api/ws.ts:MarketSocket` dispatches the frames, those of one screen
     refresh together (`frontend/src/core/lib/frameBatch.ts`), into
     `frontend/src/core/state/store.ts` (`applySignal`, `applySignalLive`);
   - `frontend/src/core/components/SignalCard/SignalCard.tsx` shows the signal;
   - `frontend/src/core/components/EvidenceTable/EvidenceTable.tsx` shows the votes of the
     minute's bias (the `bias` frame). The trade log shows a past signal's in the same table,
     rebuilt from its breakdown (`frontend/src/core/lib/signalBias.ts:biasFromSignal`).
4. Taking it: `POST /api/paper-trades` (`trade:api/trades.py`) →
   `trade:trades.py:PaperTradeManager.open`, which fills at the price now with the live
   levels and calls `SignalEngine.mark_traded`. The buttons under the signal are the trade
   feature's (`SignalActions`, reached through `useTrading()`); a page without the feature
   shows the signal and no buttons.

#### Step 11: how a signal ends

`SignalEngine._end(s, status, now)` stores and publishes the ended signal, and arms the
re-arm block for that side.

| Status | When | Where |
|---|---|---|
| `traded` | the trader paper-trades it | `mark_traded` |
| `lapsed` | `expires_at` passed (5 min) | `_expire_lapsed`, at each minute close and from housekeeping (`SignalEngine.tick`, every 0.5 s); one left waiting as the app stopped, `lapse_left_waiting` at the next start |
| `reversed` | bias inside the neutral band or on the other side | `on_bias` → `_reversed` |

Only one signal can be active per index; the next one can fire once it has ended.

#### Step 12: shadow signals and scoring

- **Shadow.** The second engine (`shadow=True`) runs the rule that is not live, on the
  same bias and flow. The third (`above_ceiling=True`) runs the live rule on the readings
  above the entry ceiling alone, so what the ceiling keeps out can be judged. Their signals
  are stored with `shadow = 1` (the third's with `above_ceiling` too), scored, and never
  offered; opening one is refused.
- **Outcomes.** `nse:engine/outcomes.py:OutcomeTracker` follows every bought-option signal
  (live and shadow, traded or not) for `outcome_horizon_minutes` (30), or until the day's
  intraday trades end when that is sooner:
  - whether the option touched the target or the stop first;
  - its best and worst price;
  - how far the index had already moved in the 10 minutes before the signal (lateness).

  Results go to `signal_outcomes`. `scorecard()` summarises them per rule and scope for
  `GET /api/signals/scorecard`.
- **Offline.** `uv run python -m tradedisha.nse.tools.score --days … --params trial.toml`
  replays recorded days through this same pipeline with trial parameters. It is the way
  to test a change before saving it. `make bench` (spec §12.6) replays a recorded stretch
  for the cost instead: what a change does to each app's CPU, memory and disk.

Tests: `backend/packages/nse/tests/test_outcomes.py`,
`backend/apps/nse/tests/test_scorecard_api.py`, `backend/packages/nse/tests/tools/`.

#### Step 13: gold and silver, what differs

The bullion pipeline mirrors the index one on its own objects, so an MCX tick never
reaches the index candles (spec §22.2, §25).

| | Index | Bullion |
|---|---|---|
| Data | `NseMarket`'s keys, core's `CandleBuilder` | `bullion:market/tracker.py:BullionTracker` (own `CandleBuilder`, the book per minute) |
| When | at the spot candle's close | `eval_offset_seconds` (10 s) after the close, on `mcx_clock` (`bullion:engine/bias.py:BullionBiasEngine.queue` / `run_due`, driven from `bullion:engine/desk.py:BullionDesk`) |
| Votes | 9 + macro | trend on the future, futures OI build-up, order flow (net volume, book lean), macro (the rupee, the other metal, the world price: cTrader's spot, or Coinbase's future with `bullion.world_price = "future"`), the metal's MCX options (PCR change, OI walls, IV skew); weights `bullion:parameters.py:bullion_weights` |
| Threshold | 0.65 | `bullion.entry_threshold` 0.60 |
| Signal | buy the ATM CE or PE | `BUY_FUT` or `SELL_FUT` on the near-month future (`bullion:engine/signals.py:BullionSignalEngine`) |
| Levels | ATR via delta, % of premium | ATR of the future (10 ATRs, held to 0.4–1.2 % of the price), target 2 × stop |
| Extra gates | trigger rule, spread | `disabled`, `event_pause` around US data releases (`config/bullion/us-events.txt`) |
| Shadow | the other entry rule, and above the ceiling | above the ceiling only (one entry rule) |
| Paper trades | `NseMarket.load` opens the book | `BullionDesk` opens one book for the four contracts |
| Scored | yes | no (outcomes follow options only) |

The four contracts GOLD, GOLDM, SILVER and SILVERM (`bullion:market/tracker.py:MARKETS`) are
each a market of their own: own candles, minutes of open interest and order book, bias,
signals and MCX tab. Their paper trades are in one book.

Tests: `backend/packages/bullion/tests/test_bias.py`,
`backend/packages/bullion/tests/test_signals.py`,
`backend/packages/bullion/tests/test_bullion_atr_levels.py`,
`backend/packages/bullion/tests/test_options_bias.py`.

#### Step 14: tracing a signal yourself

- **Replay a day:** `make try DAY=2026-12-24` replays a recorded day in a throwaway home
  (`SPEED=`, `FROM=11:00`; section 0). By hand: `TRADEDISHA_FEED_PROVIDER=replay` and
  `TRADEDISHA_REPLAY_DATE` in `.env`, then `make dev`; `TRADEDISHA_REPLAY_SPEED=0` runs flat
  out. The clock follows the ticks, so hours, lapses and square-offs happen as they did.
- **Read a stored signal:** the `signals` row has the whole `breakdown_json`, and
  `bias_minutes` has each minute's bias (its earlier days in day files, section 0). The Signal
  history panel's Config chip shows the parameter version it fired under.
- **Set a breakpoint** in `BiasEngine.evaluate` and step through `run_indicators` →
  `aggregate` → `SignalEngine.on_bias` → `_gate` → `_fire`. That is the whole decision in
  one call stack, on one minute close.
- **Change a rule:** these parts are written test-first. Start from the table-driven cases in
  `backend/packages/nse/tests/test_signals.py` or
  `backend/packages/nse/tests/indicators/test_indicators.py`. A new tunable goes in its market's
  section, `nse:parameters.py` (with its `description` and its entry in `NSE_GUIDE`), and
  `config/nse/params.toml`. A new vote also needs a factor switch
  (`backend/apps/full/tests/test_param_sections.py` and
  `backend/apps/full/tests/test_factors.py` check both).

---

## 2. Checklists

### Adding a market

The existing markets are the pattern: `nse` (signals on options), `bullion` (signals on
futures, several contracts), `shares` (no signals, traded by hand) and `macro` (data only,
no tab of its own).

1. **The package.** `backend/packages/<name>/` with `src/tradedisha/<name>/` (no
   `__init__.py` above it: `tradedisha` is a namespace) and `tests/`; its `pyproject.toml`
   depends on `tradedisha-core` (and `tradedisha-macro` if it reads the macro votes), and
   lists the libraries its code imports and no other. The workspace takes every folder
   under `packages/`. Add its `src` to `mypy_path` in `backend/pyproject.toml`, and its line
   to `MAY_IMPORT` in `core:tests/test_boundaries.py`, which fails for a package it does not
   know: core, and macro if it reads it; never another market, a connector or `trade`.
2. **The declaration.** `module.py` with its `AppModule` as `MODULE`, in
   `[project.entry-points."tradedisha.modules"]`, with `requires` (nse and bullion require
   macro).
3. **Settings.** `config.py`, a model on `CoreSettings` whose fields carry docstrings (the
   help in `.env.example`), named as the module's `settings_model`; run `make env-example`.
   Read them through `settings_as`. Add the model to `testsupport:settings.py:FullSettings`.
4. **Parameters.** A `ParamSection` as the module's `params`: the model (each field with a
   `description`), the guide (raise, lower and the doc section of each field), a factor
   switch per vote with its `factor_scopes`, and the seed file `config/<name>/params.toml`
   (`backend/apps/full/tests/test_param_sections.py`).
5. **The runtime.** `<name>:market/part.py`, a `MarketPart` with an `of(session)`: `load`
   (network work first, then the wiring; failing soft, unless the market is an app's
   first), `undo`, `starting_keys` on a role under its `owners`, its `table` and
   `side_key`, the housekeeping phases, a `GapWatch` for its liveness and its gap builders.
   If it trades it opens a book of paper trades on its `TradeRules`
   (`session.trading.open_book`, called after its signals), or, for something held with no
   end date, a share book (`session.trading.open_share_book`, spec §30.1), and it must work
   with `NoTrades`. Pure maths in `indicators/` (no I/O, no clock), the engines in `engine/`;
   time comes from the injected clock.
6. **Its ticks.** They go to a table that is there, or to a new one, which is then named in
   `core:store/ticks.py` (`TickTable`, `TABLE_COLS`, `table_for`), in `TICK_TABLES`
   (`core:store/owners.py`) and, for its finished days to leave SQLite, in
   `core:store/day_files.py:MOVED` (spec §8.4). A new key segment that must stay off the index
   candles goes in `SIDE_MARKET_SEGMENTS` (`core:store/ticks.py`). Its `tick_stores` name each
   owner in its part's `owners` (spec §8.2).
7. **Its tables**, if it has any. `store/migrations/001_*.sql` and a `Schema` in
   `[project.entry-points."tradedisha.schemas"]`; those that hold what the feed sent, or what
   is worked out from it each minute, are named in `Schema(recorded=...)`, and no transaction
   writes to both files (spec §8.1). A shipped migration is never edited; a change is a new
   numbered file. Its feed-event kinds are declared on the module
   (`backend/apps/full/tests/test_feed_event_kinds.py`).
8. **The API.** Routers, a `SignalPart` if it signals, a `FrameSource` for its frames and
   its part of the `hello`, `quotes()` for the rates strip. Live data goes in frames, never
   a poll; a per-tick stream for one open thing gets a socket of its own (`ws_routers`,
   spec §9.4). With the sign-in on, every route and socket is closed to a stranger:
   `backend/apps/full/tests/test_closed_to_strangers.py` tries every route by itself and
   lists the sockets.
9. **The apps.** Add it to the `markets` of an app in `backend/apps/<app>/`, in the order the
   session should drive it, and to that app's `pyproject.toml` dependencies. What each lean
   app leaves out is written in `backend/apps/full/tests/test_app_gates.py`. For a market that
   should run alone, make an app of it (below).
10. **The page.** `frontend/src/modules/<name>/`: `module.ts` (a `FrontendModule`: `name`,
    `hello`, the `frames` it handles, its `market` contribution with `defaultLots` if it
    trades, its `menus`), its store, `types.ts` mirroring its schemas
    (`backend/apps/full/tests/test_page_types.py`), and `modules/<name>/test/fixtures.ts`;
    list it in the `frontend/src/apps/` files that load it, in the backend app's order
    (`frontend/src/apps/apps.test.ts`). It imports core, macro and itself; its trade buttons
    come through `useTrading()` / `useTicket()`, and it shows none when the feature is
    absent.
11. **Tests and docs.** Its tests beside it, those that start an app in its lean app (spec
    §32.2), shared helpers in `testsupport:<name>.py`. spec.md gets a part, signal.md a part
    if it signals, dd.md its terms and tables.

**A new app** is a package in `backend/apps/<app>/` with its `AppDeclaration` as `APP` in the
`tradedisha.apps` entry points, and a `position` so that it can be in a list. It is also named in
`backend/pyproject.toml` (the workspace sources, the `dev` group, `mypy_path`), in the loop of gates
in `scripts/check.sh`, in `LISTED` (`frontend/src/apps/choose.ts`), in a file of its own in
`frontend/src/apps/`, and in `frontend/src/apps/apps.test.ts`. Its tests are a declaration test and
a smoke test, as the other apps have.

### Adding a connector

The existing ones are the pattern: `upstox` (a login, a socket, REST, tables), `ctrader`
(credentials entered on the page, a socket) and `coinbase` (public prices, no login, no
tables).

1. **The package.** `backend/packages/<name>/`, depending on `tradedisha-core` alone:
   `connection.py` with its `Connection` (`name`, `label`, `auth_state`, `login_kind`,
   `open_stream` returning a `MarketDataProvider`, `housekeeping`, `close`, and the
   capabilities it serves, in core's types only), and `connector.py` with its
   `ConnectorDeclaration` as `CONNECTOR`, in
   `[project.entry-points."tradedisha.connectors"]`. Its stream reconnects on
   `core:feed/reconnect.py`'s rule (spec §6.4). Its `src` goes in `mypy_path`, and its name in
   `CONNECTORS` and `MAY_IMPORT` of `core:tests/test_boundaries.py`.
2. **Settings and secrets.** A settings model, if it has any; every credential it reads goes
   through `core:logs.py:hide_in_log`, so no log shows it.
3. **Its role.** `exchange_feed`, `spot_metals` or `metal_futures`; a new role goes in
   `core:connections/connector.py`. The setting of the role's name (`core:config.py`) is what
   binds it, so change its default or set it in `.env`; each app's `bindings` states the same.
   A new key segment that is a side market gets its key function in
   `core:connections/sources.py` (as `spot_key`, `world_future_key`) and its place in
   `SIDE_MARKET_SEGMENTS`.
4. **Its data and routes.** Tables in its `<name>:store/migrations/` with a `Schema` in the
   `tradedisha.schemas` entry points, routes, event kinds, latency hops, and the files it
   downloads into the data folder in `data_files`. Its routes need a sign-in where that is
   on; only a login's way back from the broker goes in `open_paths` (spec §9.6).
5. **No trading.** `core:tests/test_no_orders.py` scans it. A broker whose API can trade
   gets an allow-list of the messages the client may send and of the hosts it may reach,
   tested, as cTrader's `SENDABLE` and `DATA_HOSTS` and Coinbase's `CHANNELS`.
6. **The apps.** Name it in the `connectors` and `bindings` of each app that uses it, and in that
   app's `pyproject.toml` dependencies.
7. **The page.** `frontend/src/connectors/<name>/`: `index.ts` (a `FrontendConnector`: its
   `name`, its `tools` in the Admin menu, an `Account` part if it has a login) and, when it
   has REST calls, `api.ts`; listed in the app files that use it.
8. **Tests.** A fake of its REST or socket in `testsupport:<name>.py`
   (`testsupport:upstox.py:upstox_rest`).

### Adding a feature

`trade` is the one feature. Another is a package with an `AppModule` in the
`tradedisha.modules` entry points and no `market`, named in an app's `features` and
dependencies and in `MAY_IMPORT` (`core:tests/test_boundaries.py`), with
`frontend/src/modules/<name>/` beside it, named in `FEATURES` in `frontend/eslint.config.js`.
Markets reach it only through a seam in core, as they reach `trade` through
`core:engine/trading.py`, and must run without it.
