# Developer guide

A guided reading of the code. Section 0 is how the suite is put together: its packages,
apps, seams and start-up. Section 1 follows a signal from the broker's tick to the screen.
Section 2 holds the checklists for adding a market or a connector. Section 1 opens with a
plain explanation of what a signal is and why, for anyone who needs the idea without the
code; it then walks the code in the order the data flows, so you can open the files one
after another and follow along.

Companion documents:

- [signal.md](signal.md): every vote, rule and parameter explained in depth for a
  non-developer.
- [spec.md](spec.md): the design, in parts (spec §5 to §13 core, spec §17 to §22 NSE, spec
  §23 to §27 bullion, spec §32 shares; the paper trades and the share book are in spec §8).
- [dd.md](dd.md): the data dictionary.

Paths are relative to `backend/packages/` unless they start with `frontend/`, `config/` or
`docs/`. Numbers quoted are the defaults in the seed files (`config/nse/params.toml` for NIFTY,
`config/bullion/params.toml` for the metals, `config/shares/params.toml` for the shares' orders,
`config/trade/params.toml` for the hints, settlement, the charges and the paper bank,
`config/core/params.toml` for the headlines). Those only seed a new database, so the values in
force are whatever the Config drawer last saved.

---

## 0. How the suite is put together

TradeDisha is a set of Python packages and one React page, put together into four **apps**:
`full` (NIFTY options, NSE's shares and MCX gold and silver), `nse` (NIFTY alone), `shares`
(NSE's shares alone) and `bullion` (gold and silver alone). An app is one process (FastAPI,
asyncio, one SQLite database in two files, spec §9.1) and its own page; the apps on one machine use one database, one at a
time.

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
| `shares` | market | NSE's shares: which there are, the trader's list, prices, circuit limits, the five-level book, minutes and days, and each share's terms for the orders; no bias and no signals | core |
| `bullion` | market | GOLD, GOLDM, SILVER, SILVERM: tracker, MCX options, spot prices, bias, the desk | core, macro |
| `trade` | feature | paper trades, the share book (orders, lots, holdings), the paper bank that funds both, their charges, payments and settlement, the hints on open trades, their routes and frames | core |
| `testsupport` | tests only | the shared fixtures and helpers (a pytest plugin) | core |

`core:tests/test_boundaries.py` keeps the layering: core imports no market or connector, no
market imports a connector, and nse, shares and bullion never import each other (nse and bullion
reach macro's view through `MacroMarket.of(session)`). Nothing imports `trade`: a market reaches
it through `core:engine/trading.py`. `core:tests/test_no_orders.py` scans every installed
connector, and `trade`, for an order, position or trade call.

### Apps

An app is a package in `backend/apps/<app>/` holding one `AppDeclaration`
(`core:apps.py`), registered in the `tradedisha.apps` entry points: its markets in the
order the session drives them, its features (`trade`, the paper trades, in every one), its
connectors, and which connector serves each **role**.
`full` is nse, shares, bullion, macro; `nse` is nse, macro; `shares` is shares alone; `bullion`
is bullion, macro.
`TRADEDISHA_APP` picks one (`core:modules.py:select_app`), and an app whose markets are
not installed, or miss one they require, refuses to start. It may also be a list (`nse,bullion`),
which `core:apps.py:find_app` joins into one app in the order of each declaration's `position`
(spec §2.2). The first market is the app's:
its clock, liveness and status banner. Everything else an app has comes from its
packages alone: its settings class (`core:appsettings.py:settings_class`, composed from
each package's model), its tables, routes, parameter sections, feed-event kinds, tick
stores and latency hops.

### The module seam: what a market adds

A market package declares an `AppModule` (`core:modules.py`) in the `tradedisha.modules`
entry points (`nse:module.py`, `shares:module.py`, `bullion:module.py`, `macro:module.py`):

- what it is: `name`, `requires`, `settings_model`, `params` (its `ParamSection`),
  `event_kinds`, `tick_stores`, `latency_hops`;
- what it serves: `routers()` and `ws_routers()`, `signal_part()` (its fields on core's
  signal routes, `core:api/signals.py:SignalPart`), `frames(hub)` (its WebSocket frames
  and its part of the `hello`, `core:api/frames.py:FrameSource`), `quotes()` (its rates);
- what runs: `clock()` and `market(session)`, its `MarketPart`.

The **market part** (`nse:market/part.py:NseMarket`, `shares:market/part.py:SharesMarket`,
`bullion:market/part.py:BullionMarket`, `macro:market/part.py:MacroMarket`) is the market's
runtime. `core:market/session.py:Session` builds one per market and drives them in the app's
order:

- `load(today)` / `undo()` / `stop()`: its piece of the pipeline, wired once a day;
- `starting_keys()`: the keys it wants, on which role, under its owner names;
  `side_key()` and `unrecorded()`: how its ticks are kept;
- `note_tick()` for liveness, then the half-second housekeeping in three phases:
  `close_minutes()`, `timers()`, `track_gaps()`. Liveness and outages are one rule for every
  market, `core:market/gap_watch.py:GapWatch` (spec §4.2): each part holds one as `gaps`, fed by
  its own ticks and given its own hours, age and event kinds;
- `gap_builders()` and `after_repair()` for a feed gap, `live()`, `banner()` and
  `health_part()` for the page, `trading()` for its paper trades.

### Connections and roles: what a connector adds

A connector package declares a `ConnectorDeclaration` (`core:connections/connector.py`) in the
`tradedisha.connectors` entry points (`upstox:connector.py`, `ctrader:connector.py`,
`coinbase:connector.py`): its `name`, `open(ConnectorContext)` returning its `Connection`,
`settings_model`, `routers`, `open_paths`, `event_kinds`, `latency_hops`, and offline `history` and `instruments`
for the tools.

A `Connection` has `auth_state()`, `login_kind()`, `open_stream()` (a `MarketDataProvider`, or None
while it cannot open), `housekeeping(now_ms)` and `close()`, and serves **capabilities**:
`InstrumentSource`, `CandleSource`, `DailyCandleSource`, `QuoteSource`, `OptionChainSource`,
`ExpiredOptionSource`, `NewsSource`, `LoginState`, `MarketDaySource` (holidays), `InstitutionSource` (FIIs and DIIs),
`ShareMargins` and `CompanyEventSource` (shares), and for a world price's stream `SpotHistory` and
`FuturesSource`. They are protocols in core's types, so no broker JSON, URL or token reaches a
market. Markets ask for a role, `exchange_feed` (NSE, MCX, NCD keys), `spot_metals` (XAUUSD,
XAGUSD) or `metal_futures` (the world's gold and silver futures), never a broker. The session's
`ConnectionHub` binds each role to a connection, counts each market's keys per connection (a key
two markets want is subscribed once and dropped when neither does), pumps every stream onto the one
tick bus, and reports health per connection. Replay and synthetic are one `StandIn` stream on
`exchange_feed`.

### Start-up, in order

1. `core:main.py:create_app` → `build_state`: the settings (the home folder's `.env`, then
   `.env.<app>`, then the environment), the log, the app's modules and connectors, the
   database with its packages' schemas, the parameters (each section, in force from the
   highest version), one connection per connector, the `Session`, the `WsHub` and the
   `NewsService`. Nothing touches the network yet.
2. The session starts at once on replay and synthetic, and on the live feed once there is a
   valid Upstox login (the Analytics Token already saved, or the day's login). It loads each
   part in order, binds the roles, wants each part's keys, opens the streams and starts the
   housekeeping (section 1, step 0).
3. A page connects to `/ws` and gets a `hello` built from core's state and each market's
   frame source, then the frames as they happen.

A start is kept short (spec §13.3): each part fetches its backfills together and wires
afterwards, the day's chart bars are read in a thread on a read-only connection of its own
(`Session.seed_chart`, `TickStore.iter_key`) while the feed runs, and each step logs its
milliseconds (`core:logs.py:timed`), so a slow step shows in the log's lines after
`starting app=...`.

### Bundles

`scripts/build.sh <app>` (`make build APP=…`) writes `dist/<app>/`: the app's wheels and
its packages', its page, the default config files it reads (`core:tools/config_files.py`),
a `pyproject.toml` pinned to `backend/uv.lock`, and `dist/<app>/run.sh`. That script runs the
app with `TRADEDISHA_HOME` (else `~/tradedisha`) as its home: the data and edited config
live there, so a newer bundle replaces the folder and keeps them. `make start APP=…` builds
and runs one with the repository as its home.

### Releases, and updates from the page

The owner's live app is such a bundle in a home of its own, outside the repository
(deploy.md, Part 5). `deploy/mac/live.sh` builds a commit there, backs the books up, switches
the link to the new release and restarts the service; when the new one does not come up, the
one before runs again. There are two ways to a release:

- **From development:** `make release` puts the last commit live, pushed or not.
- **From the page:** Admin → App, after a push (spec §2.6). The app runs no command and does
  not know how it is deployed. It reads updates.json in its home (`core:updates.py`; a missing
  or broken file is "nothing known") and leaves a request in the home's requests folder
  (`core:api/app_info.py`). The deployment's updater (`deploy/mac/updates.py`, run by
  `live.sh tick` from a second launchd agent) writes the one and acts on the other: it compares
  the commit that runs with the source's main, and upgrades forwards only.

`core:main.py:watch_updates` looks at the file every 30 seconds and publishes `UpdatesChanged`,
so the `health` frame's `update` (`none`, `available`, `upgrading`, `failed`) puts the mark on
the Admin button without a reload. The pane is
`frontend/src/core/components/AppDrawer/AppDrawer.tsx`. The file's shape is the updater's and
the reader's together: `core:tests/test_deploy_updates.py` runs the updater against a throwaway
repository and reads its file through the app's reader, so change both sides in one commit.
To see the pane without a deployment, run `make try` and write an updates file by hand into
its throwaway home.

### The page

`frontend/src/` mirrors the backend: `core/` (the page's frame: `App.tsx`, the socket,
core's store and shared components), `modules/<market>/` (each a `FrontendModule` in
`module.ts`: its store, types, components and the frames it handles), `modules/trade/` (the
feature: a `FrontendModule` with a `trading` contribution, which core and the markets reach
through `useTrading()`), `connectors/<name>/`
(each a `FrontendConnector` in `index.ts`) and `apps/<app>.ts` (an `AppDefinition`: the
app's markets, features and connectors, checked against `backend/apps` by `apps/apps.test.ts`).
`main.tsx` imports `@app/modules`, which `vite.config.ts` points at the app's file, so each
app builds its own page; `appGuard` fails a build that holds a module or connector its
app leaves out, and ESLint's `boundaries/folders` rule keeps core from importing a module.

What keeps the page quick (spec §13.4):

- **One drawing per screen refresh.** A socket does not apply a frame as it arrives: it puts
  it in a `FrameBatch` (`core/lib/frameBatch.ts`), which applies all that wait, in order, at
  the next animation frame (after 100 ms when nothing paints, at once in a hidden tab). In a
  test `FakeSocket.message` applies at once; `arrive` leaves the frame waiting.
- **A value that did not change keeps its object.** The stores take a frame through
  `keepSame` / `keptIn` (`core/lib/keep.ts`), so an unchanged row is the same object and a
  memoised row is not drawn again; a store's `set` returns the state itself when nothing
  changed, which wakes no selector.
- **Later parts.** The drawers are `lazy`; the Trade page, the ticket and a trade's chart are
  `later(...)` parts (`core/lib/later.tsx`): files of their own, fetched two seconds after
  the dashboard shows or at first use, and drawn without a flash once loaded.
- **Served to be kept.** The app compresses what it sends (`core:main.py`) and serves
  `/assets` as unchanging, `index.html` as always asked for again (`core:api/page.py`).

On the backend the same rule is that a tick's work does not grow with the day (spec §13.3): a
closed chart bar's lines carry on from the bar before (`core:indicators/chart.py:LineRun`,
equal to `overlay_series` over the whole day; a test holds them together), and what is asked
at every tick (the clock's hours, the bullion option keys) is kept until it changes.

---

## 1. Signal

### What a signal is, and how one comes about

A **signal** is TradeDisha's suggestion to make one specific trade now. On NIFTY it says *buy
this call* (`BUY_CE`, expecting the index to rise) or *buy this put* (`BUY_PE`, expecting it to
fall). It names the exact option (the strike nearest the market), the price to enter at, a
**target** to take profit and a **stop** to cut a loss. It also says how long the offer stands
(5 minutes, 2 for gold and silver) and shows all the evidence behind it. On the MCX gold and
silver tabs a signal buys or sells the near-month **future** instead of an option.

**A signal never places an order.** It is advice on screen. The trader decides whether to
take it as a **paper trade**, which the app then tracks as if it were real. There is no
real-order path in the code at all.

**Where the evidence comes from.** The app listens to the broker's live feed (Upstox), a
stream of price updates called **ticks**. For each index it follows:

- the index itself (the **spot**);
- the index's near-month **future**, which has real traded volume and an order book;
- the **option chain**: the calls and puts at the 10 strikes either side of the
  at-the-money strike, with their prices, open interest, implied volatility and best
  bid/ask;
- a few **other markets** that move the Indian index: the dollar against the rupee, crude
  oil, gold, and (for NIFTY) GIFT Nifty's overnight move and what FIIs and DIIs did the day
  before.

Every tick is also recorded, so a past day can be replayed through exactly the same code.

**The rhythm is one minute.** Ticks are rolled up into 1-minute price bars (**candles**).
When a minute closes, the app looks at everything again and forms a view.

**The view is a vote.** Nine indicators look at the market from three angles, and each
casts a vote between −1 (bearish) and +1 (bullish):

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

Either rule also needs these to hold:

- no signal already active on that index;
- inside signal hours (09:15 to 15:30; expiry day has a cut-off of its own);
- a feed that is actually delivering ticks;
- a price for the option.

**The target and stop** are sized from how much the index typically moves in a minute (its
ATR): the stop is 3 ATRs of index movement, converted into option rupees through the
option's delta. The stop is kept between 8 % and 25 % of the premium, and the target is
1.5 times the stop. On expiry day, fixed index points are used instead (NIFTY 40 target /
20 stop). When there isn't enough data for either, the fallback is +20 % / −15 % of the
premium.

**How a signal ends.** It is **traded** (the trader took it), **lapsed** (its time passed),
or **reversed** (the bias went neutral or flipped side before anyone acted).

**Every signal is scored**, traded or not. For 30 minutes the app follows the option and
records whether it touched the target or the stop first, and its best and worst price.
The scorecard is how the rules and parameters are judged and tuned (`nse:tools/score.py`
replays recorded days with trial parameters).

**Gold and silver** run a smaller engine of their own on MCX hours. It uses the same trend
votes, plus the future's open-interest build-up, order flow, the metal's MCX options, and other
markets: the rupee, the other metal and the metal's world spot price. The threshold is 0.60, and
the evaluation runs 10 seconds after each minute close. The signal buys or sells the future
(step 13).

---

### The steps, in code order

Read the steps in order. Each one names the files and functions to open, what goes in,
what comes out, and the tests that pin the behaviour down.

#### Step 0: start-up, before the first tick

The session decides **what to listen to** before any data flows.

1. `core:main.py:build_state` builds every long-lived object once and hangs it on
   `app.state.td` (an `AppState`). That includes one connection per installed connector
   (`core:connections/connector.py`: `installed_connectors()` reads the `tradedisha.connectors` entry
   points; `upstox:connection.py:UpstoxConnection` holds the login, socket, REST calls and
   instrument files, `ctrader:connection.py:CtraderConnection` the spot stream and its
   credentials, `coinbase:connection.py:CoinbaseConnection` the world futures' public
   prices). Nothing connects yet.
2. `build_state` also picks the **app** (`TRADEDISHA_APP`, `core:modules.py:select_app`):
   full, nse, shares or bullion, each declared in `backend/apps/` as an ordered list of market
   modules. Each market package declares an `AppModule` (`nse:module.py`, `shares:module.py`,
   `bullion:module.py`, `macro:module.py`, in the `tradedisha.modules` entry-point group)
   that gives its routers, its frame source, its signal part and its **market part**. The
   first market in the app gives the app its clock, liveness and status banner.
3. `core:market/session.py:Session` builds each module's part (`nse:market/part.py:NseMarket`,
   `shares:market/part.py:SharesMarket`, `bullion:market/part.py:BullionMarket`,
   `macro:market/part.py:MacroMarket`) and drives them in the app's order. `Session.start` runs
   `_start` once per day. The Upstox login callback calls it (`upstox:api/auth.py`, through
   `AppState.start_session`); on the Analytics Token `core:main.py:watch_new_day` does, each
   morning (spec §14.4). The synthetic and replay feeds start at once.
4. `Session._start` calls each part's `load(today)`, in order. `NseMarket.load`:
   - `_load_instruments`: the day's instrument master and each index's spot price, from
     the `exchange_feed` connection's capabilities (`instruments`, `ltp`); a replay
     reads the recorded day's file from the same connector, with no network.
   - `nse:instruments/resolve.py:resolve_index`: per index, the spot key, the near future, the
     options expiry and the **strike window**. That window is ATM ±
     `chain.strike_window` (8) strikes, where `atm_strike = round(spot / step) * step`.
     The result is a `ResolvedIndex` (`core:instruments/models.py`). The window and the
     re-centring distance are the `chain` parameters, read again at each tick of the index
     (spec §18.1).
   - Each consumer is subscribed to the tick bus **in the order it must see a tick**: the
     chain manager, then the candles (so a minute's chain closes before its bias reads
     it), flow, outcomes and paper trades.
   - The engines are built and chained:
     - `BiasEngine` subscribes itself to the candle builder's closes.
     - `SignalEngine` (live) and a second one with `shadow=True` go on `bias_listeners`.
     - `FlowTracker` feeds both engines' `on_flow`.
   - `_backfill`: today's earlier 1-minute candles, so the indicators are warm after a
     restart. Markets call capabilities (`CandleSource.intraday`, `QuoteSource.quotes`,
     ...), never a broker's URL or token.

   NSE's load raises if it fails, before anything is wired. The shares', bullion's and
   macro's fail soft, so the index feed always starts (the shares' raises when they are the
   app's first market). Then the session:
   - `_build_hub`: a `ConnectionHub` with each role bound as the settings say (`exchange_feed` →
     Upstox, `spot_metals` → cTrader, `metal_futures` → Coinbase), or one replay or synthetic
     stand-in for the exchange feed. `_want_keys` puts each part's `starting_keys` on it under the
     market's name (a key two markets want is subscribed once), and `hub.open()` connects,
     subscribes and starts one pump per stream. Then the background tasks: `_housekeeping` (every
     0.5 s: every part's `close_minutes`, the chart bars, every part's `timers`, then `track_gaps`,
     each connection's upkeep and health), the resubscribe queue (`hub.change(owner, ...)`), and
     each part's `tasks()`.
5. A start that fails after the wiring is undone by `_undo_start`, so a retried login
   wires everything once.

Tests: `backend/apps/full/tests/market/test_session_order.py`,
`backend/apps/nse/tests/test_session_renewal.py`.

#### Step 1: data collection

**In:** a broker socket. **Out:** `Tick` objects on the `TickBus`.

1. **The tick.** `core:feed/provider.py:Tick` is the one shape every source produces:
   - `key` (the instrument), `ts` (exchange time, epoch ms) and `ltp`;
   - when known: cumulative `volume`, `oi`, best `bid` / `ask` with their quantities,
     five-level book totals, `iv`, `delta`, `atp` (the exchange VWAP) and `ltq`.
   - `None` means "not sent this time", not zero.
2. **The sources.** Each implements `MarketDataProvider` (`connect`, `subscribe`, `ticks`,
   `close`, `health`); `TRADEDISHA_FEED_PROVIDER` chooses live connections or a stand-in:
   - `upstox:feed/client.py:UpstoxProvider`: the live socket, opened by
     `UpstoxConnection.open_stream`. Protobuf messages
     (`upstox:feed/proto/`, generated) are turned into ticks by `decode` → `_tick` →
     `_from_market` / `_from_ltpc`. It reconnects with backoff inside `ticks()`; the wait and
     the closing of the socket left are every stream's (`core:feed/reconnect.py`, spec §6.4).
   - `core:feed/synthetic.py`: a seeded random walk, for development and tests. NIFTY's
     contracts come from `nse:instruments/synthetic_master.py`; with `synthetic_mcx` the
     bullion and macro ones are generated too (`macro:instruments/synthetic_master.py`,
     `bullion:instruments/synthetic_master.py`, on `core:instruments/synthetic.py`'s
     calendar), so the MCX tabs work without a login.
   - `core:feed/replay.py`: a recorded day from SQLite. It drives the `DrivenClock`, so every
     time rule behaves as it did live.
   - `ctrader:connection.py:CtraderFeed`: spot gold and silver on the live feed, beside
     Upstox's socket (`spot_metals`).
   - `coinbase:connection.py:CoinbaseFeed`: gold and silver futures, the same way
     (`metal_futures`); opened a moment later, once the day's contracts are found.
3. **Onto the bus.** The hub's pump (`ConnectionHub._pump`) reads each stream's `ticks()`,
   stamps each with its
   arrival time and the connection's name (`StampedTick(tick, t_in, source)`) and calls `core:feed/bus.py:TickBus.publish`. That
   is a synchronous fan-out: every consumer runs on that tick before the next one is read.
   A consumer that raises is logged and skipped.
4. **First consumer, `Session._on_tick`:**
   - updates the latest prices (`prices`);
   - records the tick (`core:store/ticks.py:TickStore`, batched; a side market goes to
     `bullion_ticks`; a replay records nothing; a key a part claims with `unrecorded` is
     skipped);
   - passes an index-side tick to `NseMarket.note_tick`, which tracks NSE liveness
     (`last_index_tick_ts`, gaps); that gates signals later (`feed_live`, spec §4).

What is collected, per index:

| Data | Instruments | Read by |
|---|---|---|
| Spot price | the index (`NSE_INDEX`) | candles → trend votes, chain spot, ATM, outcomes |
| Future price, volume, book | near-month future | candles → VWAP vote; order flow |
| Option prices, OI, IV, delta, bid/ask | CE and PE at ATM ± 8 strikes (`chain.strike_window`) | chain → OI and premium votes, the signal's option, its levels |
| USD/INR, crude, gold | NSE currency future, MCX crude, MCX gold near future (all in `macro:market/tracker.py:MacroTracker`) | macro votes |
| GIFT Nifty | REST, once after the open (`nse:market/gift.py`) | NIFTY's gap vote |
| FII and DII figures | REST, each morning until the day before's are out (`nse:market/institutions.py`) | NIFTY's two institution votes (off at first) |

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
   - The chain appends a `ChainSnapshotMinute` to `history` (the last 60 minutes): ATM,
     PCR, max pain, spot, the ATM call and put prices, the ATM IV, and every other
     strike's call and put price (`premiums(strike)`: the premium votes follow one strike
     across a re-centre, spec §20.3).
   - Each minute is also written to `chain_minutes` (`nse:store/chain.py`).
4. **Re-centring.** When the ATM moves `chain.recenter_strikes` (2) strikes from the
   window's centre, `_maybe_recenter`:
   - resolves a new window, keeping the state of strikes that stay;
   - queues the subscription change;
   - publishes `WindowChanged`.

   The signal's option is always the window's centre strike (`chain.atm`), so it can be
   up to ~2 strikes from the true nearest strike.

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
     the spot's, so its candle of the minute may still be open (spec §20.1);
   - the index's `ChainState`, with its 60-minute history.
3. `run_indicators(...)` gives the nine votes (step 5). `self._macro(index, minute_ts)`
   (`NseMarket.macro_votes`) adds the macro group.
4. `core:engine/evidence.py:with_info` attaches each reading's source and data span, shown on
   hover (E48).
5. `switched_off(p.factors)`: the factors switched off in the Config drawer's Factors tab.
6. `core:engine/aggregator.py:aggregate` gives the `Bias` (step 6).
7. The chart lines (`compute_overlays`) are computed, the bias is written to `bias_minutes`
   (`BiasStore`; both shared with bullion in `core:engine/bias_common.py`), and a
   `BiasComputed` goes to `on_bias` → `Session.on_bias` → every `bias_listeners`
   entry (the two signal engines, paper trades, the WebSocket hub).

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
| macro | `fii_activity`, `dii_activity` (NIFTY) | `nse:indicators/institutions.py` via `NseMarket.macro_votes` | the day before's figures | net buying, FIIs' of index futures and DIIs' of shares against its usual; both start switched off |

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

`NseMarket._on_flow` passes it to both signal engines' `on_flow`. Order flow is not a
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
   `feed_down`: no reversal, no set-up, no signal (spec §21.1).
2. **Reversal check** (`_reversed`): an active signal ends `reversed` when |bias| falls
   inside the neutral band or the bias changes sign.
3. **Re-arm** (`rearm_hysteresis`, off by default): after a signal ends, the same side
   waits until |bias| dips that far below the threshold.
4. **Minute-close rule:** `_gate` returns the first reason not to fire, or None, and then
   `_fire`. The order is:
   - `below_threshold` (|bias| < 0.65);
   - `active_exists`;
   - then `_common_gate`: `rearm`, `outside_hours` (`within_hours`: from the market open to
     `last_signal_time`, or `last_signal_time_expiry` on expiry day, both 15:30, and before
     the day's intraday trades end, 15:25, spec §8.1; trading days only), `feed_down` (`feed_live()`) and, with a decay limit set, `decay_fast`.
5. **Trigger rule:** `_set_up` keeps the bias as the setup when |bias| ≥ 0.35, otherwise
   drops it (`no_setup`).

**About once a second, `on_flow(index, now, score)` (trigger rule only):** with a setup
and no active signal, flow must agree with the setup's side at ≥ `trigger_score` (0.25)
for `hold_seconds` (5 s) (`flow_not_confirmed`). Then `_common_gate`, then `_quote_gate`:
the ATM leg needs a two-sided quote no wider than `max_spread_pct`, 1 % (`spread_wide`).
Then `_fire(..., at_ask=True)`.

Every evaluation leaves a `Gate` in `engine.gates[index]`: fired, or the reason not. This
is what the signal panel shows as "why no signal".

Tests: `backend/packages/nse/tests/test_signals.py` (table-driven lifecycle).

#### Step 9: building the signal

`SignalEngine._fire(index, b, p, now, at_ask=...)`:

1. **The option:** the chain's centre strike, `chain.atm`. A positive bias gives the call
   (`BUY_CE`) and a negative one the put (`BUY_PE`). The instrument and trading symbol
   come from the `ResolvedIndex` strike pair. No price yet means no signal (`no_price`).
2. **The entry price:** the leg's last price. A trigger signal buys at the ask, falling
   back to the last price when no ask is quoted.
3. **The levels:** `levels_for(index, strike, direction, entry, now, p)`, the same rule a
   hand ticket uses. It returns `(basis, target, stop, target_points, stop_points,
   delta)`:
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
4. **The `Signal`** (a frozen dataclass) is built. It carries:
   - the entry, target and stop, and the basis behind them;
   - the bias, strength and full `breakdown_json`;
   - `expires_at = now + 300 s`;
   - `entry_ask`, `spread_pct`, `entry_mode`, `shadow` and `flow_score`;
   - the `config_version` it fired under.
5. The signal is stored with `SignalStore.upsert` (the `signals` table), held as
   `self.active[index]` and published through `on_signal` → `NseMarket.on_signal` →
   `Session.on_signal`:
   - `OutcomeTracker.on_signal` starts scoring it (step 12);
   - `signal_listeners` passes it on to the WebSocket hub.

Tests: `backend/packages/nse/tests/test_signals.py`,
`backend/packages/nse/tests/test_live_levels.py`,
`backend/apps/nse/tests/test_level_rounding.py`.

#### Step 10: to the screen

1. `core:api/ws.py:WsHub._on_signal` queues a `signal` frame, with the gates read at send time.
   `hello` carries the active signals and today's history on (re)connect.
2. While a signal waits, the hub sends `signal_live` once a second. It carries the
   option's price now, with the target and stop recomputed from it
   (`SignalEngine.live` → `levels_at` → `rescale_levels`).
3. The browser side:
   - `frontend/src/core/api/ws.ts:MarketSocket` dispatches the frames, those of one screen
     refresh together (`frontend/src/core/lib/frameBatch.ts`), into
     `frontend/src/core/state/store.ts` (`applySignal`, `applySignalLive`);
   - `frontend/src/core/components/SignalCard/SignalCard.tsx` shows the signal;
   - `frontend/src/core/components/EvidenceTable/EvidenceTable.tsx` shows the votes, from the
     breakdown (`frontend/src/core/lib/signalBias.ts:biasFromSignal`).
4. Taking it: `POST /api/paper-trades` → `trade:trades.py:PaperTradeManager.open`, which
   fills at the price now with the live levels and calls `SignalEngine.mark_traded`.

#### Step 11: how a signal ends

`SignalEngine._end(s, status, now)` stores and publishes the ended signal, and arms the
re-arm block for that side.

| Status | When | Where |
|---|---|---|
| `traded` | the trader paper-trades it | `mark_traded` |
| `lapsed` | `expires_at` passed (5 min) | `_expire_lapsed`, at each minute close and from housekeeping (`SignalEngine.tick`, every 0.5 s) |
| `reversed` | bias inside the neutral band or on the other side | `on_bias` → `_reversed` |

Only one signal can be active per index; the next one can fire once it has ended.

#### Step 12: shadow signals and scoring

- **Shadow.** The second engine (`shadow=True`) runs the rule that is not live, on the
  same bias and flow. Its signals are stored with `shadow = 1`, scored, and never
  offered; opening one is refused.
- **Outcomes.** `nse:engine/outcomes.py:OutcomeTracker` follows every bought-option signal
  (live and shadow, traded or not) for `outcome_horizon_minutes` (30):
  - whether the option touched the target or the stop first;
  - its best and worst price;
  - how far the index had already moved in the 10 minutes before the signal (lateness).

  Results go to `signal_outcomes`. `scorecard()` summarises them per rule and scope for
  `GET /api/signals/scorecard`.
- **Offline.** `uv run python -m tradedisha.nse.tools.score --days … --params trial.toml`
  replays recorded days through this same pipeline with trial parameters. It is the way
  to test a change before saving it. `make bench` (spec §13.6) replays a recorded stretch
  for the cost instead: what a change does to each app's CPU, memory and disk.

Tests: `backend/packages/nse/tests/test_outcomes.py`,
`backend/apps/nse/tests/test_scorecard_api.py`, `backend/packages/nse/tests/tools/`.

#### Step 13: gold and silver, what differs

The bullion pipeline mirrors the index one on its own objects, so an MCX tick never
reaches the index candles (spec §23.2, §26).

| | Index | Bullion |
|---|---|---|
| Data | `NseMarket`'s keys, core's `CandleBuilder` | `bullion:market/tracker.py:BullionTracker` (own `CandleBuilder`, the book per minute) |
| When | at the spot candle's close | `eval_offset_seconds` (10 s) after the close, on `mcx_clock` (`bullion:engine/bias.py:BullionBiasEngine.queue` / `run_due`, driven from `bullion:engine/desk.py:BullionDesk`) |
| Votes | 9 + macro | trend on the future, futures OI build-up, order flow (net volume, book lean), macro (rupee, the other metal, cTrader's spot price), the metal's MCX options (PCR change, OI walls, IV skew); weights `bullion:parameters.py:bullion_weights` |
| Threshold | 0.65 | `bullion.entry_threshold` 0.60 |
| Signal | buy the ATM CE or PE | `BUY_FUT` or `SELL_FUT` on the near-month future (`bullion:engine/signals.py:BullionSignalEngine`) |
| Levels | ATR via delta, % of premium | ATR of the future (10 ATRs, held to 0.4–1.2 % of the price), target 2 × stop |
| Extra gates | trigger rule, spread | `disabled`, `event_pause` around US data releases (`config/bullion/us-events.txt`) |
| Scored | yes | no (outcomes follow options only) |

Tests: `backend/packages/bullion/tests/test_bias.py`,
`backend/packages/bullion/tests/test_signals.py`,
`backend/packages/bullion/tests/test_bullion_atr_levels.py`,
`backend/packages/bullion/tests/test_options_bias.py`.

#### Step 14: tracing a signal yourself

- **Replay a day:** set `TRADEDISHA_FEED_PROVIDER=replay` and the day in `.env`, then run
  `make dev`. `TRADEDISHA_REPLAY_SPEED=0` runs flat out. The clock follows the ticks, so
  hours, lapses and square-offs happen as they did.
- **Read a stored signal:** the `signals` row has the whole `breakdown_json`, its gate
  history is in the evidence, and `bias_minutes` has each minute's bias. The Signal
  history panel's Config chip shows the parameter version it fired under.
- **Set a breakpoint** in `BiasEngine.evaluate` and step through `run_indicators` →
  `aggregate` → `SignalEngine.on_bias` → `_gate` → `_fire`. That is the whole decision in
  one call stack, on one minute close.
- **Change a rule:** these parts are written test-first. Start from the table-driven cases in
  `backend/packages/nse/tests/test_signals.py` or
  `backend/packages/nse/tests/indicators/test_indicators.py`. A new tunable goes in its market's
  section, `nse:parameters.py` (with its `description` and its entry in `NSE_GUIDE`), and
  `config/nse/params.toml`. A new vote also needs a factor switch.

---

## 2. Checklists

### Adding a market

1. **The package.** `backend/packages/<name>/` with `src/tradedisha/<name>/` and `tests/`;
   its `pyproject.toml` depends on `tradedisha-core` (and `tradedisha-macro` if it reads the
   macro votes). The workspace takes every folder under `packages/`.
2. **The declaration.** `module.py` with its `AppModule`, in
   `[project.entry-points."tradedisha.modules"]`, with `requires`.
3. **Settings.** `config.py`, a model on `CoreSettings` whose fields carry docstrings (the
   help in `.env.example`); run `make env-example`.
4. **Parameters.** A `ParamSection`: the model (each field with a `description`), the guide
   (raise, lower and the doc section of each field), a factor switch per vote with its
   `factor_scopes`, and the seed file `config/<name>/params.toml`.
5. **The runtime.** `<name>:market/part.py`, a `MarketPart`: `load` (failing soft, unless the
   market is an app's first), `starting_keys` on a role under its owner names, the
   housekeeping phases, its gap builders and liveness, and a book of paper trades on its
   `TradeRules` (`session.trading.open_book`, called after its signals) if it
   trades, or, for something held with no end date, a share book
   (`session.trading.open_share_book`, spec §8.12). Pure maths in `indicators/`, the
   engines in `engine/`.
6. **Its data.** Tables in `store/migrations/001_*.sql`, in
   `[project.entry-points."tradedisha.schemas"]`, with those that hold what the feed sent or
   what is worked out from it each minute named in its `Schema(recorded=...)`: they live in the
   recorded file, not in the books (spec §9.1), and no transaction writes to both; a new tick
   table whose finished days should leave SQLite is added to `core:store/day_files.py:MOVED` and read
   through `TickStore` (spec §9.4); its tick stores (`tick_stores`, with each
   owner name in its part's `owners`) and feed-event kinds.
7. **The API.** Routers, a `SignalPart` if it signals, a `FrameSource` for its frames and
   its part of the `hello`.
8. **The apps.** Add it to an app's declaration in `backend/apps/<app>/`, in the order the
   session should drive it, or make a new app package.
9. **The page.** `frontend/src/modules/<name>/`: `module.ts` (a `FrontendModule`: its
   contribution, the frames it handles, its store; `defaultLots` if it trades, and its trade
   buttons through `useTicket()`), `types.ts` mirroring its schemas, and
   `modules/<name>/test/fixtures.ts`; list it in the app files that load it.
10. **Tests and docs.** Its tests beside it, those that start an app in its lean app (spec §29.2), shared helpers in `testsupport:<name>.py`; `make
    test` runs those a change needs, and `make check` every test and the app gates (`make gate
    APP=…` one). spec.md gets a part, signal.md a part
    if it signals, dd.md its terms.

### Adding a connector

1. **The package.** `connection.py` with its `Connection` (`auth_state`, `login_kind`, `open_stream`
   returning a `MarketDataProvider`, `housekeeping`, `close`, and the capabilities it
   serves, in core's types only), and `connector.py` with its `ConnectorDeclaration`, in
   `[project.entry-points."tradedisha.connectors"]`.
2. **Settings and secrets.** A settings model; every credential it reads goes through
   `core:logs.py:hide_in_log`, so no log shows it.
3. **Its role.** `exchange_feed`, `spot_metals` or `metal_futures` (a new role goes in
   `core:connections/connector.py`), bound in each app's `bindings` and by the settings of the role's name. A
   new key segment that is a side market is named in `core:connections/sources.py` (`spot_key`,
   `world_future_key`).
4. **Its data and routes.** Tables in its `<name>:store/migrations/`, routes, event kinds, latency
   hops. Its routes need a sign-in where that is on; only a login's way back from the broker goes in
   `open_paths` (spec §10.6).
5. **No trading.** `core:tests/test_no_orders.py` scans it. A broker whose API can trade
   gets an allow-list of the messages the client may send and of the hosts it may reach,
   tested, as cTrader's `SENDABLE` and `DATA_HOSTS` and Coinbase's `CHANNELS`.
6. **The page.** `frontend/src/connectors/<name>/`: `index.ts` (a `FrontendConnector`) and
   `api.ts`, listed in the app files that use it.
7. **Tests.** A fake of its REST or socket in `testsupport:<name>.py`.
