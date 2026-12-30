# TradeDisha

A personal trading assistant for NSE index options (NIFTY), MCX gold and silver futures, and
NSE's shares. It watches each market live through a broker data feed. For NIFTY and the metals
it forms a bullish/bearish view every minute and recommends a specific trade (a call or put to
buy, a future to buy or sell) with every reason visible. Recommendations can be paper-traded with
one click, and shares are bought and sold by hand on paper, all funded by one paper bank. Real
orders are always placed by the trader in their broker's app: TradeDisha never places an order.

## What it does

The requirements are in [docs/intent.md](docs/intent.md), with enhancements not yet merged
into it in [docs/enhancements.md](docs/enhancements.md); how it was built, milestone by
milestone, is in [docs/plan.md](docs/plan.md).

It comes as four apps from one code base, each with its own page ("The apps" below):

- **full**: NIFTY options, NSE's shares and the four MCX contracts, everything below.
- **nse**: NIFTY options alone: the index's market data, view, signals and scorecard; no MCX
  tab, no cTrader or Coinbase.
- **shares**: NSE's shares alone; needs Upstox only.
- **bullion**: GOLD, GOLDM, SILVER and SILVERM alone, with the world's spot prices from
  cTrader and futures from Coinbase; no NSE tab.

Paper trading, the bank, Config, Live Feeds, Storage and Logs are in all of them, each showing its own
markets; the macro data (USD/INR, crude, gold and silver) runs in each but shares, for the votes
that read it. What follows is the full app.

- **Market data:** the live Upstox feed, on its year-long read-only Analytics Token or a
  daily login; synthetic and replay feeds for testing.
  - NSE: NIFTY's spot, future and option chain around ATM, India VIX, the sector indices,
    SENSEX as a rate, GIFT Nifty for the opening gap, and the day before's FII and DII figures.
    From 09:00 the price cards show the pre-open's expected open and its gap.
  - NSE shares: every F&O stock (218 today) and any other share you put on a watchlist (as many
    watchlists as you like), with live prices, the day's
    circuit limits, the five best buyers and sellers, and a chart by the minute or by the day with
    its average price, moving averages and the day before's high, low and close. The
    list can be ranked: the day's movers, gaps at the open, volume against a usual day's, and the
    shares nearest their 52-week high or low. The open share shows its headlines and its
    dividends, bonuses and splits, those to come first.
  - MCX: the near-month futures of GOLD, SILVER and their minis (GOLDM, SILVERM), and the
    options on GOLD and SILVER. The world spot prices come from cTrader and the world futures
    from Coinbase.
  - The currency futures and crude behind the macro evidence, and headlines for the heaviest
    index stocks.
  - Ticks are recorded and can be replayed. Starting after the open backfills the day, and
    the minutes an outage missed are fetched once the feed is back; no signal fires on
    them. NSE and MCX keep their
    own hours and holidays (fetched from Upstox), and each is judged live on its own ticks.
- **Market view:** a bias each minute, from −1 to +1.
  - NIFTY: price trend, open interest, premium behaviour, and a small share of other markets
    (USD/INR, crude, gold, GIFT Nifty's gap at the open; FII and DII activity, shown but
    switched off at first).
  - Each metal contract: trend, its open-interest build-up, order flow, its metal's MCX
    options (put/call ratio change, the OI walls, IV skew), and USD/INR, the other metal and
    the world price.
  - Every vote is visible, and any factor can be switched off for one index or contract.
- **Signals:** which ATM call or put to buy on NIFTY, or whether to buy or sell a metal's
  future, with entry, target and stop, shown as fired and live while it waits.
  - The levels are on the exchange's tick. The stop is sized from the 1-minute ATR and the
    target is a multiple of it; on expiry day they are index points.
  - A signal fires with the bias inside a range you set for each market: a threshold, and an
    optional ceiling. What the ceiling holds back is recorded and scored, never offered.
  - Every index signal is scored by what its option did next, and an order-flow trigger runs
    in shadow beside the minute-close rule. Bullion signals pause around hand-listed US data
    releases.
- **Paper trading:** opened with one click from a signal, or by hand from a ticket: any
  option in the chain, or a metal's future bought or sold, with the signal rule's target and
  stop or your own, and its lots.
  - It fills at the bid or the ask and pays what a broker and the exchange would charge,
    line by line. One paper bank funds every trade (₹25 lakh to start). An option is paid for
    when bought and a future holds its margin; losses leave at once, and what a trade brings
    in arrives the next working day.
  - It closes at its target, its stop, the square-off or by hand. One you choose to carry is
    held overnight: a future is settled every evening, with a margin call if the bank falls
    short, and an option can be held to its expiry. What fell due while the app was off is
    done when it next starts.
  - While open, its target and stop can be changed, and it carries a hint with its reason:
    Book profit, Cut loss or Hold. Hints are advice only, and every change is kept.
- **Paper trading shares:** bought and sold by hand from the open share, for delivery or intraday,
  at the market or at a limit. There are no signals for shares yet.
  - An order trades only with the five best prices shown, so a large one can fill in parts, and one
    at a circuit limit waits. A waiting order can be changed or withdrawn, and lapses with the day.
  - An order can be placed at any hour. At night it waits for the next day's opening auction, and the
    F&O stocks have the closing auction too, where everyone trades at one price. Until 16:00 shares
    to keep can be bought and sold at the closing price.
  - Charges are a broker's, delivery and intraday apart. Shares and money settle on the next working
    day of the exchange and the banks. The same paper bank pays.
  - What you hold can have a target and a stop. Intraday shares are sold at 15:20.
  - The Equity menu on the top bar has your watchlists, a tab each with its shares' prices and
    Buy and Sell beside them, and your portfolio: every share held now,
    with what each has made, today's move and its part of the whole. Performance shows the
    portfolio's return day by day beside NIFTY 50, from the first evening it is on record.
    The tax report lists a tax year's sales as intraday, short-term and long-term, with
    dividends, and saves them as a CSV; it works out no tax.
  - Intraday, a share can be sold first and bought back. The app buys it back at 15:20; one
    nobody sells back, as at the upper circuit, goes to the exchange's auction at up to 20 % over
    the price.
  - With margin funding (MTF) you pay a part of the price and borrow the rest at interest, for the
    shares on Upstox's list. The margin follows each day's closing price. If the bank cannot give what
    is missing within five trading days, or the loss gets too large, the shares are sold. A loan
    can be paid off at any time.
  - Dividends, bonuses and splits are applied on their day. A price that looks like a split nobody
    has announced pauses the share's stop and sales; rights and mergers you put right by hand.
- **The Trade page:** the bank's balance on top and four views.
  - Trades: open ones live, closed ones by day, each opening to its fills, charges, signal,
    outcome and evidence.
  - Shares: what you hold with its average and gain, the day's intraday shares and orders, and
    earlier days.
  - Analytics: today first, with its trades, profit or loss and cash in and out; then net, hit
    rate, profit factor, R and drawdown for the trades the filters leave, the top gainers and
    losers, and results by weekday, expiry, entry time and time held. Trades opened by hand are
    kept apart from the signals'.
  - Bank statement: every movement of money, with the cash and the balance after it.
  - Every trade has a chart: its price from entry to exit with its levels and hints, the
    underlying alongside, and the market's bias along the top.
- **Screen:** tabs in groups, NSE (NIFTY and Equity, the shares) and MCX (GOLD, GOLDM, SILVER,
  SILVERM), each hidden or shown from its label; panels that resize, minimise and re-order; dark
  and light themes; DD/MM/YYYY dates.
  - The top bar has the market and feed status, the open tab's prices (marked at the day's
    high or low and on a fast 5-minute move), Dashboard and Trade, the Admin menu (Config,
    Live Feeds, Storage, Logs, Latency, Ops, App, Upstox, cTrader) and, on the daily login, Login or Logout. A strip of
    rates runs under it, and a banner says why the screen isn't live.
  - The option chain shows the current or the next expiry, or how a past one closed, with open
    interest or the greeks.
    Its chart button draws the ten middle strikes over the expiry week, or one day of it,
    with NIFTY's own line if wanted; fetched once and stored, with a Refresh button. An MCX
    tab has its metal's options beside the chart, with the support and resistance walls marked.
  - The price chart has 10 s, 30 s, 1 m or 5 m bars with their net volume, the bar in progress
    included, and the bias minute by minute along the top. On an MCX tab it shades the London
    and US sessions and can switch to the metal's spot price or world future.
  - An MCX tab's card compares its contract with the world spot price and the world
    future in rupees, import duty included.
- **Config:** every tunable value is edited in Admin → Config (Parameters, each explained
  with its effect, default and range; Factors; Versions) and saved as a numbered, tagged
  version you can revert to. Each signal records the version it fired under.
- **Disclaimer:** once a day, before the app can be used, it asks you to accept that it is no
  investment advice and that its author is not liable for your losses. Until then the page
  shows behind it but cannot be used, and the server refuses changes; recording, signals and open
  paper trades carry on. If you do not accept, a button closes the page.
- **Signing in:** off on your own machine. For a server, a setting makes the page ask for a name and
  the 6-digit code of an authenticator app, once a day. Users are made on the command line, by
  scanning a QR code.
- **Backups:** the books (trades, the bank, signals, parameters, users) are kept in a small file
  of their own, apart from the recorded ticks, and backed up every hour to a file a day.
- **Storage:** Admin → Storage shows everything on disk: your data (trades and settings, recorded
  data, earlier days, backups), the app's files (the app itself, instrument files, logs) and the other
  files in the data folder, adding up to the total, with the disk's free space. It counts the ticks recorded,
  deletes old ones store by store (each app only its own markets'; a tick two markets share goes when
  the last lets go) and gives the space back to the disk.
- **App and updates:** Admin → App shows which app runs (its markets and connectors), its version,
  what the last five updates brought and the changelog. Where the app is set up for it, the Admin
  button is marked when GitHub has commits the app lacks, and the pane upgrades to them or rolls
  back to the release before on a click, asking first while a market is open. The app keeps running
  on what it had when an update does not build or start.
- **Latency:** Admin → Latency shows how long a price takes from the app taking its tick in to
  the page painting it, per market: the three budgeted hops added up against 250 ms, then each hop
  with its samples, p50, p95, p99 and worst, and a bar against its budget, over the last minute or
  the last 15.
- **Speed:** the page is sent compressed and its files are kept by the browser; the dashboard
  loads first, and the drawers, the Trade page, the ticket and a trade's chart are fetched just
  after it or at their first use. Prices that arrive between two screen refreshes are drawn
  together, and a row that did not change is not drawn again. A start reads the day's chart bars
  beside the feed and logs how long each step took.
- **Live feeds:** Admin → Live Feeds streams the raw data: every broker tick with the connection it
  came on, and every frame the page was sent; in a browser tab of its own for more room.
- **Logs:** the app logs to `data/logs/tradedisha-<app>.log` (rotating, one file per app;
  `TRADEDISHA_LOG_LEVELS` turns one package up, e.g. `{"upstox":"DEBUG"}`) as well as the
  terminal. Admin → Logs shows its warnings and errors with their tracebacks, searchable and
  by package, and the feed's gaps in words; "All apps" shows every app's in the home.

What is still open (spec §31):

- The order-flow trigger goes live only once enough live sessions of shadow scores show it is
  better, and the bullion weights are starting values to be tuned on recorded weeks.
- The FII and DII votes, and the two options that bring time decay and the greeks into NIFTY's
  signals, start switched off until recorded days show they help.
- Shares have not been watched through a live day yet: how fast their ticks fill the disk, the
  auctions on Upstox's feed, and the charges beside a real contract note.
- Running an app on a cloud server, or opening the Mac's from anywhere over Tailscale, is planned
  ([docs/deploy.md](docs/deploy.md)) and not set up.

## Documents

| File | What it is |
|---|---|
| [docs/intent.md](docs/intent.md) | Requirements: purpose, scope, behaviour, qualities. No technical detail. |
| [docs/plan.md](docs/plan.md) | Development plan and build history: the milestones, each ending in a runnable demo. |
| [docs/spec.md](docs/spec.md) | Architecture and detailed design, in eight parts: the suite (packages, apps, bundles, configuration, time), core (paper trading and the share book included), the connectors, macro, NSE, bullion, quality (code standards, testing, security), and shares. Its section numbers are fixed; code cites them. |
| [docs/signal.md](docs/signal.md) | How a signal is worked out, end to end: what the markets share, then Part A for NIFTY and Part B for gold and silver, with worked examples. |
| [docs/enhancements.md](docs/enhancements.md) | Enhancements, the companion to intent.md: each request as it was asked, what was decided and where it was built. Merged into intent.md by hand from time to time and then taken out (git keeps them); open questions and deferred ideas stay. |
| [docs/developer.md](docs/developer.md) | A guided reading of the code: how the suite is put together (packages, apps, the module seam, connections), a signal from tick to screen, and checklists for adding a market or a connector. |
| [docs/dd.md](docs/dd.md) | Data dictionary: every domain and technical term used in these documents, and every table with the package that owns it. |
| [docs/refactor.md](docs/refactor.md) | What a code change costs to test: how it was measured, what was found, and the rules that keep it low. |
| [docs/deploy.md](docs/deploy.md) | Where the app can run: on your own machine, on a cloud server or on the Mac over Tailscale, always the same app (spec §2.4). The last two are plans, not set up. |
| [docs/bias_research.md](docs/bias_research.md) | Research report: how well each part of NIFTY's bias predicts, on pulled history. |
| [docs/signal_accuracy.md](docs/signal_accuracy.md) | Analysis: how the recorded signals turned out and what would improve them, NIFTY and MCX gold and silver apart, with the commands that rerun it. The base for the next analysis. |
| [docs/strike_ladder_analysis.md](docs/strike_ladder_analysis.md) | Analysis (not built): what signals for ATM ±3 strikes would take. |
| [CHANGELOG.md](CHANGELOG.md) | What changed for the user in each release. |

## Stack

- Backend: Python 3.12, a uv workspace of packages, FastAPI, asyncio, SQLite. Lint and
  types: ruff, mypy strict.
- Frontend: Vite, React 19, TypeScript strict, Tailwind v4. Lint: ESLint strict, Prettier,
  Vitest.
- Data: Upstox API (free with an Upstox account): Analytics Token or OAuth login, V3
  websocket market feed.
  Spot gold and silver from cTrader's Open API (market data only).
  World gold and silver futures from Coinbase's public market data (no account needed).

## Setup

Requirements: [uv](https://docs.astral.sh/uv/), Node 20.19+, 22.13+ or 24+ (what Vite 8
and jsdom need).

```bash
make setup                 # uv sync, npm install, git pre-commit hook
cp .env.example .env       # runs on synthetic prices as it is; see "Feed modes" for the live feed
```

`.env.example` lists every setting with its default and what it does (it is generated:
`make env-example`). A `.env.<app>` file (`.env.nse`, `.env.shares`) overrides `.env` for
that app only, and the real environment overrides both. A key the app does not read is
named in the log at start.

### System requirements

Measured on 18/12/2026 (`make bench`, spec §13.6) on an M3 Pro, the full, NSE and bullion apps
replaying the same recorded market with one page open. **The figures are from before shares**,
which no recording holds yet: on the synthetic feed 218 of them took the full app's CPU from 8 %
to 17 % of a core (making up their prices included) and added 5 MB of memory. Memory is set by
the start more than by the app chosen: it reads the instrument files, and a restart reads back
recorded ticks.

| | Full | NSE | Bullion |
|---|---:|---:|---:|
| CPU, % of one M3 Pro core | 5.8 | 3.2 | 2.7 |
| Memory, settled | 134 MB | 140 MB | 95 MB |
| Memory, peak at start (replay) | 354 MB | 326 MB | 348 MB |
| Memory, peak at start (live feed) | to be measured | to be measured | 363 MB (restarted at 21:51) |
| Smallest Linux container that ran it (replay) | 256 MB, 0.25 CPU | 256 MB, 0.25 CPU | 256 MB, 0.25 CPU |
| Sent to one open page | 152 MB/h | 63 MB/h | 84 MB/h |
| Database growth, a full session's ticks kept (estimate) | 740 MB/day | 330 MB/day | 425 MB/day |

**What to run it on** (provisional until the full and NSE apps are measured live):

- **Any app, Mac or Linux server: 1 CPU and 1 GB of memory for the app.** That is
  over twice the live start's peak. The container's CPUs were the Mac's, and a cloud vCPU
  is usually slower, so 0.25 CPU is not a size to rent.
- **Disk: 1 GB for the app, and the growth above** until old ticks are deleted (Admin →
  Data). A month of sessions is about 16 GB for full without shares, 7 GB for NSE and 9 GB for
  bullion. **Shares add far more**: every tick of every share is kept, about 1.7 GB a day or 35 GB a
  month if they tick as often as NIFTY does. Watch the free space in the first weeks, and delete
  old days of "Share ticks" as needed.
- Python 3.12 (uv installs it) and, to build a bundle, Node as above.

To measure again: `make bench-fixture` once, then `make bench` (about 35 minutes),
`make bench-docker`, and `make bench-attach` against the app running live.

### On a new machine

What a developer new to the project needs, on a Mac or Linux. On Windows use WSL, as the scripts are
bash; that is untested.

1. **Tools:** Git, Make (both come with `xcode-select --install` on a Mac), uv and Node as above.
2. **The code**, and a check that everything works:

   ```bash
   git clone https://github.com/virtualanuj/trade-disha.git
   cd trade-disha
   make setup
   cp .env.example .env
   make check              # ends with "All checks passed."
   make dev                # then open http://localhost:5173; the prices are made up
   ```

3. **Claude Code**, if you use it: [install it](https://claude.com/claude-code), run `claude` in the
   repository's folder and sign in with your own account. It reads `CLAUDE.md`, which has the
   project's rules, by itself. No plugin is needed.
4. **Live prices**, only if you need them: your own Upstox account and token (the `upstox` row of
   "Feed modes" below). Never copy another person's `.env` or `data/`: they hold logins.
5. **What to read:** [docs/developer.md](docs/developer.md) first, then the sections of
   [docs/spec.md](docs/spec.md) it points to. "Check" below is what to run while working and before
   a commit.
6. **Sending your work:** pushing needs access to the repository on GitHub. Without it, fork the
   repository and open a pull request.

## Run

```bash
make backend               # FastAPI on http://127.0.0.1:8000, or the .env's TRADEDISHA_BIND_PORT (reload on change)
make frontend              # Vite on http://localhost:5173 (proxies /api and /ws to the backend)
make dev                   # both at once (the backend stops when the frontend does, or on Ctrl-C)
```

For daily use, one command builds the app's bundle and runs it, serving everything from
the backend:

```bash
make start                 # then open http://127.0.0.1:8000
```

To keep a live app apart from the folder you develop in, give it a home of its own and release
commits to it ([docs/deploy.md](docs/deploy.md), Part 5):

Development then takes a port of its own (`TRADEDISHA_BIND_PORT=8001` in the repository's `.env`),
and code not yet committed runs with `make try`, `make dev` or `make start`; only a release needs a
commit.

```bash
make release               # the last commit onto the live app; it restarts in seconds
make rollback              # back to the release before
make try DAY=2026-12-24    # a change from source on a recorded day, with nothing built
make try DAY=2026-12-28 FROM=11:00 BOOKS=1   # from 11:00 on, with your trades, bank and parameters
make try LIVE=1            # beside the live app, on its prices (REPLAY_SHARES=0: a quicker start, no shares)
```

Or push the commit and upgrade from the page: Admin → App shows which app runs, its version and the
last updates, marks the Admin button when GitHub has new commits, and has Upgrade and Roll back.

The day's disclaimer can also be accepted without the page, by a script or when the page will not
let you in, with the app running or stopped:

```bash
make accept                # shows the wording and asks you to type yes
make accept YES=1          # for scripts: accepts without asking; ends with 0 once accepted
```

### Signing in, for a server

On your own machine nobody signs in. An app on the internet must ask, with
`TRADEDISHA_SIGN_IN=true`: then the page wants a name and the 6-digit code of an authenticator app
(Google Authenticator, Authy, 1Password and the like), until midnight IST.

```bash
make user-new NAME=...     # before deploying: a user for the server, into deploy/home.env
make user-add NAME=...     # a user for this machine's database
make user-list             # who there is, and when they last signed in
make user-reset NAME=...   # a new key for a lost phone; the old one ends
make user-remove NAME=...  # ends their access at once
```

Each draws a QR code to scan and asks for a code from the phone before it saves anything. For
someone else's phone, `QR=file.png NOCHECK=1` saves a picture to send and asks for no code; delete the
picture afterwards, as whoever has it can sign in. On a server, the bundle's `dist/<app>/run.sh user add NAME`
does the same. With the sign-in on and no user, the app does not start.

- All users are equal: they share the paper trades, the bank and Admin.
- The code is the only proof, so pick a name that is not easy to guess, and use HTTPS.
- Signing in is no permission to share. Upstox's API policy bars showing its data to others, and
  Coinbase's is for your own use: get their consent before you add anyone else.

### Opening the app by another address

The app answers only its own page, so that another website open in your browser cannot read it or close
a trade. On your own machine that page is at `localhost` or `127.0.0.1`. If you open it through a proxy
or a tunnel with the sign-in off, put that address in `.env` and restart:

```bash
TRADEDISHA_CORS_ORIGINS=["https://trade.example.com"]
```

It is a list, with `https://` or `http://`, the port if there is one, and no slash at the end. Without it
the page opens but gets no live prices and can change nothing (403 `other_site`). With the sign-in on it is not needed, as long as the
proxy passes on the browser's `Host`. Anyone who can reach that address can use the app while the sign-in
is off.

The app itself listens on `127.0.0.1`. With `TRADEDISHA_BIND_HOST` set to an address other machines can
reach and the sign-in off, it does not start, and the log says why: turn the sign-in on, or keep it on
`127.0.0.1` behind the proxy.

### The apps: full, NSE, shares, bullion

The same code runs as one of four apps. Each loads only its own markets and opens only the
broker connections it needs:

| App | Markets and tabs | Connections | Run it with |
|---|---|---|---|
| `full` (default) | NSE (NIFTY), NSE shares and MCX (GOLD, GOLDM, SILVER, SILVERM), and the macro data NIFTY and MCX read | Upstox, cTrader, Coinbase | `make start` |
| `nse` | NIFTY, with the macro data (USD/INR, crude, MCX gold and silver for its macro vote) | Upstox | `make start APP=nse` |
| `shares` | NSE shares: the F&O stocks and those you add | Upstox | `make start APP=shares` |
| `bullion` | GOLD, GOLDM, SILVER, SILVERM, with the macro data | Upstox, cTrader (spot gold and silver), Coinbase (their futures) | `make start APP=bullion` |

**Several together**: name them with commas. `make start APP=nse,shares` runs both as one app with
one page. The order does not matter, and `full` is already every app, so it is refused in a list.

**Build and run one** (after the setup above): `make start APP=<app>` builds that app's
bundle (`dist/<app>/`, below) and runs it with the repository as its home folder, on
http://127.0.0.1:8000. In development,
`make dev APP=<app>` runs the backend with reload and the Vite page on
http://localhost:5173, and `make backend APP=<app>` the backend alone. Leaving `APP` out
runs the app named by `TRADEDISHA_APP` in `.env`, or the full app.

```bash
make start                 # full app: NIFTY, NSE shares and the four MCX tabs
make start APP=nse         # NIFTY only
make start APP=shares      # NSE shares only
make start APP=bullion     # MCX bullion only
make start APP=nse,shares  # both, as one app
make dev APP=bullion       # bullion, with reload and the Vite dev page
```

To make one app the default, set `TRADEDISHA_APP=nse` (or `shares`, `bullion`) in `.env`. Settings
for one app only go in `.env.nse` (`.env.shares`, `.env.bullion`) beside `.env`, and win over it for
that app (a different database or port, say); a list has a file of its own, with a dash for the
comma (`.env.nse-shares`). The startup log names the app and its
markets (`app=bullion feed=upstox markets=bullion,macro`) and any setting it ignores.

Things to know:

- **Each app has its own page.** `make start APP=…` and `make dev APP=…` build the page
  with that app's markets and connectors only: the bullion page opens on GOLD and carries
  no NSE code, the NSE page has no MCX tab and no Admin → cTrader. A page against a
  backend running fewer markets than it has (the full page against the bullion app, say)
  shows only the backend's markets, and a page built for another app than the server
  runs says so in a red band (`make dev APP=nse` against a full backend, say).
- **One app at a time on a machine.** The apps share the machine's database
  (`TRADEDISHA_DB_PATH`): parameters, the paper bank and recorded ticks carry over when you
  switch from one app to another. Stop one before starting the next: nothing stops a
  second one, but two at once would record the shared macro ticks twice and could undo
  each other's parameter saves.
- **The port and the Upstox login.** Every app listens on 8000 unless
  `TRADEDISHA_BIND_PORT` says otherwise. Upstox sends the login back to
  `TRADEDISHA_UPSTOX_REDIRECT_URI`, which must be registered in the Upstox app exactly, so
  an app on another port needs that URI registered too; `make dev` proxies to the `.env`'s port.
- **Replay per app.** The NSE app replays NSE's recorded ticks, and the bullion app MCX's
  (with the recorded spot prices) without `TRADEDISHA_REPLAY_BULLION`, taking the latest
  day recorded for its markets: for example
  `TRADEDISHA_FEED_PROVIDER=replay TRADEDISHA_REPLAY_SPEED=60 make start APP=bullion`.
  The shares app replays the recorded shares; another app does with `TRADEDISHA_REPLAY_SHARES=true`.
- **Synthetic.** The synthetic feed walks each app's own markets, so every app runs without a
  login.
- **Bundles.** `make build APP=<app>` writes `dist/<app>/`: the app's code only (its
  wheels and page), its default `config/` files and `.env.example`, a `pyproject.toml`
  pinning every library to `uv.lock`, `MANIFEST`, a README, and `dist/<app>/run.sh`. Copy
  the folder anywhere on a machine with uv and run its run.sh: it uses the home folder
  `TRADEDISHA_HOME`, else `~/tradedisha` (its `.env`, `config/` and `data/`), copies
  in each default config file the home lacks, and serves on http://127.0.0.1:8000. To
  upgrade, replace the folder; the home keeps the data and your config edits. Machines
  never share a database. Running one on a server is planned in
  [docs/deploy.md](docs/deploy.md).

The database is two files: the books (`TRADEDISHA_DB_PATH`: trades, the bank, signals,
parameters, users, logins), which are small, and beside them `<name>.recorded.sqlite`, which
holds the ticks and everything else recorded off the feed. The app backs the books up by itself,
at its start and every hour, into `data/backups/` (one file a day, 14 days kept;
`TRADEDISHA_BACKUP_DIR`, `TRADEDISHA_BACKUP_KEEP_DAYS`). To go back to a backup, stop the app
and copy it over the database file. The backup is on this machine: name a folder on another
disk to survive this one.

```bash
make backup                # back the books up now, the app running or not
make split                 # once, the app stopped: divide a database made before there were two files
make move-market-data      # the app stopped: move every day before today into day files
```

Each finished day's ticks and bias minutes are moved out of the recorded file into **day files**,
`<name>.days/` beside the database: one Parquet file per table and day, about a tenth of the
size, read through DuckDB. The app does it by itself once a day at 08:00 IST, or at its start when that is later
(`TRADEDISHA_MOVE_MARKET_DATA_TIME`, or `storage.move_time` in Admin → Config, which wins), each row
compared before its day is deleted from SQLite, and reads earlier days from there (a trade's
chart, a replay, the tools). A move that fails is tried again every 30 minutes; meanwhile the Admin
button shows a number, and Admin → Ops says what to do (free space on a full disk, for one). `TRADEDISHA_MOVE_MARKET_DATA=false` keeps every day in SQLite. A
copy of a database is its two files and that folder.

A database made before the two files runs as it is, without backups, until `make split`
divides it: that takes seconds, since the ticks are not rewritten.

Deleting old ticks (Admin → Storage) gives the space back to the disk. A database file whose
incremental vacuum is off (an older one) needs this once, with the app stopped:

```bash
make compact               # the database in .env; needs free disk about the size of the data kept
```

In development, open http://localhost:5173. **Admin → Latency** has the latency of each hop
against its budget; `?debug=1` in the address keeps the last minute's table in a corner of the page.

### Feed modes

Set `TRADEDISHA_FEED_PROVIDER` in `.env`:

| Value | What it does |
|---|---|
| `synthetic` (default) | Random-walk prices for NIFTY (spot, future and option chain), and for the MCX tabs (GOLD, GOLDM, SILVER, SILVERM, with the gold and silver options) and the macro contracts (USD/INR, crude) from made-up contracts, ticking regardless of market hours; `TRADEDISHA_SYNTHETIC_MCX=false` leaves those out. It also walks 20 F&O stocks (`TRADEDISHA_SYNTHETIC_SHARES`; 0 for none). With `TRADEDISHA_ENFORCE_SIGNAL_HOURS=true` each market ticks only in its own hours. Ticks are recorded to SQLite. `TRADEDISHA_SYNTHETIC_TREND_PER_TICK=0.02` adds an upward drift (in strike steps per spot tick) to exercise re-centring. |
| `replay` | Replays a recorded day from SQLite, driving the app clock from tick timestamps. `TRADEDISHA_REPLAY_DATE=YYYY-MM-DD` picks the day (default: latest); `TRADEDISHA_REPLAY_SPEED=0` runs as fast as possible. `TRADEDISHA_REPLAY_DROP='["10:05:00-10:07:30"]'` withholds the ticks in those IST time ranges, to see how the app behaves through a feed outage. |
| `upstox` | Live market data. Make an Analytics Token on Upstox's Developer Apps page (read-only, lasts a year), paste it in **Admin → Upstox**, press Test, then Save: there is no daily login. Or choose the daily login there: it needs `TRADEDISHA_UPSTOX_API_KEY` / `_SECRET` in `.env` and an Upstox app whose redirect URL is `http://127.0.0.1:8000/api/auth/callback`; press **Login** in the top bar once a day (it ends at 03:30 IST), and **Logout** ends it sooner. Set `TRADEDISHA_DB_PATH=data/live.sqlite` so live recordings stay apart from synthetic ones; replay with the same path replays a live day against that day's real instruments. The MCX tabs (GOLD, GOLDM, SILVER, SILVERM) come from this feed; a replay shows them only with `TRADEDISHA_REPLAY_BULLION=true`, which also replays that day's recorded bullion ticks (`APP=bullion` replays them without it). SENSEX is recorded with the NSE ticks, so a replay of a day recorded with it shows it. The macro ticks (currency futures, crude) and cTrader's spot gold and silver (XAUUSD, XAGUSD; the app's client id and secret in `.env` as `TRADEDISHA_CTRADER_CLIENT_ID` / `_SECRET`, or in the app, and the access and refresh tokens from its Playground pasted into **Admin → cTrader**; demo server unless `TRADEDISHA_CTRADER_HOST=live`; prices only) are recorded with the bullion ticks, so a replay has macro evidence only with that flag too; NIFTY's GIFT Nifty gap replays either way. MCX closes at 23:30, or 23:55 while the US is on standard time: set `TRADEDISHA_MCX_CLOSE=23:55` for those months. |

Trading holidays, NSE's and MCX's (which differ, and include evening-only days), are
fetched from Upstox on the live feed and kept in the database. `config/nse/nse-holidays.txt`
and `config/macro/mcx-holidays.txt` stand in where nothing was fetched, and a line in them
wins for its day. US data releases (CPI, payrolls) that pause bullion signals are kept by
hand in `config/bullion/us-events.txt`, in IST; restart after editing it.

Signal hours are enforced for replay and Upstox feeds; the synthetic feed ignores them so
signals can be seen at any hour. The intraday day ends as at a broker: for the indices at
`paper.square_off_time` (15:25), for bullion half an hour before MCX closes
(`bullion.square_off_before_close`: 23:25, or 23:00 while MCX closes at 23:30). Intraday paper
trades are squared off then, none opens after, and signals stop, so the last signal can still
be taken. Signals start at 09:15 for the indices and at `bullion.first_signal_time` (09:00)
while MCX is open. A carried trade is not squared off, and one can be opened until its contract
stops trading (spec §8.1, §8.10). With hours enforced, a trade opens only while its market is live and
before its square-off; one opened by hand, also before the signal cut-off. Set
`TRADEDISHA_ENFORCE_SIGNAL_HOURS` to override either way.

### Tuning the signal

Every parameter that shapes the bias is edited in the app. **Admin → Config** opens a drawer
on the right that shows the version in force, with three tabs:

- **Parameters**: every value, with its explanation, what raising and lowering it does,
  its default and the section of `docs/signal.md` that covers it; the allowed range sits
  under each input box. Change values, type a tag, and save. A valid save becomes the next
  numbered version and applies from the next minute close; an invalid one is rejected with
  the failing fields and nothing changes.
- **Factors**: a switch per factor of each index and metal, with a one-line explanation. A
  flip is saved at once as its own version.
- **Versions**: the versions that changed this app's settings (Show all lists every one),
  the one in force marked; any other can be reverted to, as a new version. A revert
  restores this app's markets, and the shared settings (news, hints, settlement,
  charges, the shares' too, and the bank) only when you tick that box.

Each signal shows the config version it fired under; hover it for that version's values.

Versions are kept in the database, so the live and synthetic databases each have their own
history. Each section's file (`config/core/params.toml`, the shared values;
`config/nse/params.toml`, NIFTY's; `config/bullion/params.toml`, the metals';
`config/shares/params.toml`, the shares' order times;
`config/trade/params.toml`, the trades' hints, settlement, charges and bank) only supplies it
for a new database, and an app edits only its own sections.

Every signal is scored by what its option did next (target first, stop first or neither
within `outcome_horizon_minutes`), whether or not it was paper-traded; "Signals today"
shows it. To judge a parameter change before using it, replay recorded days with a trial
file and compare the scorecards:

```
cd backend
uv run python -m tradedisha.nse.tools.score --db ../data/live.sqlite
uv run python -m tradedisha.nse.tools.score --db ../data/live.sqlite --params /path/to/trial.toml
uv run python -m tradedisha.nse.tools.score --db ../data/live.sqlite --days 2026-11-17 2026-11-18
```

`--days` picks the days to replay (default: every recorded day).

The recorded database is opened read-only; each day is replayed in a scratch copy.

To study the bias over days the app did not record, `nse:tools/research.py` pulls NIFTY's
1-minute history from Upstox (with the app's login), replays it through the same pipeline,
measures each factor's rank IC, fits weights and scores rules in net rupees per signal. See
[docs/bias_research.md](docs/bias_research.md) for the commands and the month of
16/11 to 16/12/2026. Its `signals` command reports how the recorded signals turned out, cut by
bias, time of day, expiry and more, for NIFTY's options signals and for gold's and silver's futures
signals: [docs/signal_accuracy.md](docs/signal_accuracy.md) has what it found and what it
recommends.

Two entry rules exist (`signal.entry_mode`): `minute_close`, the original, and `trigger`,
which waits for live order flow to agree with a weaker bias and buys at the ask. The one
that is not live runs in shadow: its signals are listed greyed in "Signals today" and
scored on their own scorecard row, but cannot be traded. Switch only when the shadow row
has beaten the live one over several sessions.

A signal fires only with the bias from the entry threshold up to an entry ceiling
(`bias.entry_ceiling` for NIFTY, `bullion.entry_ceiling` for the metals; 1.0, the default, is no
upper limit). Signals above the ceiling are listed greyed as "over limit", scored on a line of
their own, and cannot be traded, so you can see whether the ceiling was right.

## Check

```bash
make test                  # while working: only the tests your changes need, a few seconds
make check                 # ruff check, ruff format --check, mypy, pytest, the app gates, tsc, eslint, prettier, vitest
make gate APP=bullion      # one app gate: that app's packages alone in backend/.venv-bullion
                           # (APP=nse,bullion: the packages of both)
```

`make test` picks the tests by what each one ran the last time and by what the changed files
define; its first run is the whole suite. [docs/refactor.md](docs/refactor.md) says how, and
what it saves.

`make check` always runs everything. A milestone is not done while it is red. The pre-commit
hook runs the lint, format and type gates (ruff, ruff format, mypy, ESLint, Prettier, tsc) on
each commit, but not the tests, so run `make check` before calling something done.

## Layout

```
backend/packages/   core; the connectors upstox, ctrader and coinbase; the markets macro,
                    nse, shares and bullion; trade (paper trades, the share book and the bank);
                    testsupport. Each is src/tradedisha/<name>/ with tests/ beside it
backend/apps/       full, nse, shares, bullion: one app declaration each (the full app's tests too)
frontend/src/       core/ (the page's frame), modules/<market>/, modules/trade/ (paper trades
                    and the bank), connectors/<name>/, apps/<app>.ts (what each app's page loads)
config/             each package's files: core/ (params.toml, news-stocks.txt), nse/
                    (params.toml, nse-holidays.txt), shares/ (params.toml), macro/
                    (mcx-holidays.txt), bullion/ (params.toml, us-events.txt, the US releases
                    that pause bullion), trade/ (params.toml)
docs/               intent, enhancements, spec, signal, plan, developer, data dictionary,
                    deploy, refactor, bias research, signal accuracy, strike ladder
                    analysis
scripts/            check.sh (make check), app-gate.sh (make gate), build.sh (make build),
                    bench.Dockerfile (make bench-docker)
data/, dist/        the database, logs and instrument cache; the built bundles (both ignored by git)
```

How to add a market or a connector is in [docs/developer.md](docs/developer.md),
section 2.

## Licence

Copyright 2026 Anuj Jain. TradeDisha is source-available under the
[PolyForm Noncommercial License 1.0.0](LICENSE): you may use, change, fork and share it for any
noncommercial purpose. It is not open source in the OSI's sense, because commercial use is not
allowed.

- **Credit.** Any copy or fork you share must carry the licence (or its URL) and the
  `Required Notice:` line at the top of [LICENSE](LICENSE), which names the author. If you use
  it privately, please keep the credit too.
- **Your own trading.** The author counts an individual using TradeDisha for their own trading
  account as personal use.
- **Commercial use.** Selling it or its signals, using it to manage other people's money, or
  offering it as a paid service needs a separate licence from the author.

TradeDisha is for personal study and informational discussion only. It is not investment advice, its
author is not a SEBI-registered Investment Adviser or Research Analyst, and it comes without any
warranty.
