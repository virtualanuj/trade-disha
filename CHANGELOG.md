# Changelog

All notable changes to TradeDisha are recorded here, newest release first.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and
releases are numbered in the style of [Semantic Versioning](https://semver.org/). Each
release is the git tag `release-X.Y.Z`. Dates are ISO (YYYY-MM-DD). How each piece was
built, milestone by milestone, is in [docs/plan.md](docs/plan.md).

No release places a real order: there is no order code in TradeDisha.

## [Unreleased]

## [2.0.0] - 2026-12-18

One codebase, three separately deployable apps. NIFTY and MCX bullion can now run together
or each on its own, and each app is built, configured and shipped with only the code it
needs. How bias and signals are worked out is unchanged. See
[Upgrading from 1.2.0](#upgrading-from-120) before starting it on an existing setup.

### Added

**Apps and bundles**

- Three apps: `full` (NIFTY and the four MCX contracts, the default), `nse` (NIFTY options
  alone) and `bullion` (GOLD, GOLDM, SILVER and SILVERM alone). Pick one with
  `make start APP=nse`, or set `TRADEDISHA_APP`.
- A page for each app, holding only its own markets and connectors. The build fails if
  another app's code gets in.
- Bundles: `make build APP=<app>` writes `dist/<app>/`, a folder that runs on any machine
  with uv through its `run.sh`, with every library pinned.
- A home folder for a machine's settings, config and data (`TRADEDISHA_HOME`; a bundle uses
  `~/tradedisha` by default). Upgrading a bundle leaves the home's data and config edits
  alone.
- A red band on the page when it was built for a different app than the server is running.

**Settings and feeds**

- Settings for one app only, in `.env.<app>` beside `.env`. Keys the app does not read are
  named in the log at start.
- `TRADEDISHA_LOG_LEVEL`, and `TRADEDISHA_LOG_LEVELS` for one package or library.
- `.env.example` is generated from the settings themselves (`make env-example`).
- The synthetic feed carries the MCX contracts, the gold and silver options and the macro
  contracts, so every app runs without a login. `TRADEDISHA_SYNTHETIC_MCX=false` leaves
  NIFTY alone.
- The bullion app replays a recorded MCX day without `TRADEDISHA_REPLAY_BULLION`.

**Logs, data and health**

- The Logs drawer filters by package, and an "All apps" switch shows every app's log and
  feed events in the home.
- Health is reported for each broker connection, and the Feed pill's tooltip says when
  Upstox's limit on sockets has been reached.

**Development**

- `make gate APP=<app>` checks one app with only its own packages installed. `make check`
  runs it for the `nse` and `bullion` apps.
- Tests that enforce the boundaries between packages, and that scan every installed
  connector for an order, position or trade call.

### Changed

- The backend is a uv workspace of packages: `core`, the connectors `upstox` and `ctrader`,
  and the markets `macro`, `nse` and `bullion`. The page is split the same way.
- Markets no longer call a broker directly. Each connector offers its data through a
  connection, so another broker can be added without changing a market.
- Parameters are stored in sections: shared, NSE and bullion. An app edits only its own
  markets' sections and keeps the others as they were.
- A revert restores only the app's own markets, and the shared settings (hints, bank, news)
  only when you tick that box. The Versions tab lists the versions that changed this app's
  settings, with "Show all" for the rest.
- Each package creates and updates its own database tables.
- Tools → Data lists and deletes ticks store by store, for the app's own markets. A tick
  that two markets share goes only when the last of them lets go. A day's instrument files
  go with their exchange's last ticks.
- A bullion replay plays the recorded cTrader spot prices, so the world-price vote reads as
  it did live.
- Each app writes its own log file, `data/logs/tradedisha-<app>.log`, and keeps its own
  latency figures.
- On the Bank page, trades from a market the app does not carry are plain rows, without a
  link to the Trades page.
- `make start` builds the app's bundle and runs it with the repository as its home.
- The documents describe the suite. `docs/spec.md` is in seven parts by package with new
  section numbers (the old-to-new map is in [docs/plan.md](docs/plan.md)), and
  `docs/signal.md` covers NIFTY and bullion in separate parts.

### Removed

- The NSE gold and silver ETFs, GOLDBEES and SILVERBEES, from the feed, the rates strip and
  the Data drawer. Ticks already recorded are kept.
- The settings `TRADEDISHA_BULLION_ETFS` and `TRADEDISHA_PARAMS_PATH`.
- The single `config/params.toml`, replaced by one file per section.
- The migrations that brought databases older than 1.2.0 up to date.

### Security

- Credentials are masked in the log file and the terminal. Before this, refreshing the
  cTrader token could write its client secret and refresh token to the log.

### Upgrading from 1.2.0

1. **Database.** A 1.2.0 database is taken over as it is, with nothing lost. One last opened
   by 1.0.0 or 1.1.0 is refused: start 1.2.0 on it once first.
2. **Config files** moved into a folder per package. Carry your edits over, and correct any
   path you set in `.env`:

   | 1.2.0 | 2.0.0 |
   |---|---|
   | `config/params.toml` | `config/core/params.toml`, `config/nse/params.toml`, `config/bullion/params.toml` |
   | `config/news-stocks.txt` | `config/core/news-stocks.txt` |
   | `config/nse-holidays.txt` | `config/nse/nse-holidays.txt` |
   | `config/mcx-holidays.txt` | `config/macro/mcx-holidays.txt` |
   | `config/us-events.txt` | `config/bullion/us-events.txt` |

3. **Parameters** saved in the app need nothing: older versions are converted to sections.
   The `params.toml` files only seed a new database.
4. **Logs.** The old `data/logs/tradedisha.log` is still shown, as the full app's history,
   and may hold cTrader credentials (see Security). Delete it, and its numbered older
   files, if you share that folder.
5. **One app at a time.** The apps on a machine share its database. Stop one before starting
   another: nothing prevents two running at once, but shared ticks would be recorded twice
   and parameter saves could undo each other.

## [1.2.0] - 2026-12-16

World prices and options evidence for bullion, stops sized from volatility, advice on open
trades, and richer charts. NSE is now NIFTY alone.

### Added

- **Evidence:** spot gold and silver (XAUUSD, XAGUSD) from cTrader as a vote in the bullion
  bias, with the credentials entered in Tools → cTrader. Prices only.
- **Evidence:** MCX options on GOLD and SILVER as a fifth group in the bullion bias
  (put/call ratio change, open-interest walls, IV skew), with an options panel on the MCX
  tabs.
- **Evidence:** an info card on each row with its source, market hours and how fresh it is.
- **Paper trading:** a hint on every open trade, Book profit, Cut loss or Hold, with its
  reason. Advice only: nothing is closed for you.
- **Paper trading:** lots typed on the signal card and on every ticket, and the net profit
  or loss at the target and at the stop.
- **Paper trading:** a chart of each trade from entry to exit, with its levels, hints, the
  underlying and the bias.
- **Charts:** a bias bar along the top, the bias on hover at 1 minute, the bar in progress
  as it forms, London and US session bands on MCX, and a switch between the MCX future and
  the spot price.
- **Option chain:** the next expiry, to view only.
- **Feed:** the minutes missed in an outage are fetched once the feed is back.
- **Tools menu:** holds Config, Data, Logs, cTrader and Latency. The new Data drawer streams
  raw broker ticks; the new Logs drawer reads the new log file and explains feed gaps in
  words.
- **Screen:** the open tab's tickers in the top bar, marked at the day's high or low and on
  fast moves; each exchange's tabs can be hidden.
- **Research:** a tool that measures how well each part of NIFTY's bias predicts
  ([docs/bias_research.md](docs/bias_research.md)). It changes nothing in the app.

### Changed

- Target and stop are sized from the 1-minute ATR by default, in place of fixed percentages.
  Index options keep their index-point targets on expiry day.
- Bullion's open-interest and order-flow votes are rebuilt after a restart, instead of
  warming up for up to half an hour.
- Latency is measured per market: NSE, MCX and spot.
- A smaller first message to the page, a more compact price chart, and a gold or silver card
  that spans the main panel.
- Logout is green while logged in. A minimised option chain or headlines panel waits in the
  right-hand strip.

### Removed

- BANK NIFTY, throughout.
- The dollar-index vote: the currency futures behind it trade too rarely. USD/INR stays.
- The BULLION tab under NSE. The gold and silver ETFs stay on the rates strip.
- The "Restore panels" button, and the hover previews on Data and Latency.

### Fixed

- No NSE candles or bias are made after the close, and a login on a later day starts a fresh
  session instead of carrying on yesterday's.
- USD/INR showed no price because a weekly currency future was picked over the monthly one.
- A closed option-chain minute could carry the next minute's first price.
- A failed start is undone, so logging in again does not wire the feed twice.
- The page drops a connection that has gone silent, and charts recover from a failed load.

### Security

- Updated development dependencies with open alerts: filelock, cross-spawn and
  typescript-eslint (with its minimatch). The app itself does not load them.

## [1.1.0] - 2026-12-09

MCX gold and silver join the app with their own signals, a paper bank funds every trade, and
all tuning moves into a versioned Config in the app.

### Added

- **Bullion:** GOLD, GOLDM, SILVER and SILVERM futures, each with its own tab, market view,
  signals (buy or sell the future) and paper trades, on MCX's hours and holidays.
- **Bullion:** evidence from trend, open interest, order flow and the other metal, and a
  pause around hand-listed US data releases.
- **Market view:** macro evidence for both markets (a dollar index, USD/INR, crude, gold),
  and GIFT Nifty's opening gap for NIFTY.
- **Signals:** every index signal is scored by what its option did next, with a scorecard
  and a tool that replays recorded days against trial parameters.
- **Signals:** an order-flow trigger rule that runs in shadow beside the live one, and
  levels that follow the price while a signal waits.
- **Paper trading:** a paper bank (₹25 lakh to start) that blocks money at entry and settles
  at exit, with a statement on the Bank page.
- **Paper trading:** trades opened by hand with no signal, and target and stop changes on an
  open trade.
- **Paper trading:** a Trades page with open and closed trades, each trade's detail, and a
  summary that follows the filters.
- **Config:** every parameter is edited in the app and saved as a numbered, tagged version
  you can revert to. Each factor can be switched off for one index or metal, and each signal
  records the version it fired under.
- **Screen:** panels that resize, minimise and re-order; tabs by exchange; a strip of rates
  including SENSEX and the gold and silver ETFs; sector indices; India VIX and day and
  52-week ranges; headlines for the heaviest index stocks.
- **Charts:** 10 s, 30 s, 1 m and 5 m bars, and net volume.
- **Login:** Logout at any time, and login again without a restart.
- **Maintenance:** `make compact` shrinks an older database file.

### Changed

- The Journal page is now split between Bank (the statement) and Trades (the trades and
  their summary).
- The open-interest build-up vote takes its side from the direction of the premium, with
  the open interest moved as its weight.
- Targets and stops are whole rupees, and a paper trade takes the levels on screen when it
  opens.
- The top bar is regrouped and never scrolls sideways. Dates are shown as DD/MM/YYYY.
- A price tick redraws only the panels that show it.

### Removed

- "Reload config" and its API route. `config/params.toml` now only seeds a new database.

### Fixed

- Opening a signal twice at the same moment could make two paper trades, and a manual close
  could race a target hit.
- The bias could read the previous minute's option chain.
- A late tick could reopen a closed candle, and an outage left gaps in live candles.
- Reasons for "no signal" were a minute behind.
- In a replay, the page measured times against today's clock instead of the recorded day.
- Deleting old ticks never gave space back to the disk.

## [1.0.0] - 2026-11-13

The first release: a localhost assistant for NSE index options (NIFTY and BANK NIFTY) that
reads a live feed, forms a view every minute, recommends an option to buy with its reasons,
and tracks paper trades.

### Added

**Market data**

- The live Upstox feed: a daily login, the day's instruments, and a websocket that
  reconnects and re-subscribes by itself.
- A synthetic feed for use without a login, and replay of any recorded day at a chosen
  speed.
- Index spot and near-month futures, with ticks recorded to SQLite.

**Option chain**

- Live calls and puts around the at-the-money strike: price, change, open interest and its
  change, IV and build-up, with put/call ratio and max pain.
- The window follows the market, re-centring when the at-the-money strike moves.

**Market view**

- One-minute candles with EMA, VWAP and supertrend lines.
- A bullish or bearish bias at each minute close, from nine indicators in three groups:
  trend, open interest and premium.
- The evidence behind it: each indicator's reading, score, weight and contribution.
- Every tunable value in `config/params.toml`, reloaded from the app. An invalid file is
  refused and the values in force are kept.

**Signals**

- A signal to buy the at-the-money call or put when the bias is strong enough, with entry,
  target and stop. On expiry day the levels are index points, converted through delta.
- A signal ends when it lapses, when the bias reverses or when it is traded. New signals
  stop at 15:00, or 13:00 on expiry day.
- The signal card with a countdown and its main reasons, or why there is no signal; markers
  on the chart; and a list of the day's signals.

**Paper trading**

- One click opens a paper trade from a signal at the current price. It closes at its target,
  its stop, the 15:15 square-off or by hand.
- Profit and loss before and after costs, with slippage and the quality of each fill.
- A Journal page with filters, hit rate, average win and loss, and net result, overall and
  per index.

**Reliability**

- A banner that says why the screen is not live (login, feed outage, holiday, market
  closed), with old figures dimmed.
- A start after the open fetches the day's candles and the opening open interest.
- Feed outages are detected and logged, signals stop during one, and fills after one are
  marked.
- A Data panel that shows what is stored and deletes old ticks.

**Running and development**

- `make start` builds the page and serves everything from one process on
  `http://127.0.0.1:8000`.
- Dark and light themes, and a latency overlay (`?debug=1`) that times each step from
  exchange to screen.
- `make check` runs every lint, type and test gate, and a pre-commit hook runs the lint and
  type gates.

### Known limitations

As recorded at release:

- The full-day soak and the manual demo had not been run.
- Fetching the day's earlier data after a late start had not been checked against the live
  Upstox API.

[Unreleased]: https://github.com/virtualanuj/trade-disha/compare/release-2.0.0...HEAD
[2.0.0]: https://github.com/virtualanuj/trade-disha/compare/release-1.2.0...release-2.0.0
[1.2.0]: https://github.com/virtualanuj/trade-disha/compare/release-1.1.0...release-1.2.0
[1.1.0]: https://github.com/virtualanuj/trade-disha/compare/release-1.0.0...release-1.1.0
[1.0.0]: https://github.com/virtualanuj/trade-disha/releases/tag/release-1.0.0
