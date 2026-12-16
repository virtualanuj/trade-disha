# Module structure: one build, three flavours (full / nse / bullion) — enhancement 77

## Context

TradeDisha is one Python package (`backend/tradedisha`, ~22k lines) and one React app
(~17k lines). NSE index options and MCX bullion are tangled together in it:

- `market/session.py:FeedSession` (1,766 lines) resolves NIFTY before anything else
  (`_load_instruments` needs NSE spot quotes) and attaches bullion as a "side market".
- The shared types live in NSE modules: `BiasComputed` and `BiasStore` in
  `engine/bias_engine.py`, and `Signal`, `SignalStore`, `Direction` and `Gate` in
  `engine/signals.py`. `engine/bullion_*.py` and `engine/paper.py` import them from there.
- `ParameterSet` (`parameters/model.py`) holds every market's sections, with
  `extra="forbid"`.
- The NIFTY macro group reads gold from the bullion tracker (`market/macro.py:build_view`).
  The ETF tracker imports helpers from `market/bullion.py`.
- The frontend has one store, one frame switch (`api/ws.ts`), one `types.ts` and an `App`
  and `Live` that import both markets' components.

**Goal.** One codebase split into independent modules plus shared modules. A single build
takes a flavour choice and produces a self-contained `dist/<flavour>/` holding only that
flavour's code:

- **full**: everything.
- **bullion**: no NSE-index code is packaged or ever run. It uses only the resources bullion
  needs.
- **nse**: no bullion code is packaged or run.

**Owner decisions (16/12/2026):**
1. **Macro is a shared module in every flavour**: the NSE currency futures (dollar proxy,
   USD/INR) and MCX crude. The bullion app keeps its dollar vote.
2. **The ETFs (GOLDBEES / SILVERBEES) belong to the NSE module.**
3. **Headlines are common** to every flavour (core).
4. **Build-time composition.** The build is the same for every flavour, and the choice
   decides what goes in. `make build APP=full|nse|bullion` writes a self-contained
   `dist/<flavour>/` (wheels, web bundle, config, run script). `make start APP=…` builds
   and then runs from it.
5. **One flavour runs at a time.** All flavours may share `data/live.sqlite` and see each
   other's history (trades, bank).
6. **A synthetic MCX feed is added**, so the bullion app runs and is tested without the
   market.
7. **Dev is the full app.** `make check` adds a gate per flavour that proves the separation.
8. **spec.md becomes one spec in parts** that follow the packages (Core, Connectors,
   Macro, NSE, Bullion). It is renumbered once, and every § citation is rewritten in the
   same change. The numbers are fixed again from then on.
9. **intent.md is rewritten completely**, with every enhancement up to and including 77
   merged into it as if it had always been a requirement. The merged items leave
   enhancements.md.
10. **Each market has its own bias and signal engine, tuned only by its own parameters.**
    The trend settings and the macro window, shared today, become one copy per market.
    The framework they use (aggregator, indicator functions, signal records, paper
    trading) is shared in core.

**Hard rule carried into every module:** no real-order code path, in any module, ever.

## Target structure

### Backend: a uv workspace with namespace packages

```
backend/
  pyproject.toml                # workspace root (virtual): members, dev group, ruff/mypy/pytest config
  uv.lock
  packages/
    core/     pyproject (tradedisha-core)    src/tradedisha/core/...
    # connectors: how data gets in (see "Connections" below)
    upstox/   pyproject (tradedisha-upstox)  src/tradedisha/upstox/...    depends: core
    ctrader/  pyproject (tradedisha-ctrader) src/tradedisha/ctrader/...   depends: core
    # markets: business logic
    macro/    pyproject (tradedisha-macro)   src/tradedisha/macro/...     depends: core
    nse/      pyproject (tradedisha-nse)     src/tradedisha/nse/...       depends: core, macro
    bullion/  pyproject (tradedisha-bullion) src/tradedisha/bullion/...   depends: core, macro
    testsupport/ (dev only, never in dist)   src/tradedisha/testsupport/...
  each package has tests/ beside src/
flavours.toml   # full / nse / bullion = which markets + which connectors
```

- `tradedisha` is a PEP 420 namespace: there is no `tradedisha/__init__.py`, and each
  distribution owns one subpackage. Imports read `tradedisha.core.clock`,
  `tradedisha.bullion.desk`, and so on.
- **Two kinds of package.** Markets (macro, nse, bullion) are business logic. Connectors
  (upstox, ctrader, and any future provider) are how data gets in.
- **Discovery.** Each package declares an entry point, in group `tradedisha.modules` for
  markets or `tradedisha.connectors` for connectors. Core's `create_app` loads the
  installed ones and orders the markets by `requires` (macro before nse and bullion). An
  optional `TRADEDISHA_MODULES` setting narrows the list. An uninstalled package simply
  does not exist in that environment.
- **Layering**: `core` ← connectors, and `core` ← `macro` ← {`nse`, `bullion`}.
  - **Markets never import a connector, and connectors never import a market.** They meet
    only through protocols declared in core, joined at composition.
  - `nse` and `bullion` never import each other. `core` imports none of them.
  - Within a package the old rule still holds: indicators are pure,
    api → engine/market → store.

**Ownership of today's code** (representative; the builder assigns the rest by the same
rule):

| Package | Takes |
|---|---|
| core | `clock`, `config` (core `Settings`), `events`, `logs`, `app_state`/`main` (composition), `feed/{bus,provider,replay,synthetic(base)}` + the new `connections.py` (hub and capability protocols), `instruments/models` + `resolve_commodity_months`, `market/{candles,chart_bars,gap_backfill,news}` (news reads a `NewsSource`) + a new `market/quotes.py` (the `day_position`, `diff`, `merge_tick`, `pct`, `widen_day` and `year_range` helpers now in `market/bullion.py`), `engine/{aggregator,evidence(generic),hints,paper,bank}` + new `engine/bias_common.py` (`BiasComputed`, `BiasStore`, `OverlayPoint`, `breakdown_json`, `compute_overlays`) and `engine/signal_common.py` (`Signal`, `SignalStore`, `Direction`, `Gate`, `ManualContract`, `LiveLevels`, rounding helpers), `indicators/{__init__,series,levels,trend,chart,greeks}`, `parameters/` (container, service, schema), `store/{db,ticks,config_versions}`, `metrics/`, `api/{deps,health,data,logs,metrics,paper,trade_path,analysis(params, bias history),raw,ws(hub),news,schemas(core)}`, `tools/compact` |
| upstox (connector) | `auth/__init__.py` (`AuthService`, the token table), `api/auth.py` (login and callback), `feed/upstox.py` + `upstox_proto` (the socket), the REST calls now spread over `feed/upstox.py`, `market/backfill.py` and `market/*` (ltp, full quote, intraday/day candles, 52-week range, option chain, news, `GLOBAL_INDEX` GIFT quote), `instruments/upstox_master.py` (per-exchange master download and parsing: NSE, MCX, NCD), plus the Upstox quirks the markets now work around (`ohlc.close` as the live price, `parse_range(traded_only=True)`) |
| ctrader (connector) | `feed/ctrader.py` (`CtraderStream`, `SENDABLE`, history and gap bars), `auth/ctrader.py` (`CtraderCredentials`, token refresh, the `ctrader_credentials` table), `api/ctrader.py`, and the stream lifecycle now in `FeedSession` (`_start_world_stream`, `_world_pump`, `restart_world`, `_check_ctrader_token`) |
| macro | `market/macro.py` (and it now tracks the MCX GOLD/SILVER near-future **prices** itself, so NIFTY's gold vote no longer needs the bullion tracker), `indicators/macro.py` (`index_macro_indicators`, `bullion_macro_indicators`; `world_bullion_indicators` and `peer_metal` move to bullion), `Macro` params |
| nse | `instruments/{resolve(index),synthetic_master}`, `market/{chain,chain_manager,next_expiry,flow,stats,gift,etfs}`, `engine/{bias_engine,signals,outcomes}`, `indicators/{oi,premium,gift}`, `store/{chain,gift}`, `research/`, `tools/{score,research}`, `api/{chain,next_chain,signals,stats,instruments}`, news-free index parts of `ws` / `health`, the NSE params sections and factors, `config/nse/nse-holidays.txt` |
| bullion | `market/{bullion,bullion_chain,world,us_events}`, `engine/{bullion_bias,bullion_signals,bullion_desk}`, `indicators/{futures,bullion_options}` + `world_bullion_indicators`, `peer_metal`, `api/{bullion,bullion_chain}`, the `Bullion` params and metal factors, `config/bullion/us-events.txt` (MCX hours and `mcx-holidays.txt` go to macro; see Configuration) |

### Connections: Upstox, cTrader and future providers

**Principle.** A connection is infrastructure, shared by whichever markets need it. A
market owns the keys it asks for, never the connection. Today Upstox is one hard-wired
provider in `FeedSession`, and cTrader is a second socket wired in by hand (`_world*`).
Both become connector packages behind core protocols.

**Core (`tradedisha.core.connections`)** declares:
- **`Connection`**: a name; its stream, which is today's `MarketDataProvider` (connect,
  subscribe, unsubscribe, ticks, close, health); `auth_state()` (missing, valid, expired,
  not_configured); `restart()`; and `housekeeping(now_ms)` for token refresh.
- **Capability protocols**: only what is used today. They return core types (`Tick`,
  `Candle`, `Instrument`, `Quote`, `OptionSnapshot`, `Headline`), never raw broker JSON.
  - `InstrumentSource.instruments(exchange, day)`
  - `CandleSource` (intraday, day candles, 52-week range)
  - `QuoteSource` (ltp, full quote)
  - `OptionChainSource.snapshot(underlying, expiry)`
  - `NewsSource.headlines(stocks)`
- **Roles, not names.** A market asks for a role. NSE, macro and bullion ask for
  `exchange_feed` (NSE, MCX and NCD keys, required). Bullion also asks for `spot_metals`
  (XAUUSD and XAGUSD, optional). `flavours.toml` and settings bind each role to a
  connector, for example `exchange_feed = "upstox"` and `spot_metals = "ctrader"`. The
  default binding comes from what is installed. A market whose required role is unbound
  fails at startup with a clear message. An optional role that is unbound only drops its
  votes, as the world vote fails soft today.
- **`ConnectionHub`**, held by the core `Session`:
  - It opens only the connections some loaded market has asked for.
  - It merges every market's wanted keys per connection, reference-counted. GOLD's near
    future is wanted by both macro (the gold price) and bullion. It is subscribed once,
    and dropped only when neither wants it.
  - Every connection's ticks go onto the one `TickBus`.
  - Re-centres and rolls call `hub.want(market, role, add, remove)`. This replaces today's
    single `_sub_changes` queue, which is tied to one provider.
- **Instrument keys.** The canonical key stays Upstox's `SEGMENT|token`, which is what the
  stored ticks, candles and trades use. A future connector for the same instruments (say,
  another broker) maps its symbols onto those keys inside itself, as cTrader already maps
  `XAUUSD` to `CT|XAUUSD`. A connector for new instruments brings its own prefix.
  Re-keying stored data is out of scope.
- **Replay and synthetic** stay in core. They stand in for every live connection at once.
  - `feed_provider` = `replay` or `synthetic`. `upstox` keeps its name, for back-compat,
    and means "live, connections bound per role".
  - Replay plays `ticks` (when nse is loaded) and `bullion_ticks`, including `CT|` keys.
  - Synthetic plays the universes the markets contribute.

**Who uses what today, and what each flavour therefore opens:**

| Connection | nse | macro | bullion | core | In flavours |
|---|---|---|---|---|---|
| Upstox socket (one per process) | NSE_INDEX, NSE_FO, NSE_EQ (ETFs) | NCD_FO, MCX crude, MCX gold/silver price | MCX_FO futures and options | – | all |
| Upstox REST | ltp, candles, option chain, 52-week range, GIFT | candles | full quote, candles, 52-week range | headlines | all |
| Upstox login (one token) | shared | shared | shared | shared | all |
| Upstox instrument files | NSE file (indices, options, ETFs) | NSE file (it holds `NCD_FO`) and MCX file | MCX file | – | downloaded only for loaded markets |
| cTrader socket and credentials | – | – | `world_metal` vote, spot charts (optional) | – | full, bullion |

So the bullion app opens one Upstox socket that carries only MCX and NCD keys, and it
opens a cTrader socket.

It does still download Upstox's NSE file each day, because macro's currency futures are
listed only there. With nse not loaded, the upstox connector writes only the `NCD_FO` rows
to a small `ncd-instruments-<day>.json.gz` (a builder's call), and deletes the big file at
once. Replay reads the small file.

The nse app opens one Upstox socket, and the cTrader package isn't in its build at all.

**Lifecycle, health, UI:**
- **Lifecycle.**
  - The Upstox login callback still calls `AppState.start_session()`. Markets that need
    `exchange_feed` wait for the login, and the new-day replacement is unchanged.
  - A change of cTrader credentials calls `hub.restart("ctrader")`, which is today's
    `restart_world`.
  - Token refresh timers move into each connector's `housekeeping`.
- **Health.** `/api/health.connections.{upstox,ctrader}` reports each connection's state,
  reconnects, subscribed count and auth state. Market liveness (NSE ticks, MCX ticks)
  stays per market and gates that market's signals and trades, as today.
- **Tables.** Each connector ships its own migrations: the Upstox token table goes with
  upstox, and `ctrader_credentials` goes with ctrader.
- **Frontend.** Connectors are frontend modules too:
  - `src/connectors/upstox`: the login button and auth status in the TopBar, and the login
    banner;
  - `src/connectors/ctrader`: the `CtraderDrawer`, its Tools entry and its status.
- **Hard rule.** Connectors carry market data and auth only. The cTrader `SENDABLE`
  allow-list stays. A test scans every connector for order endpoints and order message
  types and fails if it finds any.

**`flavours.toml`:**
```toml
[full]    markets = ["macro", "nse", "bullion"]  connectors = ["upstox", "ctrader"]
[nse]     markets = ["macro", "nse"]             connectors = ["upstox"]
[bullion] markets = ["macro", "bullion"]         connectors = ["upstox", "ctrader"]
```
**A future provider is a new connector package.** It implements `Connection` and the
capabilities it can serve, adds a line in `flavours.toml` and a role binding, and changes
no market code.

### The module seam (core `tradedisha.core.modules`)

`AppModule` is a protocol. Every hook is optional, with a no-op default.

- `name`, `requires`, `settings_model` (pydantic-settings, prefix `TRADEDISHA_`),
  `param_sections` (section name → model, plus guide entries and factor scopes),
  `migrations` (package resource dir), `config_files`, `routers`, `ws_routers`.
- `market(ctx) -> MarketPart | None`: the runtime part that `Session` drives:
  - `async load(start_ctx)`: instruments and backfill. The nse part raises, which fails the
    start as today. macro and bullion fail soft.
  - `wire(bus)`.
  - `subscription_keys()` and `owns_key(key)`, which pick the tick table and side-market
    status.
  - `housekeeping(now_ms)`.
  - `liveness()`: its own live/stale/closed state, on its own `MarketClock` built from the
    shared time source.
  - `gap_builders()`, `health_part()`, `synthetic_universe()`, `replay_tables()`,
    `stop()`.
- WebSocket contributions: `hello_part()`, frame pushers (throttled with the hub's
  `_Throttle`), and listeners on the session's callback lists. Core keeps the hub, its
  throttling and its latency stamping, and the frames every module uses: `health`,
  `parameters`, `bank`, `paper_trade`, `signal`, `signal_live`, `bias`, `chart_bar`,
  `chart_forming` and `news`.
- `Session` (core, replacing `FeedSession`) keeps what is generic today: provider build,
  tick bus, `LatestPrices`, the tick stores, `ChartBars`, `GapQueue`, subscription-change
  queue, housekeeping loop (`_chore`), health publishing, `start`/`_undo_start`/`fresh`/
  `stop`. Everything NSE-specific moves to `nse.market.NseMarket`: candles, chains, bias,
  signals, shadow, flow, outcomes, paper, backfill, GIFT, next expiry, ETFs, index
  liveness. Everything bullion-specific moves to `bullion.market.BullionMarket`: tracker,
  chains, desk, the spot-price tracker (`WorldTracker`, fed by whatever is bound to
  `spot_metals`), restore, us_events, MCX liveness. Modules reach each other
  only through core-declared interfaces. For example, bullion asks `ctx.get(MacroView)` for
  its macro view. It never asks for `MacroTracker`.
- The `health` response becomes
  `{core…, connections: {upstox: …, ctrader: …}, markets: {nse: …, bullion: …}}`. Each part is
  present only if its module is loaded. `/api/health` also lists `modules`, so the page can
  warn when the server and the bundle were built for different flavours.

### Configuration: common and app-specific

Today there are five kinds of configuration. Each keeps its kind, and each item gets one
owning package.

**The ownership rule: an item lives in the lowest package that reads it.**
- If only nse reads it, nse owns it.
- If both macro and bullion read it, macro owns it.
- If nse and bullion both read it, core owns it.

So each app gets the common config (core, and macro) plus its own packages' config, and
nothing else.

| Kind | Where it lives | Needs | Common (core / macro) | App-specific |
|---|---|---|---|---|
| 1. Process settings | env `TRADEDISHA_*`, `.env` | restart | core: bind/port, CORS, frontend url/dist/serve, reload, `home`, data/log/db paths, `feed_provider`, `enforce_signal_hours`, synthetic and replay knobs, `ws_tick_hz`, `risk_free_rate` (nse and bullion options), `modules`. macro: `mcx_open`/`mcx_close`, `mcx_holidays_file` (crude and the gold price read MCX hours too) | nse: `indices`, `sector_indices`, `bullion_etfs` (the ETFs), `market_open`/`market_close`/`pre_open_start`, `holidays_file`, `feed_live_max_tick_age_ms`, `strike_window`, `recenter_strikes`, `ws_chain_hz`. bullion: `us_events_file`, `bullion_live_max_tick_age_ms`, `replay_bullion`. upstox: api key, secret, redirect URI. ctrader: client id, secret, host, `ctrader_symbols` |
| 2. Hand-edited files | `config/<package>/` | restart | `config/core/news-stocks.txt`, `config/macro/mcx-holidays.txt` | `config/nse/nse-holidays.txt`, `config/bullion/us-events.txt` |
| 3. Tunable parameters | DB `config_versions`, seeded from `config/<package>/params.toml` | next minute close | core: `paper`, `hints`, `bank`, `news` | nse: `weights`, `bias`, `trend`, `oi`, `premium`, `flow`, `signal`, `chain`, `macro`, `factors.nifty`. bullion: `bullion`, `trend`, `macro`, `factors.{gold,goldm,silver,silverm}` |
| 4. Credentials and tokens | `.env` defaults, saved in the DB | none (saved in the app) | – | upstox: the token table. ctrader: `ctrader_credentials` |
| 5. Browser preferences | `localStorage` `tradedisha.*` | none | layout, panels, theme, chart interval and bias, bank order, news | nse: `chainOpen`, `sectorsOpen`, `detailsOpen`. bullion: `bullionDetailsOpen.*`, `chartSessions`, `chartSource` |

**1. Process settings: composed per package.**
- Each package declares its own `BaseSettings` model with only its keys, for example
  `NseSettings` and `BullionSettings`. Core reads every installed package's model from the
  same environment and holds them as one `AppSettings`: `core`, plus a dict of module
  settings.
- Components take their own typed settings, never the whole object. For example,
  `BullionMarket(settings: BullionSettings, core: CoreSettings)`.
- Today's `Settings` fields keep their env names (`TRADEDISHA_MCX_OPEN`, and so on), so
  your `.env` keeps working.
- Keys that no installed package reads are ignored, as today (`extra="ignore"`). A bullion
  app therefore ignores the NSE keys in a shared `.env`. Startup logs one line listing
  `.env` keys that no installed package reads, so typos show up. It is a warning, never a
  refusal.
- **Common vs app-specific files: layered `.env`.**
  - `.env` holds what every app shares: Upstox keys, DB path, cTrader defaults.
  - `.env.<flavour>` (`.env.full`, `.env.nse`, `.env.bullion`) is optional and overrides
    `.env` for that app only, for example a different port or `replay_bullion`.
  - pydantic-settings reads them in that order, with real environment variables last.
  - The flavour name comes from the build (`dist/<flavour>/MANIFEST`, or `full` in dev).
- **`TRADEDISHA_HOME`** replaces `config.py:REPO_ROOT`. `.env`, `config/`, `data/` and
  relative paths resolve against it. It is the repo in dev and under `make start APP=…`.
  For a copied `dist/<flavour>/`, `run.sh` sets it to the folder it runs from.
- **`.env.example` is generated**, per flavour, from the installed settings models: each
  field's default, and its docstring as the comment. The repo's copy is the full one, and
  `dist/<flavour>/.env.example` holds only that app's keys. A test fails if the committed
  `.env.example` drifts from the models.

**2. Hand-edited files.**
- They move into `config/<package>/`. Each package's settings point at its own files by
  default, and the env keys can still point anywhere.
- The build copies only the folders of the packages in the flavour. The bullion app gets
  `core`, `macro` and `bullion`, with no `nse-holidays.txt`.
- **Exchange hours follow the same rule.** NSE hours and holidays belong to nse. MCX hours
  and holidays belong to macro, which every app has. So the bullion app knows MCX's
  calendar and nothing of NSE's.

**3. Tunable parameters** are covered under Parameters below.
- Core's sections (`paper`, `hints`, `bank`, `news`) are **shared by every app**, because
  the apps share one database and one paper bank. A change to `hints` in the bullion app
  is in force in the nse app too, as one more numbered version. Everything that shapes a
  bias or a signal is per market (decision 10).
- App sections are only ever read and edited by their own app. The Config drawer shows
  only the loaded packages' sections and factor tabs, because `describe()` lists only
  those.

**4. Credentials** stay as today: the `.env` values are defaults, and what is saved in the
app wins. They live in their connector's table, and the dist bundle never copies a `.env`
or the database.

**5. Browser preferences.**
- Existing keys keep their names, so nothing is lost after the split. Each key is owned by
  the frontend module that reads it (`usePref` calls move with their components).
- New module keys are named `tradedisha.<module>.*`.
- `hiddenExchanges` only ever lists the exchanges of the loaded modules.

**Build-time configuration** (what goes in an app) is `flavours.toml` only: markets,
connectors and default role bindings. It is not runtime config. At runtime
`TRADEDISHA_MODULES` can only narrow it, and the role bindings can be overridden in `.env`
(`TRADEDISHA_EXCHANGE_FEED=upstox`, `TRADEDISHA_SPOT_METALS=ctrader`).

### Bias and signal engines: a shared framework, one engine per market

Each market already has its own bias engine and signal engine, tuned with its own
parameters, data and clock. They stay separate, and each runs only in an app that holds
its package.

| | NIFTY (nse) | Gold and silver (bullion) |
|---|---|---|
| Bias engine | `engine/bias_engine.py` | `engine/bullion_bias.py` |
| Evidence | trend, chain OI (PCR, max pain, OI change at ATM), premium and IV, macro, GIFT | trend, futures OI build-up, net volume, book imbalance, peer metal, world spot price, macro |
| Signal engine | `engine/signals.py`: buy call or put, strike and delta, ATR levels, shadow, outcomes | `engine/bullion_signals.py`: buy or sell the future, US-event pause, run through the desk on `mcx_clock` |
| Parameters | `nse.weights`, `bias`, `oi`, `premium`, `flow`, `signal`, `chain`, `trend`, `macro` (window), factors | `bullion` (own weights, thresholds, times, levels), `bullion.trend`, `bullion.macro` (window), factors |

**The shared framework goes to core.** It is a set of tools with no settings of their own;
each engine passes its own parameters in:
- `aggregate` (weighted votes → score, with switched-off and idle factors handled);
- the common indicator functions (`ema_cross`, `vwap_position`, `supertrend_vote`,
  `atr_levels`, `atr_now`, `clamp_distance`, the series maths);
- `BiasComputed`, `BiasStore`, `Signal`, `SignalStore`, the evidence format;
- paper trading and the bank.

The macro votes belong to macro, and they are given the calling market's parameters.

**Owner decision 10 (16/12/2026): parameters are per market.**
- Today the `trend` section (EMA lengths, VWAP scale, Supertrend period and multiplier) is
  read by NIFTY's bias and by every metal's bias.
- It becomes two sections, NIFTY's and bullion's, each seeded with today's values. So a
  change in the bullion app can never move NIFTY.
- The same goes for the macro reading window and staleness limit (`window_minutes`,
  `max_age_seconds`). The per-instrument scales (`usdinr_full_pct`, `crude_full_pct`,
  `gold_full_pct`, `gift_full_pct`) stay with the market that reads each one.
- The macro module defines the macro settings model, and each market holds its own copy.
- The split is saved as one new parameter version, tagged `split per market`. It copies
  today's shared values into both markets, so no signal changes on the day of the split.
  Older versions are read through the same copy, so a revert to one works too.

### Parameters

- `ParameterSet` in core becomes a container of sections. Its core sections are `paper`,
  `hints`, `bank` and `news`. nse adds `weights`, `bias`, `trend`, `oi`, `premium`, `flow`,
  `signal`, `chain`, its `macro` copy and the `nifty` factors. bullion adds `bullion`, its
  own `trend` and `macro` copies and the metals' factors. No market reads another
  market's section (decision 10).
- Components take a **typed projection**, never the whole set. For example,
  `params: Callable[[], BullionParams]` is built by core as
  `lambda: service.params.section(BullionParams)`. Every `self.params().bullion.x` call site
  changes once.
- **Storage.** `config_versions` keeps one JSON blob per version. A flavour validates the
  sections it knows (each section is still `extra="forbid"`). It keeps the sections it
  doesn't know verbatim and writes them back on save. So a save in the bullion app never
  wipes NSE's settings in a shared database. Seeding: `config/<package>/params.toml`, one
  file per package, replaces `config/params.toml`. Version 1 is built from the files of the
  installed modules. A later full app that finds an NSE section missing seeds it from
  `config/nse/params.toml` as a new version tagged `seed nse`.
- `parameters/guide.py`, `schema.describe()` and the factor switches are assembled from the
  module contributions. The existing tests (every tunable has a guide entry, every
  indicator has a switch) run per module.

### Database

- Each package ships its own `migrations/NNN_*.sql`, tracked in a new table
  `schema_versions(module TEXT PRIMARY KEY, version INT)`.
- Each module's `001_baseline.sql` creates its tables in their shape as of today's 018,
  with `CREATE TABLE IF NOT EXISTS`.
  - core: `candles_1m`, `bias`, `signals`, `paper_trades`, ledger, `trade_hints`,
    `config_versions`, `feed_events`, latency, `bullion_ticks` (the side-market tick table,
    name kept).
  - nse: `ticks`, chain snapshots, `signal_outcomes`, `gift_nifty`.
  - upstox: the token table. ctrader: `ctrader_credentials`. Connectors track their own
    versions in `schema_versions` too.
- **Existing databases** (`PRAGMA user_version` = 18, no `schema_versions` table): run the
  installed modules' baselines (no-ops) and record them. A database that a bullion build
  created gets the NSE tables the first time a full or nse build opens it.
- The legacy `store/migrations/001–018` chain is retired from the tree (git keeps it). It
  is never edited. A test proves that a fresh database built from the baselines has exactly
  the schema that the legacy chain produces: `sqlite_master` plus `PRAGMA table_info` and
  `index_list`, normalised.

### Data cleanup: each app cleans its own, and shared data goes when the last owner lets go

**Today.**
- Tools → Data → Delete ticks (`api/data.py:prune_ticks`, `TickStore.prune`) deletes
  **both** `ticks` and `bullion_ticks` up to a date, in batches. Then it runs incremental
  vacuum and writes `ticks_pruned` to `feed_events`.
- `make compact` VACUUMs a database once.
- The log file rotates by size (`logs.py`).
- Nothing else is ever deleted: candles, bias, signals, trades, the bank, `feed_events`
  and latency are kept for good. So are the instrument files in `data/` (23 NSE and 22 MCX
  so far).

**The problem the split creates.** The apps share one database. If the bullion app's
Delete deleted everything up to a date, it would delete the NSE ticks the nse app needs
for replay. One data set is also owned by two markets: the near GOLD and SILVER futures
are read by bullion (its tabs) and by macro (NIFTY's gold vote).

**The rules.**
1. **Every stored thing has owners**, the markets that need it, by the same rule as
   config:
   - `ticks` is nse's alone (indices, options, ETFs).
   - In `bullion_ticks`:
     - NCD currency and MCX crude are macro's;
     - MCX metal futures and options, and `CT|` spot, are bullion's;
     - the near gold and silver futures are **both** macro's and bullion's;
     - legacy `US|` rows are bullion's.
2. **An app cleans only what its loaded markets own.** The Data drawer lists one store per
   loaded market, each with its own usage figures: "NSE ticks" (nse), "MCX bullion ticks"
   and "Spot ticks" (bullion), "Macro ticks" (macro, in every app). The bullion app never
   lists NSE ticks, and never touches them.
3. **Shared rows are deleted only when the last owner lets go.**
   - Each market's prune records how far it has let go, in `prune_marks(market, until_day)`.
   - A tick row is deleted once **every** owner of that key on that day has a mark at or
     past the day.
   - Example: the nse app (macro) prunes to 10/12. Gold near-future ticks are still held
     for bullion. When the bullion app later prunes to 10/12, they go.
   - The preview says this in plain words: "12,340 rows kept: still needed by bullion".
4. **Owners are recorded when a tick is written.** The `ConnectionHub` already knows which
   markets want each key, through its reference counts. The writer adds one
   `tick_owners(day, key, market)` row per key, market and day, held in memory so each is
   written once. That is a few hundred tiny rows a day.
   - Days recorded before this change get owners from the key's segment and that day's
     cached MCX file (CRUDEOIL is macro's; GOLD, SILVER and their minis are bullion's).
   - Near gold and silver futures, and any MCX key the file cannot place, get both owners,
     so the guess always errs toward keeping data.
5. **Pruning everything gives exactly today's result.** In the full app every owner is
   loaded and every store is ticked by default, so "Delete up to D" removes exactly what
   it removes today. Today's prune tests move to core and must stay green.
6. **History is never pruned**, as today. That covers candles, bias, signals, outcomes,
   paper trades, the bank ledger, hints, `feed_events` and latency. Their rows carry the
   index or metal they belong to, so each app's views show only its own.
7. **Instrument files** are owned by the upstox connector and named by exchange and day.
   After a prune, a day's file is deleted once no tick of that exchange is left for that
   day, because a day that can't be replayed no longer needs it. Today's file is never
   deleted.
   - NSE and NCD files are dropped once neither nse's nor macro's ticks for the day remain.
   - MCX files are dropped once neither bullion's nor macro's MCX ticks remain.

   Today these files are never deleted, so this is new behaviour. It is a builder's call
   you can veto.
8. **Ownership of the rest.**
   - Logs: one rotating file per app (see Logging).
   - `data/research/` is nse's (research tools).
   - `make compact` stays a core tool and works on any app's database.
   - The new `make clean APP=…` removes `dist/<flavour>/` and `.venv-<flavour>`. It never
     touches `data/`.

**API and UI.**
- `GET /api/data/usage?until_date=` returns one entry per loaded store: rows, days,
  oldest, newest, what a prune would delete, and what would be kept and for whom.
- `POST /api/data/prune-ticks {until_date, stores: [...]}` prunes only the named stores of
  the loaded markets. It logs `ticks_pruned` with the stores, and the instrument files it
  removed.
- The Data drawer's Storage tab shows a store list with tick boxes in place of the single
  figure.

### Logging: one mechanism in core, every line says which app and package wrote it

**Today there are three channels.**
1. **The app log** (`logs.py`): Python `logging` to the terminal (text) and to
   `data/logs/tradedisha.log`, as rotating JSON lines (10 MB × 6). Tools → Logs → App log
   reads it.
2. **`feed_events`** (a DB table): session start and stop, NSE gaps (`feed_gap*`),
   bullion gaps (`bullion_gap*`), backfill, `gap_backfill`, recentre, `next_chain`,
   logout and `ticks_pruned`. Tools → Logs → Feed events pairs the gaps and flags
   problems (`api/logs.py`: `GAP_EDGES`, `PROBLEMS`, and a hard-coded `market="NSE"`).
3. **Latency** (`metrics/latency.py`): hop timings per market (`nse`, `mcx`, `spot`), with
   one summary per minute saved to `latency_samples`, and the browser's paint times. The
   debug overlay shows them.

**After the split.** The mechanism stays in core, and each package contributes its part.

- **Who wrote a line.**
  - Loggers keep `getLogger(__name__)`, so after the move every logger name starts with
    its package: `tradedisha.nse.…`, `tradedisha.bullion.…`, `tradedisha.upstox.…`.
  - A core logging filter adds two fields to every JSON line: `"app"` (the flavour) and
    `"pkg"` (core, macro, nse, bullion, upstox or ctrader).
  - The terminal line gets a short `[bullion]` app tag.
- **One file per app** (recommended): `data/logs/tradedisha-<flavour>.log`.
  - Each app keeps its own 10 MB × 6 history. The bullion app runs to 23:30 and would
    otherwise rotate the NSE app's errors out of a shared file.
  - The existing `tradedisha.log` is read as the full app's older history.
  - The other way is one shared file with the `app` field. It is simpler, but the apps
    compete for the size budget.
- **Logs → App log** shows this app's file by default and can filter by package. An
  "All apps" switch merges every app's files, newest first, by time (`read_entries`
  already reads several files backwards).
- **Startup writes one summary line** saying what is running:
  - the app and the package versions;
  - the connectors and their role bindings;
  - which `.env` files were read, and unused keys (a warning);
  - the DB path and its `schema_versions`.

  The flavour gate's smoke test checks that line.
- **Levels.** `TRADEDISHA_LOG_LEVEL` (default INFO) is a new core setting. An optional
  `TRADEDISHA_LOG_LEVELS` map sets a level per package, for example
  `{"upstox": "DEBUG"}`, so one connector can be traced without the rest. A builder's call:
  today the level is fixed at INFO.
- **Secrets.** Connectors own the redaction of their own credentials, as cTrader's
  `__repr__` does now. A test runs a login and token refresh against fakes, and checks
  that no token or secret value appears in the log.

**Feed events.**
- `feed_events` stays one core table. A core migration adds `source` (the package that
  wrote the event) and `app` (the flavour). Old rows get `source` from their kind:
  `feed_gap*` is nse, `bullion_gap*` is bullion, `logout` is upstox, the rest are core.
- Each package declares its own event kinds: their label, whether one is a problem, and
  which kinds pair up as a gap. `GAP_EDGES`, `PROBLEMS` and the hard-coded
  `market="NSE"` move into those declarations:
  - connectors: connect, disconnect, logout, token refresh, cTrader rejected;
  - markets: their gaps, backfills, recentres and gap repairs;
  - core: session start and stop, ticks pruned.
- The Feed events tab shows the events of the loaded packages, with the same
  "All apps" switch.
- Feed events are never pruned, as today.

**Latency.**
- Core keeps the tracker. Markets and connectors register their hops (nse: `nse`;
  bullion: `mcx`, `bullion_eval_lag`; ctrader: `spot`), in place of today's fixed `Market`
  literal.
- Saved summaries get the `app` column.
- The debug overlay and the per-minute browser post show only the loaded markets.

**Frontend.**
- The frame log ("Sent to browser") tags each frame with the module that owns its type,
  using the frame registry.
- The Data drawer's raw ticks show only the keys of loaded markets, which they already do
  once the hub subscribes only those.

**Cleanup.**
- Log files rotate per app.
- Feed events and latency summaries are kept, as today.
- `make clean APP=…` never touches `data/logs`.

### Other cross-cutting rules

- **Versions.** All packages share one version number and move together. A dist bundle is
  built from one commit, and core refuses to load a package whose version differs from its
  own. There is no mixing of package versions across bundles.
- **Failure isolation.** A market or connector whose `load` fails is logged once and
  reported in health. The other packages carry on, as bullion's load steps fail soft
  today. Only a failure of the required `exchange_feed`, or of nse wherever it is loaded,
  stops the start, as today.
- **Docs.** See "Docs" below.

### Feeds

- **Synthetic.** Core's `SyntheticProvider` takes `SyntheticUniverse`s contributed by
  modules:
  - nse: today's index, future and options universe.
  - bullion (new): random-walk GOLD, GOLDM, SILVER and SILVERM near futures with depth, OI
    and volume, the GOLD/SILVER option chains, and a synthetic MCX master.
  - macro (new, small): the currency futures and crude, so the macro group votes under
    synthetic.

  Bullion's synthetic universe ticks on MCX hours when hours are enforced, and always
  otherwise, as NSE's does.
- **Replay.** The replay day and its tables come from the installed parts. A bullion
  flavour replays `bullion_ticks` alone and drives the clock from them. `replay_bullion`
  keeps its meaning in full. It is ignored, and treated as on, when nse isn't installed.
- **Live.** The hub opens the bound connections (see Connections). With no NSE part there
  is no NSE spot quote, no index liveness, and no NSE instrument file kept beyond its
  `NCD_FO` extract. The session starts on whatever the loaded parts return.

### Frontend

```
frontend/src/
  core/      api (socket, client, core types), state (core slice), components shared by both
             (PriceChart, SignalCard, EvidenceTable, TradeLog, Bank*, Config/Logs/Data drawers,
             TopBar, StatusBanner, Headlines, RatesStrip, TradeChart…), lib shared
  modules/
    macro/   types, rates for the strip
    nse/     IndexTiles, OptionChain, FlowLine, ExpirySelect, next chain, ETF rates, nse types+slice
    bullion/ BullionView, BullionOptions, ChartSessions, ChartSource, bullion types+slice
  connectors/
    upstox/  login button + auth status, login banner
    ctrader/ CtraderDrawer, its Tools entry and status
  apps/      full.ts, nse.ts, bullion.ts  -> export const MODULES, CONNECTORS
```

- `FrontendModule` contributes:
  - its exchange tab group (`lib/tabs.ts` becomes the module registry);
  - its frame handlers and hello part (`ws.ts` dispatches through a registry);
  - a Zustand slice;
  - the focus panels (tiles, chain panel, right-column parts);
  - Tools menu drawers;
  - chart extras (sessions, source).

  `App` and `Live` render the contributions and import no module directly.
- `types.ts` splits per module, and still mirrors its backend module's schemas.
- **Flavour build.** In `vite.config.ts` an alias, `@app/modules →
  src/apps/${TRADEDISHA_APP ?? 'full'}.ts`, means only the chosen modules are in the
  import graph. A small inline Vite plugin (`flavourGuard`, `generateBundle`) fails the
  build if any `src/modules/<excluded>/` id is in the bundle.
- **Boundaries.** ESLint `no-restricted-imports` overrides, no new dependency:
  - `src/core/**` may not import `src/modules/**` or `src/apps/**`;
  - `modules/nse` and `modules/bullion` may not import each other;
  - `modules/*` may import only core and macro;
  - `connectors/*` may import only core;
  - modules and connectors never import each other.

### Build, run and checks

- `scripts/build.sh <flavour>` (`make build APP=…`, default `full`) writes `dist/<flavour>/`:
  - `wheels/`: `uv build --package` for the packages that `flavours.toml` lists (core, the
    markets, the connectors). testsupport is never included.
  - `web/`: the Vite build with `TRADEDISHA_APP=<flavour>`.
  - `config/`: the `config/<package>/` folders of the packages in the flavour, and the
    flavour's generated `.env.example`. It never includes `.env` or `data/`.
  - a generated `pyproject.toml` with path sources pointing at the wheels, and its
    `uv.lock`.
  - `run.sh`: `uv sync` and then `uv run tradedisha` with `TRADEDISHA_SERVE_FRONTEND=true`
    and the frontend dist set to `web/`. pip is never used.
  - `MANIFEST`: the packages and versions inside.
- `make start APP=…` builds and runs `dist/<flavour>/run.sh`. It points
  `TRADEDISHA_HOME`, `.env` and `data/` at the repo, so all flavours share the database.
  `config.py:_relative_to_repo` becomes relative to `TRADEDISHA_HOME`.
- `scripts/check.sh` runs today's gates over the whole workspace and the full frontend.
  Then, for `nse` and `bullion`, it runs a **flavour gate**:
  1. `UV_PROJECT_ENVIRONMENT=.venv-<f> uv sync` with exactly that flavour's packages from
     `flavours.toml` (plus testsupport);
  2. pytest on the tests of those packages;
  3. a smoke test: `create_app` on the synthetic feed, check the loaded modules and routes,
     receive a `hello` and one market frame;
  4. `TRADEDISHA_APP=<f> npm run build` with the guard.

  An import of the absent module fails the gate. An AST import-boundary test in core's
  tests checks the layering inside the full workspace too.

### Docs: rewritten to describe the app as it is after the split

**Today.**
- `docs/` has ten files (about 9,000 lines), plus `README.md` and `CLAUDE.md`. Living docs
  quote about 330 code paths, all in the single-package layout.
- Code comments cite spec sections (`spec §6`, `§9a`, and so on) in 66 files. So do
  `parameters/guide.py` (the `doc` behind each parameter's help text) and
  `frontend/src/lib/factors.ts`.
- spec.md is ordered by topic, so each market's design is spread out: bullion is in §6.6,
  §6.8, §8.6, §9a and parts of §10 and §13.
- intent.md is out of date. It still lists BANK NIFTY, which item 61 removed, and items
  48–76 have not been merged into it.

**Rule.** Living docs describe the modular app as one design, as if it had always been
built that way: no "after the split" wording. History docs keep their history.

| Doc | Kind | What happens |
|---|---|---|
| `intent.md` | requirements | **Rewritten completely** (decision 9). Items 48–77 are merged as if they had always been requirements, and every statement is checked against the built app (for example, BANK NIFTY goes, per item 61). The scope is laid out by part: what every app has (the screen, paper trading, bank, config, headlines, macro), NSE index options, MCX bullion, and a new "The apps" section (full, NSE only, bullion only; one runs at a time; they share the history). Where the old text and the app disagree, I list each correction for you at review, so no requirement changes silently. |
| `enhancements.md` | requirements companion | Items 48–77 are removed once merged. The header's "Merged" note gives the commit that holds their full text, as it does for 1–47. **Open** and **Deferred** stay, with their paths updated. Numbering carries on from 78. |
| `spec.md` | design | **Reorganised into parts** (decision 8; outline below). Every section names its owning package and its code root. It is renumbered once, and every citation is rewritten in the same change (code comments, `guide.py`, `factors.ts`, signal.md, developer.md, dd.md, enhancements.md). |
| `signal.md` | explainer for a non-developer | Same purpose and tone. Part A covers index (NIFTY) signals and Part B bullion signals (today's §13, grown). An opening covers what both share once: votes → bias, evidence, factor switches, paper exits. Each part ends with "Where the code is", giving package paths. Parameter names follow the per-package sections. |
| `developer.md` | guided reading of the code | **Rewritten.** A new §0 "How the app is put together" covers the packages, the apps, what a module plugs in, connections and roles, and the startup order. §1 "Signal" is walked again: tick → connector → hub → bus → market part → engines → core WS → browser. New checklists cover "Adding a market" and "Adding a connector": entry point, `flavours.toml`, settings model, parameter sections and guide, migration baseline, config folder, frontend module, gates. Paths are written `nse:engine/signals.py`. |
| `dd.md` | data dictionary | New terms: app (flavour), module, market package, connector, role, capability, ConnectionHub, MarketPart, Session, `schema_versions`, tick owner, prune mark, last-owner rule, flavour gate, dist bundle, `TRADEDISHA_HOME`. §6 paths are updated. The §7 table list gains an "Owner" column. |
| `README.md` | entry point | "What it does" per app, plus setup, build and run for each app (`make start APP=…`). |
| `CLAUDE.md` | guide for the coding agent | **Rewritten** for the package layout. Commands: build/start per app, flavour gates, tests per package. The module rules: layering, and where a new thing goes (market vs core vs connector). "Things that are easy to get wrong" grouped by package. The spec-numbering rule is restated for the new numbers. |
| `plan.md` | build history | Earlier milestones are untouched, because they are history and name the files as they were then. A note under the title says that milestones before E77 cite the single-package layout. The E77 entry holds an **old path → new path table**, generated from the moves in E77.2, so every old reference can still be followed. |
| `bias_research.md` | dated analysis | Findings are untouched. "How to rerun" gets the new commands. |
| `strike_ladder_analysis.md` | proposal, not built | Paths are updated to the nse package, so it can still be built from. |
| `tdv2.md` | this plan (E77.0) | While the work runs, it is the working plan. At E77.11 its design has gone into spec.md, its requirements into intent.md and its milestones into plan.md. It then stays as a record of the plan, with one line under the title pointing at those docs. |
| `antig_review.md` | review of commit `9e1ac57` | Untouched, apart from one line under the title: "reviewed before E77; paths are the single-package layout". |

**spec.md outline** (the builder settles the exact numbering and the split of
subsections):
- **Part I: The app.**
  1. Overview and principles (incl. the no-order rule).
  2. Packages and apps: layout, layering, discovery, flavours, the dist bundle.
  3. Configuration: settings per package, layered `.env`, config files, parameters, browser prefs.
  4. Time, calendars, operating modes.
- **Part II: Core.**
  5. Session, tick bus, tick stores, chart bars, gap queue.
  6. Connections: hub, roles, capabilities, replay, synthetic.
  7. Bias and signal foundations: aggregator, evidence, signal common, factor switches.
  8. Paper trading: lifecycle, P&L, bank, hints, trade chart.
  9. Persistence: `schema_versions`, data ownership and cleanup.
  10. API and WebSocket: core frames, module contributions.
  11. Frontend core: shell, registry, store, shared components, visual design.
  12. Headlines.
  13. Logging, performance and latency.
- **Part III: Connectors.**
  14. Upstox: auth, socket, REST capabilities, instrument files, quirks.
  15. cTrader: credentials, stream, `SENDABLE`.
- **Part IV: Macro.**
  16. Instruments, tracker, the macro group for indices and metals.
- **Part V: NSE.**
  17. Instruments and expiries.
  18. Chains: ATM, re-centring, roll-over, next expiry.
  19. Market state: candles, chain state, Greeks, stats, flow, GIFT, ETFs.
  20. Indicators.
  21. Signal engine: state machine, entry rules, shadow, outcomes.
  22. NSE API and frontend module.
- **Part VI: Bullion.**
  23. Contracts and tracker.
  24. Options chain and spot prices.
  25. Bias.
  26. Signals and the desk, US events.
  27. Bullion API and frontend module.
- **Part VII: Quality.**
  28. Code standards.
  29. Testing, including the flavour gates.
  30. Security and safety.
  31. Open items.

**Keeping docs true** (two new tests in core):
- `test_doc_paths`: every backticked code path in the living docs (spec, signal,
  developer, dd, README, CLAUDE.md, the Open/Deferred items) names a file that exists.
  History docs are excluded.
- `test_spec_citations`: every `spec §N(.M)` cited in code, `guide.py`, the frontend and
  the docs exists as a heading in spec.md. It replaces "numbers never change" with
  "a citation never dangles".

**When.**
- E77.2 moves every file, so it also rewrites the paths in the living docs mechanically
  and adds `test_doc_paths`. Docs never point at a missing file at any commit.
- Each later milestone updates the spec, developer and CLAUDE.md text for what it changes,
  as the project's rule already asks.
- The final milestone (E77.11) carries out the rewrites above, once the design has
  settled.

## Milestones

Each milestone keeps the full app's behaviour unchanged unless it says otherwise. Each
ends with `make check` green and a runnable demo. Then I stop and ask you whether to run
an end-to-end test in the running app, and I commit (`Milestone E77.n: …`) only after your
explicit yes.

0. **E77.0 The plan into the repo.** This plan is written, as it stands when approved,
   to `docs/tdv2.md` (the owner's choice of file and name). Nothing else changes. It is
   committed only after your explicit yes. Later milestones keep its Status lines
   current.
1. **E77.1 Seams, no moves.** Extract `bias_common` / `signal_common` / `market/quotes`.
   Move `SubscriptionChange` to core. Give the macro tracker its own gold/silver price legs
   (NIFTY's gold vote no longer reads `BullionTracker`). Move `world_bullion_indicators`
   and `peer_metal`. Update the imports. *Demo:* the full app is unchanged. Every test
   passes.
2. **E77.2 Reorganise inside one package.** Move code into `tradedisha/{core,upstox,
   ctrader,macro,nse,bullion}` by the ownership table. The hand-edited files move to
   `config/<package>/`, and the settings defaults follow them. Add the AST boundary test (it
   fails on any cross-import). Tests move into matching folders. The paths in the living
   docs are rewritten mechanically, and `test_doc_paths` is added. The list of old → new
   paths is kept for plan.md. *Demo:* unchanged app, and the boundary and doc-path tests
   are green.
3. **E77.3 Connections.** The `Connection` and capability protocols. Upstox's socket,
   REST, instrument files and login sit behind them, and its quirks move inside the
   connector. cTrader becomes a hub connection: its stream, token refresh and restart
   leave `FeedSession`. The `ConnectionHub` adds role binding and reference-counted keys,
   and health is reported per connection. Markets call capabilities, never Upstox
   functions. The no-order scan test is added. *Demo:* the full app is unchanged on live
   login, cTrader and replay. Health shows both connections.
4. **E77.4 Module seam and session split.** `AppModule`/`MarketPart`, a core `Session`,
   `NseMarket`, `BullionMarket` and `MacroMarket`. Liveness and clocks per module. Routers,
   hello, frames and health come from contributions. Settings are split per package by
   the ownership rule, with typed settings per component, `TRADEDISHA_HOME`, the layered
   `.env` → `.env.<flavour>`, the unused-key warning and the generated `.env.example` with
   its drift test. Logging gets the `app`/`pkg` fields, the per-app log file, the startup
   summary line, the per-package levels, and hops registered per market. Modules are
   loaded from a static list for now. *Demo:* the full app works on synthetic, replay
   (with bullion) and live login, and nse-only / bullion-only run with
   `TRADEDISHA_MODULES=…`.
5. **E77.5 Parameters split.** Sections per module, typed projections, unknown sections
   preserved, per-module seed TOMLs, guide/schema/factors assembled. `trend` and the
   macro window become one copy per market, through a `split per market` version that
   copies today's values. *Demo:* the Config drawer shows a Trend section under NIFTY and
   one under bullion, otherwise unchanged. A bullion-only save keeps the NSE sections
   intact. A replay scores the same signals before and after the split.
6. **E77.6 Database per module, data cleanup per app.** `schema_versions`, the
   baselines, adoption of existing databases, the schema-equivalence test, the legacy
   chain retired. Then the cleanup, in a core migration after the baseline:
   `tick_owners` and `prune_marks`, `feed_events.source`/`app` (old rows backfilled),
   event kinds declared per package, owners written at record time, the legacy owners
   backfilled, the per-store usage and prune API, the last-owner rule, and instrument-file
   cleanup. *Demo:* `live.sqlite` opens unchanged. A fresh bullion-only database has no
   NSE tables. A bullion-only prune leaves NSE ticks and the macro-held gold ticks in
   place. A full-app prune of every store matches today's prune.
7. **E77.7 Synthetic MCX and macro, replay per module.** *Demo:* `TRADEDISHA_MODULES=
   bullion,macro` on synthetic shows four MCX tabs with bias, signals and paper trades at
   any hour.
8. **E77.8 Workspace packaging.** The uv workspace (markets and connectors as members),
   namespace packages, entry-point discovery, `flavours.toml`, the testsupport package, the
   flavour gates in `make check`. *Demo:*
   `.venv-bullion` has no `tradedisha.nse` and its gate is green.
9. **E77.9 Frontend modules.** The core/modules/connectors/apps layout, `FrontendModule`, the slices
   and frame registry, the ESLint boundaries, the flavour alias and `flavourGuard`, the
   Logs drawer's package filter and "All apps" switch, and the per-flavour build in the
   gates. *Demo:* each flavour's bundle builds and its page shows
   only its tabs.
10. **E77.10 Build and start.** `make build|start APP=…`, the `dist/` layout and run
   script, the modules field in health and the mismatch banner. `docs/enhancements.md`
   gains item 77 (the request, the owner's decisions above, the builder's calls), and
   `docs/plan.md` gains milestones E77.1–10 (Goal, bullets, Demo, Status, Design).
   *Demo:* `make start APP=bullion` and `APP=nse` run from their bundles.
11. **E77.11 Docs rewrite** (see "Docs"), in this order:
   1. intent.md is rewritten with items 48–77 merged. enhancements.md is compacted
      (Open and Deferred kept).
   2. spec.md is reorganised into parts and renumbered. Every citation is rewritten, and
      `test_spec_citations` is added.
   3. signal.md, developer.md, dd.md, README and CLAUDE.md are rewritten.
   4. The notes go into plan.md, `antig_review.md` and `bias_research.md`, the path table
      goes into plan.md, and `strike_ladder_analysis.md` gets its paths.

   *Demo:* the docs read end to end, both doc tests are green, and the Config drawer's
   help links open the right spec and signal sections. With the intent.md diff, I list
   every requirement I corrected against the built app, for your review.

## Builder's calls (stated so you can correct them)

- Namespace packages under `tradedisha.*` rather than separate top-level names, so imports
  stay readable.
- Entry points for discovery, because "not installed" then means "not there" without a
  config list.
- The legacy migration chain is retired behind a schema-equivalence test, rather than kept
  in core (it creates NSE tables).
- `bullion_ticks` keeps its name and sits in core, because it also holds the macro (and
  older `US|`) ticks.
- `dist/` is gitignored. The run script uses `uv sync` with a generated project, never pip.
- Boundaries are enforced with tests and ESLint, adding no new dependency (no
  import-linter, no eslint-plugin-boundaries).
- Connectors are separate packages, not part of a market. cTrader serves only bullion
  today, but it is a data source, and the nse build must not carry it.
- The core parameter sections (paper, hints, bank, news) are shared by every app rather
  than kept per app, because the apps share one database and one bank. Per-app values
  for them would need per-scope overrides, which are not planned.
- The trend settings are split per market, not per contract (decision 10). GOLD, GOLDM,
  SILVER and SILVERM share bullion's settings, as they do today.
- Data cleanup uses per-row owners and "the last owner lets go", rather than one
  database per app. You chose a shared database, and this is the smallest rule that lets
  each app clean its own data without breaking another's replay.
- Instrument files are deleted along with the ticks of their day. Today they are kept for
  ever, so this is new.
- One log file per app (`tradedisha-<flavour>.log`) rather than one shared file, so a
  long MCX evening never rotates the NSE app's history away. The "All apps" view merges
  them.
- Env key names are kept, not renamed per package (no `TRADEDISHA_NSE_` prefix), so the
  existing `.env` keeps working.
- Capability protocols cover only what is used today. A future provider that offers less
  (say, no option chain) leaves those votes absent, the way an unbound optional role does.
- Docs: plan.md's earlier milestones and `antig_review.md` stay as history (one note each,
  plus the old → new path table) rather than having their paths rewritten. The docs are
  not shipped in `dist/`. Each bundle gets a short generated `README.md` instead: its
  packages, how to run it, and its config keys.
- spec.md is renumbered once, in E77.11 after the design has settled, rather than in
  E77.2, so the citations change only once.

## Review notes (risks I checked the plan against)

- **Behaviour drift during the session split** (E77.4) is the biggest risk. The existing
  session tests (`market/test_session_*`, `test_ws`, `test_hello_brief`,
  `test_session_renewal`, the bullion replay tests) move unchanged in meaning and must stay
  green. The order in which consumers are subscribed to the tick bus is preserved
  explicitly (`test_session_order`).
- **NIFTY's gold vote** must read the same price after E77.1. A test compares the old and
  new macro views on a recorded bullion replay.
- **Shared-database safety.** Unknown parameter sections are preserved, the baselines are
  idempotent, and the bank and trades are core tables. Opening `data/live.sqlite` with each
  flavour in turn loses nothing. This is tested on a copy.
- **Tests in separate environments.** Module-specific support moves out of
  `tests/support` (for example `support/bullion.py` → bullion's tests). Only genuinely
  shared helpers go to testsupport. Pytest uses `--import-mode=importlib` to avoid clashes
  between test packages.
- **mypy over a namespace workspace.** `mypy_path` lists each `packages/*/src`, with
  `explicit_package_bases`. The flavour gates run mypy too, so a type that leaks across a
  boundary is caught.
- **Moving the Upstox calls behind protocols** (E77.3) touches backfill, bullion enrich,
  macro, ETFs, GIFT and news. The existing tests that fake Upstox with
  `httpx.MockTransport` (`market/test_backfill.py`, `test_bullion.py`, `test_gift.py`,
  `test_news.py`) move to the upstox connector, unchanged. The markets' tests get a
  small fake capability.
- **The intent.md rewrite could change a requirement without anyone noticing.** Every
  statement is checked against the built app and the enhancement that set it. Each
  correction is listed for you, and the old intent.md plus items 48–77 stay in git.
- **Renumbering spec.md** could break help links in the app (`guide.py` `doc`,
  `factors.ts`). `test_spec_citations` covers code and docs alike.
- **Size.** Eleven milestones touching most files. Each is shippable on its own, so the
  work can pause after any of them with a working app.

## Verification

- Per milestone: `make check` (later including the nse and bullion flavour gates), then
  an end-to-end test in the running app if you ask for one.
- End state:
  0. On live with `APP=bullion`: the Upstox subscribe list holds only `MCX_FO|` and
     `NCD_FO|` keys, and `data/` keeps only the small `ncd-instruments-<day>` file (no full
     NSE file). cTrader connects.
     With `APP=nse`, there is no cTrader wheel and health has no `ctrader` entry.
  1. `make build APP=bullion`: `dist/bullion/MANIFEST` lists core, upstox, ctrader, macro
     and bullion only.
     `unzip -l` on the wheels shows no `tradedisha/nse`. `flavourGuard` passed, and a grep
     of `web/assets` for NSE component markers finds nothing.
  2. `make start APP=bullion` on synthetic: the MCX tabs, bias, signals and a paper trade
     open and close. `/api/health` lists modules `core, macro, bullion`. No NSE routes exist
     (`/api/chain` returns 404). The process never imports `tradedisha.nse`
     (`sys.modules` is checked in the smoke test).
  3. The same for `APP=nse` (NIFTY tabs, chain, flow, ETFs on the strip, no MCX), and
     `APP=full` matches today's app.
  4. A replay of a recorded day in full and in bullion gives the same bullion signals for
     that day (`tools` scoring, or comparing the `signals` rows).
  5. Open `data/live.sqlite` (a copy) with each flavour in turn. Parameters, trades and
     the bank are intact.
  6. Cleanup on a copy of `live.sqlite`:
     - the bullion app's Data drawer lists MCX bullion, spot and macro ticks, and no NSE
       ticks;
     - pruning there to a date leaves `ticks` untouched, and keeps the gold near-future
       rows macro still holds;
     - pruning macro in the nse app to the same date then removes them;
     - a day's MCX instrument file goes only when no MCX tick of that day is left.
  7. Logging:
     - a bullion-app run writes only to `tradedisha-bullion.log`;
     - every line has `"app":"bullion"` and a `pkg` that is never `nse`;
     - its startup line lists core, upstox, ctrader, macro and bullion;
     - its Feed events tab shows `bullion_gap` and connector events but no NSE gaps,
       until "All apps" is switched on;
     - `TRADEDISHA_LOG_LEVELS={"upstox":"DEBUG"}` makes only the upstox lines verbose.
  8. Config:
     - the bullion app's Config drawer shows only the core, macro and bullion sections
       and the metal factor tabs;
     - `dist/bullion/config/` has no `nse/` folder, and its `.env.example` has no NSE keys;
     - a key in `.env.bullion` overrides `.env` for the bullion app only;
     - an NSE key left in the shared `.env` is ignored by the bullion app and named in its
       startup warning.
  9. Docs:
     - `test_doc_paths` and `test_spec_citations` are green;
     - intent.md has no BANK NIFTY and has "The apps" section, and enhancements.md starts
       at Open, with numbering at 78;
     - spec.md's parts match the packages, and each section names its package;
     - following developer.md §1 file by file opens real files in the order the data
       flows;
     - `dist/bullion/README.md` lists only the bullion app's packages and keys.
