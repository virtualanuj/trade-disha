# TradeDisha

A personal trading assistant for NSE index options (NIFTY) and MCX gold and
silver futures. It watches each market live through a broker data feed, forms a
bullish/bearish view every minute, and recommends a specific trade (a call or put to buy on
an index, a future to buy or sell on a metal) with every reason visible. Recommendations
can be paper-traded with one click, funded by a paper bank; real orders are always placed
by the trader in their broker's app. TradeDisha never places an order.

## What it does

The requirements are in [docs/intent.md](docs/intent.md), with enhancements not yet merged
into it in [docs/enhancements.md](docs/enhancements.md); how it was built, milestone by
milestone, is in [docs/plan.md](docs/plan.md).

It comes as three apps from one code base, each with its own page ("The three apps"
below):

- **full**: NIFTY options and the four MCX contracts, side by side, everything below.
- **nse**: NIFTY options alone: the index's market data, view, signals and scorecard; no MCX
  tab, no cTrader.
- **bullion**: GOLD, GOLDM, SILVER and SILVERM alone, with the world spot price from
  cTrader; no NSE tab.

Paper trading, the bank, Config, Data and Logs are in all three, each showing its own
markets; the macro data (USD/INR, crude, gold and silver) runs in each, for the votes
that read it. What follows is the full app.

- **Market data:** the live Upstox feed (on Upstox's year-long read-only Analytics
  Token, or a daily login with Logout at any time), with synthetic
  and replay feeds for testing. Index spot and futures, the option chain around ATM, India
  VIX and the sector indices; SENSEX; MCX GOLD and SILVER near-month futures and their minis
  (GOLDM, SILVERM), and the MCX options on GOLD and SILVER; the currency futures and crude
  behind the macro evidence; GIFT Nifty for the opening gap; headlines for the
  heaviest index stocks. Ticks are recorded (bullion apart from the NSE day) and can be
  replayed; starting after the open backfills the day, and the minutes an outage missed
  (NSE, MCX, spot gold and silver) are fetched once the feed is back. NSE and MCX keep their own hours
  and holidays, and each is judged live on its own ticks.
- **Market view:** a per-minute bias for each index from price trend, open interest,
  premium behaviour and a small share of other markets (USD/INR, crude, gold;
  GIFT Nifty's gap at the open for NIFTY). For each metal contract: trend, its
  open-interest build-up, order flow, its metal's MCX options (put/call ratio change, the
  OI walls, IV skew), and USD/INR, the other metal and the world spot price. Every vote is visible, and any factor can be switched off for one
  index or metal contract.
- **Signals:** an index signal says which ATM call or put to buy, a bullion signal whether
  to buy or sell the future, with entry, target and stop (on the exchange's tick; the stop sized
  from the 1-minute ATR and the target a multiple of it, index points via delta on expiry
  day) shown as fired and live while it waits. Every index signal is
  scored by what its option did next; an order-flow trigger runs in shadow beside the
  minute-close rule. Bullion signals pause around hand-listed US data releases and read the
  world spot price (XAUUSD, XAGUSD, from a cTrader account, about 23 hours a day).
- **Paper trading:** one click to open from a signal, or by hand with no signal: any
  option from the chain or a bullion future, bought or sold, from a ticket with the signal
  rule's target and stop (or your own) and its lots (typed on the signal card too); the ticket, the open
  trades and a trade's detail show the net profit or loss at the target and at the stop. GOLD, GOLDM, SILVER and
  SILVERM each have their own market view and signals, which trade that contract, with
  default lots per contract set in Config. Funded by a paper bank (an option is paid for
  when bought, a future holds its margin; losses and charges leave at once, and what a trade brings in arrives the next
  working day, though option sale money can buy options the same day; ₹25 lakh to start, set in Config). Trades close at target, stop, the
  square-off or by hand. One you choose to carry is held overnight instead: a future's profit or loss is settled
  every evening, with a margin call if the bank falls short, and an option can be held to its expiry. Whatever fell
  due while the app was off is done when it next starts. The target and stop of an open trade can be changed; P&L is
  net of what a broker and the exchange would charge, line by line. Each open trade carries a hint, Book profit, Cut loss or Hold, with its
  reason, wherever it is shown (advice only; every change is kept, with what the first
  Book profit or Cut loss would have netted). Trades opened by hand are kept out of the signal stats. The Trade page has the
  bank's balance on top and three views. Bank statement lists, newest or oldest first, every deposit, withdrawal, premium, sale, margin and
  arrival with the cash and money free after it (another app's market's trades as
  plain rows). Trades lists open trades
  live and closed ones by day, each opening to its fills, signal, outcome and evidence.
  Analytics sums up the trades the same filters leave (net, hit rate, profit factor, expectancy
  and R, best and worst, drawdown), lists the top gainers and losers, and shows how the closed ones did by
  weekday, expiry, entry time and time held. Every trade has a chart icon, there and in the open
  trades panel: a drawer charts its price from entry to exit (live while open), with the
  entry, exit, target and stop on its price scale, a pill where each hint changed, the
  underlying alongside in green or red as it moves for or against the trade, and a bar of
  the market's bias along the top (hover it for the value).
- **Screen:** tabs by exchange: NSE (NIFTY) and MCX (GOLD, GOLDM,
  SILVER, SILVERM), each exchange's tabs hidden or shown from
  its label; panels that resize, minimise and re-order; a top bar with the market and feed
  status, the open tab's tickers (NIFTY spot and future, or the MCX contract and its spot
  price; marked at the day's high or low and on a fast 5-minute move), the pages, the tools
  (Config, Data, Logs, Upstox, cTrader and Latency under an Admin menu) and Login, or Logout in green
  while logged in (hover Trade for a quick look); under it a strip of rates (NIFTY, SENSEX, gold, silver, then
  XAUUSD and XAGUSD, with the day's change; a click opens the tab); DD/MM/YYYY dates; dark and
  light themes. A banner says why the screen isn't live. The option chain's expiry is a
  dropdown: pick the next expiry to view its chain (not in a replay; no trades from it). Its chart button
  draws the ten middle strikes over the expiry week or one day of it, with NIFTY's own line if wanted, fetched once and stored, with a Refresh button. An MCX tab shows its metal's
  options beside the chart, with the support and resistance walls marked. The price chart can be drawn at
  10 s, 30 s, 1 m or 5 m bars, with its lines and net volume on the same bars; on an MCX
  tab it shades the London and US sessions, with the LBMA gold auctions marked. The bar in
  progress is drawn too, refreshed every 5 seconds, and settles when it closes. Hovering a
  bar on the 1-minute chart shows that minute's bias, and at every interval a bar along the
  top shows the bias minute by minute (red, grey, green, deeper the stronger, its number
  stamped at each 0.10 move; a Bias box hides it). On an MCX tab a dropdown switches the
  chart between the MCX future (Upstox) and the metal's spot price (XAUUSD or XAGUSD, cTrader).
- **Config:** every tunable value is edited in the app (Admin → Config: a wide drawer with Parameters,
  each explained with its effect, default and range, Factors and Versions), saved as a
  numbered, tagged version you can revert to; each signal records the version it fired
  under.
- **Data:** Admin → Data shows what the database holds and deletes old raw ticks, store by
  store (each app only its own markets'; a row two markets share goes when the last of them
  lets go; a day's instrument files go with their exchange's last ticks), giving the space
  back to the disk, and streams the raw data: every broker tick with all its
  fields, filtered by market or name, and every frame the page was sent.
- **Logs:** the app logs to `data/logs/tradedisha-<app>.log` (rotating; one file per app,
  `TRADEDISHA_LOG_LEVELS` turns one package up, e.g. `{"upstox":"DEBUG"}`) as well as the
  terminal;
  Admin → Logs shows its warnings and errors with their tracebacks, searchable and by
  package, and the feed's gaps in words: how long, from when, and whether the computer was
  asleep; "All apps" shows every app's log and events in the home.

What is still open: the order-flow trigger goes live only once enough live sessions of
shadow scores show it is better; the bullion weights are starting values to be tuned on
recorded weeks; `chain.strike_window` and `chain.recenter_strikes` are shown in Config but
not read (spec §31).

## Documents

| File | What it is |
|---|---|
| [docs/intent.md](docs/intent.md) | Requirements: purpose, scope, behaviour, qualities. No technical detail. |
| [docs/plan.md](docs/plan.md) | Development plan and build history: the milestones, each ending in a runnable demo. |
| [docs/spec.md](docs/spec.md) | Architecture and detailed design, in seven parts: the suite (packages, apps, bundles, configuration, time), core, the connectors, macro, NSE, bullion, and quality (code standards, testing, security). Its section numbers are fixed; code cites them. |
| [docs/signal.md](docs/signal.md) | How a signal is worked out, end to end: what the markets share, then Part A for NIFTY and Part B for gold and silver, with worked examples. |
| [docs/enhancements.md](docs/enhancements.md) | Enhancements, the companion to intent.md: each request as it was asked, what was decided and where it was built. Merged into intent.md by hand from time to time and then taken out (git keeps them); open questions and deferred ideas stay. |
| [docs/developer.md](docs/developer.md) | A guided reading of the code: how the suite is put together (packages, apps, the module seam, connections), a signal from tick to screen, and checklists for adding a market or a connector. |
| [docs/dd.md](docs/dd.md) | Data dictionary: every domain and technical term used in these documents, and every table with the package that owns it. |
| [docs/tdv2.md](docs/tdv2.md) | The plan for enhancement 77, the full, NSE-only and bullion-only apps, built in milestones E77.0 to E77.11 (its status table). Kept as a record; the design is in spec.md. |
| [docs/bias_research.md](docs/bias_research.md) | Research report: how well each part of NIFTY's bias predicts, on pulled history. |
| [docs/strike_ladder_analysis.md](docs/strike_ladder_analysis.md) | Analysis (not built): what signals for ATM ±3 strikes would take. |

## Stack

- Backend: Python 3.12, a uv workspace of packages, FastAPI, asyncio, SQLite. Lint and
  types: ruff, mypy strict.
- Frontend: Vite, React 19, TypeScript strict, Tailwind v4. Lint: ESLint strict, Prettier,
  Vitest.
- Data: Upstox API (free with an Upstox account): OAuth login, V3 websocket market feed.
  Spot gold and silver from cTrader's Open API (market data only).

## Setup

Requirements: [uv](https://docs.astral.sh/uv/), Node 20.19+, 22.13+ or 24+ (what Vite 8
and jsdom need).

```bash
make setup                 # uv sync, npm install, git pre-commit hook
cp .env.example .env       # Upstox key and secret are needed only for the live feed
```

`.env.example` lists every setting with its default and what it does (it is generated:
`make env-example`). A `.env.<app>` file (`.env.nse`, `.env.bullion`) overrides `.env` for
that app only, and the real environment overrides both. A key the app does not read is
named in the log at start.

### System requirements

Measured on 18/12/2026 (`make bench`, spec §13.6) on an M3 Pro, the three apps replaying
the same recorded market with one page open. Memory is set by the start more than by the
app chosen: it reads the instrument files, and a restart reads back recorded ticks.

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
  Data). A month of sessions is about 16 GB for full, 7 GB for NSE and 9 GB for bullion.
- Python 3.12 (uv installs it) and, to build a bundle, Node as above.

To measure again: `make bench-fixture` once, then `make bench` (about 35 minutes),
`make bench-docker`, and `make bench-attach` against the app running live.

## Run

```bash
make backend               # FastAPI on http://127.0.0.1:8000 (reload on change)
make frontend              # Vite on http://localhost:5173 (proxies /api and /ws to the backend)
make dev                   # both at once (backend in the background; Ctrl-C stops the frontend)
```

For daily use, one command builds the app's bundle and runs it, serving everything from
the backend:

```bash
make start                 # then open http://127.0.0.1:8000
```

### The three apps: full, NSE, bullion

The same code runs as one of three apps. Each loads only its own markets and opens only the
broker connections it needs:

| App | Markets and tabs | Connections | Run it with |
|---|---|---|---|
| `full` (default) | NSE (NIFTY) and MCX (GOLD, GOLDM, SILVER, SILVERM), and the macro data both read | Upstox, cTrader | `make start` |
| `nse` | NIFTY, with the macro data (USD/INR, crude, MCX gold and silver for its macro vote) | Upstox | `make start APP=nse` |
| `bullion` | GOLD, GOLDM, SILVER, SILVERM, with the macro data | Upstox, cTrader (spot gold and silver) | `make start APP=bullion` |

**Build and run one** (after the setup above): `make start APP=<app>` builds that app's
bundle (`dist/<app>/`, below) and runs it with the repository as its home folder, on
http://127.0.0.1:8000. In development,
`make dev APP=<app>` runs the backend with reload and the Vite page on
http://localhost:5173, and `make backend APP=<app>` the backend alone. Leaving `APP` out
runs the app named by `TRADEDISHA_APP` in `.env`, or the full app.

```bash
make start                 # full app: NIFTY and the four MCX tabs
make start APP=nse         # NIFTY only
make start APP=bullion     # MCX bullion only
make dev APP=bullion       # bullion, with reload and the Vite dev page
```

To make one app the default, set `TRADEDISHA_APP=nse` (or `bullion`) in `.env`. Settings
for one app only go in `.env.nse` or `.env.bullion` beside `.env`, and win over it for
that app (a different database or port, say). The startup log names the app and its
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
  an app on another port needs that URI registered too; `make dev` proxies to port 8000.
- **Replay per app.** The NSE app replays NSE's recorded ticks, and the bullion app MCX's
  (with the recorded spot prices) without `TRADEDISHA_REPLAY_BULLION`, taking the latest
  day recorded for its markets: for example
  `TRADEDISHA_FEED_PROVIDER=replay TRADEDISHA_REPLAY_SPEED=60 make start APP=bullion`.
- **Synthetic.** The synthetic feed walks each app's own markets, so all three run without
  a login.
- **Bundles.** `make build APP=<app>` writes `dist/<app>/`: the app's code only (its
  wheels and page), its default `config/` files and `.env.example`, a `pyproject.toml`
  pinning every library to `uv.lock`, `MANIFEST`, a README, and `dist/<app>/run.sh`. Copy
  the folder anywhere on a machine with uv and run its run.sh: it uses the home folder
  `TRADEDISHA_HOME`, else `~/tradedisha` (its `.env`, `config/` and `data/`), copies
  in each default config file the home lacks, and serves on http://127.0.0.1:8000. To
  upgrade, replace the folder; the home keeps the data and your config edits. Machines
  never share a database. Running on a server (systemd, HTTPS) is not planned for now.

Deleting old ticks (Admin → Data) gives the space back to the disk. A database file whose
incremental vacuum is off (an older one) needs this once, with the app stopped:

```bash
make compact               # the database in .env; needs free disk about the size of the data kept
```

In development, open http://localhost:5173. Add `?debug=1` (or choose **Admin → Latency**) for the
per-hop latency overlay.

### Feed modes

Set `TRADEDISHA_FEED_PROVIDER` in `.env`:

| Value | What it does |
|---|---|
| `synthetic` (default) | Random-walk prices for NIFTY (spot, future and option chain), and for the MCX tabs (GOLD, GOLDM, SILVER, SILVERM, with the gold and silver options) and the macro contracts (USD/INR, crude) from made-up contracts, ticking regardless of market hours; `TRADEDISHA_SYNTHETIC_MCX=false` leaves NIFTY alone. With `TRADEDISHA_ENFORCE_SIGNAL_HOURS=true` each market ticks only in its own hours. Ticks are recorded to SQLite. `TRADEDISHA_SYNTHETIC_TREND_PER_TICK=0.02` adds an upward drift (in strike steps per spot tick) to exercise re-centring. |
| `replay` | Replays a recorded day from SQLite, driving the app clock from tick timestamps. `TRADEDISHA_REPLAY_DATE=YYYY-MM-DD` picks the day (default: latest); `TRADEDISHA_REPLAY_SPEED=0` runs as fast as possible. `TRADEDISHA_REPLAY_DROP='["10:05:00-10:07:30"]'` withholds the ticks in those IST time ranges, to see how the app behaves through a feed outage. |
| `upstox` | Live market data. Make an Analytics Token on Upstox's Developer Apps page (read-only, lasts a year), paste it in **Admin → Upstox**, press Test, then Save: there is no daily login. Or choose the daily login there: it needs `TRADEDISHA_UPSTOX_API_KEY` / `_SECRET` in `.env` and an Upstox app whose redirect URL is `http://127.0.0.1:8000/api/auth/callback`; press **Login** in the top bar once a day (it ends at 03:30 IST), and **Logout** ends it sooner. Set `TRADEDISHA_DB_PATH=data/live.sqlite` so live recordings stay apart from synthetic ones; replay with the same path replays a live day against that day's real instruments. The MCX tabs (GOLD, GOLDM, SILVER, SILVERM) come from this feed; a replay shows them only with `TRADEDISHA_REPLAY_BULLION=true`, which also replays that day's recorded bullion ticks (`APP=bullion` replays them without it). SENSEX is recorded with the NSE ticks, so a replay of a day recorded with it shows it. The macro ticks (currency futures, crude) and cTrader's spot gold and silver (XAUUSD, XAGUSD; the app's client id and secret in `.env` as `TRADEDISHA_CTRADER_CLIENT_ID` / `_SECRET`, or in the app, and the access and refresh tokens from its Playground pasted into **Admin → cTrader**; demo server unless `TRADEDISHA_CTRADER_HOST=live`; prices only) are recorded with the bullion ticks, so a replay has macro evidence only with that flag too; NIFTY's GIFT Nifty gap replays either way. MCX closes at 23:30, or 23:55 while the US is on standard time: set `TRADEDISHA_MCX_CLOSE=23:55` for those months. |

Trading holidays, NSE's and MCX's (which differ, and include evening-only days), are fetched from
Upstox on the live feed and kept in the database. `config/nse/nse-holidays.txt` and
`config/macro/mcx-holidays.txt` stand in where nothing was fetched, and a line in them wins for its
day. US data releases (CPI, payrolls)
that pause bullion signals are kept by hand in `config/bullion/us-events.txt`, in IST; restart
after editing it. Signal hours are enforced for
replay and Upstox feeds; the synthetic feed ignores them so signals can be seen at any
hour. For the indices that is 09:15 to `signal.last_signal_time` (15:30), with paper
trades squared off at `paper.square_off_time` (15:45). For bullion it is
`bullion.first_signal_time` to `last_signal_time` (09:00–23:55) while MCX is open, squared
off at `bullion.square_off_time` (23:58). Both are at the latest 10 minutes before the contract
stops trading (`trade.settlement.square_off_before_close`). A carried trade is not squared off
(spec §8.10). With hours enforced, a trade opens only while its
market is live and before its square-off; one opened by hand, also before the signal
cut-off. Set `TRADEDISHA_ENFORCE_SIGNAL_HOURS` to override
either way.

### Tuning the signal

Every parameter that shapes the bias is edited in the app. The **Config** button in the top
bar shows the version in force and opens a drawer on the right with three tabs:

- **Parameters**: every value, with its explanation, what raising and lowering it does,
  its default and the section of `docs/signal.md` that covers it; the allowed range sits
  under each input box. Change values, type a tag, and save. A valid save becomes the next numbered version
  and applies from the next minute close; an invalid one is rejected with the failing
  fields and nothing changes.
- **Factors**: a switch per factor of each index and metal, with a one-line explanation. A
  flip is saved at once as its own version.
- **Versions**: the versions that changed this app's settings (Show all lists every one),
  the one in force marked; any other can be reverted to, as a new version. A revert
  restores this app's markets, and the shared settings (news, hints, bank) only when you
  tick that box.

Each signal shows the config version it fired under; hover it for that version's values.
Two parameters, `chain.strike_window` and `chain.recenter_strikes`, are not read yet: the
chain uses `TRADEDISHA_STRIKE_WINDOW` / `TRADEDISHA_RECENTER_STRIKES` (open item, spec §31).

Versions are kept in the database, so the live and synthetic databases each have their own
history. Each section's file (`config/core/params.toml`, the shared values;
`config/nse/params.toml`, NIFTY's; `config/bullion/params.toml`, the metals';
`config/trade/params.toml`, the hints and the paper bank) only supplies it for a new
database, and an app edits only its own sections.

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
16/11 to 16/12/2026.

Two entry rules exist (`signal.entry_mode`): `minute_close`, the original, and `trigger`,
which waits for live order flow to agree with a weaker bias and buys at the ask. The one
that is not live runs in shadow: its signals are listed greyed in "Signals today" and
scored on their own scorecard row, but cannot be traded. Switch only when the shadow row
has beaten the live one over several sessions.

## Check

```bash
make check                 # ruff check, ruff format --check, mypy, pytest, the app gates, tsc, eslint, prettier, vitest
make gate APP=bullion      # one app gate: that app's packages alone in backend/.venv-bullion
```

A milestone is not done while `make check` is red. The pre-commit hook runs the lint,
format and type gates (ruff, ruff format, mypy, ESLint, Prettier, tsc) on each commit, but
not the tests, so run `make check` before calling something done.

## Layout

```
backend/packages/   core; the connectors upstox and ctrader; the markets macro, nse and
                    bullion; trade (paper trades and the bank); testsupport. Each is src/tradedisha/<name>/ with tests/ beside it
backend/apps/       full, nse, bullion: one app declaration each (the full app's tests too)
frontend/src/       core/ (the page's frame), modules/<market>/, modules/trade/ (paper trades
                    and the bank), connectors/<name>/, apps/<app>.ts (what each app's page loads)
config/             each package's files: core/ (params.toml, news-stocks.txt), nse/
                    (params.toml, nse-holidays.txt), macro/ (mcx-holidays.txt), bullion/
                    (params.toml, us-events.txt, the US releases that pause bullion), trade/
                    (params.toml)
docs/               intent, enhancements, spec, signal, plan, developer, data dictionary,
                    tdv2, bias research, strike ladder analysis
scripts/            check.sh (make check), app-gate.sh (make gate), build.sh (make build)
data/, dist/        the database, logs and instrument cache; the built bundles (both ignored by git)
```

How to add a market or a connector is in [docs/developer.md](docs/developer.md),
section 2.
