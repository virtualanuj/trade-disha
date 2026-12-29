# Changelog

All notable changes to TradeDisha are recorded here, newest release first.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and
releases are numbered in the style of [Semantic Versioning](https://semver.org/). Each
release is the git tag `release-X.Y.Z`. Dates are ISO (YYYY-MM-DD). How each piece was
built, milestone by milestone, is in [docs/plan.md](docs/plan.md).

No release places a real order: there is no order code in TradeDisha.

## [Unreleased]

### Added

- Admin → Latency is a pane like the others: per market, the three budgeted hops added up against
  250 ms with how it stands, then each hop with a bar against its budget, over the last minute or
  the last 15. The small overlay stays, with `?debug=1` in the address.

- A failed move of earlier days raises an alert: a number on the Admin button, and in the new Admin →
  Ops what happened, what to do (make space on a full disk, for one) and when it is tried again. Ops also says when a move went well and what it
  moved.

- Admin → Storage, a pane for everything on disk: your data, the app's own files (the app itself,
  instrument files, logs) and the other files in the data folder, adding up to the total, the disk's free space, the ticks recorded, and deleting
  old ticks. The Data pane showed the recorded file and the earlier days alone.
- NIFTY's Spot and Fut cards say what their prices are in the pre-open (an estimate, the expected open,
  the auction's price) and the gap on yesterday's close, with GIFT Nifty's overnight move; until 09:45
  they show how the day opened.

- `make release` puts a commit on the live app in seconds and `make rollback` takes it back; the live
  app has a home of its own (`~/apps/tradedisha`) and a launchd service (docs/deploy.md, Part 5).
  `make try` runs a change from source on a recorded day, with nothing built.
- An open page reloads itself after a release.
- Admin → App says which app runs, its version and what the last five updates brought, with the
  changelog. Where the app is set up for it (docs/deploy.md, Part 5), "Update" shows on the Admin
  button when new commits are on GitHub, Upgrade installs them and Roll back returns to the release
  before; both ask first while a market is open.

### Changed

- The shares' tab is "Equity", under NSE beside NIFTY, in place of a group of its own. The NSE label
  hides or shows both.
- The app refuses to open a database that a later build has upgraded.
- Admin → Data is Admin → Live Feeds, with the live prices alone; its own tab is `#feeds` (`#data`
  still opens it).
- A move that fails is tried again every 30 minutes until it succeeds, not the next day.
- The app looks for the day's move every 5 minutes instead of every 20 seconds, so it starts up to 5
  minutes after its time, or after the app's start.

- A backup of the books put back without the recorded file beside it (a lost disk) starts the app: the
  recorded tables are made again, empty. It stopped at "no such table" before.
- `make try` takes `FROM=11:00` (the hours before are replayed flat out) and `BOOKS=1` (your trades,
  bank, signals and parameters, without a login). `LIVE=1` runs beside the live app on its prices, read
  from what it records, with no connection or login of its own. A replayed day has its shares too, unless
  `REPLAY_SHARES=0`. A change to the Python code during a replay plays
  the day again from a clean start; its signals and trades were there twice before.

**Speed**

- The app starts sooner after a busy day: the day's chart bars are read beside the feed instead of
  before it, each market's earlier candles are fetched together, and the log says how long each
  step of a start took.
- The page loads less before it shows: it is sent compressed, the browser keeps its files between
  visits, and the drawers, the Trade page, the ticket and a trade's chart are fetched after the
  dashboard or at their first use (the dashboard's own code went from 356 kB to 247 kB).
- Prices that arrive between two screen refreshes are drawn together, and a row whose values did
  not change is not drawn again.
- The app does less at each tick, which matters most in NSE's hours with the shares on: a chart
  bar's lines carry on from the bar before instead of being worked out over the whole day. A
  recorded morning replayed flat out takes 72 s of processor time in place of 135 s.

## [2.1.1] - 2026-12-28

Earlier days' market data kept in a tenth of the disk, the books in a file of their own and
backed up, a disclaimer to accept each day, a sign-in for a server, and trades that open and
close when a broker's would. NIFTY's premium votes changed, so its signals do not compare
exactly with the recorded days before (see Changed).

### Added

**Storage**

- Earlier days take about a tenth of the disk. Once a day the app moves each finished day's ticks
  and bias minutes out of the database into day files beside it (`<name>.days/`), comparing every
  row before the day leaves the database, and reads earlier days from there: a trade's chart, a
  replay, the tools. On nine recorded days, 2.9 GB became 0.26 GB.
- The move runs at 08:00 IST, or at the app's start when that is later. The time is
  `TRADEDISHA_MOVE_MARKET_DATA_TIME` in `.env`, or `storage.move_time` in Admin → Config, which
  wins when it has one. `TRADEDISHA_MOVE_MARKET_DATA=false` keeps every day in the database.
- `make move-market-data` moves every earlier day at once, with the app stopped. Admin → Data
  shows the day files' size as "Earlier days", and deleting old ticks there covers them.

**Disclaimer**

- Once a day the app shows a disclaimer to accept before it can be used: no investment advice, and
  no liability of the author for losses, as far as the law allows. Until then the app shows behind it
  but cannot be used, and the server refuses changes. Recording, signals and open paper trades carry
  on. A second button does not accept and closes the page.
- `make accept` (in a bundle, `./run.sh accept`) accepts it from the command line. A script adds
  `YES=1` (`--yes`).

**Signals**

- An entry ceiling beside the entry threshold, for NIFTY and for the metals: a signal fires only
  with the bias between the two. It is off (1.0) until you set it. A bias above it is listed greyed
  as "over limit" and scored, and cannot be traded.

**Data**

- Admin → Data says beside each broker tick which connection it came on: Upstox, cTrader or
  Coinbase.
- The Data drawer is nearly as wide as the window, and opens in a browser tab of its own from
  "Open in a new tab".

**Licence**

- TradeDisha is under the PolyForm Noncommercial License 1.0.0: free to use, change and share for
  noncommercial purposes, with the author credited. A footer on every page names the author and
  links to the licence.

**Signing in**

- A sign-in with a six-digit code from an authenticator app, off by default
  (`TRADEDISHA_SIGN_IN`). Users are made on the command line (`make user-add NAME=...`), which
  shows the QR code to scan. Every user sees the same trades, bank and Admin.

**Backups**

- The books (trades, the bank, signals, parameters, users, logins) are in a file of their own, and
  the recorded market data in a second, `<name>.recorded.sqlite`.
- The app backs the books up at its start and every hour into `data/backups/`, one file a day,
  14 days kept. `make backup` does it at any time.

### Changed

- Trades open and close when a broker's would. Intraday paper trades are squared off at 15:25 in
  NIFTY and half an hour before MCX closes in gold and silver, no intraday trade opens after
  that, and signals stop then, so every signal shown can be taken. A trade to carry can be opened
  until its contract stops trading; the ticket then offers Carry alone.
- NIFTY's option chain takes its width and re-centring from the parameters `chain.strike_window`
  and `chain.recenter_strikes` in Config, at once and without a restart. The settings
  `TRADEDISHA_STRIKE_WINDOW` and `TRADEDISHA_RECENTER_STRIKES` are gone.
- An app that other machines can reach (`TRADEDISHA_BIND_HOST`) with the sign-in off does not
  start, and the log says why.
- A minute worked out late, catching up after the feed was silent, fires no signal.
- NIFTY's premium votes compare the at-the-money strike with its own earlier price, and the
  future's minute is taken by its time. Signals from this release on do not compare exactly with
  the recorded days before it.
- A trade's result in R is measured against its first stop.
- The bank shows "Unrealised —" while a trade or a share in it has no price.
- A drawer with unsaved changes asks before it closes.
- A market after the first that cannot load is left out, and the app starts without it.
- Deleting ticks in Admin → Data no longer holds up the live prices.

### Fixed

- In the bullion-only app, the 10 s and 30 s charts did not follow the price until the app was restarted.
- Another website open in the same browser could read the app's live data and trades, and close a paper
  trade. The app now answers only its own page.
- A split or bonus heard of late divided a target and stop the trader had set since its day a
  second time, and a dividend heard of after a later split was paid on too many shares.
- A write to the database that failed could leave a trade or a holding on the page that was not
  in the database.
- Two restarts of a price stream at once left one stream open and unwatched.
- One unreadable line in the US releases file dropped every release's pause. The others now
  count, and the MCX tabs name the line.
- A cTrader token that was refused was refreshed without end, and a forgotten one stayed in the
  database.
- A research day rebuilt a second time kept the first run's ticks.

### Upgrading from 2.1.0

- NIFTY's square-off keeps the time you saved (`paper.square_off_time`, 15:45 unless changed), so
  its intraday day ends at 15:40. Save 15:25 in Config to follow the broker's time. Bullion needs
  nothing: `bullion.square_off_before_close` (30 minutes) applies at once.
- `trade.settlement.square_off_before_close` is gone; each market has its own.
- The option chain now follows `chain.strike_window` in Config, 8 unless you saved another value,
  where it ran at 10 (`TRADEDISHA_STRIKE_WINDOW`). To keep 10 strikes either side, save 10.
- The database is brought up to date at the first start. Its recordings, signals and trades
  are kept.
- A script that changes anything through the API must accept the day's disclaimer first, or it gets a
  403.
- An existing database stays one file, and is not backed up, until you stop the app and run
  `make split` once.
- The first move of an existing database's earlier days happens by itself at 08:00 IST, or at
  the app's start when that is later, with the app running; it took about two minutes for nine
  days. To do it with the app stopped, run `make move-market-data`. A copy of a database is now
  its two files and its `<name>.days/` folder; the day files are not backed up.
- If you open the app through a proxy or a tunnel with the sign-in off, add its address to
  `TRADEDISHA_CORS_ORIGINS`, or the page gets no live prices (README, "Opening the app by another address").

## [2.1.0] - 2026-12-25

NSE's shares: live prices, and buying and selling them on paper. Shares are traded by hand;
they have no signals. NIFTY's and the metals' signals are worked out as before.

### Added

**NSE shares**

- A Shares tab with every F&O stock and any other share you add: live prices, the day's circuit
  limits, the five best buyers and sellers, and a chart by the minute or by the day.
- Paper orders at the market or at a limit, for delivery or intraday. An order fills against the
  five prices shown, so a large one can fill in parts, and it can be changed or withdrawn while it
  waits.
- Holdings and positions with their average price, a target and a stop. Intraday shares are closed
  at 15:20.
- Short selling within the day, bought back at 15:20. What nobody sells back goes to the
  exchange's auction.
- Margin funding (MTF): shares bought with a part of the price borrowed, with daily interest, a
  margin worked out every evening, margin calls, and paying the loan off.
- Dividends, bonuses and splits on their day. Rights and mergers are put right by hand.
- Orders at any hour: at night for the next day's opening auction, in the closing auction for the
  F&O stocks, and at the closing price until 16:00.
- A broker's charges for shares, and settlement on the exchange's and the banks' next working day,
  from the same paper bank.
- A Shares view on the Trade page, and shares in Analytics and the bank statement.

**Apps**

- A fourth app, `shares`, for NSE's shares alone. The full app has them too.
- Several apps run as one from a list with commas: `make start APP=nse,shares`. `full` is already
  every app, so it is refused in a list.

### Upgrading from 2.0.3

- The database is brought up to date at the first start. Its recordings, signals and trades
  are kept.
- Every tick of every share is recorded in the full app: an estimated 1.7 GB a day, 35 GB a month.
  Watch the free space, and delete old "Share ticks" in Admin → Data.

## [2.0.3] - 2026-12-24

Trade analytics, a chart of the expiry week, the option greeks, and world gold and silver
futures. The new evidence and the new signal options start switched off, so signals are
worked out as before, apart from finer target and stop prices (see Changed).

### Added

**Trades**

- An Analytics tab on the Trade page: today first, with its trades, profit or loss and cash,
  then the top gainers and losers, and results by weekday, expiry, entry time and time held.

**NIFTY options**

- A chart of the ten strikes nearest the index over the expiry week, or one day of it, with
  NIFTY's own line if wanted. Its prices are fetched once and stored; Refresh fetches again.
- Gamma, theta, vega and rho are recorded beside delta, for NIFTY's, gold's and silver's
  options.
- An OI / Greeks switch on the option chain, and the option's delta and daily time decay on
  a waiting signal's card.
- Two signal options in Config, both off: `signal.max_decay_pct` holds back a signal whose
  option would lose too much to time, and `signal.level_greeks` works out target and stop
  with gamma and time decay as well as delta.
- What foreign and domestic institutions (FII and DII) did the day before, as two votes in
  the macro group. Both are shown and start switched off.

**Gold and silver**

- World gold and silver futures from Coinbase's public prices, with no login: on the rates
  strip, the top bar, the MCX card and as a chart source.
- The MCX card compares its contract with each world price in rupees, import duty included.
- `bullion.world_price` chooses whether the world-price vote reads spot (the default) or
  the futures.
- A dot beside each gold and silver price: live, slow, not updating, or market shut.

**Screen and calendar**

- The rates strip is in three groups (indices, gold, silver), each hidden or shown by its
  own switch.
- The browser's tab names the current view.
- NSE's and MCX's holidays and special sessions are fetched from Upstox. A line in a holiday
  file still wins for its day.

### Changed

- Targets and stops follow the exchange's smallest price step (₹0.05 for NIFTY options, ₹1
  for MCX gold and silver) instead of the nearest rupee.
- Trades square off at a short day's own close.
- The bank statement's last column reads "Balance", and "Margin used" reads "Margin held".
- `GET /api/paper-trades/summary` replaces `/api/journal/stats`, and `#bank` alone opens the
  bank statement.

### Removed

- The old page address `#journal`.

### Fixed

- NIFTY's implied volatility was read in the wrong unit. The option chain showed 0.1 for
  9.7 %, the `iv_change` factor (switched off) was about 100 times too weak, and a delta
  worked out by the app came out near 0 or 1.
- The bank statement up to a day also listed money arriving at the next midnight.
- MCX's Christmas holiday covers the whole day.

### Upgrading from 2.0.2

- The database is brought up to date at the first start. Its recordings, signals and trades
  are kept.
- On the live feed the app now also connects to Coinbase. Set `TRADEDISHA_METAL_FUTURES=`
  (empty) to leave it out.
- A synthetic day recorded before this release holds NIFTY's implied volatility in the old
  unit and replays it 100 times too high. Live recordings are not affected.

## [2.0.2] - 2026-12-21

### Added

- A choice of Upstox login in Admin → Upstox: the year-long, read-only Analytics Token, or
  the daily login. Switching needs no restart and keeps both. On the token the app starts
  each new day itself from 08:45 IST.
- A banner, and a chip beside Admin, when the token is missing or refused.

### Changed

- The Analytics Token is the default until a choice is made. To stay on the daily login,
  choose it in Admin → Upstox.
- A new database starts with the parameter values the live app runs. An existing database
  keeps its own.

### Removed

- BANKNIFTY's expiry-day points, the last of its parameters.

## [2.0.1] - 2026-12-20

Paper trades are filled, charged and settled as at a broker.

### Added

- Charges on every paper order: brokerage, transaction tax, exchange and SEBI fees, stamp
  duty and GST, listed line by line. The rates are parameters.
- Paper trades can be carried overnight. A carried future is settled every evening, with a
  margin call if the bank falls short, and an option can be held to its expiry. What fell due
  while the app was off is done at the next start.
- `make bench` compares what each app costs to run, and the README lists the system
  requirements.

### Changed

- Paper trades buy at the ask and sell at the bid. Before, they filled at the last price.
- An option is paid for when bought and a future holds its margin. Losses leave the bank at
  once, and what a trade brings in arrives the next working day.
- A trade is squared off at least ten minutes before its contract stops trading.
- An open trade's contract stays on the feed when its strike leaves the option chain.
- The bank is part of the Trade page, and the Tools menu is now Admin.
- Paper trading is a package of its own (`trade`), with its own parameter section. Saved
  parameters are converted once, with no value changed.
- Trades opened before this release keep their flat cost and settle as they did.

### Removed

- The flat-cost parameters, replaced by the charges.

### Fixed

- Each batch of ticks is saved in one commit, which cuts disk writes by more than half.
- A late restart reads only the option ticks it needs, so it is quicker and uses less memory.
- The page no longer freezes or disconnects when prices return after a long silence.
- The trade chart leaves a gap where there were no prices, instead of a line across it.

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

[Unreleased]: https://github.com/virtualanuj/trade-disha/compare/release-2.1.1...HEAD
[2.1.1]: https://github.com/virtualanuj/trade-disha/compare/release-2.1.0...release-2.1.1
[2.1.0]: https://github.com/virtualanuj/trade-disha/compare/release-2.0.3...release-2.1.0
[2.0.3]: https://github.com/virtualanuj/trade-disha/compare/release-2.0.2...release-2.0.3
[2.0.2]: https://github.com/virtualanuj/trade-disha/compare/release-2.0.1...release-2.0.2
[2.0.1]: https://github.com/virtualanuj/trade-disha/compare/release-2.0.0...release-2.0.1
[2.0.0]: https://github.com/virtualanuj/trade-disha/compare/release-1.2.0...release-2.0.0
[1.2.0]: https://github.com/virtualanuj/trade-disha/compare/release-1.1.0...release-1.2.0
[1.1.0]: https://github.com/virtualanuj/trade-disha/compare/release-1.0.0...release-1.1.0
[1.0.0]: https://github.com/virtualanuj/trade-disha/releases/tag/release-1.0.0
