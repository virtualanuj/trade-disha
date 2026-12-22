# TradeDisha v2: one codebase, separately deployable apps (enhancement 77)

> **A record.** Enhancement 77 is built (the status table below). The design is now in
> [spec.md](spec.md), the requirements in [intent.md](intent.md), and how each step was
> built in [plan.md](plan.md), milestones E77.0 to E77.11d. Where this plan and those
> differ, they hold.

## At a glance

- **What.** The code is split into packages. Core is shared by every app. The markets are
  macro, nse and bullion, and the connectors are upstox and ctrader. One build makes an
  **app**: the full suite, NSE only, or bullion only. An app is any combination of
  markets.
- **Why.** So that an app can be deployed on its own, on the Mac or on a cloud server.
  Apps on different machines run at the same time, for example NSE on the Mac during the
  day and bullion on a server until 23:30. A bullion app carries no NSE code and uses
  only the resources bullion needs.
- **Data.** Each machine has one database for the whole suite. One app runs on a machine
  at a time. Apps on different machines share nothing.
- **Engines.** Each market has its own bias and signal engine, tuned by its own
  parameters. Core holds the framework they share.
- **Proof.** `make check` builds the NSE-only and bullion-only apps in environments of
  their own and tests them, so an import across a boundary fails the gate.
- **Work.** Milestones E77.0 to E77.11. Each leaves a working full app.

| Milestone | Status |
|---|---|
| E77.0 Plan into the repo | done (`feef431`; the reviewed revision in `7c2b5f4`, `4f74d2d`) |
| Docs baseline: intent.md and spec.md rewritten for the app as built | done (`0052f21`, `fd08ba5`, `b32d555`; plan.md "Docs baseline") |
| E77.1 Seams, no moves | done (`5d88610`; plan.md "Milestone E77.1") |
| E77.2 Workspace and the move | done (`55b62c5`; plan.md "Milestone E77.2") |
| E77.3 Synthetic MCX and macro | done (`fbef674`; plan.md "Milestone E77.3") |
| E77.4 Connections | done (`3c9a167`; plan.md "Milestone E77.4") |
| E77.5a Module seam and session split | done (`0bab8f1`; plan.md "Milestone E77.5a") |
| E77.5b Replay per module | done (`4fe3208`; plan.md "Milestone E77.5b") |
| E77.5c Settings per package | done (`4d0bd31`; plan.md "Milestone E77.5c") |
| E77.5d Logging and latency per app | done (`72a8913`; plan.md "Milestone E77.5d") |
| E77.6a Parameter sections per module | done (`48b7446`) |
| E77.6b Revert per app, the filtered Versions list | done (`4c562c5`; plan.md "Milestone E77.6b") |
| E77.7a Schema per package | done (`71b6d36`; plan.md "Milestone E77.7a") |
| E77.7b Feed events and latency per package | done (`456b535`; plan.md "Milestone E77.7b") |
| E77.7c Cleanup per app | done (`921d048`; plan.md "Milestone E77.7c") |
| E77.8 App gates | done (`d149747`; plan.md "Milestone E77.8") |
| E77.9a Frontend seams, files not moved | done (`be03e41`; plan.md "Milestone E77.9a") |
| E77.9b The move, the boundaries, the per-app builds | done (`f209788`; plan.md "Milestone E77.9b") |
| E77.9c Views across apps | done (`c9a5111`; plan.md "Milestone E77.9c") |
| E77.10 Bundles and the home folder (local only) | done (`b7e4ff6`; plan.md "Milestone E77.10") |
| E77.11a intent.md brought up to date | done (`d1b375e`; plan.md "Milestone E77.11a") |
| E77.11b spec.md in parts, renumbered | done (`8a0aace`; plan.md "Milestone E77.11b", with the old → new map) |
| E77.11c signal, developer and dd docs for the suite | done (`926a120`; plan.md "Milestone E77.11c", with the signal.md map) |
| E77.11d README, CLAUDE.md and the closing notes | done (`cc3550c`; plan.md "Milestone E77.11d") |

## Context

TradeDisha is one Python package (`backend/tradedisha`, ~22k lines) and one React app
(~17k lines). NSE index options and MCX bullion are tangled together in it:

- `market/session.py:FeedSession` (1,766 lines) resolves NIFTY before anything else
  (`_load_instruments` needs NSE spot quotes) and attaches bullion as a "side market".
- The shared types live in NSE modules: `BiasComputed` and `BiasStore` in
  `engine/bias_engine.py`, and `Signal`, `SignalStore`, `Direction` and `Gate` in
  `engine/signals.py`. `engine/bullion_*.py` and `engine/paper.py` import them from there.
- `ParameterSet` (`parameters/model.py`) holds every market's sections, with
  `extra="forbid"`. NIFTY and the metals both read the `trend` section.
- NIFTY's macro gold vote reads the bullion tracker (`market/macro.py:build_view`). The
  ETF tracker imports helpers from `market/bullion.py`.
- `api/signals.py` serves index and bullion signals alike.
- The research tools call Upstox directly (`research/history.py`), and read the Upstox
  token from the `sessions` table (`tools/research.py`).
- The frontend has one store, one frame switch (`api/ws.ts`), one `types.ts`, and an `App`
  and `Live` that import both markets' components.

**Goal.** One codebase of independent market modules plus shared modules. A single build
takes an app's name and produces a self-contained, portable `dist/<app>/` that holds only
that app's code:

- **full**: macro, nse, bullion; upstox and ctrader.
- **nse**: macro, nse; upstox. No bullion code, and no cTrader.
- **bullion**: macro, bullion; upstox and ctrader. No NSE-index code is packaged or ever
  run.

**Owner decisions (16/12/2026):**
1. **Macro is a shared module in every app.** It covers the NSE currency futures (dollar
   proxy, USD/INR) and MCX crude, so the bullion app keeps its dollar vote.
2. **The ETFs (GOLDBEES and SILVERBEES) belong to nse.** (Since removed from the app,
   17/12/2026, enhancement 78; the rest of this plan no longer counts them.)
3. **Headlines are common** to every app, in core.
4. **Build-time composition.** The build is the same for every app, and the app's name
   decides what goes in. An app is one market or a combination of markets.
   `make build APP=full|nse|bullion` writes `dist/<app>/`.
5. **Deployment.**
   - An app runs on the Mac or on a cloud server.
   - On one machine, one app runs at a time. Every app on that machine uses the
     machine's one database, and the owner may switch apps from day to day.
     (Owner, 18/12/2026: documented, not enforced, for now. Two apps at once on one
     database would record the shared macro ticks in `bullion_ticks` twice (no unique
     key), let one app's parameter save undo the other's (a version carries every
     section as the saving app loaded it), split the Upstox login and the two sockets,
     and race the bank's funds check.)
   - Apps on different machines run at the same time, each with its own database.
   - Nothing is shared or synced between machines, and no history is pulled from one
     machine to another.
   - Any app, in any combination, can be deployed on either. A cloud server's app is
     opened over the public internet, for the owner's own use.
6. **A synthetic MCX feed is added**, so the bullion app runs and is tested without the
   market.
7. **Development uses the full app.** `make check` adds a gate per app that proves the
   separation.
8. **spec.md becomes one spec in parts** that follow the packages: the app, Core,
   Connectors, Macro, NSE, Bullion and Quality. It is renumbered once, and every §
   citation is rewritten in the same change. From then on the numbers are fixed again.
9. **intent.md and spec.md are rewritten now, before E77.1**, as a clean baseline of the
   app as built.
   - Every enhancement up to 76, and every bug fix, is merged as if it had always been
     a requirement, and the merged items leave enhancements.md.
   - intent.md also gains "The apps" (this request).
   - They stay two documents: intent.md holds the requirements, and spec.md the design.
   - spec.md keeps its section numbers until the one renumbering at E77.11
     (decision 8).
10. **Each market has its own bias and signal engine, tuned only by its own parameters.**
    The trend settings and the macro window, shared today, become one copy per market.
11. **One paper bank per database.** Every app shows all of its rows. The other market's
    trades appear as plain ledger rows (date, contract, P&L), without their detail view.
12. **A settings revert changes only the reverting app's own sections.** The Versions
    list shows each app the versions that changed something it uses.
13. **The Upstox login on a server is manual**, each morning from the browser at the
    server's address, as on the Mac today. Automated logins (scripting the password and TOTP) are not
    planned.
14. **Every `make check` runs the per-app gates, kept lean.** Each gate runs only what
    can catch a leak: mypy, collecting that app's tests, the smoke test, and the
    bundle build with its guard and the app's `App` tests. The full test suite runs
    once, in the full environment.
15. **No sign-in for the app, for now** (owner, 16/12/2026). A server's app is open to
    anyone who has its address. The Upstox login and the cTrader credentials are required
    as everywhere. The known exposure is under "No sign-in" in Deploying an app.

**Hard rule carried into every package:** there is no real-order code path, in any
package, ever.

## Target structure

### Backend: a uv workspace with namespace packages

```
backend/
  pyproject.toml          # workspace root (virtual): members, dev group, ruff/mypy/pytest config
  uv.lock                 # the one lock; every app and bundle is pinned to it
  packages/
    core/     tradedisha-core     src/tradedisha/core/...
    # connectors: how data gets in
    upstox/   tradedisha-upstox   src/tradedisha/upstox/...    depends: core
    ctrader/  tradedisha-ctrader  src/tradedisha/ctrader/...   depends: core
    # markets: business logic
    macro/    tradedisha-macro    src/tradedisha/macro/...     depends: core
    nse/      tradedisha-nse      src/tradedisha/nse/...       depends: core, macro
    bullion/  tradedisha-bullion  src/tradedisha/bullion/...   depends: core, macro
    testsupport/ (development only, never in a bundle)
  apps/
    full/     tradedisha-app-full     depends: macro, nse, bullion, upstox, ctrader
    nse/      tradedisha-app-nse      depends: macro, nse, upstox
    bullion/  tradedisha-app-bullion  depends: macro, bullion, upstox, ctrader
  each package has tests/ beside src/
```

- **Namespace.** `tradedisha` is a PEP 420 namespace. There is no
  `tradedisha/__init__.py`, and each distribution owns one subpackage. Imports read
  `tradedisha.core.clock`, `tradedisha.bullion.desk` and so on.
- **Three kinds of package:**
  - markets (macro, nse, bullion) hold the business logic;
  - connectors (upstox, ctrader, and any future provider) are how data gets in;
  - apps hold no code beyond one declaration.
- **An app package defines the app.** Its dependencies are its markets and connectors.
  It declares an entry point in group `tradedisha.apps`: its name, its markets, its
  connectors and its default role bindings. A test checks that the declaration matches
  the dependencies. This replaces a separate `flavours.toml`. A new combination of markets
  is a new app package plus a frontend app file.
- **Markets and connectors** declare entry points in `tradedisha.modules` and
  `tradedisha.connectors`. Core's `create_app` loads the app named by `TRADEDISHA_APP`,
  then that app's modules, ordered by `requires` (macro before nse and bullion).
  - In a bundle exactly one app is installed, and it is the default.
  - In development all three are installed, and `full` is the default.
  - An uninstalled package does not exist in that environment, so it can never be
    imported.
- **Layering.** `core` ← connectors, and `core` ← `macro` ← {`nse`, `bullion`}.
  - **Markets never import a connector, and connectors never import a market.** They
    meet only through protocols declared in core, joined at composition.
  - `nse` and `bullion` never import each other, and `core` imports none of them.
  - Within a package the existing rule holds: indicators are pure, and
    api → engine/market → store.

**Ownership of today's code** (representative; the builder assigns the rest by the same
rule):

| Package | Takes |
|---|---|
| core | `clock`, `config` (core settings), `events`, `logs`, `app_state`/`main` (composition), `feed/{bus,provider,replay,synthetic(base)}` + new `connections.py` (hub and capability protocols), `instruments/models` + `resolve_commodity_months`, `market/{candles,chart_bars,gap_backfill,news}` (news reads a `NewsSource`; its stock keys come from `config/core/news-stocks.txt`, so no instrument file is needed) + new `market/quotes.py` (`day_position`, `diff`, `merge_tick`, `pct`, `widen_day`, `year_range`, now in `market/bullion.py`), `engine/{aggregator,evidence(generic),hints,paper,bank}` + new `engine/bias_common.py` (`BiasComputed`, `BiasStore`, `OverlayPoint`, `breakdown_json`, `compute_overlays`) and `engine/signal_common.py` (`Signal`, `SignalStore`, `Direction`, `Gate`, `ManualContract`, `LiveLevels`, rounding helpers), `indicators/{__init__,series,levels,trend,chart,greeks}`, `parameters/` (container, service, schema), `store/{db,ticks,config_versions}`, `metrics/`, `api/{deps,health,data,logs,metrics,paper,trade_path,analysis,raw,ws(hub),news,schemas(core)}` + the generic part of `api/signals` (list, active), `tools/compact` |
| upstox | `auth/__init__.py` (`AuthService`; the token in the `sessions` table), `api/auth.py` (login and callback), `feed/upstox.py` + `upstox_proto` (the socket), every Upstox REST call now spread over `feed/upstox.py`, `market/backfill.py`, `market/*` and `research/history.py` (ltp, full quote, intraday and day candles, history including expired contracts, 52-week range, option chain, news, the `GLOBAL_INDEX` GIFT quote), `instruments/upstox_master.py` (NSE, MCX and NCD files), and the Upstox quirks the markets work around today (`ohlc.close` as the live price, `parse_range(traded_only=True)`) |
| ctrader | `feed/ctrader.py` (`CtraderStream`, `SENDABLE`, history and gap bars), `auth/ctrader.py` (`CtraderCredentials`, token refresh, `ctrader_credentials`), `api/ctrader.py`, and the stream lifecycle now in `FeedSession` (`_start_world_stream`, `_world_pump`, `restart_world`, `_check_ctrader_token`) |
| macro | `market/macro.py`, which also tracks the MCX GOLD and SILVER near-future prices itself, using the same `resolve_commodity_months` that bullion uses, so NIFTY's gold vote reads the same contract without the bullion tracker; `indicators/macro.py` (`index_macro_indicators`, `bullion_macro_indicators`); the macro settings model; MCX hours and `config/macro/mcx-holidays.txt` |
| nse | `instruments/{resolve(index),synthetic_master}`, `market/{chain,chain_manager,next_expiry,flow,stats,gift}`, `engine/{bias_engine,signals,outcomes}`, `indicators/{oi,premium,gift}`, `store/{chain,gift}`, `research/` (through a `HistorySource`, never the token table), `tools/{score,research}`, `api/{chain,next_chain,stats,instruments}` + the signal gates and scorecard, the NSE parts of `ws` and `health`, its parameter sections (including `paper`) and factors, `config/nse/nse-holidays.txt` |
| bullion | `market/{bullion,bullion_chain,world,us_events}`, `engine/{bullion_bias,bullion_signals,bullion_desk}`, `indicators/{futures,bullion_options}` + `world_bullion_indicators` and `peer_metal` (from `indicators/macro.py`), `api/{bullion,bullion_chain}` + the bullion trade preview from `api/signals`, its parameter sections and the metals' factors, `config/bullion/us-events.txt` |

### Connections: Upstox, cTrader and future providers

**Principle.** A connection is infrastructure, shared by whichever markets need it. A
market owns the keys it asks for, never the connection. Today Upstox is one hard-wired
provider in `FeedSession`, and cTrader is a second socket wired in by hand (`_world*`).
Both become connector packages behind core protocols.

**Core (`tradedisha.core.connections`) declares:**
- **`Connection`**: a name, plus:
  - its stream, which is today's `MarketDataProvider` (connect, subscribe, unsubscribe,
    ticks, close, health);
  - `auth_state()`: missing, valid, expired or not_configured;
  - `restart()`;
  - `housekeeping(now_ms)` for token refresh.
- **Capability protocols**, covering only what is used today. They return core types
  (`Tick`, `Candle`, `Instrument`, `Quote`, `OptionSnapshot`, `Headline`), never raw
  broker JSON.
  - `InstrumentSource.instruments(exchange, day)`
  - `CandleSource` (intraday candles, day candles, 52-week range)
  - `HistorySource` (minute candles for a key and a date range, expired contracts
    included; for research)
  - `QuoteSource` (ltp, full quote)
  - `OptionChainSource.snapshot(underlying, expiry)`
  - `NewsSource.headlines(stocks)`
- **Roles, not names.** A market asks for a role, and the app binds each role to a
  connector.
  - nse, macro and bullion ask for `exchange_feed`: NSE, MCX and NCD keys. It is
    required.
  - bullion also asks for `spot_metals`: XAUUSD and XAGUSD. It is optional.
  - Typical bindings are `exchange_feed = "upstox"` and `spot_metals = "ctrader"`. `.env`
    can override them (`TRADEDISHA_EXCHANGE_FEED`, `TRADEDISHA_SPOT_METALS`; empty means
    unbound).
  - If a required role is unbound, the market fails at startup with a clear message. If
    an optional role is unbound, only its votes drop, as the world vote fails soft today.
- **`ConnectionHub`**, held by the core `Session`:
  - It opens only the connections that some loaded market has asked for.
  - It merges every market's wanted keys for each connection, counting the requests. For
    example, macro wants GOLD's near future for the gold price and bullion wants it too.
    It is subscribed once, and dropped only when neither wants it.
  - Every connection's ticks go onto the one `TickBus`.
  - Re-centres and rolls call `hub.want(market, role, add, remove)`. This replaces
    today's single `_sub_changes` queue, which is tied to one provider.
- **Instrument keys.** The canonical key stays Upstox's `SEGMENT|token`, which is what the
  stored ticks, candles and trades use.
  - A future connector for the same instruments maps its symbols onto those keys, as
    cTrader already maps `XAUUSD` to `CT|XAUUSD`.
  - A connector for new instruments brings its own prefix.
  - Re-keying stored data is out of scope.
- **Replay and synthetic** stay in core. Each stands in for every live connection at once.
  - `feed_provider` is `replay` or `synthetic`. `upstox` keeps its name, for
    compatibility, and means "live, with connections bound per role".
  - Replay plays `ticks` (when nse is loaded) and `bullion_ticks`, including `CT|` keys.
  - Synthetic plays the universes that the markets contribute.

**Who uses what, and so what each app opens:**

| Connection | nse | macro | bullion | core | Apps |
|---|---|---|---|---|---|
| Upstox socket (one per app) | NSE_INDEX, NSE_FO, BSE_INDEX (SENSEX, for the strip) | NCD_FO, MCX crude, MCX gold and silver price | MCX_FO futures and options | – | all |
| Upstox REST | ltp, candles, history, option chain, 52-week range, GIFT | candles | full quote, candles, 52-week range | headlines | all |
| Upstox login (one token per app) | shared | shared | shared | shared | all |
| Upstox instrument files | NSE file (indices, options) | NSE file (it holds `NCD_FO`) and MCX file | MCX file | – | only for the loaded markets |
| cTrader socket and credentials | – | – | `world_metal` vote, spot charts (optional) | – | full, bullion |

- **The bullion app** opens one Upstox socket that carries only MCX and NCD keys, plus a
  cTrader socket.
  - It still downloads Upstox's NSE file each day, because macro's currency futures are
    listed only there.
  - With nse not loaded, the upstox connector writes only the `NCD_FO` rows to a small
    `ncd-instruments-<day>.json.gz` and deletes the big file at once. Replay reads the
    small file.
- **The nse app** opens one Upstox socket, and has no cTrader package at all.

**Lifecycle, health, UI:**
- **Lifecycle.**
  - The Upstox login callback still calls `AppState.start_session()`. Markets that need
    `exchange_feed` wait for the login, and the replacement on a new day is unchanged.
  - A change of cTrader credentials calls `hub.restart("ctrader")`, which is today's
    `restart_world`.
  - Token refresh timers move into each connector's `housekeeping`.
- **Health.** `/api/health` reports `connections.{upstox,ctrader}`: each one's state,
  reconnects, subscribed count and auth state. A refused socket (Upstox answers 403 past
  its per-user limit) is reported as "connection limit". Market liveness (NSE ticks, MCX
  ticks) stays per market and gates that market's signals and trades, as today.
- **Tables.** Each connector ships its own migrations: `sessions` (the Upstox token) with
  upstox, and `ctrader_credentials` with ctrader.
- **Frontend.** Connectors are frontend modules too.
  - `src/connectors/upstox`: the login button and auth status in the TopBar, and the
    login banner.
  - `src/connectors/ctrader`: the `CtraderDrawer`, its Tools entry and its status.
- **Hard rule.** Connectors carry market data and auth only. The cTrader `SENDABLE`
  allow-list stays. A test scans every connector for order endpoints and order message
  types, and fails if it finds one.

**A future provider is a new connector package.** It implements `Connection` and the
capabilities it can serve, is added to an app package with its role bindings, and changes
no market code.

### The module seam (core `tradedisha.core.modules`)

`AppModule` is a protocol. Every hook is optional, with a no-op default.

- **Declarations:** `name`, `requires`, `settings_model` (pydantic-settings, prefix
  `TRADEDISHA_`), `param_sections` (section name → model, plus guide entries and factor
  scopes), `migrations` (a package resource directory), `config_files`, `routers`,
  `ws_routers`, `event_kinds`, `latency_hops`.
- **`market(ctx) -> MarketPart | None`**, the runtime part that `Session` drives:
  - `async load(start_ctx)`: instruments and backfill. The nse part raises, which fails
    the start as today; macro and bullion fail soft.
  - `wire(bus)`.
  - `subscription_keys()` and `owns_key(key)`, which choose the tick table and
    side-market status.
  - `housekeeping(now_ms)`.
  - `liveness()`: the market's own live, stale or closed state, on its own `MarketClock`
    built from the shared time source.
  - `gap_builders()`, `health_part()`, `synthetic_universe()`, `replay_tables()`,
    `stop()`.
- **WebSocket contributions:** `hello_part()`, frame pushers (throttled with the hub's
  `_Throttle`), and listeners on the session's callback lists.
  - Core keeps the hub, its throttling and its latency stamping.
  - Core also keeps the frames every module uses: `health`, `parameters`, `bank`,
    `paper_trade`, `signal`, `signal_live`, `bias`, `chart_bar`, `chart_forming` and
    `news`.
- **`Session`** (core, replacing `FeedSession`) keeps what is generic today: building the
  connections, the tick bus, `LatestPrices`, the tick stores, `ChartBars`, `GapQueue`, the
  housekeeping loop (`_chore`), health publishing, and `start` / `_undo_start` / `fresh` /
  `stop`.
  - **`nse.market.NseMarket`** takes everything NSE-specific: candles, chains, bias,
    signals, shadow, flow, outcomes, paper, backfill, GIFT, next expiry and index
    liveness.
  - **`bullion.market.BullionMarket`** takes everything bullion-specific: tracker, chains,
    desk, `WorldTracker` (fed by whatever `spot_metals` is bound to), restore, US events
    and MCX liveness.
  - Modules reach each other only through interfaces declared in core. For example,
    bullion asks `ctx.get(MacroView)` for its macro view, never for `MacroTracker`.
- **Health.** The response becomes `{core…, app, modules, connections: {…}, markets:
  {nse: …, bullion: …}}`, and each part is present only if its module is loaded. The page
  shows a banner if its bundle was built for a different app than the server's.

### Bias and signal engines: a shared framework, one engine per market

Each market already has its own bias engine and signal engine, with its own data and
clock. They stay separate, and each runs only in an app that holds its package.

| | NIFTY (nse) | Gold and silver (bullion) |
|---|---|---|
| Bias engine | `engine/bias_engine.py` | `engine/bullion_bias.py` |
| Evidence | trend; chain OI (PCR, max pain, OI change at ATM); premium and IV; macro; GIFT | trend; futures OI build-up; net volume; book imbalance; peer metal; world spot; macro |
| Signal engine | `engine/signals.py`: buy a call or put, strike and delta, ATR levels, shadow, outcomes | `engine/bullion_signals.py`: buy or sell the future, US-event pause, run through the desk on `mcx_clock` |
| Parameters | `weights`, `bias`, `trend`, `oi`, `premium`, `flow`, `signal`, `chain`, `paper`, `macro`, factors | `bullion` (its own weights, thresholds, times, levels, lots, costs), `trend`, `macro`, factors |

**The shared framework goes to core.** These are tools with no settings of their own;
each engine passes its own parameters in.
- `aggregate`: weighted votes become one score, with switched-off and idle factors
  handled.
- The common indicator functions: `ema_cross`, `vwap_position`, `supertrend_vote`,
  `atr_levels`, `atr_now`, `clamp_distance` and the series maths.
- `BiasComputed`, `BiasStore`, `Signal`, `SignalStore` and the evidence format.
- Paper trading (`PaperTradeManager`, with the rules each market contributes:
  `index_rules` from nse, `bullion_rules` from bullion) and the bank.

The macro votes belong to macro. Each call is given the calling market's macro
parameters.

**Per-market parameters (decision 10).**
- `trend` (EMA lengths, VWAP scale, Supertrend period and multiplier) becomes two
  sections, NIFTY's and bullion's. GOLD, GOLDM, SILVER and SILVERM share bullion's, as
  they share today's.
- Today's `macro` section is split field by field, by who reads each field today:

  | Field | Read today by | After the split |
  |---|---|---|
  | `window_minutes`, `max_age_seconds`, `usdinr_full_pct` | NIFTY and the metals | one copy in each market's `macro` section |
  | `crude_full_pct`, `gold_full_pct`, `gift_full_pct`, `gift_fade_minutes`, `gift_direction` | NIFTY only | nse's `macro` section |
  | `world_window_minutes`, `world_metal_full_pct` | the metals only (the world vote) | bullion's `bullion` section, beside its other vote settings |

  Macro's package defines the shared fields as a base model, and each market's `macro`
  section extends it with its own.
- The split is saved as one new version, tagged `split per market`. It copies today's
  values into both markets for `trend` and for the shared macro fields, and moves the
  rest to their owner. So no signal changes on the day of the split. Older versions are
  read through the same conversion, so restoring one still works.

### Configuration: common and app-specific

There are five kinds of configuration. Each item gets one owning package, by one rule: an
item lives in the lowest package that reads it.
- Read only by nse: nse owns it.
- Read by both macro and bullion: macro owns it.
- Read by both nse and bullion: core owns it.

So every app gets the common configuration (core and macro) plus its own packages', and
nothing else.

| Kind | Where | Takes effect | Common (core, macro) | App-specific |
|---|---|---|---|---|
| 1. Process settings | env `TRADEDISHA_*`, `.env` files in the home folder | restart | core: bind and port, CORS, frontend serving, reload, `home`, data, log and DB paths, `app`, `feed_provider`, `enforce_signal_hours`, synthetic and replay knobs, `ws_tick_hz`, `ws_chain_hz` (the NIFTY chain and the MCX options frames), `risk_free_rate`, `log_level`, `log_levels`, role bindings. macro: `mcx_open`, `mcx_close`, `mcx_holidays_file` | nse: `indices`, `sector_indices`, `market_open`, `market_close`, `pre_open_start`, `holidays_file`, `feed_live_max_tick_age_ms`, `strike_window`, `recenter_strikes`. bullion: `us_events_file`, `bullion_live_max_tick_age_ms`, `replay_bullion`. upstox: api key, secret, redirect URI. ctrader: client id, secret, host, `ctrader_symbols` |
| 2. Hand-edited files | `config/<package>/` in the home folder | restart | `core/news-stocks.txt`, `macro/mcx-holidays.txt` | `nse/nse-holidays.txt`, `bullion/us-events.txt` |
| 3. Tunable parameters | DB `config_versions`, seeded from `config/<package>/params.toml` | next minute close | core: `hints`, `bank`, `news` | nse: `weights`, `bias`, `trend`, `oi`, `premium`, `flow`, `signal`, `chain`, `paper`, `macro`, `factors.nifty`. bullion: `bullion`, `trend`, `macro`, `factors.{gold,goldm,silver,silverm}` |
| 4. Credentials and tokens | `.env` defaults; saved in the DB | none (saved in the app) | – | upstox: `sessions`. ctrader: `ctrader_credentials` |
| 5. Browser preferences | `localStorage` `tradedisha.*` | none | layout, panels, theme, chart interval and bias, bank order, news | nse: `chainOpen`, `sectorsOpen`, `detailsOpen`. bullion: `bullionDetailsOpen.*`, `chartSessions`, `chartSource` |

**1. Process settings are composed per package.**
- Each package declares a `BaseSettings` model holding only its own keys, for example
  `NseSettings` and `BullionSettings`. Core reads every loaded package's model from the
  same environment and holds them as one `AppSettings`: `core`, plus a dict of module
  settings.
- Components take their own typed settings, never the whole object. For example,
  `BullionMarket(settings: BullionSettings, core: CoreSettings)`.
- Today's env names are kept (`TRADEDISHA_MCX_OPEN` and so on), so an existing `.env`
  keeps working.
- Keys that no loaded package reads are ignored, as today (`extra="ignore"`). Startup
  logs one warning that lists them, so typos show up. It never refuses to start.
- **Layered `.env`.**
  - `.env` holds what every app on the machine shares: Upstox keys, cTrader defaults.
  - `.env.<app>` is optional and overrides `.env` for that app only, for example a
    different port.
  - Real environment variables come last.
- **`TRADEDISHA_HOME`** replaces `config.py:REPO_ROOT`. `.env`, `config/`, `data/` and
  relative paths resolve against it. It is the repo in development; see "Deploying an
  app" for a bundle.
- **`.env.example` is generated** from the settings models: each field's default, with its
  docstring as the comment.
  - The repo's copy is the full app's.
  - Each bundle holds its own app's.
  - A test fails if the committed copy drifts from the models.

**2. Hand-edited files.**
- They move into `config/<package>/`. Each package's settings point at its own files by
  default, and the env keys can still point anywhere.
- A bundle carries only its packages' folders, so the bullion app has no
  `nse-holidays.txt`.
- **Exchange hours follow the same rule.** NSE hours and holidays belong to nse; MCX hours
  and holidays belong to macro, which every app has. So the bullion app knows MCX's
  calendar and nothing of NSE's.

**3. Tunable parameters** are described under Parameters, below.

**4. Credentials** stay as today: the `.env` values are defaults, and what is saved in the
app wins. They live in their connector's table. A bundle never contains a `.env` or a
database.

**5. Browser preferences.**
- Existing keys keep their names, so nothing is lost. Each key belongs to the frontend
  module that reads it, and the `usePref` calls move with their components.
- New keys are named `tradedisha.<module>.*`.
- `hiddenExchanges` only ever lists the exchanges of the loaded modules.

### Parameters

- **Sections.** `ParameterSet` in core becomes a container of sections per module:
  - core: `hints`, `bank` and `news`;
  - nse: `weights`, `bias`, `trend`, `oi`, `premium`, `flow`, `signal`, `chain`, `paper`
    (NIFTY's lots, cost per trade and 15:15 square-off), `macro` and the `nifty` factors;
  - bullion: `bullion` (which already holds its own lots, costs and square-off), `trend`,
    `macro` and the metals' factors.

  No market reads another market's section.
- **Typed projections.** Components take a typed projection, never the whole set. For
  example, core builds `params: Callable[[], BullionParams]` as
  `lambda: service.params.section(BullionParams)`. Every `self.params().bullion.x` call
  site changes once.
- **Storage.**
  - `config_versions` keeps one JSON blob per version, keyed by module, then by section.
  - An app validates the sections it knows; each section is still `extra="forbid"`.
  - It keeps the sections it doesn't know verbatim and writes them back on save. So a save
    in the bullion app never wipes NSE's settings in the machine's database.
  - Older, flat versions are read through the `split per market` conversion.
- **Seeding.**
  - `config/<package>/params.toml`, one file per package, replaces `config/params.toml`.
  - Version 1 is built from the files of the loaded modules.
  - An app that finds one of its modules' sections missing seeds it as a new version,
    tagged `seed <module>`. This happens, for example, when the nse app first runs on a
    database that only the bullion app has used.
- **Revert and the Versions list (decision 12).**
  - Restoring version N in an app restores only the sections of that app's markets.
  - Core's shared sections (`hints`, `bank`, `news`) are restored only when the owner
    ticks "also restore shared settings", which is off by default.
  - Other markets' sections keep their current values.
  - The restore is saved as a new version, as today.
  - The Versions tab lists the versions that changed a section the app loads, with a
    "Show all" switch.
- **Assembled from the modules.** `parameters/guide.py`, `schema.describe()` and the
  factor switches are built from what each module contributes. The existing tests (every
  tunable has a guide entry, every indicator has a switch) run per module.

### Database

- Each package ships its own `migrations/NNN_*.sql`, tracked in a new table,
  `schema_versions(module TEXT PRIMARY KEY, version INT)`.
- Each package's `001_baseline.sql` creates its tables in their shape as of today's
  migration 018, with `CREATE TABLE IF NOT EXISTS`:
  - core: `candles_1m`, `bias_minutes`, `signals`, `paper_trades`, `paper_trade_levels`,
    `paper_trade_hints`, `bank_ledger`, `config_versions`, `feed_events`,
    `latency_samples`, and `bullion_ticks` (the side-market tick table, name kept);
  - nse: `ticks`, `chain_minutes`, `signal_outcomes`, `gift_nifty`;
  - upstox: `sessions`;
  - ctrader: `ctrader_credentials`.
- `app_state` and `instruments` (from `001_init.sql`) are read by no code. Once they have
  been checked to hold nothing, a core migration drops them.
- **Existing databases** have `PRAGMA user_version` = 18 and no `schema_versions` table.
  Opening one runs the loaded modules' baselines, which change nothing, and records them.
  A database that the bullion app created gets the NSE tables the first time the full or
  nse app opens it.
- **Older databases are refused** (the owner's call, 18/12/2026): an unversioned file below
  18, above it, or with tables and no version stops the start, with a message saying to
  open it once with a build before E77.7 or delete it. It is checked before anything is
  written, so the file is left as it was.
- **`user_version` stays at 18** in every file, new or adopted, so a build from before the
  split sees the file as current and runs none of the old ALTERs.
- **Discovery.** A package's schema is registered in the `tradedisha.schemas` entry points,
  so the store finds it without importing the market. An app opens the database with its
  own packages' schemas; tools and tests with every installed one.
- **The legacy chain is retired.** `store/migrations/001–018` leaves the tree (git keeps
  it) and is never edited. A test proves that a fresh database built from the baselines
  has exactly the schema the legacy chain produces, less the two dropped tables. It
  compares `sqlite_master`, `PRAGMA table_info` and `index_list`, normalised.

### Data cleanup: each app cleans its own, and shared data goes when the last owner lets go

These rules matter on a machine where the owner switches between apps on the one
database. On a machine that only ever runs one app, every store belongs to that app and a
prune works as it does today.

**Today.**
- Tools → Data → Delete ticks (`api/data.py:prune_ticks`, `TickStore.prune`) deletes
  both `ticks` and `bullion_ticks` up to a date, in batches. It then runs incremental
  vacuum and writes `ticks_pruned` to `feed_events`.
- `make compact` VACUUMs a database once.
- The log rotates by size.
- Nothing else is ever deleted, including the instrument files in `data/`.

**The rules.**
1. **Every stored thing has owners**: the markets that need it.
   - `ticks` belongs to nse alone (indices, options).
   - In `bullion_ticks`:
     - NCD currency futures and MCX crude belong to macro;
     - MCX metal futures and options, and `CT|` spot, belong to bullion;
     - the near gold and silver futures belong to both macro and bullion;
     - legacy `US|` rows belong to bullion.
2. **An app cleans only what its markets own.** The Data drawer lists one store per loaded
   market, each with its own usage figures:
   - "NSE ticks" (nse);
   - "MCX bullion ticks" and "Spot ticks" (bullion);
   - "Macro ticks" (macro, in every app).
3. **Shared rows go only when the last owner lets go.**
   - Each market's prune records how far it has let go, in
     `prune_marks(market, until_day)`.
   - A tick row is deleted once every owner of that key on that day has a mark at or past
     that day.
   - The preview says so in plain words: "12,340 rows kept: still needed by bullion".
4. **Owners are recorded when a tick is written.** The hub knows which markets want each
   key. The writer adds one `tick_owners(day, key, market)` row per key, market and day,
   remembered in memory so each is written once.
   - Days recorded before this change get owners from the key's segment and that day's
     cached MCX file.
   - The near gold and silver futures, and any MCX key the file cannot place, get both
     owners, so the guess errs toward keeping data.
5. **Pruning everything gives exactly today's result.** In the full app every owner is
   loaded and every store is ticked by default, so "Delete up to D" removes what it
   removes today. Today's prune tests move to core and must stay green.
6. **History is never pruned**, as today: candles, bias, signals, outcomes, paper trades,
   the bank ledger, hints, `feed_events` and latency.
7. **Instrument files** belong to the upstox connector.
   - After a prune, a day's file is deleted once no tick of its exchange is left for that
     day. Today's file is never deleted.
   - NSE and NCD files go once neither nse's nor macro's ticks for the day remain.
   - MCX files go once neither bullion's nor macro's MCX ticks for the day remain.
8. **The rest.**
   - Logs rotate per app.
   - `data/research/` belongs to nse.
   - `make compact` is a core tool.
   - `make clean APP=…` would remove `dist/<app>/` and `.venv-<app>`, never the home
     folder. Not built: `make build` replaces `dist/<app>/` whole, and `make gate`
     syncs its `.venv-<app>` to the app's packages, so neither builds up.

**API and UI.**
- `GET /api/data/usage?until_date=` returns one entry per loaded store: rows, days, oldest
  and newest, what a prune would delete, and what would be kept and for whom.
- `POST /api/data/prune-ticks {until_date, stores}` prunes only the named stores. It logs
  `ticks_pruned` with the stores and the instrument files it removed.
- The Storage tab shows the stores as a list with tick boxes.

### Views across markets

- **The bank (decision 11).** One account per database. Every app shows all of its rows.
  The other market's trades appear as plain ledger rows (date, contract, side, P&L),
  without their detail view or trade chart. So the balance always adds up from the rows
  shown.
- **Trades, signals, bias history, evidence:** each app shows its own markets only.
  Their rows already carry the index or metal they belong to.
- **Feed events and logs:** each app shows its own packages' entries, with an "All apps"
  switch for the whole database (see Logging).

### Logging: one mechanism in core, and every line says which app and package wrote it

**Today there are three channels.**
1. **The app log** (`logs.py`): Python `logging` to the terminal as text, and to
   `data/logs/tradedisha.log` as rotating JSON lines (10 MB × 6). Tools → Logs → App log
   reads it.
2. **`feed_events`**, a table: session start and stop, NSE gaps (`feed_gap*`), bullion
   gaps (`bullion_gap*`), backfill, `gap_backfill`, recentre, `next_chain`, logout and
   `ticks_pruned`. `api/logs.py` pairs the gaps and flags problems with `GAP_EDGES`,
   `PROBLEMS` and a hard-coded `market="NSE"`.
3. **Latency** (`metrics/latency.py`): hop timings per market (`nse`, `mcx`, `spot`), with
   one summary per minute saved to `latency_samples`, and the browser's paint times.

**The design.**
- **Who wrote a line.**
  - Loggers keep `getLogger(__name__)`, so every logger name starts with its package.
  - A core filter adds `"app"` and `"pkg"` to every JSON line.
  - The terminal line shows a short `[bullion]` tag.
- **One file per app:** `data/logs/tradedisha-<app>.log`, 10 MB × 6 each. The existing
  `tradedisha.log` is read as the full app's older history.
- **Logs → App log** shows the current app's file, with a package filter. An "All apps"
  switch merges every app's files by time.
- **Startup writes one summary line**, which the app gate's smoke test checks. It
  records:
  - the app and the package versions;
  - the connectors and their role bindings;
  - the home folder and the `.env` files read;
  - the unused keys, as a warning;
  - the database path and its `schema_versions`.
- **Levels.** `TRADEDISHA_LOG_LEVEL` (default INFO). An optional `TRADEDISHA_LOG_LEVELS`
  map sets a level per package, for example `{"upstox": "DEBUG"}`.
- **Secrets.** Each connector redacts its own credentials. A test runs a login and a token
  refresh against fakes, and checks that no token or secret value reaches the log.

**Feed events.**
- The table gains two columns: `source` (the package that wrote the event) and `app`.
  - Old rows get `source` from their kind: `feed_gap*` is nse, `bullion_gap*` is bullion,
    `logout` is upstox, and the rest are core. As built (E77.7b), the rest go to the
    package they were written for, by kind and detail: `backfill`, `next_chain`, a
    re-centre of an index and an `nse:` backfill are nse's; a re-centre of a metal and an
    `mcx:` or `spot:` backfill bullion's. Old rows keep no app.
- Each package declares its own event kinds: the label, whether the kind is a problem,
  and which kinds pair up as a gap. `GAP_EDGES`, `PROBLEMS` and `market="NSE"` move into
  those declarations.
- The tab shows the loaded packages' events, with "All apps". Feed events are never
  pruned. As built (E77.7b): the app's packages' rows whichever app wrote them, and
  core's rows only when this app wrote them or their app is unknown; the gaps are paired
  over every app's rows before that filter, so another app's stop still ends a gap. The
  API has `all_apps`, and the drawer's switch (E77.9c) sends it.

**Latency.**
- Markets and connectors register their own hops (nse: `nse`; bullion: `mcx`,
  `bullion_eval_lag`; ctrader: `spot`), in place of today's fixed `Market` literal.
- Each saved summary records the app.
- The overlay shows only the loaded markets.

**Frontend.** The frame log ("Sent to browser") tags each frame with the module that owns
its type.

### Feeds

- **Synthetic.** Core's `SyntheticProvider` takes the `SyntheticUniverse`s that the
  modules contribute:
  - nse: today's index, future and options universe;
  - bullion (new): random-walk GOLD, GOLDM, SILVER and SILVERM near futures, with depth,
    OI and volume; the GOLD and SILVER option chains; and a synthetic MCX master;
  - macro (new): the currency futures, crude and the gold and silver prices, so the macro
    group votes under synthetic.

  Bullion's universe ticks on MCX hours when hours are enforced, and always otherwise.
  **One key has one source.** The GOLD and SILVER near futures are in both universes:
  bullion's walk is used when bullion is loaded, and macro's only when it isn't. So the
  gold price NIFTY's macro vote reads is the same series the GOLD tab shows.
- **Replay.** The replay day and its tables come from the loaded parts. The bullion app
  replays `bullion_ticks` alone and drives the clock from them. `replay_bullion` keeps its
  meaning in the full app, and counts as on when nse isn't loaded.
- **Live.** The hub opens the bound connections. With no nse part there is no NSE spot
  quote, no index liveness, and no NSE instrument file beyond its `NCD_FO` extract.

### Frontend

```
frontend/src/
  core/        api (socket, client, core types), state (core slice), shared components
               (PriceChart, SignalCard, EvidenceTable, TradeLog, Bank*, the Config, Logs and
               Data drawers, TopBar, StatusBanner, Headlines, RatesStrip, TradeChart, …),
               shared lib
  modules/
    macro/     types, rates for the strip
    nse/       IndexTiles, OptionChain, FlowLine, ExpirySelect, next chain,
               nse types and slice
    bullion/   BullionView, BullionOptions, ChartSessions, ChartSource, bullion types and slice
  connectors/
    upstox/    login button and auth status, login banner
    ctrader/   CtraderDrawer, its Tools entry and status
  apps/        full.ts, nse.ts, bullion.ts   (export MODULES and CONNECTORS)
```

- **`FrontendModule`** contributes:
  - its exchange tab group (`lib/tabs.ts` becomes the module registry);
  - its frame handlers and hello part (`ws.ts` dispatches through a registry);
  - a Zustand slice;
  - its focus panels (tiles, chain panel, right-column parts);
  - its Tools drawers;
  - its chart extras (sessions, source).

  `App` and `Live` render the contributions and import no module directly.
- **Types.** `types.ts` is split per module, and each part still mirrors its backend
  module's schemas.
- **App build.**
  - An alias in `vite.config.ts`, `@app/modules → src/apps/${TRADEDISHA_APP ?? 'full'}.ts`,
    keeps only the chosen app's modules in the import graph.
  - An inline Vite plugin, `flavourGuard`, fails the build if any excluded module's file
    is in the bundle.
- **Boundaries**, as ESLint `no-restricted-imports` overrides, with no new dependency:
  - `src/core/**` may not import `src/modules/**` or `src/apps/**`;
  - `modules/nse` and `modules/bullion` may not import each other;
  - modules may import only core and macro;
  - connectors may import only core;
  - modules and connectors never import each other.
- **Tests per app.**
  - Vitest runs over everything in development.
  - Each app's gate also runs the `App` tests with `@app/modules` pointed at that app, so
    a bullion-only page that renders an empty panel fails.
  - A test checks that each `src/apps/<app>.ts` lists the same modules as the backend app
    package.

### Build, run and checks

**Development.**
- The workspace root's `dev` dependency group depends on the three app packages (as
  workspace sources) and the dev tools. So the plain `uv sync` that `make setup` runs,
  and that the owner runs after every pull, installs every package. A bare `uv sync` in
  a virtual workspace root installs only what the root declares and removes the rest,
  so nothing may rely on `--all-packages`.
- `make dev` and `make backend` run the full app.
- `make dev APP=bullion` runs the backend with `TRADEDISHA_APP=bullion` and Vite with
  the bullion bundle, both with reload on.
- The home folder is the repo, as today.

**Bundles.** `scripts/build.sh <app>` (`make build APP=…`, default `full`) writes
`dist/<app>/`:
- `wheels/`: `uv build --package` for the app package and each package it depends on.
  All are pure Python. testsupport is never included.
- `web/`: the Vite build with `TRADEDISHA_APP=<app>`.
- `config/`: the default `config/<package>/` folders of the app's packages, and the app's
  generated `.env.example`.
- A generated `pyproject.toml` with path sources pointing at the wheels. Its third-party
  versions are pinned to the repo's `uv.lock`: `uv export --package tradedisha-app-<app>
  --frozen --no-emit-workspace` becomes its `constraint-dependencies`. So a bundle runs
  the library versions the tests ran on, and its own `uv.lock` resolves to exactly those.
- `run.sh`: `uv sync`, then `uv run tradedisha`, serving `web/`. uv itself must be
  installed on the machine (the bundle README gives the one-line install). uv installs
  Python 3.12 if the machine has none. pip is never used. `run.sh install-service` writes a systemd
  user unit on Linux (see "Deploying an app").
- `MANIFEST`, listing the app, the packages and the version.
- A generated `README.md`: the app's packages, how to run and deploy it, and its config
  keys.

`make start APP=…` builds the bundle and runs it with the repo as its home folder.

**Checks.** `scripts/check.sh` first runs today's gates, the full test suite included,
over the whole workspace and the full frontend. Then, for `nse` and `bullion`, it runs a
lean **app gate** (decision 14): only what can catch a leak, since the tests themselves
already ran.
1. `UV_PROJECT_ENVIRONMENT=.venv-<app> uv sync --package tradedisha-app-<app>`, plus the
   dev tools and testsupport.
2. mypy on that app's packages, **against the app's packages only.** The gate's mypy
   configuration lists only that app's sources, on `mypy_path` too, never every
   `packages/*/src`: then an import of `tradedisha.nse` would resolve from source in the
   bullion gate and pass. The testsupport modules the app's tests reach are listed as
   files, since mypy silences errors in a folder an editable install names.
3. `pytest --collect-only` on that app's packages' tests, so a test module that imports
   an absent package fails. pytest has no `pythonpath` setting, now or later, so
   imports resolve only through the installed packages.
4. A smoke test: `create_app` on the synthetic feed, which checks the loaded modules, the
   routes, the startup line, a `hello` and one market frame, and that `sys.modules` holds
   no excluded package.
5. `TRADEDISHA_APP=<app> npm run build` with the guard, and the app's `App` tests.

An import of an absent package fails the gate. An AST import-boundary test in core's tests
checks the layering inside the full workspace as well.

### Deploying an app

*As built (E77.10): the bundles and the home folder, on the Mac. Everything for a server
below (systemd, Caddy, the server's Upstox API app, two machines at once) was left out
(owner, 18/12/2026: everything stays local). It was asked for again on 20/12/2026 as
enhancement 86, and [deploy.md](deploy.md) is its plan: where the text below differs, that
one holds.*

**Home folder vs bundle.**
- A bundle is code only: wheels, web, default config. A **home folder** holds the
  machine's state: `.env`, `.env.<app>`, `config/`, `data/` (the database, instrument
  files, logs).
- `run.sh` uses `TRADEDISHA_HOME` when it is set. Otherwise it uses `~/tradedisha`, the
  machine's one home for the suite (decision 5).
- On first run, the bundle's default `config/<package>/` files are copied into the home
  folder where they are missing. The owner's edits there survive an upgrade.
- Upgrading means replacing the bundle folder. Switching apps on one machine means
  running another bundle against the same home folder.

**On the Mac.** Copy or build the bundle, then `./run.sh`. The page is at
`http://127.0.0.1:8000`, as today.

**On a cloud server** (Linux; builder's calls):
- Prerequisite: uv installed for the user who runs the app.
- Copy the bundle over (for example with `rsync`), then `./run.sh install-service`. That
  writes a systemd user unit that starts the app at boot and restarts it on failure.
  Lingering (`loginctl enable-linger`) keeps it running without a login; on some
  distributions that one command needs sudo.
- **HTTPS from a reverse proxy.** Caddy, installed by the owner, serves the server's
  domain on 443 with an automatic Let's Encrypt certificate and passes everything to the
  app, the WebSockets (`/ws`, `/ws/raw`, `/ws/next-chain`) included, with no extra
  configuration. `./run.sh install-proxy <domain>` writes the Caddyfile beside the
  systemd unit. The domain must point at the server (a prerequisite in the bundle README).
- The app stays bound to `127.0.0.1:8000` behind Caddy. Only Caddy (80 and 443) and SSH
  are open in the firewall. SSH is for administration only; the page is not reached
  through a tunnel.
- **One origin.** The bundle serves the page (`serve_frontend`), so production needs no
  CORS origins.
- **The login is manual, each morning** (decision 13). Upstox tokens expire at 03:30, so
  the owner opens `https://<domain>` and logs in before the session, as on the Mac today.
  The server's Upstox API app registers `https://<domain>/api/auth/callback`, and the
  server's `.env` sets `TRADEDISHA_UPSTOX_REDIRECT_URI` to the same (the setting exists
  today). The callback already checks the OAuth `state` and redirects to `/`
  (`api/auth.py`). A restart during the day reuses the saved token.
- **No sign-in** (decision 15). Until one is added, anyone who has the address can:
  - see the market, signals and trades;
  - open or close paper trades and change settings;
  - delete old ticks, read the logs, and log the app out of Upstox;
  - replace or forget the cTrader credentials.

  They cannot place a real order (there is no order code), and no Upstox or cTrader token
  or secret reaches the page (secrets are masked). Only the domain keeps the app unlisted.
  A sign-in can be added later in core, without touching the markets, since every route
  and socket goes through core's app factory (`main.py:create_app`).
- Market times are IST in code (`clock.py`), so the server's time zone does not matter.
  The deployment check confirms this on a UTC server.

**Two machines at once** (for example, nse on the Mac and bullion on the server):
- **Upstox sockets.** Upstox allows 2 market-data sockets per user on the standard plan,
  and 5 with Upstox Plus. Each app opens exactly one, so two machines are at the limit,
  and a third app would be refused. Health reports the refusal as "connection limit".
- **Upstox login.** Whether a login on one machine cancels the other's token is not
  documented. The recommendation is a second Upstox API app for the server, with its own
  key, secret and redirect URI, so the two tokens are independent. E77.10's check runs
  both machines through a full day.
- **Login redirects.** The Mac's app keeps `http://127.0.0.1:8000` and its own Upstox API
  app's redirect; the server's uses `https://<domain>/api/auth/callback`. Each login
  returns to the machine it started on. The two pages are different browser origins, so
  their preferences stay apart too.
- **cTrader.** Its credentials are entered on each machine. If the full app on the Mac
  and the bullion app on the server both need spot prices, E77.10 checks that cTrader
  allows two sessions at once. If it doesn't, one machine sets `TRADEDISHA_SPOT_METALS=`
  (unbound) and that app's world vote drops out, as an unbound optional role does.
- Backups of a server's database are out of scope. `make compact` and the Data drawer
  work the same there.

### Docs: rewritten to describe the app as it is after the split

**Today.**
- `docs/` has ten files (about 9,000 lines), plus `README.md` and `CLAUDE.md`. The living
  docs quote about 330 code paths, all in the single-package layout.
- Code comments cite spec sections (`spec §6`, `§9a`, …) in 66 files. So do
  `parameters/guide.py` (the `doc` behind each parameter's help) and
  `frontend/src/lib/factors.ts`.
- spec.md is ordered by topic, so each market's design is spread out. Bullion, for
  example, is in §6.6, §6.8, §8.6, §9a and parts of §10 and §13.
- Before E77 starts, intent.md and spec.md are rewritten as a clean baseline of the app
  as built (decision 9; the "Docs baseline" row in At a glance). intent.md had been out
  of date: it listed BANK NIFTY (removed by item 61) and the US ETFs (removed by item 66),
  and items 48–76 had never been merged into it.

**Rule.** The living docs describe the modular suite as one design, as if it had always
been built that way. The history docs keep their history.

| Doc | Kind | What happens |
|---|---|---|
| `intent.md` | requirements | **Rewritten in the docs baseline** (decision 9): items 48–76 and the bug fixes merged, "The apps" added, every statement checked against the built app, and the scope laid out by part (the apps, every app, NSE index options, MCX gold and silver). At E77.11 it is only brought up to date with E77 as built, with each change listed for the owner. |
| `enhancements.md` | companion to intent | Items 48–76 leave it in the docs baseline; the header's note gives the commit that holds their text, as for 1–47. Request 77 lives in intent.md ("The apps") and this plan. Open and Deferred stay, with their paths updated at E77.2. Numbering carries on from 78. |
| `spec.md` | design | **Rewritten in place in the docs baseline**, keeping §1–17 and every cited subsection number, with dated notes turned into facts. Each E77 milestone then updates the sections it changes. At E77.11 it is **reorganised into parts** (decision 8; outline below). Each section names its owning package and code root. It is renumbered once, and every citation is rewritten in the same change (code comments, `guide.py`, `factors.ts`, signal.md, developer.md, dd.md, enhancements.md). |
| `signal.md` | explainer for a non-developer | Same purpose and tone. An opening covers what the markets share (votes → bias, evidence, factor switches, paper exits). Part A covers NIFTY signals, and Part B bullion signals (today's §13, grown). Each part ends with "Where the code is". |
| `developer.md` | guided reading of the code | **Rewritten.** A new §0 "How the suite is put together" covers the packages, apps, the module seam, connections and roles, startup order and deployment. §1 "Signal" is walked again: tick → connector → hub → bus → market part → engines → core WS → browser. It gains checklists for "Adding a market" and "Adding a connector". Paths are written `nse:engine/signals.py`. |
| `dd.md` | data dictionary | New terms: app, app package, module, market package, connector, role, capability, ConnectionHub, MarketPart, Session, home folder, bundle, app gate, `schema_versions`, tick owner, prune mark, last-owner rule. Paths updated. The table list gains an "Owner" column. |
| `README.md` | entry point | "What it does" per app; setup, build, run and deploy per app. |
| `CLAUDE.md` | guide for the coding agent | **Rewritten** for the package layout: commands (build, start, dev and gates per app; tests per package), the module rules (layering; where a new thing goes: market, core or connector), and "easy to get wrong" grouped by package. The rule on spec numbering is restated for the new numbers. |
| `plan.md` | build history | Earlier milestones are untouched. A note under the title says that milestones before E77 cite the single-package layout. The E77 entry holds the **old path → new path table** generated in E77.2. |
| `tdv2.md` | this plan | It is the working plan while E77 runs, with its Status lines kept current, and is listed in CLAUDE.md's documents. At E77.11 its design has gone into spec.md, its requirements into intent.md and its milestones into plan.md. It then stays as a record, with one line pointing at those docs. |
| `bias_research.md` | dated analysis | Findings untouched; "How to rerun" gets the new commands. |
| `strike_ladder_analysis.md` | proposal, not built | Paths updated to the nse package. |

**spec.md outline** (the builder settles the exact numbering and the subsections):
- **Part I: The suite.**
  1. Overview and principles, including the no-order rule.
  2. Packages and apps: layout, layering, discovery, app packages, bundles, deployment.
  3. Configuration: settings per package, the home folder and layered `.env`, config
     files, parameters, browser preferences.
  4. Time, calendars, operating modes.
- **Part II: Core.**
  5. Session, tick bus, tick stores, chart bars, gap queue.
  6. Connections: hub, roles, capabilities, replay, synthetic.
  7. Bias and signal foundations: aggregator, evidence, signal records, factor switches.
  8. Paper trading: lifecycle, P&L, bank, hints, trade chart.
  9. Persistence: `schema_versions`, data ownership and cleanup.
  10. API and WebSocket: core frames, module contributions.
  11. Frontend core: shell, registry, store, shared components, visual design.
  12. Headlines.
  13. Logging, performance and latency.
- **Part III: Connectors.**
  14. Upstox: auth, socket, REST capabilities, instrument files, quirks, limits.
  15. cTrader: credentials, stream, `SENDABLE`.
- **Part IV: Macro.**
  16. Instruments, the tracker, and the macro group for indices and metals.
- **Part V: NSE.**
  17. Instruments and expiries.
  18. Chains: ATM, re-centring, roll-over, next expiry.
  19. Market state: candles, chain state, Greeks, stats, flow, GIFT.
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
  29. Testing, including the app gates.
  30. Security and safety.
  31. Open items.

**Keeping the docs true** (two new tests in core):
- `test_doc_paths`: every backticked code path in the living docs (spec, signal, developer,
  dd, README, CLAUDE.md, and the Open and Deferred items) names a file that exists. The
  history docs are excluded.
- `test_spec_citations`: every `spec §N(.M)` cited in code, `guide.py`, the frontend and the
  docs exists as a heading in spec.md.

**When.**
- E77.2 moves every file, so it also rewrites the paths in the living docs mechanically
  and adds `test_doc_paths`.
- Each later milestone updates the spec, developer.md and CLAUDE.md text for what it
  changes.
- E77.11 does the remaining rewrites above, once the design has settled: spec.md's
  reorganisation, intent.md's update, and the signal.md, developer.md, dd.md, README and
  CLAUDE.md rewrites.

### Other cross-cutting rules

- **Versions.** All packages share one version number and move together. A bundle is
  built from one commit. Core refuses to load a package whose version differs from its
  own.
- **Failure isolation.** A market or connector whose `load` fails is logged once and
  reported in health, and the others carry on, as bullion's load steps fail soft today.
  Only two failures stop the start, as today: a required `exchange_feed`, or nse wherever
  it is loaded.

## Milestones

Each milestone keeps the full app's behaviour unchanged unless it says otherwise, and
ends with `make check` green and a runnable demo. The builder then asks the owner whether
to run an end-to-end test in the running app. A commit (`Milestone E77.n: …`) is made only
after the owner's explicit yes. Each milestone's Status line is kept current here, and its
entry goes into plan.md.

0. **E77.0 The plan into the repo.** This plan goes into `docs/tdv2.md`.
   *Status:* done (`feef431`; the reviewed revision in `7c2b5f4` and `4f74d2d`).

   **Docs baseline** (not a milestone, before E77.1). intent.md and spec.md are rewritten
   for the app as built (decision 9), enhancements.md drops items 48–76, plan.md records
   the baseline, and CLAUDE.md lists this plan. *Status:* done (`0052f21`, `fd08ba5`,
   `b32d555`).
1. **E77.1 Seams, no moves.**
   - Extract `bias_common`, `signal_common` and `market/quotes`.
   - Move `SubscriptionChange` to core.
   - Give the macro tracker its own gold and silver price legs, so NIFTY's gold vote no
     longer reads `BullionTracker`.
   - Move `world_bullion_indicators` and `peer_metal`.
   - Split `api/signals.py` into its generic, NSE and bullion parts.
   - Give research a history interface, so it no longer reads `sessions` itself.

   *Demo:* the full app is unchanged; a test shows NIFTY's macro view is identical on a
   recorded day. *Status:* done (`5d88610`; plan.md "Milestone E77.1").
2. **E77.2 Workspace and the move.**
   - Create the uv workspace, then move the code once, by the ownership table, into
     `packages/<pkg>/src/tradedisha/<pkg>/`, tests beside each.
   - Add the three app packages (`apps/full`, `apps/nse`, `apps/bullion`), each with its
     declaration and the declaration-matches-dependencies test, and the root `dev` group
     that installs all three with a plain `uv sync`.
   - Move the hand-edited files to `config/<package>/`, with the settings defaults
     following them.
   - Add the AST boundary test.
   - Rewrite the doc paths mechanically, add `test_doc_paths`, and keep the old → new
     path table.

   *Demo:* the app is unchanged; the boundary and doc-path tests are green; a fresh
   clone with a plain `uv sync` passes `make check`. *Status:* done (`55b62c5`; plan.md
   "Milestone E77.2").
3. **E77.3 Synthetic MCX and macro.** The bullion and macro universes, and a synthetic MCX
   master; bullion and macro load under the synthetic feed. *Demo:* the full app on
   synthetic shows the four MCX tabs with bias, signals and paper trades at any hour.
   *Status:* done (`fbef674`; plan.md "Milestone E77.3").
4. **E77.4 Connections.**
   - The `Connection` and capability protocols. Upstox's socket, REST, history, instrument
     files and login sit behind them, with its quirks inside the connector.
   - cTrader becomes a hub connection.
   - The hub gets role binding and counted keys. Health is reported per connection,
     including the connection limit.
   - The no-order scan test.

   *Demo:* the full app is unchanged on live login, cTrader, replay and synthetic.
   *Status:* done (`3c9a167`; plan.md "Milestone E77.4").
5. **E77.5 Module seam and session split.**
   - `AppModule` and `MarketPart`; a core `Session`; `NseMarket`, `BullionMarket` and
     `MacroMarket`; liveness and clocks per module.
   - Replay per module.
   - Routers, hello, frames and health come from the contributions.
   - Settings per package: typed settings, `TRADEDISHA_HOME`, layered `.env`, the
     unused-key warning, and the generated `.env.example` with its drift test.
   - Logging: the `app` and `pkg` fields, a file per app, the startup line, levels per
     package, and latency hops registered per market.
   - Entry-point discovery: `TRADEDISHA_APP` selects among the app packages' declarations
     (all three installed in development since E77.2).

   *Demo:* the full app works on synthetic, replay and live login, and `make dev
   APP=bullion` and `APP=nse` run on synthetic and replay.

   Built in four steps, each checked and committed on its own (the owner's call):
   - **E77.5a Module seam and session split**: `AppModule` and `MarketPart`
     (`core:modules.py`), `Session` and the three parts, liveness and clocks per module,
     routers, hello, frames, quotes and health from the modules, the raw tap and trade
     path through the parts, and `TRADEDISHA_APP`. The boundary test's known crossings are
     gone. *Status:* done (`0bab8f1`; plan.md "Milestone E77.5a").
   - **E77.5b Replay per module**: each part names its table (`MarketPart.table`), the
     replay plays the loaded markets' tables and takes its day from the first market's,
     the bullion app replays `bullion_ticks` without `replay_bullion`, and a replay plays
     the recorded `CT|` spot ticks (the owner's call). *Status:* done (`4fe3208`; plan.md
     "Milestone E77.5b").
   - **E77.5c Settings per package**: a settings model per package on core's, one
     composed class per app (the owner's call, in place of core plus a dict), layered
     `.env`, `TRADEDISHA_HOME`, unread keys logged, generated `.env.example`; macro's own
     `currency_holidays_file`; `replay_bullion` core's, `ctrader_symbols` bullion's.
     *Status:* done (`4d0bd31`; plan.md "Milestone E77.5c").
   - **E77.5d Logging and latency per app**: `app` and `pkg` on every line, a file per app
     (the old file the full app's history), the startup line, levels per package, secrets
     masked, latency hops declared per market and connector. `feed_events.source`/`app`,
     the app on `latency_samples` and `schema_versions` in the startup line move to E77.7
     (migrations); the drawer's package filter and "All apps" to E77.9. *Status:* done
     (`72a8913`; plan.md "Milestone E77.5d").
6. **E77.6 Parameters split**, in two steps (the owner's call, 17/12/2026):
   - **E77.6a Parameter sections per module**: sections per module (`AppModule.params`),
     typed projections, unknown sections preserved, seed TOMLs per section, and guide,
     schema and factors assembled from the modules. `paper` moves to nse. `trend` and the
     macro fields go per market, field by field (see "Bias and signal engines"), through
     the `split per market` version. *Demo:* the Config drawer shows Trend under NIFTY and
     under bullion; a bullion-only save leaves NSE's sections intact; a replay scores the
     same signals before and after. *Status:* done (`48b7446`; plan.md "Milestone
     E77.6a").
   - **E77.6b Revert per app and the filtered Versions list** (decision 12): a restore in
     an app restores only its markets' sections, core's only when "also restore shared
     settings" is ticked; the Versions tab lists the versions that changed a loaded
     section, with "Show all". *Status:* done (`4c562c5`; plan.md "Milestone E77.6b").
7. **E77.7 Database per module, cleanup per app.**
   - `schema_versions`, the baselines, adoption of existing databases, the
     schema-equivalence test, the two unused tables dropped, and the legacy chain retired.
   - `tick_owners` and `prune_marks`; `feed_events.source` and `app`; event kinds per
     package; the app on each `latency_samples` row and `schema_versions` in the startup
     line (moved here from E77.5d).
   - The per-store usage and prune API, the last-owner rule, and instrument-file cleanup.
   - The bank's plain rows for the other market.

   *Demo:* `live.sqlite` (a copy) opens unchanged. A fresh bullion-only database has no
   NSE tables. A bullion-only prune leaves NSE ticks and macro's gold ticks in place. A
   full prune matches today's.

   Built in three steps, each checked and committed on its own (the owner's call,
   18/12/2026):
   - **E77.7a Schema per package**: `schema_versions`, a `Schema` per package found
     through the `tradedisha.schemas` entry points, the baselines, adoption of a database
     at 18, refusal of any other unversioned one (the owner's call), the two unused tables
     dropped, the legacy chain retired behind the equivalence test, and `schema_versions`
     in the startup line. *Status:* done (`71b6d36`; plan.md "Milestone E77.7a").
   - **E77.7b Feed events and latency per package**: `feed_events.source` and `app`,
     event kinds declared per package, the app on each `latency_samples` row.
     *Status:* done (`456b535`; plan.md "Milestone E77.7b").
   - **E77.7c Cleanup per app**: `tick_owners` and `prune_marks`, the per-store usage and
     prune API with the last-owner rule, instrument-file cleanup, the Storage tab's list of
     stores, and the bank's plain rows for the other market (backend). *Status:* done
     (`921d048`; plan.md "Milestone E77.7c").
8. **E77.8 App gates.**
   - The testsupport package.
   - The backend half of the lean app gates in `make check` (decision 14): the per-app
     environments, mypy against installed packages only, test collection and the smoke
     test.

   *Demo:* `.venv-bullion` has no `tradedisha.nse`, and its gate is green.
   *Status:* done (`d149747`; plan.md "Milestone E77.8").
9. **E77.9 Frontend modules**, in three steps (the owner's call, 18/12/2026), each with
   its own commit:
   - **E77.9a Seams in place, files not moved.** `FrontendModule` and
     `FrontendConnector` (`lib/modules.ts`), the full app's registry (`lib/registry.ts`),
     a store per module, the frame registry, the types split per module, and `App`,
     `Live` and the shared files reading the registry. The full app's behaviour is
     unchanged; the bullion app's page opens on its first metal, with no NSE entry on the
     strip. *Status:* done (`be03e41`; plan.md "Milestone E77.9a").
   - **E77.9b The move, the boundaries and the per-app builds.** The core / modules /
     connectors / apps layout, the ESLint boundaries, the app alias and `flavourGuard`,
     the app list test, the frontend half of the app gates, and the latency overlay's
     rows for the loaded markets only. *Status:* done (`f209788`; plan.md
     "Milestone E77.9b").
   - **E77.9c Views across apps.** The Logs drawer's package filter and "All apps"
     switch, and the bank's plain rows. *Status:* done (`c9a5111`; plan.md
     "Milestone E77.9c").

   *Demo:* each app's bundle builds and its page shows only its tabs.
10. **E77.10 Bundles and the home folder (local only).**
    - `make build|start APP=…` and the `dist/` layout, pinned to the repo's lock.
    - The home folder, `run.sh` and the generated README.
    - The health app field and the mismatch banner.
    - plan.md's E77 milestones (an entry per milestone, as built).

    *Demo:* the bullion bundle, copied out of the repo, runs on a fresh home folder;
    an upgrade keeps the home's data and config edits.

    **Not planned for now** (owner, 18/12/2026: everything stays local): the Linux
    server, `run.sh install-service` (systemd) and `install-proxy` (Caddy), the server's
    Upstox API app, the two machines streaming for a full day, and the cTrader
    two-session check. A password at the proxy was offered and declined (decision 15
    stands).

    *Status:* done (`b7e4ff6`; plan.md "Milestone E77.10").
11. **E77.11 Docs rewrite** (see "Docs"), in this order:
    1. intent.md is brought up to date with E77 as built (it was rewritten in the docs
       baseline).
    2. spec.md is reorganised into parts and renumbered, every citation is rewritten,
       and `test_spec_citations` is added.
    3. signal.md, developer.md, dd.md, README and CLAUDE.md are rewritten.
    4. The notes go into plan.md, `tdv2.md` and `bias_research.md`,
       and `strike_ladder_analysis.md` gets its new paths.

    *Demo:* both doc tests are green, and the Config drawer's help links open the right
    sections. The owner gets a list of every requirement changed in intent.md.

    In four steps (the owner's call, 18/12/2026), each with its own commit: **11a**
    intent.md; **11b** spec.md in parts, renumbered, with `test_spec_citations`; **11c**
    signal.md, developer.md and dd.md; **11d** README, CLAUDE.md and the closing notes.
    *Status:* 11a done (`d1b375e`); 11b done (`8a0aace`; plan.md "Milestone E77.11b"); 11c done (`926a120`; plan.md "Milestone E77.11c"); 11d done (`cc3550c`; plan.md "Milestone E77.11d"). Enhancement 77 is complete.

## Builder's calls (stated so the owner can correct them)

- **Namespace and modules.**
  - Packages are namespace packages under `tradedisha.*`, so imports stay readable.
  - App packages define the apps. This replaces a separate `flavours.toml` and a
    `TRADEDISHA_MODULES` list, and gives one definition per app, checked against its
    dependencies.
- **The code moves once**, in E77.2, straight into `packages/`. There is no intermediate
  layout.
- **Database.**
  - The legacy migration chain is retired behind a schema-equivalence test, rather than
    kept in core, because it creates NSE tables. The test compares the baselines with
    `apps/full/tests/fixtures/legacy_018.sql`, the chain's schema generated once.
  - `user_version` is frozen at 18, so an older build can still open a new file.
  - Schemas are found through their own entry-point group (`tradedisha.schemas`), not the
    module declarations, so a test or tool opens a database without loading the markets.
  - `bullion_ticks` keeps its name and sits in core, because it also holds the macro (and
    old `US|`) ticks.
  - `app_state` and `instruments` are dropped, after they are checked to be empty.
- **Boundaries.** They are enforced by tests and ESLint, with no new dependency.
- **Connectors.** They are separate packages, not part of a market. Capabilities cover
  only what is used today, plus history for research.
- **Shared parameters.** Core's sections (`hints`, `bank`, `news`) are shared by the apps
  on a machine. A restore leaves them alone unless the owner asks.
- **Trend split.** The trend settings are split per market, not per contract.
- **Cleanup.**
  - Data cleanup uses per-row owners and "the last owner lets go".
  - Instrument files are deleted with the last ticks of their day. That is new: today
    they are kept for ever.
- **Logs.** There is one log file per app.
- **Feed events (E77.7b).**
  - A row's source is the package it was written for, not only the module that ran the
    write: the session writes a re-centre or a gap's backfill under the market that asked.
  - Event kinds are read from every installed package, not only the app's, so "All apps"
    still pairs and names another app's events.
  - Core's migration gives the old rows their package (one-time data from before the
    packages); a package's own file would not run in an app without that package.
- **Cleanup (E77.7c).**
  - Ticks recorded before owners were get owners by segment alone (the owner's call,
    18/12/2026): every MCX key counts as both macro's and bullion's, so an old MCX row goes
    once both have let go. No day's MCX file is read.
  - Prune marks are per store, not per market: bullion has two stores, and pruning its spot
    prices must not let go of its MCX ticks.
  - Owners are recorded for `bullion_ticks` only; `ticks` is nse's alone. A day with no
    owner rows goes with any pruned store that holds its key; an owner whose package is not
    installed never lets go.
  - Instrument files go only for days the prune emptied, and never on the synthetic feed:
    the synthetic and live databases share `data/`.
  - The usage figures are counted on a read-only connection in a worker thread (about 3 s
    on live.sqlite), so the feed's writes never wait for them.
  - A prune deletes day by day in time order through the `ts` index, not key by key (one
    key's rows are spread over its day: about nine times slower).
  - The bank's `own` flag is the backend half; the page shows those rows plain (E77.9c).
- **App gates (E77.8).**
  - `tradedisha-testsupport` depends on core alone. `app.py` and `apps.py` are core only;
    each market's or connector's helpers are in a module of their own that imports it
    (`nse.py`, `bullion.py`, `macro.py`, ...); `FullSettings` and `full_params` are the
    full app's (`settings.py`).
  - The gate's `mypy_path` is the app's own sources (the installed set;
    `explicit_package_bases` needs them to name the modules), not nothing: an absent
    package still resolves nowhere.
  - mypy silences errors in a folder an editable install names, testsupport's source
    among them, so the gate lists as files the testsupport modules the app's tests reach
    (an AST walk of their imports). Helpers no test of the app reaches are left to the full
    gates.
  - The smoke test's check that no left-out package is loaded is skipped where one is
    installed, so it runs in the gate only.
  - The gate runner is `tradedisha.testsupport.gate`, linted and typed by the full gates;
    the lean apps' pyprojects carry the gate's dev group (no ruff: lint runs once).
- **Frontend seams (E77.9a).**
  - One Zustand store per module (core's `useMarketStore`, `useNseStore`,
    `useBullionStore`), not slices of one store: they type cleanly when the module list is
    chosen at build time, and a bullion bundle never imports NSE's store.
  - A module contributes components (rendered by core, keyed by the module's name), pure
    functions, and `Reader`s over its own store (`lib/reader.ts`, read through
    `useSyncExternalStore`). Core never calls a module's hook in a loop, so the hook order
    stays fixed when the focus moves between markets.
  - The bundle's list is filtered at run time by `health.modules`, so the full bundle
    against a bullion backend shows bullion and macro only. Before the first health (no
    list yet) every module counts as loaded.
  - The tabs are core's (`tabs`, by module): each module sets its own, and one rule picks
    the first offered tab when the open one is no longer offered. During a hello every
    module sets its tabs first and the rule runs once after, so a metal tab survives a
    reconnect.
  - A name no market claims (any index) is NSE's (`rest`), as the backend has it.
  - The factor labels and help text stay in core: they are display text for the Factors
    tab, and the scopes come from the modules.
  - Connectors are not filtered at run time (the health lists none): the nse app's page
    shows the cTrader entry until E77.9b's per-app bundle drops it.
  - Macro has no frames and no types file of its own yet; its module only says it is
    loaded.
- **Frontend layout and builds (E77.9b).**
  - `App` takes its app as a prop (`<App app={APP}/>`); only `main.tsx` imports
    `@app/modules`. Core then never needs the alias, and each app's page is tested in the
    one Vitest run (`apps/<app>.test.tsx`), not by rerunning the App tests with the alias
    switched. The gate's build, through the guard, proves what each bundle holds.
  - The boundaries are a local ESLint rule (`boundaries/folders` in `eslint.config.js`),
    not `no-restricted-imports`: that rule matches the import string, and an import between
    sibling modules (`'../bullion/store'` from `modules/nse`) never names `modules/`. The
    local rule resolves each import's path and checks it against the table. No new
    dependency.
  - Core's tests may import the full app's list (`apps/full`) and its test support
    (`apps/test`: `resetStores`, `WithModules`), never a module's file. A test of one
    module lives in it; a test across markets (the whole page, the hello across modules,
    the full rates strip and tickers) is the full app's, in `apps/`, as the backend's
    `apps/full/tests`.
  - `flavourGuard` takes the folders an app may bundle from what its `apps/<app>.ts`
    imports, so the list is written once.
  - The app list test reads the backend's declarations as text through Vite's `?raw`;
    Vitest alone may read `backend/apps` (`server.fs.allow`).
  - Six files both markets use but core does not (`Facts`, `TabTickers`, `TradeTicket`,
    `tickers`, `useFlash`, `useTicket`) stay in core as shared parts.
  - cTrader's REST calls and types and Upstox's logout moved to their connectors; the
    health's `auth` and `ctrader` fields stay core's, as in core's backend schema.
  - The factor names and help text and the latency overlay's labels stay in core: they
    are display text, and the Trades and Bank pages read stored evidence of any market
    (retired factors included) with them. The overlay already shows only the hops
    `/api/metrics` lists (E77.5d), so the loaded markets' rows alone.
  - The CSS is the same for every app: Tailwind scans all of `src` for class names. Class
    names only, no code.
- **Views across apps (E77.9c).**
  - One "All apps" switch for the Logs drawer, shown in both tabs and held by the drawer,
    so it holds across the tabs; it is off each time the drawer opens (not remembered),
    so the drawer always opens on this app's own.
  - The package filter lists the app's own packages in its order (`core`, its markets,
    its connectors: `App` passes the names through the Tools menu, so core never reads
    an app file), then any other package seen in an answer since the drawer opened (a
    library, another app's), sorted. No package list is asked of the server.
  - The app column shows only with All apps: without it every row is this app's.
  - A plain bank row keeps its contract, side and money as any other row and loses only
    its link to the Trades page, which holds only this app's markets; its title says the
    detail is in that app. The Bank page has no chart link of its own to hide.
- **Env names.** They are kept as they are (no `TRADEDISHA_NSE_` prefix).
- **Bundles and deployment.**
  - A bundle is code only, and the state lives in a home folder (`~/tradedisha` by
    default), so upgrades and app switches keep the data.
  - Bundles are pinned to the repo's lock.
  - On a server the app stays on `127.0.0.1` behind Caddy (HTTPS on the server's
    domain), with systemd, and is opened over the public internet; there is no sign-in
    for now (decision 15).
  - The server gets a second Upstox API app, with its redirect on the server's domain.
    (The server items are not planned for now: owner, 18/12/2026.)
- **Bundles, as built (E77.10).**
  - The bundle's `config/` is what the app reads, listed by
    `core:tools/config_files.py` from its parameter sections' seeds and its settings'
    file paths, not a copy of whole package folders. Macro reads
    `config/nse/nse-holidays.txt` as the currency futures' calendar, so the bullion
    bundle carries that one NSE file (moving it would strand every home's edited copy).
  - The bundle's `pyproject.toml` names every `tradedisha-*` package as a dependency with
    its wheel as the source, and the libraries as `constraint-dependencies` from `uv
    export` (markers kept). On first run `uv sync` writes the bundle's own `uv.lock`.
  - `run.sh` sets `TRADEDISHA_APP` itself, so a home's `.env` cannot start another app
    from a bundle that does not hold it.
  - `make start` runs `scripts/build.sh --run`: the bundle, with the repo as its home
    (`TRADEDISHA_HOME` when set). `make dev` and `make backend` still run the workspace.
  - Health's `app` is the app's name; a page for another app shows an error banner
    after a lost connection and before the server's banner. Only development can show
    it: a bundle serves its own page.
  - One app per host at a time is documented in the bundle's README, not enforced.
- **Synthetic.** A key contributed by two universes has one source: the market that
  trades it (bullion for GOLD and SILVER) when loaded.
- **Macro split.** Fields read by both markets are copied; fields read by one market move
  to it, the world-vote settings into bullion's own section.
- **Parameters (E77.6a).**
  - Each market's section has its own `macro` group (NIFTY's with crude, gold and the GIFT
    gap; the metals' with the window, the age limit and USD/INR), and the world vote's two
    fields sit in bullion's own `bullion` group.
  - Core's shared code takes only what it needs: `aggregate()` the market's group weights
    and neutral band (`effective_group_weights` moves to nse, `bullion_weights` to
    bullion); the paper rules and manager are generic over the market's section, with the
    hints passed apart (`index_rules` in nse, `bullion_rules` in bullion); the bank reads
    core's `bank` group; each chart draws its lines with its own market's trend; the macro
    view takes the reading market's age limit.
  - A group named as its section (bullion's `bullion`) is headed by the section alone,
    "Bullion".
  - The score tool's `--params` is a NIFTY file (`config/nse/params.toml` by default), and
    the research tool's `--set group.name=value` names a field of NIFTY's section.
  - The flat-version conversion is tested against a whole version dumped from the build
    before the split (`apps/full/tests/fixtures/flat_params.json`).
- **Docs.**
  - intent.md is laid out by part (the apps, every app, NSE, bullion) in the docs
    baseline, so E77.11 need not restructure it again.
  - plan.md's earlier milestones stay as history.
  - Bundles carry a generated README, not the design docs.
  - spec.md is renumbered once, in E77.11.

## Review notes

**Checked against the code (16/12/2026):**
- Headlines' stock keys come from `config/news-stocks.txt`. So the bullion app needs no
  NSE instrument file for them.
- Macro and bullion pick the gold and silver near futures with the same
  `resolve_commodity_months`, so moving the gold price into macro keeps the same contract.
- Each app opens exactly one Upstox socket (`market/session.py`, `UpstoxProvider`).
- `paper` is NIFTY-only (lots, cost, 15:15 square-off). Bullion's are in `bullion`.
- `api/signals.py`, `research/history.py` and `tools/research.py` cross the planned
  boundaries. E77.1 fixes them.
- **Crossings left after E77.1** (found while building it; E77.2's boundary test lists them
  as known until E77.5 closes them through the module seam):
  - `api/trade_path.py` (core) imports bullion's `family`, for a metal's spot symbol, and
    tells the tick table by `engine/paper.py:METALS`;
  - `engine/paper.py` (core) keeps the `METALS` set that splits index and bullion rules,
    and the API's `SignalPart`s (`api/nse_signals.py`, `api/bullion_signals.py`) own a
    signal by it;
  - `tools/research.py` (nse) reads bullion's `CONTRACTS` / `contracts_from` for the
    metals' recorded minutes (`factors --live --index GOLD`);
  - `api/ws.py`, `api/health.py` and `market/session.py` still hold both markets, as
    planned for E77.5.
  - All closed in E77.5a: the trade path asks the part that owns a trade, the signal
    parts come from the modules, research asks the bullion module for a metal's contracts
    (`near_symbol`, `symbol_keys`), and the hub, health and session are generic.
- **Found while building E77.4:**
  - A replay never plays the recorded `CT|` spot ticks: the replay stream plays only the
    keys subscribed, and the spot keys never were, so the world vote is empty in every
    replay. Kept as it was (replays match); E77.5's replay per module is the place to
    decide whether a bullion replay should play them. Decided in E77.5b: it plays them.
  - The stand-ins bind `exchange_feed` alone. The spot role is bound only on the live feed
    (or by `Session.bind_spot`), so restarting it can never restart a replay or the
    synthetic walk.
  - A connection's upkeep runs before its stream opens, so a cTrader token due for
    refresh is refreshed before the first socket, as the session did before.
- **Found while building E77.5b:** a flat-out replay is not always repeatable for the
  bullion options votes. One of three runs of 16/12 on the same code moved GOLD's and
  GOLDM's `option_walls` reading at 20:40 instead of 21:10 (four bias rows); the other two
  matched the earlier dumps. The likely cause: the housekeeping runs every half second of
  wall-clock time, so where it falls in a flat-out stream of ticks, and so which minute an
  option's OI lands in, can depend on how fast the replay runs. Recorded, not changed.
- **Found while building E77.5d:** cTrader's token refresh sends the client secret and
  the refresh token as URL parameters, and httpx logs every request URL at INFO, so the
  next automatic refresh would have written both into the log file (none had yet). The
  redaction in core's log now masks them, with a test against the fake token endpoint.
- **Seen in E77.5b's bullion-app check, for E77.9:** the bullion app's page starts focused
  on NIFTY ("Waiting for instruments…" until an MCX tab is picked), and its rates strip
  keeps empty NIFTY and SENSEX entries. Fixed in E77.9a (the run-time filter and the
  first-tab rule; an App test checks).

**Risks:**
- **Behaviour drift in the session split** (E77.5) is the biggest risk.
  - The session tests (`market/test_session_*`, `test_ws`, `test_hello_brief`,
    `test_session_renewal`, the bullion replay tests) keep their meaning and stay green.
  - The order in which consumers subscribe to the tick bus is kept explicit
    (`test_session_order`).
  - The synthetic MCX feed (E77.3) gives the split a bullion test at any hour.
- **Shared-database safety.** Unknown sections are preserved, revert is per app, the
  baselines are idempotent, and the bank and trades are core tables. Opening a copy of
  `live.sqlite` with each app in turn loses nothing.
- **Tests in separate environments.**
  - Module-specific support moves out of `tests/support`, for example
    `support/bullion.py` goes to bullion's tests.
  - Pytest uses `--import-mode=importlib`.
- **mypy over a namespace workspace.** In the full workspace, mypy may list each
  `packages/*/src`, with `explicit_package_bases`. An app gate must not: its mypy sees
  only that app's sources and the installed packages, so a stray import of an absent
  package fails (see Checks).
- **The Upstox calls behind protocols** (E77.4).
  - The tests that fake Upstox with `httpx.MockTransport` move to the upstox connector
    unchanged.
  - The markets' tests get small fake capabilities.
- **Two machines on one Upstox account.** They sit at the 2-socket limit, and token
  independence is unverified. Hence the second API app (with its own redirect on the
  server's domain), and a full-day check, once a server is planned (not for now).
- **No sign-in on a public server** (decision 15). Anyone with the address can use the
  page (see Deploying an app); it cannot place a real order or read a token. Adding a
  sign-in later is a core change.
- **A plain `uv sync` in the workspace.** Without the root `dev` group naming the app
  packages, it would uninstall every member. E77.2's demo includes a fresh clone, a plain
  `uv sync`, and `make check`.
- **Bundles on Linux.** The lock is universal and the packages are pure Python. Proving
  it on a Linux host waits for the server, which is not planned for now.
- **The intent.md rewrite** could change a requirement silently. Every statement is
  checked against the built app and its enhancement, each correction is listed for the
  owner, and the old text stays in git.
- **Renumbering spec.md** could break help links. `test_spec_citations` covers code and
  docs alike.
- **Size.** Twelve milestones (E77.0–E77.11) touch most files. Each is shippable, so the
  work can pause after any one with a working app.

## Verification

- **Each milestone:** `make check` (with the app gates from E77.8 on), then an end-to-end
  test if the owner asks for one.
- **End state:**
  1. **Bundle contents.** `make build APP=bullion`: `MANIFEST` lists core, upstox, ctrader,
     macro, bullion and the bullion app package. `unzip -l` shows no `tradedisha/nse`.
     `flavourGuard` passed, and `web/assets` holds no NSE component.
  2. **The bullion app on synthetic.** The MCX tabs, bias, signals, and a paper trade that
     opens and closes.
     - `/api/health` shows app `bullion` and modules `core, macro, bullion`.
     - `/api/chain` returns 404.
     - `sys.modules` never holds `tradedisha.nse`.
  3. **The other apps.** The same for `APP=nse` (NIFTY tabs, chain, flow, no MCX,
     no cTrader), and `APP=full` matches today's app.
  4. **Bullion on live.** The Upstox subscribe list holds only `MCX_FO|` and `NCD_FO|`
     keys. `data/` keeps only the small `ncd-instruments-<day>` file, and cTrader
     connects.
  5. **Replay.** A recorded day replayed in full and in bullion gives the same bullion
     signals.
  6. **One database, several apps.** A copy of `live.sqlite` is opened with each app in
     turn.
     - Parameters, trades and the bank are intact.
     - A bullion restore leaves NSE's sections alone.
     - The bank's balance adds up in every app.
  7. **Cleanup** (on that copy).
     - The bullion app lists the MCX, spot and macro stores, and no NSE ticks.
     - Pruning there leaves `ticks` alone and keeps macro's gold ticks.
     - Pruning macro in the nse app then removes them.
     - An MCX file goes only with its day's last MCX tick.
  8. **Logging.**
     - A bullion run writes only `tradedisha-bullion.log`, and every line has
       `"app":"bullion"` and a `pkg` that is never `nse`.
     - The startup line lists the packages, bindings and home folder.
     - Feed events show no NSE gaps until "All apps" is on.
     - `TRADEDISHA_LOG_LEVELS={"upstox":"DEBUG"}` makes only the upstox lines verbose.
  9. **Config.**
     - The bullion Config drawer shows only core's, macro's and bullion's sections.
     - `dist/bullion/config/` has no NSE `params.toml` (only macro's `nse-holidays.txt`),
       and its `.env.example` has no NSE keys.
     - `.env.bullion` overrides `.env` for bullion only.
     - A leftover NSE key is named in the startup warning.
  10. **Deployment** (not planned for now, except the upgrade, checked on the Mac in
      E77.10).
      - The bullion bundle runs under systemd on a UTC Linux host, and its market times
        and cut-offs are IST.
      - It is opened over HTTPS from another network, and the Upstox login completes
        through the public redirect.
      - An upgrade (a new bundle) keeps the home folder's data and config edits.
      - With the nse app on the Mac at the same time, both sockets stay up and both
        tokens stay valid for the whole day; the server's login returns to the server
        and not to the Mac's app.
  11. **Docs.**
      - `test_doc_paths` and `test_spec_citations` are green.
      - intent.md has "The apps" and no BANK NIFTY, and enhancements.md numbering is at
        78.
      - Following developer.md §1 opens real files in data-flow order.
