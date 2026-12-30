# TradeDisha — Development Plan

Requirements live in [intent.md](intent.md), with its companion
[enhancements.md](enhancements.md) for enhancements not yet merged into it. This plan is
the build history: the milestones the product was built in, in the order they were built.
Milestones 0 to 6 made version 1.0.0; the E, C and S milestones, and a few passes that
were not milestones, followed as the enhancements came in. Every milestone ends with
something that runs and can be looked at, so the direction can be corrected early rather
than at the end.

Most milestones are kept short here: the goal, what was built and how it stands. The full
notes as they were written, with each milestone's file-by-file list, tests and demo, are
in git: `git show b5d2d13:docs/plan.md` for those before E20, and
`git show f06ba34:docs/plan.md` for E20 to E31.

**Reading older entries.** An entry says what was true when it was built; later ones may
have changed it.
- Before E77.2, files are named in the single package of the time
  (`backend/tradedisha/engine/signals.py`, now `nse:engine/signals.py`; tests in
  `backend/tests/`). The E77.2 entry maps each path to where it is now.
- Before E77.11b, spec.md's section numbers are the old ones, and before E77.11c
  signal.md's. Those two entries map them to today's.
- "Enhancement N" was an item of enhancements.md. The table at the top of that file says
  which commit holds the text of each.

## Approach

- **Iterative.** Each milestone delivers a thin, working slice from data to screen. Later
  milestones deepen the slice rather than adding new layers that cannot yet be seen.
- **Test-first.** Indicator maths, signal rules, and paper-trade exits are written against
  tests before the code, using recorded market data so they can run outside market hours.
- **Record early, replay always.** The first milestone with a live feed also records it.
  From then on, every later milestone can be developed and demonstrated on a replay of a
  real session, independent of market hours or the daily broker login.
- **Provider behind an interface.** Upstox is the chosen feed, but all market data enters
  through one adapter so that the provider can be swapped (Angel One SmartAPI is the free
  fallback) without touching the rest of the system.

## Quality bar (applies to every milestone)

| Quality | Target | How it is checked |
|---|---|---|
| Latency | tick arrival at app to painted < 250 ms p95 (broker→app hop reported separately); detected minute close to bias/signal painted < 100 ms p95; UI frame time < 16 ms while the chain is updating | built-in latency metrics from Milestone 1; measured in every milestone demo |
| UI | dark trading-terminal default, light toggle; no jank, no flicker, no manual refresh | visual check each demo; frame-time overlay in dev |
| Clean code | ruff + mypy strict + pre-commit on backend; ESLint strict + Prettier + `tsc --noEmit` on frontend; tests for all trading logic | CI-style check script runs green before a milestone is called done |
| Tunability | every signal-shaping parameter editable in the app, validated, applied at the next minute and kept as numbered versions (`config/<section>/params.toml` only seeds a new database) | Milestone 3 (file and reload), replaced by C1 (versions in the database) |

## Stack

As built (the source of truth is `backend/pyproject.toml` and `frontend/package.json`):

- Backend: Python 3.12 managed with uv; FastAPI + uvicorn; pydantic and
  pydantic-settings for models and settings; `websockets`, `httpx` and `protobuf` for the
  broker (`grpcio-tools` in dev, to regenerate the protobuf code); SQLite through the
  standard `sqlite3` module; pure-Python indicator maths; pytest, pytest-asyncio,
  hypothesis; ruff, mypy strict, pre-commit.
- Frontend: Vite + React 19 + TypeScript (strict); Zustand for live stores; plain `fetch`
  for REST; TradingView `lightweight-charts`; Tailwind v4 with a design-token theme;
  ESLint, Prettier, Vitest with Testing Library and jsdom.
- Layout: `backend/` (a uv workspace of packages) and `frontend/` under the repository
  root; `docs/` for the documents, which the README lists.

Planned at the start and **not adopted**: orjson, SQLAlchemy Core, numpy, TanStack Query,
TanStack Virtual, import-linter, Playwright and OpenAPI-generated types. Each turned out
unnecessary at this size (the chain is 21 rows; the indicator windows are a few hundred
bars).

## Prerequisite (owner: Anuj)

Open an Upstox account and register an API application to obtain an API key, secret, and
redirect URI. Milestone 1 can be built without these, but cannot be verified live. (Done:
the live feed has been in daily use since 13/11/2026. Since E85 an Analytics Token made on
Upstox's site is enough.)

## Milestones at a glance

In the order they were built; the sections below follow the same order.

| Milestone | What | Built | Status |
|---|---|---|---|
| 0 | Skeleton that runs | 12/11/2026 | built |
| 1 | Live feed on screen, and recorded | 12/11/2026 | built on the synthetic feed; the Upstox parts came with 5 |
| 2 | Option chain panel | 12/11/2026 | built |
| 3 | Candles, chart, and market view | 12/11/2026 | built |
| 4 | Signals | 12/11/2026 | built |
| 5 | Paper trading and journal, and the live Upstox feed | 13/11/2026 | built; version 1.0.0 |
| 6 | Hardening for daily use | 13/11/2026 | built; demo and full-day soak run by the owner |
| E1 | Layout, dates and index details | 13/11/2026 | built; checked on the live feed |
| E2 | Minimisable panels | 13/11/2026 | built; checked on the live feed |
| S1 | Signal yardstick and order-flow recording | 13/11/2026 | built; order-flow fields recorded live |
| S2 | Order-flow trigger, in shadow | 14/11/2026 | built; shadow data being collected |
| E3 | Re-ordering the main column | 16/11/2026 | built; checked on the live feed |
| C1 | Editable, versioned config | 16/11/2026 | built; checked in a browser |
| E4 | BULLION tab | 16/11/2026 | built; checked on the live feed |
| E5 | NSE and MCX hours apart | 16/11/2026 | built; checked on the live feed |
| E6 | Bullion signals and paper trades | 16/11/2026 | built; checked live, signal trades live since 17/11/2026 |
| E7 | Live signal levels | 16/11/2026 | built, with unit tests |
| E8 | Net volume per candle | 16/11/2026 | built, with unit and replay tests |
| E9 | One Market view panel | 16/11/2026 | built; checked in a browser |
| E10 | Headlines | 17/11/2026 | built, with unit tests |
| E11 | Sector indices, ATM in Details | 17/11/2026 | built, with unit tests |
| E12 | Macro evidence: dollar, crude, gold | 18/11/2026 | built; weights to be tuned on recorded weeks |
| E13 | Futures OI, order flow and the other metal in the bullion bias | 18/11/2026 | built; replayed on 16–18/11 |
| E14 | GIFT Nifty opening gap in the NIFTY bias | 19/11/2026 | built; checked against Upstox |
| E15 | Factor switches in the Evidence panel | 19/11/2026 | built; superseded the same day by E16 |
| E16 | Factor switches in the versioned config | 19/11/2026 | built; checked by the owner in the app |
| — | Config drawer (not a milestone) | 19/11/2026 | built; checked by the owner in the app |
| E17 | Paper bank account | 20/11/2026 | built; checked end to end on the synthetic feed |
| E18 | Pause bullion around US data releases | 24/11/2026 | built, with unit tests |
| — | Logout (not a milestone) | 24/11/2026 | built, with unit tests |
| E19 | Executed paper trades page | 25/11/2026 | built; checked by the owner in the app |
| — | Top bar redesign (not a milestone) | 25/11/2026 | built; checked by screenshot |
| — | Performance pass (not a milestone) | 25/11/2026 | built; `make compact` not yet run on the live database |
| — | Review fixes (not a milestone) | 26/11/2026 | built, with tests |
| — | Frontend review fixes (not a milestone) | 26/11/2026 | built, with tests |
| E20 | Paper trades opened by hand, whole-rupee levels | 26/11/2026 | built, with unit tests |
| E21 | Gold BeES and Silver BeES | 26/11/2026 | built; accepted without an end-to-end check |
| E22 | Rates strip under the top bar | 26/11/2026 | built; accepted without an end-to-end check |
| E23 | Hover previews on Trades, Data and Latency | 27/11/2026 | built; accepted without an end-to-end check |
| E24 | GOLDM and SILVERM, and lots per contract | 27/11/2026 | built; accepted without an end-to-end check |
| E25 | Tabs by exchange: NSE and MCX | 27/11/2026 | built; accepted without an end-to-end check |
| E26 | The Journal as the bank statement; the summary on Trades | 27/11/2026 | built, with unit tests |
| E27 | Chart intervals: 10 s, 30 s, 1 m, 5 m | 27/11/2026 | built, with unit tests |
| E28 | Open trades stand out on the Trades page | 27/11/2026 | built, with a unit test |
| E29 | GOLDM and SILVERM: markets with their own signals | 27/11/2026 | built, with unit tests |
| — | Config drawer, wider (not a milestone) | 09/12/2026 | built, with unit tests |
| — | Bank page (not a milestone) | 09/12/2026 | built, with unit tests |
| E30 | US prices for bullion (GLD, SLV, UUP) | 09/12/2026 | built; run live since 09/12/2026 |
| E31 | Real yields and miners in the bullion bias (TIP, GDX, SIL) | 09/12/2026 | built; run live since 09/12/2026 |
| — | Hiding an exchange's tabs (not a milestone) | 09/12/2026 | built, with unit tests |
| — | MCX and US latency (not a milestone) | 09/12/2026 | built, with unit tests |
| — | US quote filter (not a milestone) | 09/12/2026 | built, with unit tests; to be re-measured in US hours |
| — | NSE hours and a new day (not a milestone) | 09/12/2026 | built, with unit tests; review fixes 10/12/2026 |
| — | A smaller hello (not a milestone) | 09/12/2026 | built, with unit tests |
| — | Frontend review fixes (not a milestone) | 10/12/2026 | built, with unit tests; one question waits for the owner |
| — | Evidence and chart passes: monthly currency futures, info on hover, bullion readings after a restart, the dollar index out, a more compact chart (enhancements 48 to 52) | 10/12/2026 | built, with unit tests |
| — | MCX options as evidence, the metals' card, ATR targets and stops (53 to 55) | 10/12/2026 | built, with unit tests |
| — | Tools menu and Data drawer, London and US sessions, P&L at the levels, the forming bar, the log and Logs drawer (56 to 60) | 11/12/2026 | built |
| — | BANK NIFTY and the BULLION tab removed, bias on hover, trade hints, spot metals from cTrader, Alpaca removed (61 to 66) | 14/12/2026 | built |
| — | Chart source, next expiry, backfill after a gap, tab tickers, panel notes and strip (67 to 72) | 15/12/2026 | built |
| — | Lots, a chart of each trade, the bias bar, the bias research (73 to 76) | 16/12/2026 | built; the research's second phase waits for the owner |
| — | Docs baseline | 16/12/2026 | done |
| E77.1–E77.11 | One codebase, three apps: full, NSE only, bullion only | 16/12/2026 to 18/12/2026 | built; version 2.0.0 |
| E78 | The NSE gold and silver ETFs removed | 17/12/2026 | built |
| E79 | What each app costs to run | 18/12/2026 | built; the full and NSE apps' live figures still to be taken |
| E80.1–E80.3 | Paper trades and the bank as a module of their own | 19/12/2026 | built |
| E81 | The bank inside Trade, and the Admin menu | 19/12/2026 | built |
| E82.1–E82.4 | Paper trades fill, pay and settle like real ones; carry | 20/12/2026 | built |
| E83 | No freeze after a long silence | 20/12/2026 | built |
| E84 | The Mac's parameters are the defaults | 20/12/2026 | built |
| E85 | A choice of Upstox login | 20/12/2026 | built; a trading day on the token still to be seen |
| E87 | Trade analytics | 22/12/2026 | built |
| E88 | The holiday lists, fetched and kept | 22/12/2026 | built; the hourly refresh still to be seen live |
| E89–E91 | The expiry week's chart, by day, with the index | 22/12/2026 | built; Refresh still to be seen live |
| E92 | Targets and stops on the exchange's tick | 22/12/2026 | built |
| — | Docs compaction | 22/12/2026 | done |
| E93 | FII and DII activity in NIFTY's macro group | 23/12/2026 | built |
| E94–E96 | Today on the Analytics tab, "Balance" on the statement, the view in the browser's tab | 23/12/2026 | built |
| E97 | Whether gold and silver prices are live | 23/12/2026 | built |
| E98 | World gold and silver futures, and MCX against the world price | 23/12/2026 | built; the live start with all three connections still to be seen |
| E99 | The rates strip in groups | 23/12/2026 | built |
| E100 | Code clean-up and one vocabulary | 23/12/2026 | built |
| E101 | NIFTY's IV in percent | 24/12/2026 | built |
| E102 | The greeks | 24/12/2026 | built: recorded, shown, and in the signals (off) |
| E103 | Paper trading NSE shares: app lists, seeing shares, buying and selling, company events, short selling, margin funding, auctions | 24/12/2026, code review 25/12/2026 | built; the auctions, the charges and the disk's growth still to be seen live |
| — | Docs compaction | 25/12/2026 | done |
| E104 | Run only the tests a change needs | 25/12/2026 | built: `make test`, `make check` in half the time, each test in the smallest app that can run it, and the costly files split |
| E105–E107 | Working on it from a new machine; a licence and a footer; a disclaimer to accept each day | 25/12/2026 | built |
| E108 | Sign in with an authenticator code | 25/12/2026 | built; still to be seen on a server (E86) |
| E109–E110 | Fixes from a review; the Data view's sources and room | 26/12/2026 | built |
| E111 | The app and its deployment kept apart | 26/12/2026 | built |
| E112 | An analysis of signal accuracy, and the report that reruns it | 26/12/2026 | built; its recommendations are the owner's to decide |
| E113 | A range for the entry bias | 26/12/2026 | built; off (the ceiling is 1.0) until the owner sets one |
| E114 | A review of the code's quality, in five parts | 27/12/2026 | built; the larger restructuring is deferred |
| E115 | The books in a file of their own, backed up daily | 27/12/2026 | built; the live database divided on 27/12/2026 |
| E116 | The option chain reads its parameters | 27/12/2026 | built |
| E117 | The trade window as at a broker | 27/12/2026 | built; Upstox's times are to be checked against its own notice |
| — | Docs compaction | 27/12/2026 | done |
| E86 | A cloud server | — | planned: [deploy.md](deploy.md), Part 3; or the Mac over Tailscale, Part 4 |
| S3 | Switch the trigger on, on evidence | — | planned: after five live sessions of shadow data |

---

## Milestone 0 — Skeleton that runs

**Goal:** a repository that starts, with both halves talking to each other.

**Built:** the uv backend with a FastAPI health endpoint; the Vite frontend with dark and
light theme tokens and the app shell; `.env.example`, the README and the `docs/` folder;
the gates (ruff, mypy strict, pre-commit, ESLint, Prettier, Vitest) behind one `check`.

**Status:** built.

## Milestone 1 — Live feed on screen, and recorded

**Goal:** real NIFTY and BANK NIFTY ticks flowing from Upstox into the browser, and saved
to disk for replay.

**Built:** the provider interface with synthetic and replay feeds; instrument resolution
(spot, near future, nearest expiry, the strike window); tick recording to SQLite and the
replay provider reading it back; WebSocket push; latency stamps on every tick and the
overlay; the top bar with market status, feed health and tick age.

**Status (12/11/2026):** built and demoed on the synthetic provider. The Upstox parts (the
login, the real instrument master, the websocket adapter) came with Milestone 5, behind the
same interfaces.

## Milestone 2 — Option chain panel

**Goal:** the right-hand panel of the final screen, live.

**Built:** chain state per index from ticks and the option-chain snapshot; ATM, PCR, OI
change since open and since the previous minute, max pain and build-up classes;
`chain_minutes` once a minute; re-centring with live subscribe and unsubscribe; the chain
table with ATM highlighted and OI heat; `/api/chain/{index}` and the `chain` frame.

**Status (12/11/2026):** built on the synthetic provider. Both open questions were settled
later on the live feed: IV comes from the feed and delta is computed when absent; opening
OI is backfilled (Milestone 6).

## Milestone 3 — Candles, chart, and market view

**Goal:** the main area shows the index chart and a live bullish/bearish meter with its
evidence.

**Built:** the 1-minute candle builder with gap fill; `candles_1m` and `bias_minutes`;
nine indicators as pure functions with unit and property tests; the weighted aggregator
with expiry-day reweighting; `config/params.toml` with validation (the reload button was
replaced by C1); the chart with overlays, the bias meter and the evidence table.

**Status (12/11/2026):** built on the synthetic provider. By design the bias is worked out
at every minute close whatever the market status (signals are what the hours gate), and
indicators recompute over the stored window rather than incrementally.

## Milestone 4 — Signals

**Goal:** the app issues recommendations with entry, target, stop, and reasons.

**Built:** the signal engine (fire, lapse, reverse, traded; open trades never gate; the
re-arm knob, off by default; hours and feed-live gates); expiry-day point targets through
the feed's delta or Black-Scholes; the `signals` table; REST and WS frames; a gate reason
per index; the signal card with countdown, chart markers and the day's history.

**Status (12/11/2026):** built on the synthetic provider.

## Milestone 5 — Paper trading and journal

**Goal:** one-click paper trades tracked to exit, with a journal that answers "is this
worth real money?"

**Built:** `PaperTradeManager`, opening only from the Paper trade button at the current
price and closing on target, stop, square-off or by hand, with fill quality (`live`,
`after_gap`, `stale`); net P&L with a per-trade cost; trades left open across a restart
picked up again; open trades on the dashboard with live P&L and the bias-reversed flag;
the Journal with summary cards. The live Upstox feed (login, instrument master, websocket)
came in the same milestone.

**Status (13/11/2026):** built; this completed version 1.0.0. The click-through from a
trade to its signal's evidence came later, with the Trades page (E19).

## Milestone 6 — Hardening for daily use

**Goal:** the app survives a real trading week without babysitting.

**Built:** one `banner` in `/api/health` for every degraded state, shown under the top bar
with last-known data dimmed; the late start (today's candles seeded, opening OI from the
chain snapshot, each part failing on its own); feed gaps detected, logged to
`feed_events` and marking open trades `after_gap`; fault injection on replay
(`TRADEDISHA_REPLAY_DROP`); tick pruning with the Data panel; `make start`, the backend
serving the built page.

**Status (13/11/2026):** built. The demo and the full-day soak were run by the owner, and
the backfill is in daily use.

---

## Enhancements

Built after release 1.0.0. Each request, with what was decided and the items left for
later, is documented in [enhancements.md](enhancements.md), the companion to
[intent.md](intent.md), and merged into intent.md from time to time. Merged items are
taken out of enhancements.md, whose header says where their text is.

## Milestone E1 — Layout, dates and index details

**Goal:** the screen fits how the trader works: panels sized to taste, dates in the
familiar format, and the day's key index facts one click away.

**Built:** dates as DD/MM/YYYY everywhere (`fmtDate`); dragged dividers for the chain
width and chart height, remembered and clamped; a hideable option-chain column; India VIX
and the 52-week range per index; the index details view. Previous close is stored with
recorded ticks, so a replay shows change on the day. Design: spec §6.2, §6.5, §7.4, §12,
§13.2–13.4.

**Status (13/11/2026):** built, and checked by the owner on the live feed, including the
52-week figures against NSE's and India VIX ticking.

## Milestone E2 — Minimisable panels

**Goal:** the trader can tuck any panel away so the others get the room, and bring it back
where it was, without missing a signal or an open trade.

**Built:** one `PanelFrame` around every panel, minimising to its title bar with a
one-line summary; a minimised signal or open-trades panel opens itself for a new signal or
trade; "Restore panels" in the top bar; the open paper trades panel always on the page.
Design: spec §13.2 (PanelFrame, SidePanel).

**Status (13/11/2026):** built, with unit tests; checked in a browser, and on a live day
by the owner.

## Milestone S1 — Signal yardstick and order-flow recording

**Goal:** know how good the signals are, and start recording what the trigger will need,
without changing a single signal.

**Built:** the order-flow fields of the `full` feed recorded with every tick; every signal
followed to target, stop or neither, with best and worst move and lateness (§9.5); the
scorecard (`GET /api/signals/scorecard`, the outcome column, a day line) and
`tools/score.py` to replay recorded days. Design: spec §6.2, §9.5, §11, §12.1, §13.2.

**Status (13/11/2026):** built. The order-flow fields are recorded live, and table growth
is watched from the Data panel (spec §17).

## Milestone S2 — Order-flow trigger, in shadow

**Goal:** see, on real days and without risk, whether "setup, then trigger" beats the
minute-close rule.

**Built:** a flow score per index from the future's book and trades and the ATM call and
put; the trigger rule (a setup from the last minute's bias, then order flow agreeing,
inside the minute); a shadow engine running whichever rule is not live, its signals scored
the same way, greyed on the page and never tradable; the scorecard split by rule and the
flow line under the evidence. Design: spec §8.5, §9.6, §12, §13.2.

**Status (14/11/2026):** built. The shadow rule has run on the live sessions since
16/11/2026; switching it on waits for S3.

## Milestone E3 — Re-ordering the main column

**Goal:** the trader can put the panels of the main column in the order that suits them.

**Built:** up and down buttons on each main-column panel; the order remembered, read
tolerantly, and reset by "Restore panels"; the index tabs and the option chain stay put.
Design: spec §13.2 (Panel order).

**Status (16/11/2026):** built, with unit tests; checked in a browser on the live feed.

## Milestone C1 — Editable, versioned config

**Goal:** the trader tunes the parameters in the app, can always get back to an earlier
set, and can see which set produced each signal.

**Built:** `config_versions` (migration 010), the highest version in force, a version
never rewritten (a revert is a new one); the edit form, the history with revert, and each
signal's `config_version` as a chip; the old reload button removed. Design: spec §3.2,
§12, §13.2 (Config control, ConfigVersionChip).

**Status (16/11/2026):** built, with unit tests; checked in a browser.

## Milestone E4 — BULLION tab

**Goal:** gold and silver on their own tab beside NIFTY and BANKNIFTY, with what Upstox
already provides.

**Built:** the MCX GOLD and SILVER near and next contracts picked each day from Upstox's
MCX file; a card per metal with the day's figures, liquidity, the contract's range and
limits, the next month and the gold/silver ratio. Display only at first (E6 added signals
and trades). Design: spec §6.6, §13.2.

**Status (16/11/2026):** built, with unit tests; checked by the owner on the live feed.

## Milestone E5 — NSE and MCX hours apart

**Goal:** bullion keeps MCX hours, and gold ticking never hides an index outage.

**Built:** index liveness from NSE ticks only; MCX hours and holidays (`mcx_open`,
`mcx_close`, `config/mcx-holidays.txt`); the bullion status (`live`, `stale`, `closed`,
`holiday`) in the health frame; the banner and the top bar following the tab; session
banners in amber. Design: spec §6.6 (Hours and liveness), §14.

**Status (16/11/2026):** built, with unit tests; checked on the live feed, including a
network drop while MCX was open.

## Milestone E6 — Bullion signals and paper trades

**Goal:** gold and silver get their own market view, signals and paper trades, on MCX
hours, without touching the index engines.

**Built:** the bullion bias (trend at first), buy and sell signals on the near future,
long and short paper trades priced by the contract's point value, GOLD, SILVER and bullion
rows in the Journal, `bullion_ticks` (migration 011) with a bullion replay, and the
bullion desk running `eval_offset_seconds` after each minute. Design: spec §6.6, §9a, §10,
§13.2.

**Status (16/11/2026):** built, with unit and replay tests. The bias, evidence and panels
were checked live; a live bullion paper trade is still to be seen.

## Milestone E7 — Live signal levels

**Goal:** while a signal waits for the trader, its entry, target and stop follow the
price, and a paper trade gets the levels that were on screen.

**Built:** the fired levels kept on the signal and the live ones worked out from the price
now, sent as `SignalOut.live` and a `signal_live` frame once a second; the card's Fired
and Live rows; a paper trade taking the live levels at its fill. Design: spec §9.3, §10.1.

**Status (16/11/2026):** built, with unit tests.

## Milestone E8 — Net volume per candle

**Goal:** see, minute by minute, whether buyers or sellers drove the traded volume.

**Built:** each tick's volume signed in the candle builder against the quote before it;
`bv` and `sv` on the candles and the near future's candles in the index response; a
net-volume pane under the price chart. Display only. Design: spec §7.1, §11, §12, §13.2.

**Status (16/11/2026):** built, with unit and replay tests.

## Milestone E9 — One Market view panel

**Goal:** the market view and the evidence that produces it in one full-width panel, with
the signal on its own row.

**Built:** "Market view" holding the meter with the evidence and the flow line under it;
the signal as its own panel; every panel moving on its own; an older stored layout carried
over. Design: spec §13.1, §13.2 (Panel order, PanelFrame).

**Status (16/11/2026):** built, with unit tests; checked in a browser.

## Milestone E10 — Headlines

**Goal:** a quick check on what is moving the market: Upstox headlines for the heaviest
NIFTY and BANK NIFTY stocks, newest first, under the option chain.

**Built:** the news poller (`market/news.py`) on Upstox's news API while logged in, from
the stocks in `config/news-stocks.txt`; the `news` frame; the Headlines panel under the
chain with its divider, day groups, unseen marks and index chips. Display only: nothing
reaches the bias or signals, nothing is stored. Design: spec §3.1, §6.7, §12.2, §13.1,
§13.2.

**Status (17/11/2026):** built, with unit tests.

## Milestone E11 — Sector indices, ATM in Details

**Goal:** see how the sectors behind the index are moving, beside spot and futures.

**Built:** the `sector_indices` setting (ten for NIFTY, three bank sub-indices for BANK
NIFTY), subscribed and recorded like VIX; `IndexStats.sectors`; the Sectors block on the
Index panel; ATM and the strike count moved into Details. Display only. Design: spec §3.1,
§7.4, §13.1, §13.2 (IndexTiles).

**Status (17/11/2026):** built, with unit tests.

## Milestone E12 — Macro evidence: dollar, crude, gold

**Goal:** the index and bullion biases take account of the dollar, the rupee, crude oil
and gold, live with a small weight.

**Built:** a dollar-index proxy rebuilt from NSE's currency futures; `MacroTracker` for
the currency futures and MCX crude; each market's move over `macro.window_minutes` scored
with its sign; a fourth evidence group, `macro`, with its own weight. Design: spec §3.2,
§6.8, §8.4, §8.6, §9a; signal.md §3.4, §4, §13.

**Status (18/11/2026):** built, with unit tests. The weights and full-strength moves are
starting values, to be tuned with `tools/score.py` on recorded weeks.

## Milestone E13 — Futures OI, order flow and the other metal in the bullion bias

**Goal:** the gold and silver bias reads more of what Upstox already sends for the near
future, not just its price.

**Built:** `futures_oi`, `net_volume` and `book_imbalance` in `indicators/futures.py`;
`BullionTracker.minute_book()`; the other metal's trend as `peer_metal`; a `flow` group
and `bullion_weights()`; a volume jump after a silence counted but not signed. Design:
spec §7.1, §8.4, §9a; signal.md §13.

**Status (18/11/2026):** built, with unit tests. Replayed on the MCX sessions of
16–18/11/2026 against the previous build: 168 bullion signals before, 80 after; SILVER
better (+0.04 % → +0.10 % per signal), GOLD worse (+0.04 % → −0.02 %). Too little data to
judge; the weights are starting values.

## Milestone E14 — GIFT Nifty opening gap in the NIFTY bias

**Goal:** NIFTY's bias takes account of how far the market moved overnight, as GIFT Nifty
shows it, for the first minutes after the open.

**Built:** GIFT Nifty fetched over REST once NSE opens (`market/gift.py`), stored per day
in `gift_nifty`; the overnight move scored at the open and fading over
`macro.gift_fade_minutes`; three `macro.gift_*` parameters. Design: spec §6.8, §8.6;
signal.md §3.4.

**Status (19/11/2026):** built, with unit tests; checked against Upstox on 19/11/2026.
Replayed on 16–18/11/2026 it changed no signal: in the macro group it moves NIFTY's bias by
at most about 0.02, so real influence needs a weight of its own, which is the owner's call.

## Milestone E15 — Factor switches in the Evidence panel

**Goal:** the trader can leave any factor out of an index's or metal's bias with a switch
on its Evidence row; every factor is on by default.

**Built:** `aggregate(off=...)`, giving a switched-off factor weight 0 and its share to the
live ones, and switches on the Evidence rows. Design: spec §8.4; signal.md §4, §11.

**Status (19/11/2026):** built, and superseded the same day by E16, which moved the
switches into the versioned config.

## Milestone E16 — Factor switches in the versioned config

**Goal:** the factor switches are parameters, so each signal's config version says which
factors were on; they are flipped in the Config control and shown read only in Evidence.

**Built:** `factors.nifty`, `factors.banknifty`, `factors.gold`, `factors.silver` in the
model; `ParameterService.set_factor` and `PUT /api/parameters/factors/{scope}/{name}`, one
version per flip; the Factors tab; read-only switches in Evidence; a test keeping the
names equal to the engines'. Design: spec §8.4; signal.md §4, §11.

**Status (19/11/2026):** built, with unit tests; checked by the owner in the app.

## Config drawer (19/11/2026, not a milestone)

**Goal:** the config is easier to read and edit: more room than a dropdown, and every
value explained where it is shown.

**Built:** a drawer on the right with three tabs, Parameters (help text and allowed range
under each value), Factors (a one-line explanation each) and Versions (the one in force
marked), closing on its button, the backdrop or Escape. Design: spec §13.2 (Config
control).

**Status (19/11/2026):** built, with unit tests; checked by the owner in the app.

## Milestone E17 — Paper bank account

**Goal:** paper trades are funded by a fake bank account. A trade opens only if the bank
can block its money, and its net P&L is deposited or deducted when it closes. The opening
balance is a parameter.

**Built:** `bank.opening_balance` and the metals' margin rates; `PaperBank`, one for every
market; the money a trade blocks and settles; `bank_ledger` (migration 015) with deposits
and withdrawals when the opening balance changes; `GET /api/bank` and the `bank` frame;
the bank strip on the dashboard and the ledger in the Journal. Design: spec §10.5.

**Status (20/11/2026):** built, with unit tests; checked end to end on the synthetic feed,
including a withdrawal, a refused trade and the deposit back.

## Milestone E18 — Pause bullion around US data releases

**Goal:** no GOLD or SILVER signal fires in a window around a US data release (CPI,
payrolls), where a 1-minute trend signal is mostly noise. The releases are a hand-kept
file; the window and what else it stops are parameters.

**Built:** `config/us-events.txt` and its loader; the `event_pause` gate; the window
parameters and the two switches (end a waiting signal, refuse a trade by hand); the reason
on the signal card. Design: spec §9a; signal.md §13.6, §13.8–13.10.

**Status (24/11/2026):** built, with unit tests.

## Logout (24/11/2026, not a milestone)

**Goal:** end the Upstox login on demand instead of waiting for the 03:30 expiry, and log
in again without restarting the app.

**Built:** `POST /api/auth/logout`, revoking the token at Upstox (best effort), deleting it
and closing the feed socket until the next login; Logout in the top bar, asking once before
it acts. Design: spec §4, §12.

**Status (24/11/2026):** built, with unit tests.

## Milestone E19 — Executed paper trades page

**Goal:** a page of the paper trades, where each one opens to why it was taken and how it
went: levels and fills, P&L, the signal, what the instrument did after it, and the
evidence at the minute it fired. Display only; nothing new is stored.

**Built:** `GET /api/paper-trades/{id}` with the trade and its signal; the Trades page
(`#trades`) with filters, open trades first at the live price with a Close button, closed
trades by day, and each trade's detail; the Journal keeping the bank and the summary cards.
Design: spec §12, §13.2 (Trades page).

**Status (25/11/2026):** built, with unit tests; checked by the owner in the app.

## Top bar redesign (25/11/2026, not a milestone)

**Goal:** the owner found the top bar scrolling sideways (Logout hidden off the edge at
1440 px), the items after the feed's tick age jumping as the number changed width, and
every control looking the same.

**Built:** the bar in groups (the brand linking home, the status strip, the page tabs, the
dashboard's tools, the app's tools, Login or Logout on its own); a fixed-width tick age;
the Config button showing the version only; wrapping instead of scrolling. Design: spec
§13.1, §13.2.

**Status (25/11/2026):** built, with unit tests; checked by screenshot at 1440, 1280 and
1024 px, dark and light.

## Performance pass (25/11/2026, not a milestone)

**Goal:** the owner asked for a performance review with changes that keep behaviour and
look as they are. Measured on the running app first: the backend had headroom; the cost
was in the browser, plus two bugs.

**Built:** latency sampled with one animation-frame callback per paint; `App` no longer
reading the slices that change with the frames; one shared clock per interval; SQLite
incremental vacuum, with `make compact` for an older file. Design: spec §10.4, §11, §14a.

**Status (25/11/2026):** built, with unit tests. `make compact` is not yet run on the live
database (it needs the app stopped).

## Review fixes (26/11/2026, not a milestone)

**Goal:** the owner asked for a code review and its five most important issues, fixed.
Each fix started with a test that failed on the old code.

**Built:** routes made `async` so they run on the event loop; the chain closing its minute
before the candles drive the bias; a late tick no longer reopening a flushed candle;
Logout during a reconnect; the gate reasons sent with the bias of the same minute.
Design: spec §7.1, §12.1.

**Status (26/11/2026):** built, with tests.

## Frontend review fixes (26/11/2026, not a milestone)

**Goal:** the owner asked for a review of the frontend and its five most important issues,
fixed. Each fix started with a test that failed on the old code.

**Built:** market time on the page (`lib/marketClock.ts`, re-based on each frame's
`t_mkt`, so a replay reads as the recorded day); the config-version tooltip; busy state per
row; the "applies from" minute after a save; a price flash no longer stuck. Design: spec
§12.2.

**Status (26/11/2026):** built, with tests.

## Milestone E20 — Paper trades opened by hand

**Goal:** open a paper trade with no signal (enhancement 23): any option in the chain
window, or a metal's future either way, with the signal rule's target and stop or the
trader's own; change the levels of any open trade; keep these trades out of the signal
stats.

**Built:** the ticket (`GET /paper-trades/ticket`, which never opens) and
`POST /paper-trades/manual`, from the option chain's prices and the bullion cards' Buy and
Sell; `PATCH /paper-trades/{id}/levels` and the LevelsEditor on the dashboard and the
Trades page; every set of levels a trade has had in `paper_trade_levels` (migration 016),
with a hand trade stored under `signal_id = 'manual'`; one entry gate for signal and hand
trades, the signal cut-off included; a `manual` scope in the stats. A follow-up
(enhancement 24) made targets and stops whole rupees everywhere (`round_levels`: half up,
a level rounded onto the entry moves a rupee out, the 0.05 stop floor). Design: spec
§9.3, §10.1, §11, §12, §13.2 (TradeTicket, LevelsEditor).

**Status (26/11/2026):** built, with unit tests.

## Milestone E21 — Gold BeES and Silver BeES on the BULLION tab

**Goal:** show the NSE gold and silver ETFs beside their metals (enhancement 25), display
only.

**Built:** the `bullion_etfs` setting; `market/etfs.py:EtfTracker` with its start quote
and 52-week range, each failing soft; the ETF ticks on the NSE path (`prices`, `ticks`);
the side markets' loading moved out of `_start` into `_load_side_markets`; an ETF card
with Details and a "NSE closed" note. On the way, two flaky tests were fixed
(`test_level_rounding`'s property test, `test_net_volume`'s volume baseline). Design: spec
§6.6 (Gold and silver ETFs), §13.2.

**Status (26/11/2026):** built, with unit tests; accepted by the owner without an
end-to-end check in the running app.

## Milestone E22 — Rates strip under the top bar

**Goal:** NIFTY, SENSEX, GOLD, SILVER, GOLDBEES and SILVERBEES with price and day change %
in a strip under the top bar on every page; a click opens the tab (enhancement 26).

**Built:** SENSEX subscribed (`BSE_INDEX|SENSEX`); `GET /api/quotes` and a throttled
`quotes` frame; `RatesStrip`, read through `LiveRatesStrip` so its frames never re-render
`App`. Design: spec §12, §13.2 (RatesStrip).

**Status (26/11/2026):** built, with unit tests; accepted by the owner without an
end-to-end check in the running app.

## Milestone E23 — Hover previews on Trades, Data and Latency

**Goal:** a read-only card on hovering the Trades tab (open trades), Data (stored data) and
Latency (latency numbers), with clicks unchanged (enhancement 27).

**Built:** one shared `HoverCard` (opens after 250 ms, keyboard focus too, Esc or a click
closes it), mounted only while open; `OpenTradesPeek`, `DataPeek` and `LatencyPeek`
reusing the panels' own data. Code comments' wrong enhancement tags on the ETF and rates
code were corrected. Design: spec §13.2 (TopBar, hover cards).

**Status (26/11/2026):** built, with unit tests; accepted by the owner without an
end-to-end check in the running app.

## Milestone E24 — GOLDM and SILVERM, and lots per contract

**Goal:** each metal can trade its mini; default lots per contract, changeable on the
ticket (enhancement 28).

**Built:** the minis loaded from the MCX file as contracts of their own; lots per contract
(`gold_lots`, `goldm_lots`, `silver_lots`, `silverm_lots`, a stored `lots` read as all
four); the ticket's Lots box; a signal's trade contract on the signal card. Follow-ups:
the tiles show only the metal in focus (enhancement 29), the mini cards get the metal
cards' Details (30), and each card's Details opens on its own (31). The per-metal choice of
contract to trade was retired by E29. A test that failed before about 12:20 IST
(`test_net_volume`'s ticks 700 minutes ahead) was fixed. Design: spec §6.6 (Minis), §10.1,
§13.2 (BullionCards, TradeTicket).

**Status (27/11/2026):** built, with unit tests; accepted by the owner without an
end-to-end check in the running app.

## Milestone E25 — Tabs by exchange: NSE and MCX

**Goal:** the dashboard's tabs grouped by exchange, NSE (NIFTY, BANKNIFTY, BULLION with the
ETFs) and MCX (one tab per metal), in place of one BULLION tab with a metal switch
(enhancement 32). Frontend only.

**Built:** `ETF_TAB` and `METAL_TABS` in the store, with a selected tab falling back when
its data goes; `lib/tabs.ts` and the grouped `IndexTabs`; NSE's BULLION as the ETF panel
alone with no chain; the metal switch removed; the rates strip opening the MCX tab or NSE's
BULLION. Design: spec §13.1, §13.2 (IndexTabs, MCX tabs, NSE BULLION tab, RatesStrip).

**Status (27/11/2026):** built, with unit tests; accepted by the owner without an
end-to-end check in the running app.

## Milestone E26 — The Journal as the bank statement; the summary on Trades

**Goal:** the Journal becomes the paper bank's full statement, every cash move with the
running figures, and the summary moves to the Trades page (enhancements 33 to 35).

**Built:** `PaperBank.statement`, worked out from `bank_ledger` and the funded trades with
no migration, and `GET /api/bank/statement`; the Journal rewritten as the statement with
market, kind and date filters. On the Trades page: the summary (`TradeSummary`,
`lib/tradeStats.ts`) heading the table, worked out from the rows shown, with profit
factor, expectancy, average R, best and worst, drawdown, the longest losing run and a
by-market table (it replaced the first build's summary cards); the table folding away;
neutral call / put / long / short tags in place of green and red. Design: spec §10.5
(Statement), §13.2 (Bank page, Trades page).

**Status (27/11/2026):** built, with unit tests.

## Milestone E27 — Chart intervals: 10 s, 30 s, 1 m, 5 m

**Goal:** the price chart can be drawn at 10 s, 30 s, 1 m or 5 m, on index and MCX tabs,
with its lines and net volume recomputed on those bars (enhancement 36). Display only.

**Built:** `CandleBuilder(bar_ms=...)`; `market/chart_bars.py:ChartBars`, 10 s and 30 s
bars from the tick bus, seeded from today's stored ticks at start (not in replay), 5 m
grouping the 1-minute candles; `indicators/chart.py` for the lines on any series;
`GET /api/chart/{name}?interval=` and the `chart_bar` frame; the interval buttons above the
chart, remembered in the browser. Design: spec §7.1 (Chart intervals), §12, §13.2
(PriceChart).

**Status (27/11/2026):** built, with unit tests. Seeding a recorded day (191,457 ticks over
six keys) takes about 1.2 s at start.

## Milestone E28 — Open trades stand out on the Trades page

**Goal:** the open trades in the Trades table are easy to notice (enhancement 37).
Frontend only.

**Built:** an open trade's rows tinted in the accent colour with an accent bar down the
left edge, and a pulsing dot before its name and on "Open now" (still under reduced
motion). Design: spec §13.2 (Trades page).

**Status (27/11/2026):** built, with a unit test.

## Milestone E29 — GOLDM and SILVERM: markets with their own signals

**Goal:** the minis are markets of their own, each with its market view, signals and MCX
tab, and its signals trade it (enhancement 38).

**Built:** GOLD, GOLDM, SILVER and SILVERM each with candles, book, bias and signals
(`bullion.py:MARKETS`); the peer each reads is the other metal's full future; a signal
trades its own contract; `gold_contract` / `silver_contract` retired (dropped when an old
version loads); margin by metal family; factor switches `factors.goldm` and
`factors.silverm`; four MCX tabs, one card each. Trades a GOLD signal opened in GOLDM
before this stay under GOLD. Design: spec §6.6 (Minis), §8.4, §9a, §13.2 (MCX tabs,
BullionCards).

**Status (27/11/2026):** built, with unit tests.

## Config drawer, wider (09/12/2026, not a milestone)

**Goal:** room to explain each parameter: what moving it does, where it started and where
it is explained, with the allowed range at the box.

**Built:** the drawer at about two thirds of the window, below the top bar and rates
strip; per parameter a Higher/Lower pair (`parameters/guide.py`, a test keeps it
complete), the params.toml default and the signal.md or spec.md section, sent by
`/parameters/schema`; the range hint under each input (`rangeHint` in `lib/config.ts`).
Enhancement 8c; design: spec §3.2, §13.2 (Config control).

**Status (09/12/2026):** built, with unit tests.

## Bank page (09/12/2026, not a milestone)

**Goal:** the Journal is called what it shows, the bank, and its statement reads either way.

**Built:** the Journal renamed Bank (tab, bank icon, `#bank`, with `#journal` still
opening it; component `BankPage`); the statement newest first by default, flipped from a
button or the Date header and remembered in the browser. Enhancement 39; design: spec
§13.1, §13.2 (Bank page).

**Status (09/12/2026):** built, with unit tests.

## Milestones E30 and E31 — US prices in the bullion bias

**Goal:** the bullion bias reads the US market in real time: each metal's US ETF and the
US dollar (E30, enhancement 40), then real yields and the miners (E31, enhancement 41).

**Built:** `feed/alpaca.py`, Alpaca's IEX market-data stream (market-data hosts only, a
test checks every address), the snapshot and the 1-minute bars; `market/us.py:UsTracker`
with its ticks on the tick bus as `US|<symbol>`, a side market recorded in
`bullion_ticks`; four votes in the bullion macro group, `us_metal` (GLD, SLV),
`us_dollar` (UUP), `us_real_yield` (TIP) and `us_miners` (GDX, SIL), each with its
`macro.us_*` full-strength parameter and a factor switch on the four bullion scopes; GLD,
SLV and UUP on the rates strip and in `quotes`; the metal card's US line. Design: spec
§6.8 (US prices), §9a, §13.2, §16; signal.md §13.3, §13.10.

**Status (09/12/2026):** built, with unit tests; run live from the evening of 09/12/2026,
all six symbols recorded (the latency and quote-filter work below measured the feed).

## Hiding an exchange's tabs (09/12/2026, not a milestone)

**Goal:** a trader watching only MCX (or only NSE) can put the other exchange's tabs away.

**Built:** each exchange label in the tab bar shows or hides that exchange's tabs ("NSE ▸ 3"
when hidden), remembered in the browser; the last open exchange cannot be hidden; a hidden
selected tab moves to the first open one; a hidden exchange's rates leave the rates strip too
(US prices stay), and the strip lists the NSE ETFs before MCX. Display only. Enhancement 42;
design: spec §13.2 (IndexTabs).

**Status (09/12/2026):** built, with unit tests.

## MCX and US latency (09/12/2026, not a milestone)

**Goal:** know whether MCX and US prices reach the page as fast as NSE's.

**Built:**
- The four price hops are kept per market: NSE as before, MCX and US suffixed.
- The backend times `bullion` and `quotes` frames an MCX or US tick set off and tags them;
  the browser times them too and posts them per market.
- The Latency hover card has NSE, MCX and US columns, and the debug overlay a section each.

Enhancement 43; design: spec §14a (Measurement).

**Status (09/12/2026):** built, with unit tests.

## US quote filter (09/12/2026, not a milestone)

**Goal:** stop US quote updates that no signal uses from loading the event loop and the
database.

**Built:** `feed/alpaca.py:TickMaker` sends every trade and every quote that moves the bid
or ask. A quote that moves only the sizes updates the symbol's state and is held back,
except a 10 s heartbeat that keeps thin symbols fresh. About 73% fewer US ticks and rows.
Enhancement 44; design: spec §6.8.

**Status (09/12/2026):** built, with unit tests; to be re-measured in US hours.

## NSE hours and a new day (09/12/2026, not a milestone)

**Goal:** no NSE work after the close, and no morning that opens on yesterday's session.

**Built:**
- The index candle builder and the chart's index bars keep to the NSE session
  (`MarketClock.in_session`): no evening or pre-open candles or fillers, so no evening
  NSE bias.
- A login on a later day replaces the running session with a fresh one
  (`AppState.start_session`, `FeedSession.fresh()`); the WS hub follows it.

Enhancement 45; design: spec §7.1, §4, §14.

**Status (09/12/2026):** built, with unit tests.

**Review fixes (10/12/2026):**
- the new-day swap is serialised, and the hub follows a fresh session even if its start
  fails;
- `started_day` is the day the start began;
- the pusher survives stale entries and drops queued flow with no page open;
- a tick after the close carries quiet minutes up to the close;
- `bullion_eval_lag` is reported (enhancement 43).

## A smaller hello (09/12/2026, not a milestone)

**Goal:** a smaller first frame, sent at every page load and reconnect.

**Built:** today's signals in `hello` are `SignalBriefOut`, the signal without its evidence;
the active signals keep theirs for the signal card. About 340 KB of the evening's 1.5 MB,
and the stored evidence is no longer decoded for the list. Enhancement 46; design: spec
§12.2.

**Status (09/12/2026):** built, with unit tests.

## Frontend review fixes (10/12/2026, not a milestone)

**Goal:** the findings of a full frontend code review, fixed. Enhancement 47.

**Built:**
- the theme applies before the chart reads its colours;
- the lost-backend band shows as soon as a connected page reconnects;
- a ping watchdog drops a half-open socket;
- the chart redraws in full when a series is replaced;
- an outcome still being scored is refetched;
- interval charts hold the bars that arrive while they load, drop a superseded answer
  and retry a failed load;
- nits: the version chip, re-renders, the ticket's re-quote and stale price, the history's
  evidence, and the `bullion_eval_lag` row (enhancement 43).

**Status (10/12/2026):** built, with unit tests. Item 13 (what R means) waits for the owner.

## Monthly currency futures (10/12/2026, not a milestone)

**Goal:** the macro group's dollar and USD/INR have a price again. Upstox's NSE file lists
weekly currency futures too; from 26/11/2026 the nearest of them was picked as the near
month, never traded, and left Dollar and USD/INR on "no price" for the indices and bullion.

**Built:** `parse_currency_futures` skips rows marked `weekly`, so the near month is the
monthly contract (live and replay).

**Status (10/12/2026):** built, with a unit test.

## Evidence info on hover (10/12/2026, not a milestone)

**Goal:** each evidence row says where its data comes from and what of it there is.
Enhancement 48.

**Built:** `EvidenceInfo` on each indicator result (source, hours, first and last minute
of data, last tick), filled in by the engines and the session's macro and US reads, stored
with the bias; an info icon on each Evidence row with a hover card.

**Status (10/12/2026):** built, with unit tests.

## Bullion OI and order flow after a restart (10/12/2026, not a milestone)

**Goal:** a restart in MCX hours does not leave the OI and order-flow votes warming up for
half an hour. Enhancement 49.

**Built:** `BullionTracker.restore` rebuilds the per-minute book and the backfilled
minutes' buy/sell split from the day's `bullion_ticks`, called from
`FeedSession.restore_bullion` after the candle backfill; only recording that runs up to the
restart (parameter `bullion.restore_max_gap_minutes`, 5).

**Status (10/12/2026):** built, with unit tests and a dry run on the day's recording.

## Dollar index taken out (10/12/2026, not a milestone)

**Goal:** no dollar-index vote in the index or bullion bias. Enhancement 50.

**Built:** the `dollar_index` vote, `macro.dollar_full_pct`, its factor switches and the
EUR/INR, GBP/INR and JPY/INR subscriptions removed; stored versions with them still load.

**Status (10/12/2026):** built, with unit tests.

## A more compact chart (10/12/2026, not a milestone)

**Goal:** the price chart takes less height. Enhancements 51 and 52.

**Built:** default chart height 320 to 256 px; the interval switch and the legend moved to
a column left of the chart (`ChartSide`); the net-volume pane down from a fifth of the
chart to an eighth.

**Status (10/12/2026):** built, with unit tests.

## MCX options as evidence (10/12/2026, enhancement 53)

**Goal:** GOLD and SILVER option chains feed the bullion bias with three votes (PCR
change, OI walls, IV skew) in a new `options` group, and show in an "MCX options" panel on
the MCX tabs. Signals and paper trades stay on the future.

**Built**, test-first, in nine tasks (their list is in `git show e915199:docs/plan.md`):
- The options read from the MCX instrument file with the future each is written on
  (`Instrument.underlying_key`), and implied volatility from Black-76 where the feed sends
  none.
- `BullionChains`: the series in use and its roll, the window of strikes placed on its
  future's price and re-centred at a minute's turn, a reading a minute, and the day's
  readings rebuilt after a restart.
- The `options` group with its parameters and factor switches. A vote with nothing to read
  is `warming`, so the bias is then what it would be without the options.
- The `bullion_chain` frame, the panel (a mini shows its metal's options) and the group in
  the Evidence table.

**Status (10/12/2026):** built, with unit tests; `make check` green. Not then seen on a live
MCX session: whether Upstox sends IV for MCX options, and how thin the strikes are.

## The gold and silver card across the panel (10/12/2026, enhancement 54)

**Built:** on an MCX tab the contract's card spans the main panel, the gold/silver ratio
sits in its price row beside Buy and Sell, and its Details shows the four groups in one
row on a wide screen (`components/BullionView`).

**Status (10/12/2026):** built, with unit tests.

## Target and stop sized from the ATR (10/12/2026, enhancement 55)

**Goal:** stops outside the market's ordinary 1-minute noise, so sudden spikes do not take
trades out, and closer stops when it is quiet; for the bullion futures and the index
options.

**Built:** `indicators/levels.py` (ATR now, the clamp, the levels); `signal.levels` and
`bullion.levels` with the ATR multiple, reward to risk, floor and cap; the index engine
sizes from the spot's ATR through delta, the bullion engine from the contract's own; the
new `target_basis = atr` re-applied for live levels and fills; the signal card's "ATR
levels" tag. Defaults chosen by the owner after a replay of the recorded trades.

**Status (10/12/2026):** built, with unit tests; replayed offline (enhancements.md item 55).

## Tools menu and the Data drawer (11/12/2026, enhancement 56)

**Goal:** see the raw data as it streams: every tick the broker sent, with all its fields,
and every frame the page was sent; with Config and Data under one Tools menu.

**Built:** `api/raw.py` (`RawTap` on the tick bus, a buffer of the last 2,000 ticks and
the `/ws/raw` socket, filtered per page, every 250 ms); the shared `Drawer`; `ToolsMenu`;
`ConfigControl` became `ConfigDrawer` and `DataPanel` the `Storage` strip of the new
`DataDrawer`, with its Broker ticks (`api/rawFeed.ts`) and Sent to browser
(`lib/frameLog.ts`, recorded by `MarketSocket`) tabs. The Latency toggle moved into the menu; its
hover preview (`LatencyPeek`) went with the top-bar button.

**Status (11/12/2026):** built, with unit tests; `make check` green.

## London and US sessions on the bullion chart (11/12/2026, enhancement 57)

**Goal:** read gold and silver moves against the hours London and the US market are open.

**Built:** `lib/sessions.ts` (the sessions in each city's own time, converted through its
time zone; bands for a range, the day's hours in IST); `SessionBands`, a lightweight-charts
series primitive in `components/PriceChart/sessionBands.ts`, drawing them behind the bars;
`PriceChart`'s `sessions` prop and legend lines; the `ChartSessions` checkbox under the
interval switch on MCX tabs, remembered as `tradedisha.chartSessions`. Frontend only.

**Status (11/12/2026):** built, with unit tests; `make check` green.

## P&L at the target and the stop (11/12/2026, enhancement 58)

**Goal:** see what a trade makes at its target and loses at its stop, in rupees after cost,
before opening it and while it is open.

**Built:** `lib/pnl.ts` (the server's `pnl_at` on the page, side-aware, a typed level
rounded as the server keeps it); `LevelPnl`, a line under the levels of the
`TradeTicket` and the `LevelsEditor`; At target and At stop columns in `OpenTrades`; a
"Net at target / stop" fact in a trade's detail on the Trades page. Frontend only.

**Status (11/12/2026):** built, with unit tests; `make check` green.

## The chart's last bar moves while it forms (11/12/2026, enhancement 59)

**Goal:** see the bar in progress on the chart, refreshed every 5 seconds, instead of
waiting for the minute to close.

**Built:** `ChartBars.forming` (each chart's open bars at every interval; the 5 m bar from
its closed minutes plus the one in progress) fed by `FeedSession._chart_current`; the
hub's `chart_forming` frame every 5 s when one moved; the store's `forming`,
`lib/chartSeries.ts:withForming`, `LiveMinuteChart` (the 1-minute chart) and
`LiveIntervalChart` drawing the open bar last; `PriceChart` gives the bar before a new
one its close (`update(..., true)`).

**Status (11/12/2026):** built, with unit tests; `make check` green.

## Fixes from the code-comment review (11/12/2026)

**Goal:** fix the faults found while commenting the codebase.

**Built:**
- **Chain minutes.** The first tick of a new minute closes the chain's minute before it is
  applied or re-centres the window (`ChainManager.on_tick`). Before, the closed minute's
  snapshot and `chain_minutes` rows carried the next minute's first price, and after a
  re-centre its new window and ATM. Replays of earlier days now record slightly different
  chain minutes from the ones stored live.
- **A failed start is undone** (`FeedSession._undo_start`). Its tasks are cancelled, its
  feeds closed, and its tick-bus, bias and chart wiring taken off, so a retried login
  wires everything once.
- **Hours gates** judge the moment they are given, its day included. The bullion gate read
  the clock's own status; the index gate read the clock when given 0.
- **Sockets.** The main socket's `pong` goes through the page's queue (one sender per
  socket), and a `ping` is parsed as JSON. A Data drawer joins in the same step as its
  `raw_hello` is built, so each tick reaches it once.
- **REST.**
  - `/signals`, `/signals/{id}` and the scorecard read the signals table, so they work
    before the feed starts.
  - `/data/usage` estimates the space freed as one share of the file (it was up to twice
    the file's size), and counts the days either table has.
  - `/health` drops the unused `milestone`, and its tick age uses the market clock.
- **Smaller fixes.**
  - Outcomes follow bought options only.
  - A signal's trade contract says whether it is expiry day.
  - The bias meter draws the focus's own `neutral_band`.
  - The signal table heads a metal's column "Future".
  - Signed figures use a true minus.
  - The frame log counts UTF-8 bytes.
  - The unused `fmtAge` is removed.

**Status (11/12/2026):** built test-first; `make check` green.

## A log file, and a Logs drawer (11/12/2026, enhancement 60)

**Goal:** keep the app's warnings and errors once the terminal closes, and read them, with
the feed's gaps, in the app.

**Built:** `tradedisha/logs.py` (`setup_logging`: the terminal and a rotating file of JSON
lines under `log_dir`, called by `create_app` when it runs for real; `read_entries`: the
file read backwards, newest first, by level and text); `api/logs.py` (`GET /logs`, and
`GET /logs/feed-events` with `feed_events_out` pairing each gap's start and end and
marking the ones noted when the app ran again); `FeedEventLog.recent`. Frontend: the
Logs drawer (`LogsDrawer`, `AppLog`, `FeedEvents`) under Tools → Logs.

**Status (11/12/2026):** built test-first; `make check` green.

## BANK NIFTY removed (14/12/2026, enhancement 61)

**Goal:** NSE covers NIFTY only: no BANK NIFTY tab, option chain, subscription or stored
data.

**Built:** `Settings.indices` is `["NIFTY"]` and `sector_indices` has NIFTY's sectors only;
BANKNIFTY left `INDEX_SPOT_NAMES`, the synthetic master, the `expiry_points` default,
`FACTOR_SCOPES` and `Factors` (a version saved with `factors.banknifty` still loads: the
key is dropped). The headline stock list and chips are NIFTY or other. Frontend: the
BANK NIFTY factor scope and chip colour are gone; the tabs follow the instruments. The
BANK NIFTY rows were deleted from `data/live.sqlite` and `data/tradedisha.sqlite` once,
by hand, with the app stopped (no tool kept for it).

**Status (14/12/2026):** `make check` green.

## No BULLION tab on NSE (14/12/2026, enhancement 62)

**Goal:** NSE's tabs are NIFTY alone; the gold and silver ETFs are prices on the rates
strip only.

**Built:** `lib/tabs.ts:tabGroups` takes the indices and the metals only; `ETF_TAB`,
`EtfTilesPanel`, `EtfCards` and `etfSummary` removed; the strip's ETF entries open no tab.
Backend unchanged.

**Status (14/12/2026):** `make check` green.

## Bias on hover (14/12/2026, enhancement 63)

**Goal:** hovering a bar on the 1-minute chart shows the bias worked out at that minute.

**Built:** `CandlesResponse` and `BullionCandlesOut` carry `bias`, today's `bias_minutes`
rows as `BiasPoint`s (`api/analysis.py:bias_points`, shared with `/bias/{index}/history`),
so `hello` has them; the store keeps `biasPoints` per index or metal, seeded from those
and added to by each `bias` frame. `LiveMinuteChart` passes them to `PriceChart`, which
shows a card by the cursor from the crosshair it already followed for net volume. The
other intervals pass none. No new frame, table or migration.

**Status (14/12/2026):** built test-first; `make check` green.

## Trade hints (14/12/2026, enhancement 64)

**Goal:** every open paper trade is hinted Book profit, Cut loss or Hold, with a reason,
wherever a trade is shown. Advice only.

**Built:** `engine/hints.py:trade_hint`, a pure rule (table and property tests) over the
trade's progress to target or stop, give-back from its best price, the market's bias label
and the time to square-off, tuned by the new `hints` parameter group. `PaperTradeManager`
tracks the best price on ticks and each market's label on its bias, works the hint out on
its housekeeping pass and at each bias, and records a change on the trade and in
`paper_trade_hints` (migration 017), keeping the first Book profit or Cut loss.
`PaperTradeOut` carries the hint and `first_exit_hint_net`; the trade detail its history.
Frontend: a `TradeHint` badge on the Open trades panel, the peek, the Trades page rows and
the signal card's open trades, replacing the "bias reversed" flag; the Trades detail shows
the hint, the first Book profit or Cut loss with its net, and the history.

**Status (14/12/2026):** built test-first; `make check` green.

## Spot gold and silver from cTrader (14/12/2026, enhancement 65)

**Goal:** the bullion bias reads the world spot price (XAUUSD, XAGUSD), which trades about
23 hours a day, from the owner's cTrader account; the credentials are entered in the app
and take effect without a restart.

**Built:** `feed/ctrader.py`, an asyncio client of cTrader's Open API (JSON over a
WebSocket, port 5036) that can send only the messages in `SENDABLE` (auth, accounts,
symbols, spot subscription, trend bars, heartbeat; a test checks no trading message is
there): handshake, a first-connect backfill of 1-minute and daily bars, spot events as
`CT|<symbol>` ticks at the mid, heartbeat, reconnect with backoff, stop on a refused token;
`refresh_tokens` for the token endpoint. `auth/ctrader.py:CtraderCredentials` keeps each
save, refresh or forget in `ctrader_credentials` (migration 018) over `.env`'s client id and
secret, and refreshes within three days of expiry. `market/world.py:WorldTracker` is the US
tracker's shape (`UsTracker` gained `_key`, `_source`, `_hours` hooks). `FeedSession` loads
it on the live feed, runs the stream as a task, restarts it on new credentials
(`restart_world`), refreshes once when cTrader refuses the token, and checks the token's age
hourly; `"CT|"` is a side-market segment. The bullion `us=` read gains the `world_metal`
vote (`indicators/macro.py:world_bullion_indicators`, parameter
`macro.world_metal_full_pct`, its own factor switch). `api/ctrader.py`: `GET /ctrader`, `PUT`
and `DELETE /ctrader/credentials`, `POST /ctrader/refresh`; `health.ctrader`; `CtraderChanged`
pushes the health frame; XAUUSD and XAGUSD join `quotes` and the Data drawer's new cTrader
group. Frontend: Tools → cTrader (`CtraderDrawer`), a warn chip beside Tools while the token
is missing or expired, and the two spot prices on the rates strip.

**Status (14/12/2026):** built test-first; `make check` green.

## Alpaca removed (14/12/2026, enhancement 66)

**Goal:** with cTrader's spot prices in (E65), take Alpaca and the US ETF votes out.

**Built:** removed `feed/alpaca.py`, `market/us.py` (its tracker now lives, standalone, as
`market/world.py:WorldTracker`; `Bar` moved to `feed/ctrader.py`), `us_bullion_indicators`,
the Alpaca settings and the session's US loading, stream and read; the bullion engines'
`us=` hook is `world=`. Parameters: `us_metal`, `us_dollar`, `us_real_yield`, `us_miners`
switches and the five US macro tunables retired (`RETIRED_FACTORS`, `RETIRED_MACRO`), with
a test that an old version still loads; `macro.world_window_minutes` replaces the US window.
Latency market "us" renamed "spot" on both sides. Frontend: `spotRead` replaces `usRead`
(the metal card shows spot), the strip and its tooltip read cTrader, factor labels gain
`world_metal` and mark the US ones retired, the overlay's Spot section.

**Status (14/12/2026):** `make check` green.

## Chart source: MCX or spot (15/12/2026, enhancement 67)

**Goal:** on an MCX tab, draw the chart from cTrader's spot price instead of the MCX future,
chosen from a dropdown at the top left of the chart.

**Built:** `ChartBars.add(..., minute_frames=True)` sends a chart's 1-minute closes as
`1m` bars; `FeedSession.attach_world` adds a chart per spot symbol (`XAUUSD`, `XAGUSD`),
`_minute_builder` routes a chart key to the builder that owns its minutes, `_seed_chart`
reads `bullion_ticks` with the spot tracker alone, and the housekeeping flushes the spot
minutes. Frontend: `ChartSource` (the dropdown, `lib/chartSource.ts`,
`tradedisha.chartSource`), `spotSymbol` in `lib/rates.ts`, and `LiveIntervalChart` takes
`1m`, `volume={false}` and `biasOf` for the spot chart.

**Status (15/12/2026):** `make check` green.

## Next expiry in the option chain (15/12/2026, enhancement 68)

**Goal:** NIFTY's Option chain panel can show the next options expiry's chain, chosen from
a dropdown in place of the expiry date; its strikes are on the feed only while it is shown.

**Built:** `resolve_index(..., expiry_rank)` and `option_expiries`; `ChainManager` with optional
store and events, re-centring each chain at its own expiry, and the current chain's
`next_expiry` (on `ChainOut`); `market/next_expiry.py:NextExpiryChains` (watchers counted,
subscribe and unsubscribe through the session's subscription queue, labelled `"<index> next"`,
baselined from the chain snapshot); `FeedSession.watch_next_chain` / `unwatch_next_chain`;
`/ws/next-chain/{index}` (`api/next_chain.py`); the synthetic feed lists the next expiry's
options. Frontend: `ExpirySelect`, `api/nextChainFeed.ts`, `lib/useNextChain.ts`,
`OptionChain`'s `expiry` slot and `ChainPanel`. The next expiry's ticks are not recorded. Tests
cover a re-centre then close leaving no key, two watchers, a new day's session, expiry day and
quick switching.

**Status (15/12/2026):** `make check` green.

## Backfill after a feed gap (15/12/2026, enhancement 69)

**Goal:** the minutes a feed outage carried forward are replaced with the real ones once
the feed is back: NSE and MCX from Upstox, spot XAUUSD and XAGUSD from cTrader.

**Built:** `CandleBuilder.fill`; `market/gap_backfill.py` (`repair_gap`, and `GapQueue`:
5 s wait, one retry at 60 s, one repair per exchange); `FeedSession._gap_over` at the end
of an NSE or MCX gap, `_repair_gap` (stores the index and bullion minutes, redraws the
index lines with `BiasEngine.redraw`, logs `gap_backfill`); `CtraderStream.on_gap` fetches
the bars missed since each symbol's last tick on a reconnect, put in by
`FeedSession._world_gap`; the `CandlesRepaired` event, on which `WsHub` sends every page a
fresh `hello`. No frontend change. Tests cover the fill rules, a failed key, a minute
Upstox lacks, a gap ending during a repair, an NSE and an MCX gap through the session, and
a cTrader reconnect.

**Status (15/12/2026):** `make check` green.

## Tab tickers in the top bar (15/12/2026, enhancement 70)

**Goal:** the open tab's prices in the top bar, marked at the day's high or low and on a
fast move; the login shown only as its button, Logout green while it is valid.

**Built:** `market/stats.py:price_ago` (the close of the minute that ended five minutes
ago, none across a gap) and `day_range`; `IndexStats` gains the future's day range and
change (`FutDay`) and each price five minutes ago; `BullionMetalOut.ago_5m`;
`WorldTracker.day_range` gives the spot symbols' range over the spot day
(`world.spot_day`, 18:00 to 17:00 New York; the spot history kept and fetched is now 1,440
minutes, a whole day), and `QuoteOut` carries it with `ago_5m`. Frontend:
`lib/tickers.ts` (the pair per tab, `fastMove`, `atExtreme`, `heldExtreme`),
`TabTickers`, `LiveTabTickers` and the `TopBar` `tickers` slot; the login pill is gone and
Logout is green. Tests cover `price_ago`'s window and gap, the future's figures, the spot
day (US standard and daylight time, the break, the weekend) and its range,
the new API fields, the tickers per
tab, the thresholds, the hold, and that a tick re-renders the tickers and not the page.

**Status (15/12/2026):** `make check` green.

## No Restore panels; a note on the Dashboard tab (15/12/2026, enhancement 71)

**Goal:** a top bar on one line: the Restore panels button goes, and the Dashboard tab
says when panels are minimised or closed.

**Built:** `Panels.hidden` (the panels minimised, and the headlines when off the page) and
`PANEL_NAMES` in `lib/panels.ts`, replacing `changed` and `restoreAll`; the TopBar's
`hiddenPanels` prop and its badge on the Dashboard tab; `RestoreIcon` removed. Tests
cover the list (once each, in panel order, the headlines closed or minimised, a moved
panel not counted) and the badge's count and names on every page.

**Status (15/12/2026):** `make check` green.

## Minimised headlines in the right-hand strip (15/12/2026, enhancement 72)

**Goal:** the headlines minimise into the right-hand strip as the option chain does; no
Headlines button on the top bar.

**Built:** `SideStrip` (`components/SidePanel/SidePanel.tsx`), a button per minimised
right-hand panel; `RightColumn` puts the expanded panels in the column and the minimised
ones in the strip (`chainName`, `onOpen` replace `newsHidden` and `onExpandAll`); the
headlines' hidden flag, `showNews`, the TopBar's Headlines toggle, `PanelFrame.onClose`
and `NewsIcon` removed; an old `tradedisha.newsHidden` is read once as minimised. Tests
cover each layout of the column and strip, the MCX options' name, the carried-over flag,
and the whole loop in `App`.

**Status (15/12/2026):** `make check` green.

## Lots on every paper trade (16/12/2026, enhancement 73)

**Goal:** the trader types the lots of a paper trade on the signal card and on an option's
ticket, not only on a future's.

**Built:** `POST /paper-trades` takes `lots` (`OpenRequest`), and `PaperTradeManager.open`
checks it with `_lots_refusal` before anything else and uses it over the default. The
signal card's `PaperTradeRow` holds a Lots box beside Paper trade, keyed by the signal.
`TradeTicket` shows its Lots box for options too. `lib/ticket.ts` remembers each market's
last lots (`rememberedLots`, `rememberLots`) and reads the index default from the
parameters (`defaultPaperLots`, selected in `Live.tsx:SignalPanel`). The lots parameters'
help text says they are defaults. Tests (`tests/test_trade_lots.py`, `SignalCard`,
`TradeTicket`, `lib/ticket`) cover lots typed and left alone, the range, the bank refusing,
a mini's contract and cost, the memory, and the API.

**Status (16/12/2026):** `make check` green.

## A chart of each trade (16/12/2026, enhancement 74)

**Goal:** a chart icon on every trade, open or closed, opening a drawer with the trade's
price over its life, its entry, exit, levels and hint changes, and its underlying.

**Built:** `GET /api/paper-trades/{id}/path` (`api/trade_path.py`, `path_step`) over
`TickStore.price_path` (the last price per step from `ticks` or `bullion_ticks`), with the
underlying (the index spot or the cTrader spot); `find_trade` shared with the detail endpoint.
At the owner's requests the target and stop became pills on the price scale with the entry and
exit, the underlying is coloured by its last minute's move for the trade (`trendOf`), a hint is
pinned above the lines only where it changes (`hintChanges`, `withLiveHint`, `HintPins`),
Underlying, Hints and Bias boxes show or hide each layer, and a bias bar runs along the top
(`bias` in the path from `bias_minutes`; `biasSegments`, `mergeBias`, `BiasBar`, its number
stamped at each 0.10 move, `biasStamps`), the pins and bar placed after the left scale. The
page: `TradeChartButton` on the Trades page rows and the Open paper trades panel sets the
store's `chartTradeId`; `App` opens `TradeChart` in a `Drawer`, which grows an open trade's path
from the live frames through a store subscription. `lib/tradePath.ts` (live points, gaps, the
point at a moment); `lib/chartTime.ts` holds the IST axis shift `PriceChart` used alone before.
Tests (`tests/test_trade_path.py`, `TradeChart`, `TradeChartButton`, `lib/tradePath`, the rows,
`App`) cover the step, the store query, the window open and closed, both markets' underlyings,
the bias minutes, gaps, no ticks, the hover readout, the bias bar's colours, hover and toggle,
and live growth.

**Status (16/12/2026):** `make check` green.

## A bias bar on the price chart (16/12/2026, enhancement 75)

**Goal:** the trade chart's bias bar along the top of the main price chart.

**Built:** the trade chart's bar moved to `components/BiasBar` (with clip edges for the price
scales) and its helpers to `lib/biasBar.ts` (`biasAlpha`, `biasStamps`, and `biasRuns`,
which gives each bar the latest minute recorded within it and joins bars showing the same
minute). `PriceChart` takes `biasBar` and places the runs from `timeToCoordinate` and the
bar spacing on the next frame after new bars, a scroll, a zoom or a resize; the bias hover
stays at 1 m. `LiveIntervalChart` now reads the bias at every interval (`biasOf`, given for
the index and metal charts too), and `App` has the **Bias** box (`ChartBias`,
`tradedisha.chartBias`). Tests (`lib/biasBar`, `BiasBar`, `PriceChart`, `ChartBias`,
`LiveIntervalChart`, `App`) cover the runs at 1 m, 10 s and 5 m, colours, stamps, clipping,
hover, the box and the bias at every interval.

**Status (16/12/2026):** `make check` green.

## Bias research, phase 1 (16/12/2026, enhancement 76)

**Goal:** measure how well each part of NIFTY's bias predicts, on a month pulled from
Upstox, fit evidence-based weights on three weeks and test them on the fourth; report and
recommend before anything in the app changes.

**Built:** `tradedisha/research/` and its command, `tools/research.py`:

- `history` and `pull` fetch the 1-minute candles, with OI, for every contract the app would
  have read each day; expired contracts come from the expired-instruments API and today
  from the intraday candles. The pull is paced, retries on 429 and can be resumed.
- `candle_ticks` and `rebuild` replay each day through the real pipeline, using
  `tools/score.py`'s replay, now public as `replay_day` with a `prepare` hook. A rebuild
  can take trial parameter changes (`--set`).
- `stats` gives rank IC over the period with a leave-one-day-out t, within-day IC, `fit`
  and `combine`.
- `challenger` runs the app's `SignalEngine` on a re-weighted bias as a shadow in the replay.
- `scoring` gives net rupees per signal.

The tests cover parsing, back-off and the token never being logged; candles and ticks
round-tripping; a rebuilt day; the challenger's shadow signals; the statistics against
hand-worked tables, with hypothesis properties; and the scoring. The findings are in
[bias_research.md](bias_research.md).

**Status (16/12/2026):** `make check` green. Phase 2 (a challenger in shadow in the app)
waits for the owner, and the report recommends against it for these weights.

## Docs baseline (16/12/2026)

**Goal:** a clean starting point for enhancement 77 (the apps: full, NSE only, bullion
only; planned in tdv2.md), so the module split starts from documents that say
what the app is, not how it got there.

**Done:** documents only; no code changed.
- `intent.md` rewritten as one set of requirements for the app as built, with every
  enhancement (1 to 76) and every recorded fix merged as if it had always been asked for.
  It also gains "The apps", the requirement of request 77. BANK NIFTY and the US prices
  leave scope as scope choices; the defaults match `config/params.toml`.
- `spec.md` rewritten in place as one design. Its section numbers (§1 to §17 and every
  cited subsection) are kept, since the code cites them; the reorganisation into the
  packages' parts stays with E77.11. Dated notes became facts, §17 keeps only the open
  checks, and statements that no longer held were corrected against the code (the
  instrument master is read into memory, not into `instruments`; the four contracts where
  two were named; the MCX options group; the Tools menu; the layout sketch).
- `enhancements.md`: items 48 to 76 taken out as merged (their text is in `feef431`);
  request 77 is recorded in intent.md and planned in tdv2.md; numbering carries on from 78.
- `tdv2.md`: the review's fixes and the owner's answers of 16/12/2026 (decisions 13 and
  14: a manual daily login on a server, and lean per-app checks on every `make check`).

## E77 — The owner's decisions, the builder's calls and what was found (16 to 19/12/2026)

Enhancement 77 (the apps: full, NSE only, bullion only) was planned in a document of its own,
`tdv2.md`, which the entries below name. Its design went into spec.md, its requirement into
intent.md and its steps into the milestones E77.1 to E77.11d here. What only it held is kept in
this section, as it was written, so some of it has since changed: the ETFs left the app (E78), the
server's plan is deploy.md (E86), the app has a sign-in (E108) and a fourth app, `shares` (E103).
The whole document, with its target structure, risks and checks, is in git:
`git show ed20db4:docs/tdv2.md`.

**The owner's decisions (16/12/2026):**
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

**The builder's calls** (stated so the owner could correct them):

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

**Checked against the code, and found while building:**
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

## Milestone E77.1 — Seams, no moves (16/12/2026, enhancement 77)

**Goal:** the first step of tdv2.md: cut the code paths that cross the planned
package boundaries (core, macro, nse, bullion, upstox) while every file stays where it is
and the full app behaves as before.

**Built:**
- `engine/bias_common.py` (`BiasComputed`, `OverlayPoint`, `breakdown_json`, `BiasStore`,
  `compute_overlays`, which now takes the calling market's `Trend` section) and
  `engine/signal_common.py` (`Signal`, `Gate`, `Direction` and the other literals,
  `ManualContract`, `LiveLevels`, the level rounding, `SignalStore`), taken out of the
  index's `bias_engine.py` and `signals.py`; bullion, paper trades, the API and research
  import them from there.
- `market/quotes.py`: the price helpers the ETFs took from `market/bullion.py`.
- `SubscriptionChange` moved to `feed/provider.py`.
- Macro tracks the MCX gold and silver near futures itself (`market/macro.py`), chosen by
  the same `resolve_commodity_months` as bullion's, so `build_view` / `build_info` no
  longer read `BullionTracker`. The key both want is subscribed once
  (`subscription_keys()` keeps the first of each). The session closes macro's quiet
  minutes on time, as it does every 1-minute builder's, so gold reads as it did off the
  bullion tracker. Two edges differ, both on late ticks: a gold tick older than the newest
  no longer moves freshness back, and a crude or USD/INR tick arriving over 2 s after its
  minute closed no longer changes that minute.
- `indicators/metals.py`: `peer_metal` and `world_bullion_indicators`, out of
  `indicators/macro.py`.
- `api/signals.py` split into the generic routes and a `SignalPart` per market
  (`api/nse_signals.py`: outcome, scorecard, flow; `api/bullion_signals.py`: the trade
  preview), listed in `AppState.signal_parts`. The wire format is unchanged.
- Research reads history through `feed/history.py:HistorySource`; Upstox's client is
  `feed/upstox_history.py:UpstoxHistory`, which reads the login through
  `auth.valid_token`. `tools/research.py` no longer reads `sessions`.

Tests: macro's gold equals what bullion's near contract gave (hypothesis, with backfill,
quiet minutes and the half-second flush) and the late-tick rule; macro and bullion pick the
same near month; the near future is subscribed once; every signal carries both market
keys and the fixed signal paths are not read as an id; the login is read only while valid
and never shown.

**Status (16/12/2026):** `make check` green. Two recorded days (15/12, and 16/12 to 23:09)
were replayed through the whole pipeline (NSE, bullion and macro, `replay_bullion`) before
and after, and compared row for row: every bias, every factor's score and every signal is
the same (4,162 and 3,951 minutes; 35 and 54 signals). Two HEAD runs of one day already
differ in a signal's `status_ts` and an evidence row's `last_tick_ts` (the bullion desk
runs on housekeeping time), so those two fields were left out. One display field moved:
after 23:13 the metals' USD/INR evidence shows its data from one minute later, as the
900-minute candle history is now trimmed a minute sooner (macro's quiet minute closes on
time). Committed as `5d88610`.

## Milestone E77.2 — Workspace and the move (17/12/2026, enhancement 77)

**Goal:** the second step of tdv2.md: turn `backend/` into a uv workspace and
move every module once into the package that owns it, so a package boundary is a folder
and a dependency from here on. Behaviour does not change. The owner's calls: the layer
folders stay inside each package and redundant file-name prefixes go
(`engine/bullion_desk.py` is `bullion:engine/desk.py`); the composition (`FeedSession`,
`main`, `app_state`, the API that serves both markets) stays in core behind an explicit
allow-list until E77.4 / E77.5; the shared test helpers become the development-only
`testsupport` package now.

**Built:**
- The workspace: a virtual root `backend/pyproject.toml` (members; the `dev` group, which
  names the three apps and testsupport so that a plain `uv sync` installs every member;
  the ruff, mypy and pytest settings) and seven packages under `backend/packages/`
  (`core`, `upstox`, `ctrader`, `macro`, `nse`, `bullion`, `testsupport`), each
  `src/tradedisha/<name>/` in the PEP 420 namespace `tradedisha`, with its tests beside
  it. Imports read `tradedisha.core.clock`, `tradedisha.bullion.engine.desk`.
- Three app packages, `backend/apps/{full,nse,bullion}`, each one declaration
  (`core:apps.py:AppDeclaration`: markets, connectors, role bindings) published as a
  `tradedisha.apps` entry point. Each has a test that its declaration equals its
  dependencies. Nothing selects an app yet (E77.5).
- The move was scripted (`git mv` and an import rewriter over one module map). Before it,
  two modules were split along the line: `instruments/resolve.py` gave
  `resolve_commodity_months` to core, and `engine/evidence.py` became core's generic
  rows, the index's and bullion's. While writing the boundary test, `price_ago` and
  `day_range` moved from nse's `market/stats.py` to core's `market/quotes.py`, since
  bullion's world prices and cards use them.
- Tests: those that need the whole app (the `client` fixture, `FeedSession`) or both
  markets are in `backend/apps/full/tests/`; the others are in the package their imports
  lead to. The `conftest.py` fixtures are `testsupport`'s pytest plugin. pytest runs with
  `--import-mode=importlib`; mypy runs strict over every `src` and `tests` with
  `explicit_package_bases`. The routes-on-the-loop test walks every package's `api`.
- `config/`: `nse/nse-holidays.txt`, `macro/mcx-holidays.txt`, `bullion/us-events.txt`,
  `core/news-stocks.txt`; the settings defaults follow. `params.toml` stays until E77.6.
- The boundary test (`backend/packages/core/tests/test_boundaries.py`, AST): core ←
  connectors, core ← macro ← {nse, bullion}; indicators import no api, feed or store
  module and no connector. 29 crossings are known, each with the milestone that removes
  it: the composition in core and the research tool's metals (E77.5), and the markets'
  Upstox and cTrader calls (E77.4). A new crossing fails, and so does an entry that no
  longer crosses.
- `test_doc_paths`: every backticked path in spec, signal, developer, dd, README,
  CLAUDE.md and the Open and Deferred enhancements names a file that exists. Those docs'
  paths were rewritten from the map and are now written `<package>:<path>`
  (`core:market/session.py`); spec §2's layout tree shows the workspace.
- The Makefile's `compact` command and the `python -m` commands in the docs follow
  (`tradedisha.nse.tools.score`, `tradedisha.core.tools.compact`).

Where each module went:

| `backend/tradedisha/...` | now |
|---|---|
| `__init__.py` | `core:__init__.py` |
| `api/analysis.py` | `core:api/analysis.py` |
| `api/auth.py` | `upstox:api/auth.py` |
| `api/bullion.py` | `bullion:api/snapshot.py` |
| `api/bullion_chain.py` | `bullion:api/chain.py` |
| `api/bullion_signals.py` | `bullion:api/signals.py` |
| `api/chain.py` | `nse:api/chain.py` |
| `api/ctrader.py` | `ctrader:api/routes.py` |
| `api/data.py` | `core:api/data.py` |
| `api/deps.py` | `core:api/deps.py` |
| `api/health.py` | `core:api/health.py` |
| `api/instruments.py` | `nse:api/instruments.py` |
| `api/logs.py` | `core:api/logs.py` |
| `api/metrics.py` | `core:api/metrics.py` |
| `api/news.py` | `core:api/news.py` |
| `api/next_chain.py` | `nse:api/next_chain.py` |
| `api/nse_signals.py` | `nse:api/signals.py` |
| `api/paper.py` | `core:api/paper.py` |
| `api/raw.py` | `core:api/raw.py` |
| `api/schemas.py` | `core:api/schemas.py` |
| `api/signals.py` | `core:api/signals.py` |
| `api/stats.py` | `nse:api/stats.py` |
| `api/trade_path.py` | `core:api/trade_path.py` |
| `api/ws.py` | `core:api/ws.py` |
| `app_state.py` | `core:app_state.py` |
| `auth/__init__.py` | `upstox:auth.py` |
| `auth/ctrader.py` | `ctrader:auth.py` |
| `clock.py` | `core:clock.py` |
| `config.py` | `core:config.py` |
| `engine/aggregator.py` | `core:engine/aggregator.py` |
| `engine/bank.py` | `core:engine/bank.py` |
| `engine/bias_common.py` | `core:engine/bias_common.py` |
| `engine/bias_engine.py` | `nse:engine/bias.py` |
| `engine/bullion_bias.py` | `bullion:engine/bias.py` |
| `engine/bullion_desk.py` | `bullion:engine/desk.py` |
| `engine/evidence.py` (`bullion_infos`, `peer_info`, `option_info`) | `bullion:engine/evidence.py` |
| `engine/bullion_signals.py` | `bullion:engine/signals.py` |
| `engine/evidence.py` (`candle_info`, `with_info`) | `core:engine/evidence.py` |
| `engine/hints.py` | `core:engine/hints.py` |
| `engine/evidence.py` (`index_infos`) | `nse:engine/evidence.py` |
| `engine/outcomes.py` | `nse:engine/outcomes.py` |
| `engine/paper.py` | `core:engine/paper.py` |
| `engine/signal_common.py` | `core:engine/signal_common.py` |
| `engine/signals.py` | `nse:engine/signals.py` |
| `events.py` | `core:events.py` |
| `feed/bus.py` | `core:feed/bus.py` |
| `feed/ctrader.py` | `ctrader:feed/stream.py` |
| `feed/history.py` | `core:feed/history.py` |
| `feed/provider.py` | `core:feed/provider.py` |
| `feed/replay.py` | `core:feed/replay.py` |
| `feed/synthetic.py` | `core:feed/synthetic.py` |
| `feed/upstox.py` | `upstox:feed/client.py` |
| `feed/upstox_history.py` | `upstox:feed/history.py` |
| `feed/upstox_proto/` | `upstox:feed/proto/` |
| `indicators/bullion_options.py` | `bullion:indicators/options.py` |
| `indicators/chart.py` | `core:indicators/chart.py` |
| `indicators/futures.py` | `bullion:indicators/futures.py` |
| `indicators/gift.py` | `nse:indicators/gift.py` |
| `indicators/greeks.py` | `core:indicators/greeks.py` |
| `indicators/levels.py` | `core:indicators/levels.py` |
| `indicators/macro.py` | `macro:indicators/votes.py` |
| `indicators/metals.py` | `bullion:indicators/metals.py` |
| `indicators/oi.py` | `nse:indicators/oi.py` |
| `indicators/premium.py` | `nse:indicators/premium.py` |
| `indicators/series.py` | `core:indicators/series.py` |
| `indicators/trend.py` | `core:indicators/trend.py` |
| `instruments/models.py` | `core:instruments/models.py` |
| `instruments/resolve.py` (`resolve_commodity_months`) | `core:instruments/months.py` |
| `instruments/resolve.py` | `nse:instruments/resolve.py` |
| `instruments/synthetic_master.py` | `nse:instruments/synthetic_master.py` |
| `instruments/upstox_master.py` | `upstox:instruments/master.py` |
| `logs.py` | `core:logs.py` |
| `main.py` | `core:main.py` |
| `market/backfill.py` | `upstox:market/backfill.py` |
| `market/bullion.py` | `bullion:market/tracker.py` |
| `market/bullion_chain.py` | `bullion:market/chain.py` |
| `market/candles.py` | `core:market/candles.py` |
| `market/chain.py` | `nse:market/chain.py` |
| `market/chain_manager.py` | `nse:market/chain_manager.py` |
| `market/chart_bars.py` | `core:market/chart_bars.py` |
| `market/etfs.py` | `nse:market/etfs.py` |
| `market/flow.py` | `nse:market/flow.py` |
| `market/gap_backfill.py` | `core:market/gap_backfill.py` |
| `market/gift.py` | `nse:market/gift.py` |
| `market/macro.py` | `macro:market/tracker.py` |
| `market/news.py` | `core:market/news.py` |
| `market/next_expiry.py` | `nse:market/next_expiry.py` |
| `market/quotes.py` | `core:market/quotes.py` |
| `market/session.py` | `core:market/session.py` |
| `market/stats.py` | `nse:market/stats.py` |
| `market/us_events.py` | `bullion:market/us_events.py` |
| `market/world.py` | `bullion:market/world.py` |
| `metrics/latency.py` | `core:metrics/latency.py` |
| `parameters/guide.py` | `core:parameters/guide.py` |
| `parameters/model.py` | `core:parameters/model.py` |
| `parameters/schema.py` | `core:parameters/schema.py` |
| `parameters/service.py` | `core:parameters/service.py` |
| `research/candle_ticks.py` | `nse:research/candle_ticks.py` |
| `research/challenger.py` | `nse:research/challenger.py` |
| `research/history.py` | `nse:research/history.py` |
| `research/pull.py` | `nse:research/pull.py` |
| `research/rebuild.py` | `nse:research/rebuild.py` |
| `research/scoring.py` | `nse:research/scoring.py` |
| `research/stats.py` | `nse:research/stats.py` |
| `store/chain.py` | `nse:store/chain.py` |
| `store/config_versions.py` | `core:store/config_versions.py` |
| `store/db.py` | `core:store/db.py` |
| `store/gift.py` | `nse:store/gift.py` |
| `store/migrations/` | `core:store/migrations/` |
| `store/ticks.py` | `core:store/ticks.py` |
| `tools/compact.py` | `core:tools/compact.py` |
| `tools/research.py` | `nse:tools/research.py` |
| `tools/score.py` | `nse:tools/score.py` |

**Status (17/12/2026):** `make check` green (1,226 backend tests, 704 frontend). A copy
of the tree with nothing installed passed `make check` after a plain `uv sync`, and
`uv run tradedisha` served the synthetic feed. The recorded day 15/12 was replayed
through the whole pipeline (`replay_bullion`) in the running app and compared with E77.1's
run of the same: every bias row, its evidence included, and all 37 signals are identical.
The scripted replay gives the same 35 signals and scores as E77.1's, and differs in one
evidence field at one minute: at 23:14, where E77.1 began to show the metals' USD/INR
data from a minute later, whether the 900-minute trim runs before that evaluation is
housekeeping timing. The page showed the NIFTY and MCX tabs, the bias with its evidence,
the macro group and the day's signals, with no console errors. Awaiting the owner's
check and commit. Committed as `55b62c5`.

## Milestone E77.3 — Synthetic MCX and macro (17/12/2026, enhancement 77)

**Goal:** the third step of tdv2.md: the synthetic feed carries MCX bullion and
the macro contracts, so the MCX tabs (and later the bullion-only app) can be worked on and
tested at any hour without a login.

**Built:**
- `core:instruments/synthetic.py`: the calendar helpers the NSE synthetic master had
  (`next_weekdays`, `monthly_expiries`), plus `day_of_month_expiries` (a fixed day, or the
  month's last business day, in listed months) and the future and option keys in the live
  file's shape (`MCX_FO|GOLD FUT 05 FEB 27`).
- `macro:instruments/synthetic_master.py`: USD/INR (NCD, last business day), CRUDEOIL (the
  19th), GOLD (the 5th of even months) and SILVER (the 5th of March, May, July, September
  and December), three months listed each, read back through the same
  `macro_contracts_from` as the live file.
- `bullion:instruments/synthetic_master.py`: GOLDM and SILVERM, and the GOLD and SILVER
  options (monthly series on the last business day, each on the metal's first future after
  it, 30 strikes a side), read back through `contracts_from` and `pick_series`.
- `core:feed/synthetic.py`: a `SyntheticUniverse` may have no spot. It then walks on its
  near future; its other futures follow at a carry (`linked`), its futures may carry open
  interest (`fut_oi`), and it may tick only while `is_open` says so. Volume is kept per
  future. A NIFTY-only stream with a fixed seed is tick for tick what it was before.
- `FeedSession` loads bullion and macro from the generated contracts when the feed is
  synthetic and the new setting `synthetic_mcx` is on (the default). A key held by both
  has one walk. Where hours are enforced the MCX keys tick in MCX hours and USD/INR in the
  currency market's (09:00–17:00, NSE days; `FeedSession.currency_clock`).
- `bullion_status()` treats MCX as open at any hour where hours are not enforced, as
  the index side already did.
- Found in the end-to-end check: the MCX options panel showed IV in the thousands. The
  bullion chain reads the feed's IV as a fraction (0.22 for 22 %), as Upstox sends it;
  the synthetic feed sent percent. The bullion universes now send a fraction
  (`SyntheticUniverse.iv_fraction`); NIFTY's synthetic chain keeps percent.

**Builder's calls (agreed with the owner):**
- `synthetic_mcx` is a setting, on by default; the test fixture turns it off, so the
  existing tests keep their NIFTY-only world and the MCX tests turn it on.
- Synthetic bullion has no start quote and no one-year range, so the cards show "—" for
  the day change and the range bar.

**Status (17/12/2026):** `make check` green (1,260 backend tests, 704 frontend). In the
running app on the synthetic feed (hours not enforced, after midnight) 138 keys were
subscribed, bullion was `live`, all four metals priced, and within three minutes the bias
table had rows for NIFTY, GOLD, GOLDM, SILVER and SILVERM; macro resolved USD/INR, crude,
gold and silver, and the GOLD options chain resolved. In the page: the four MCX tabs on
their own contracts (GOLD FUT 05 FEB 27, GOLDM 05 JAN 27, SILVER 05 MAR 27, SILVERM 26 FEB
27), the options panel with IV of 14–36 %, a GOLD future opened and closed by hand
(margin blocked, the bank settled). On the random walk the bias reached 0.56 in 30
minutes, short of the 0.60 entry; with `synthetic_trend_per_tick=0.02` all four metals
fired `BUY_FUT`, and a paper trade taken from the GOLD signal exited at its target. No
console errors; nothing above INFO in the log. Committed (`fbef674`).

## Milestone E77.4 — Connections (17/12/2026, enhancement 77)

**Goal:** the fourth step of tdv2.md: Upstox and cTrader sit behind core's
connection and capability protocols, so no market imports a connector and core imports
neither; the session reaches the brokers through a connection hub.

**Built:**
- `core:connections.py`: the `Connection` protocol and the capabilities (`InstrumentSource`,
  `CandleSource`, `QuoteSource`, `OptionChainSource`, `NewsSource`, `LoginState`;
  `ExchangeRest` is all of them; `SpotHistory` for a spot connection's backfill), in core
  types (`Quote`, `OptionSnapshot`, `InstrumentRequest`, `LoginNeededError`, the `CT|`
  spot key). The connector registry: `ConnectorDeclaration` in the
  `tradedisha.connectors` entry-point group. The roles `exchange_feed` and
  `spot_metals`, bound by the settings of those names. `StandIn` for replay and
  synthetic. `ConnectionHub`: role binding, keys counted per connection and per owner,
  one pump per stream onto the tick bus, upkeep before a stream opens and every half
  second (a refreshed token reopens the stream), `restart`, and health per connection
  with `limited`.
- `upstox:connection.py:UpstoxConnection`: the login (`AuthService`), the socket, every
  REST call on one shared client, and the instrument files (`UpstoxInstruments`: one
  `parse_instruments` over `InstrumentRequest`s; the kept files for replay and research).
  A 401 is `LoginNeededError`; a socket refused with 403 is the connection limit
  (`limited`, logged). `parse_news` moved here from core; `apply_baseline` to
  `nse:market/chain.py`.
- `ctrader:connection.py:CtraderConnection` with `CtraderFeed`: the spot stream as a hub
  stream, its credentials' hourly upkeep, one refresh after a refused token, and its bars
  handed over as core candles. `WorldTracker` takes core candles and a source label.
- The markets take capabilities: `macro.load_macro_contracts` / `backfill`,
  `bullion.load_contracts` / `enrich` / `backfill`, `enrich_etfs`, `GiftNifty.fetch`,
  `repair_gap`, `NewsService`, and the research pull (`find_master`, `plan_day`, `pull`
  through an `InstrumentSource`; the tool gets its sources from the connector's
  declaration).
- `FeedSession` keeps its shape (the split is E77.5) but owns a hub in place of the
  provider, the cTrader socket and its refresh tasks; `provider` is the hub's exchange
  stream. Subscription changes carry their owner. A replay with no connection reads the
  recorded instrument files through the connector's offline source.
- `main.py` opens every installed connector and includes its routers; the Upstox and
  cTrader routers find their connection in `AppState.connections`. `/health` gains
  `connections` and `feed.limited`; the Feed pill's tooltip names the connection limit.
- `core/tests/test_no_orders.py`: every installed connector is scanned for an order,
  position or trade call, and every Upstox URL must be a market-data or login one. The
  boundary allow-list lost every `E77.4` entry and the composition's connector imports.

**Builder's calls (agreed with the owner):**
- The connector registry comes now rather than in E77.5, and the role bindings are
  settings.
- The stand-ins bind `exchange_feed` alone: restarting the spot role must never restart a
  replay or the synthetic walk. `FeedSession.bind_spot` binds a spot connection on a
  started session (the live start does, and tests put cTrader beside the synthetic feed).

**Found (recorded, not changed):** a replay never plays the recorded `CT|` spot ticks: the
replay stream plays only subscribed keys and the spot keys were never subscribed, so the
world vote is empty in every replay. Kept as it was so replays match.

**Status (17/12/2026):** `make check` green (1,272 backend tests, 705 frontend). Replays of
15/12 and 16/12 (NIFTY, bullion and macro, flat out) give the same `bias_minutes` rows and
the same signals as before, field for field; the only differences are 182 MCX minutes of
16/12 recorded after the earlier dump was taken and `status_ts`, which varies run to run
(wall-clock timing in a flat-out replay). On the synthetic feed with MCX the hub
subscribes the same 54 keys in the same order. Committed (`3c9a167`).

## Milestone E78 — The NSE ETFs removed (17/12/2026, enhancement 78)

**Goal:** the owner's request to drop GOLDBEES and SILVERBEES for now, before the session
split (E77.5a) would have had to carry them across the NSE/bullion line.

**Built:**
- Removed:
  - `nse:market/etfs.py` (`EtfTracker`), the session's ETF load and wiring (owner
    `etfs`), and the `bullion_etfs` setting;
  - `etfs` in `/api/bullion` and the `bullion` frame (`BullionEtfOut`);
  - the raw tap's ETF group and the WS hub's ETF branch.
- The page: the rates strip drops its two ETF entries, and `BullionEtfOut` and `makeEtf`
  go.
- The tests that covered the ETFs are removed (`test_etfs.py`, `testsupport/etfs.py`, the
  ETF-only latency test), and the rest are updated.
- Docs: spec (§2, §3.1, §6.1, §6.4, §6.6, §12, §13.2, §14, §14a), README, CLAUDE.md, developer,
  dd and tdv2.

**Status (17/12/2026):** `make check` green (1,257 backend tests, 705 frontend). Committed
(`3bf4a53`).

## Milestone E77.5a — Module seam and session split (17/12/2026, enhancement 77)

**Goal:** the first of E77.5's four steps (tdv2.md): the composition leaves
core. The 1,825-line `FeedSession` splits into a core `Session` and three market parts,
and every other place that held both markets (WS hub, health, routers, raw tap, trade
path, research) takes what each loaded module contributes. `TRADEDISHA_APP` picks the
app.

**Built:**
- `core:modules.py`: `AppModule` (routers, ws routers, clock, market part, signal part,
  frames, quotes, research hooks), `MarketPart` (load, undo, stop, tasks, starting keys,
  side keys, tick notes, the three housekeeping phases, gap builders and repair, the
  synthetic universes, liveness, banner, health, paper trades, the raw tap's names), the
  `tradedisha.modules` entry points, `select_app` with `requires`. Each market package
  declares its module (`nse:module.py`, `bullion:module.py`, `macro:module.py`); the app
  declarations are in the order the session drives them, the first giving the clock and
  status.
- `core:market/session.py:Session` (renamed, no alias): the hub, the tick bus and
  `_on_tick`, prices, recording, chart bars, gap repair, subscription changes, and
  housekeeping in phases (every part's minutes, the chart, every part's timers, then gaps).
- `nse:market/part.py:NseMarket` (instruments, chains, candles, bias and signals, flow,
  outcomes, paper, backfill, GIFT, the next expiry, stats, index liveness),
  `bullion:market/part.py:BullionMarket` (tracker, restore, options, desk, world prices,
  MCX liveness and banner), `macro:market/part.py:MacroMarket` (the tracker and its
  `view` / `info` for the other two).
- `core:api/frames.py:FrameSource` with `nse:api/frames.py` and `bullion:api/frames.py`;
  the WS hub is generic. `/api/quotes` and the `quotes` frame come from the modules.
  NSE's candle and bias routes moved to `nse:api/candles.py`. Health gains `modules`; its
  banner and status are the first market's. Paper, the trade path and the raw tap ask the
  parts. Research asks the bullion module for a metal's contracts.
- `Settings.app` and `make backend|dev|start APP=nse|bullion`. The page reads absent hello
  parts as empty.
- Tests: `core/tests/test_modules.py` (order, phases, failed and fail-soft loads, one walk
  per key, `requires`), the NSE and bullion app tests, app selection; about 190 test
  references moved onto `nse_of` / `bullion_of` / `macro_of`. The boundary test's
  known crossings are empty.

**Builder's calls:** the ETFs were removed first (E78) rather than carried across the
split; the bullion app's status pill and banner follow MCX.

**Status (17/12/2026):** `make check` green (1,269 backend tests, 707 frontend). Replays
of 15/12 and 16/12 match the E77.4 dumps: 15/12's 4,162 bias rows are identical; on 16/12
two end-of-day bullion rows (23:55 SILVER, 23:57 GOLD) differ, as they already did
between two runs of the old code; signals differ only in `status_ts`. On synthetic, the
NSE and bullion apps serve their own routes and frames and 404 the other market's. On
the live feed (a copy of `live.sqlite`, after the NSE close) the full app loaded all three
markets with Upstox and cTrader connected: the MCX tabs, a bullion signal with its macro
group and spot price, the Data drawer's groups, and the trade paths of the day's NIFTY and
SILVER trades all worked, with nothing logged above INFO. Committed (`0bab8f1`).

## Milestone E77.5b — Replay per module (17/12/2026, enhancement 77)

**Goal:** the second of E77.5's four steps (tdv2.md): a replay plays what the
app's markets recorded, so the bullion app replays a bullion day on its own.

**Built:**
- `MarketPart.table` (`core:modules.py`): the table a market's ticks are recorded in and a
  replay plays: `ticks` for NSE, `bullion_ticks` for bullion and macro.
- `Session`: the replay plays the loaded markets' tables, merged by time
  (`ReplayProvider` takes a list of stores in place of `extra`); without `replay_date` the
  day is the latest in the first market's table; `replays_side_markets()` is
  `replay_bullion`, or always in an app with no market on `ticks`. The bullion and macro
  parts ask it in place of reading `replay_bullion`.
- The recorded cTrader spot ticks (`CT|`) are played: in replay the bullion part wants the
  world keys on the one stand-in stream, so the `world_metal` vote reads as it did live.
- `testsupport:replay.py:replay_recorded`, and tests: the spot ticks reach the world
  tracker; the bullion app replays `bullion_ticks` alone, takes its day from them and fires
  the GOLD signal; the NSE app replays `ticks` alone.

**Builder's calls (agreed with the owner):** the spot ticks are played, so replayed bullion
bias and signals change from earlier replays (NIFTY's do not).

**Found (recorded, not changed):** a flat-out replay is not always repeatable for the
bullion options votes (tdv2.md, "Found while building E77.5b").

**Status (17/12/2026):** `make check` green (1,272 backend tests, 707 frontend). With the spot
ticks still off, replays of 15/12 and 16/12 matched the committed code's (15/12 row for
row; 16/12 too on a second run, the first having hit the options-vote timing above). With
them on, NIFTY is unchanged and the world vote reads in every bullion minute: about 950
bias rows per contract change (mostly the macro group's weights, now shared with the world
vote), and the bullion signals go from 17 to 21 on 15/12 and from 24 to 28 on 16/12. The
bullion app replays 16/12 on its own (day from `bullion_ticks`, no flag) to the full app's
28 bullion signals, the same apart from fire times a fraction of a second apart.
In the running bullion app (`APP=bullion`, replay of 16/12 at 300×) the four MCX tabs,
the bias with the world vote, the chart's spot series and the spot quotes played through;
the NSE routes are 404 and nothing was logged above INFO. The page still starts focused on
NIFTY ("Waiting for instruments…" until a tab is picked) and its rates strip keeps empty
NIFTY and SENSEX entries: left for E77.9's per-module frontend. Committed (`4fe3208`).

## Milestone E77.5c — Settings per package (17/12/2026, enhancement 77)

**Goal:** the third of E77.5's four steps (tdv2.md): each package declares the
process settings it reads, and an app has only its packages' keys.

**Built:**
- `core:config.py:CoreSettings` (core's keys, each documented in a docstring;
  `settings_as`, `own_fields`, `home_dir`) and a model on it in each package:
  `NseSettings`, `MacroSettings`, `BullionSettings` (on macro's), `UpstoxSettings`,
  `CtraderSettings`. `AppModule.settings_model` and `ConnectorDeclaration.settings_model`
  name them.
- `core:appsettings.py`: `settings_class(app)` composes one class from the app's models,
  `load_settings` reads `.env`, then `.env.<app>`, then the real environment;
  `TRADEDISHA_HOME` (real environment only) replaces the repo root, and relative paths are
  the home folder's; `unread_keys` (logged once at start: a typo as a warning, another app's
  key as a note); `as_app` (the NSE replay tools run as the NSE app); `env_example`.
- `.env.example` is generated (`make env-example`, `core:tools/env_example.py`); the old
  hand-kept one had drifted (Alpaca, the ETFs).
- The parts' `settings` properties, the modules' clocks, the connectors and the tools read
  their own model; core's app clock no longer falls back to NSE's hours.
- `Connection.label` names a connection's prices in evidence ("cTrader (demo)"), so bullion
  never reads cTrader's host; in a replay the spot source reads "recorded spot prices". The
  cTrader drawer lists the spot keys wanted on its connection, not the symbol setting.
- Tests: `core/tests/test_config.py` (home paths, own keys, `settings_as`),
  `apps/full/tests/test_settings.py` (each app's keys, layered `.env`, unread keys,
  `as_app`, `.env.example` current); `testsupport:settings.py:FullSettings` for the
  tests; a package's own tests use its own model.

**Builder's calls (agreed with the owner):** one composed settings object rather than core
plus a dict (reads stay `settings.strike_window`); macro reads its own
`currency_holidays_file` (NSE's file by default). Mine: `replay_bullion` is core's (the
replay reads it); `ctrader_symbols` is bullion's (env name kept).

**Status (17/12/2026):** `make check` green (1,280 backend tests, 707 frontend). The real `.env`
loads with no unread key in the full app. On the live feed with that `.env` (a copy of the
database): the full app started with no unread-key line, Upstox and cTrader connected, the
cTrader drawer listed XAUUSD and XAGUSD, and GOLD's world vote named its source "cTrader
(demo)"; the bullion app started with 94 Upstox keys (no NSE one), cTrader connected and MCX
live. With an NSE key and a typo in the environment, the bullion app warns of the typo and notes
the NSE key.

## Milestone E77.5d — Logging and latency per app (17/12/2026, enhancement 77)

**Goal:** the last of E77.5's four steps (tdv2.md): every log line says which
app and package wrote it, each app has its own log file, and each app measures only its own
markets' latency.

**Built:**
- `core:logs.py`: a filter adds `app` and `pkg` to every record; the file is
  `tradedisha-<app>.log` (10 MB × 6), the terminal tags lines `[<app>]`; the older
  `tradedisha.log` is read as the full app's history. `read_entries` reads one app's files
  or every app's merged by time (`all_apps`), and filters by package; `/api/logs` takes
  `pkg` and `all_apps` and returns each entry's `app` and `pkg` (the drawer's controls for
  them are E77.9's).
- Settings `log_level` and `log_levels` (core's): a level per package, or per library
  logger (`httpx`); a key naming neither is a warning at start.
- One startup line (`main.py:startup_summary`): the app, its packages' versions, the role
  bindings, the feed, the home folder, the `.env` files present, the database and its
  schema version.
- Secrets masked in both outputs: credential-named parameters (`client_secret=`,
  `refresh_token=`, `code=`, JSON `"access_token"`, `Bearer`) and every value a connector
  hands to `hide_in_log` (Upstox: the API secret and each token; cTrader: the client
  secret and both tokens). Found while building it: cTrader's token refresh sends the
  secret and refresh token in the URL, and httpx logs every request URL at INFO, so the
  next automatic refresh would have written both into the log (none had yet).
- Latency: the fixed market list is gone. `AppModule.latency_hops` (nse: NSE's four;
  bullion: MCX's four and `bullion_eval_lag`) and `ConnectorDeclaration.latency_hops`
  (cTrader: the spot four) give the app's hops, `loop_lag` core's; `LatencyTracker(hops=)`
  keeps those alone and drops a sample of another market. The debug overlay shows a
  section only for a market whose hops `/metrics` lists.
- Tests: the log fields, file per app, legacy history, all-apps merge, package filter and
  levels (`apps/full/tests/test_logs.py`); redaction, and a login (Upstox) and a refresh
  (cTrader) against fakes writing no token or secret (`testsupport:logs.py:log_output`);
  a real start from a home folder writes one startup line to the bullion app's file, with
  the level and typo warnings (`apps/full/tests/test_startup.py`); each app's hops
  (`core/tests/test_latency.py`, `test_latency_markets.py`, the nse and bullion app
  tests); the overlay's sections.

**Status (17/12/2026):** `make check` green (1,307 backend tests, 708 frontend). The
bullion app on the live feed (a copy of the database, logs to a scratch folder): only
`tradedisha-bullion.log` written, every line `"app":"bullion"` and no `nse` package; the
startup line named the packages, `exchange_feed:upstox,spot_metals:ctrader`, the home
folder, `.env` and the database; `/api/metrics` listed MCX's, `bullion_eval_lag`, spot's
and `loop_lag` only, with live MCX and spot samples; none of the Upstox token, its API
secret or cTrader's secret and tokens anywhere in the file or the terminal. The check found
that a library which makes its loggers on first use (httpcore) was refused as "no package
or logger"; a key naming an installed module is now taken as its logger, and with
`{"httpcore":"DEBUG"}` only httpcore's lines turned verbose.

**Builder's calls:** the terminal tag is the app (the logger name already shows the
package); a value shorter than eight characters is not masked on its own; the startup
line names the `.env` files present in the home folder. Left for E77.7 (each needs a
migration, and E77.7 brings the schema work together): `feed_events.source` and `app` with
event kinds per package, the app on each `latency_samples` row, and `schema_versions` in
the startup line (it shows `user_version` until then). Left for E77.9: the Logs drawer's
package filter and "All apps" switch, and the frame log's module tags.

## Milestone E77.6a — Parameter sections per module (17/12/2026, enhancement 77)

**Goal:** the first of E77.6's two steps (tdv2.md): the parameters come in
sections, core's and one per market module, so an app reads and saves only its own
markets' values and no market reads another's.

**Built:**
- `core:parameters`: `ParameterSet` is a set of sections (`section(NseParams)`, `core`),
  with the sections of markets the app does not load kept as stored (`others`) and written
  back on every save. `ParamSection` (name, label, model, `from_flat`, guide, factor
  scopes) is what a module declares (`AppModule.params`); core's own is `CORE_SECTION`
  (`hints`, `bank`, `news`). `parameter_service` builds the app's service from its modules.
- The markets' models: `nse:parameters.py` (`NseParams`: NIFTY's groups, `paper`, its own
  `trend`, `macro` with crude, gold and the GIFT gap, and its switches) and
  `bullion:parameters.py` (`BullionParams`: `bullion` with the world vote's two fields,
  its own `trend`, `macro` with the window, age limit and USD/INR, and each contract's
  switches); `macro:parameters.py` holds the macro groups both build on. Each module's
  guide sits beside its model.
- Seeds per section, `config/core/params.toml`, `config/nse/params.toml` and
  `config/bullion/params.toml` (the `params_path` setting is gone). A section a version
  lacks is seeded as a version of its own (`seed <section>`); one no longer valid takes its
  file (`file defaults: vN <section> no longer valid`).
- A version saved before the sections is converted by every installed module's
  `from_flat` and saved split (`split per market`), every installed section in it, so no
  value changes in any app; the version list and a revert show such a version converted.
- Typed projections: each part reads its section through `params()`; core's shared code
  takes what it needs (`aggregate()` the weights and band; the paper rules and manager
  generic over the section, hints apart; the bank its `bank` group; a chart its market's
  trend; the macro view the reader's age limit).
- Schema paths carry the section (`nse.trend.ema_fast`, group `nse.trend`) with a heading
  per group ("NIFTY · trend", "Bullion"); factor scopes are paths in their section. The
  score tool's `--params` is a NIFTY file; the research tool's `--set` names NIFTY's fields.
- Frontend: values by section (`params.nse.bias`, `lib/params.ts:paramGroup`), factor
  scopes by path, the drawer's group headings from the schema, the version chip grouped
  by section and group.
- Tests: core's service and schema against a market section declared in the test
  (`core/tests/test_parameters.py`: seeding, a missing section seeded alone, saves keeping
  the other apps' sections, a flat version split and reverted, a section no longer valid);
  NIFTY's and bullion's models (`nse/tests/test_parameters.py`,
  `bullion/tests/test_parameters.py`); every installed section's guide, docs, seeds and
  switches, and a whole version of the build before the split converted field by field
  (`apps/full/tests/test_param_sections.py`, `apps/full/tests/fixtures/flat_params.json`); each
  app saves it split with every section; a chart's lines from its own market's trend.

**Status (17/12/2026):** `make check` green (1,340 backend tests, 711 frontend). Replays of
15/12 and 16/12 (with the recorded spot prices) against a fresh replay of the build before
(`72a8913`): signals identical apart from `status_ts` (39 and 58); every NIFTY bias row
identical; 12 of 4,162 and 4 of 4,144 bullion rows differ only by replay timing (a
`last_tick_ts`, or the peer metal read a moment either side of its candle close), as two
runs of the same build already do. The options chain's strike range in the source text
varies with when the chain re-centres, in the build before as well. On the live feed (a
copy of `live.sqlite`, MCX open): the full app split the database's flat v20 into v21 at
its first start, every one of its 186 values where it is read, and did not split again on
a restart; the Config drawer showed the Shared, NIFTY and Bullion groups; a save of one
NIFTY and one bullion value was in the next minute's bullion weights; a NIFTY and a GOLD
switch were each a version of their own, and GOLD's left GOLDM's factor alone. The NSE app
and the bullion app each showed only their own groups, saved their own section and kept
the other's unchanged, and refused the other market's switch (its message now says the
market is not in the app). Nothing above INFO in any of the three logs. Committed
(`48b7446`).

**Builder's calls:** listed in tdv2.md under "Parameters (E77.6a)". Until E77.6b a revert
restores every section the version holds.

## Milestone E77.6b — Revert per app, the filtered Versions list (17/12/2026, enhancement 77)

**Goal:** the second of E77.6's two steps (tdv2.md, decision 12): a revert in
an app changes only that app's markets, and its Versions tab lists the versions that
changed something it uses.

**Built:**
- `ParameterService.revert(n, tag, *, shared=False)` restores version n's sections of the
  app's own markets, and core's (`hints`, `bank`, `news`) only with `shared`. A market the
  app does not load keeps its values, as does a section version n lacks; a revert that
  would change nothing is refused like a save. `POST .../revert` takes `{tag?, shared?}`.
- `ParameterService.changes()`: each version's sections whose values differ from the
  version before (the first: all it holds), a version saved before the sections compared
  as converted, so `split per market` changes nothing. The versions API gives each version
  its `changed` sections and `GET /api/parameters` the app's `sections`, each with its
  name and label (`ParameterService.label`).
- The Versions tab lists the versions that changed one of the app's sections and the one
  in force, says how many others are hidden, and has "Show all"; each version shows what
  it changed. Revert says which markets it restores and has an "also restore shared
  settings (hints, bank, news)" box, off by default.
- Tests: core's service on its own sections (`core/tests/test_parameters.py`: a revert
  restores the app's market, the shared settings only when asked, another app's section
  never; a section the old version lacks keeps its values; what each version changed,
  through seeds, edits, flips, reverts and the split); a bullion revert keeps NIFTY's
  values and a full-app revert restores both (`apps/full/tests/test_param_sections.py`);
  the API's `changed`, `sections` and `shared` (`apps/full/tests/test_config_api.py`); the
  tab's filter, Show all, what changed and the box (`ConfigDrawer.test.tsx`).

**Status (17/12/2026):** `make check` green (1,346 backend tests, 713 frontend). On the live
feed (a copy of `live.sqlite`, MCX open), after a save in the full app that changed the
opening balance, NIFTY's setup threshold and bullion's macro share: the bullion app's
Versions tab listed the versions that changed Shared or Bullion (12 others hidden), each
with what it changed; a revert to v18 there brought back bullion's macro share alone,
in the next minute's bias for all four contracts, with NIFTY's threshold and the balance
kept; the same revert with "also restore shared settings" ticked brought back the
balance alone, booked by the bank as a withdrawal. The NSE app's tab hid the bullion-only
versions and the split (10 hidden), and "Show all" listed all 24. Nothing above INFO in
any of the three logs.

**Builder's calls:** the version in force is always listed, whatever it changed; "Show
all" is not remembered between openings of the drawer; one app runs on a machine at a
time (decision 5), so a save carries the other apps' sections as this app last loaded
them.

## Milestone E77.7a — Schema per package (18/12/2026, enhancement 77)

**Goal:** the first of E77.7's three steps (tdv2.md, "Database"; the owner's
call to build it in steps a, b and c): each package creates only its own tables, so an
app's database holds its own packages' tables alone.

**Built:**
- `core:store/db.py`: a `Schema` per package (its `store/migrations/NNN_*.sql`), tracked
  per package in the new `schema_versions` table. Core's always run first; the others are
  found through the `tradedisha.schemas` entry points (nse, upstox, ctrader; macro and
  bullion have no tables), so the store imports no market. `connect(path, schemas)` takes
  the schemas (`None`: every installed package's); `build_state` passes the app's own, so
  a file the bullion app makes has no NSE tables until the full or nse app opens it.
- The baselines: each package's `001_baseline.sql` creates its tables as migration 018 left
  them (`CREATE ... IF NOT EXISTS`, the old comments kept). Core's `002_drop_unused.sql`
  drops `app_state` and `instruments` (read by no code; empty in `live.sqlite`). The legacy
  chain (`core:store/migrations/001–018`) is gone from the tree.
- A database at 18 without `schema_versions` is adopted on the same path as a new one: the
  baselines change nothing and the versions are recorded. Any other unversioned file (below
  18, above, or one with tables but no version) is refused before anything is written, so
  the app does not start and the file is left as it was. `PRAGMA user_version` stays at 18,
  so a build from before the split sees the file as current.
- The startup line's `schema=` lists each package's version (`core:2,ctrader:1,nse:1,upstox:1`).
- Tests: the schema mechanics on fake packages (`core/tests/store/test_db.py`: fresh, named
  only, applied once, a failing file leaves nothing, refusal to the byte, adoption, every
  package with migrations registered); the baselines against the chain's schema
  (`apps/full/tests/test_schema.py` with `fixtures/legacy_018.sql`, generated once from the
  chain: columns, indexes and foreign keys equal; a file the chain built adopted with every
  row kept; the bullion app's file gaining the NSE tables in the full app); the bullion
  app's real start logs no nse schema (`test_startup.py`). The test of migration 014's
  cleanup went with the chain.

**Status (18/12/2026):** `make check` green (1,359 backend tests, 713 frontend). A copy of
`live.sqlite` (4.9 M NSE ticks, 7.4 M bullion ticks) was adopted in 0.01 s, with every table's
row count unchanged and the two unused tables gone. A second copy started in replay as the
bullion app (`schema=core:2,ctrader:1,upstox:1`, its NSE rows untouched), then as the full app
(`nse:1` added). The old `data/tradedisha.sqlite` (schema 4) is refused, byte for byte
unchanged. End to end in the running app (replay, the built page): the full app took over a
fresh copy at start; Bank showed the balance with realised P&L matching the original's banked
trades (₹2,52,724.92 over 150), Trades all 186 with a NIFTY trade's chart drawn from its ticks,
and the Config drawer v1–v21 (v21 being E77.6a's split, which this copy had not had yet). The
bullion app took over another fresh copy (no nse in `schema=`), replayed 17/12 with the four MCX
tabs, GOLD's bias, evidence, options and spot; the full app then opened that file, added
`nse:1`, and served NIFTY's chain from it. No error in any run.

**Builder's calls:** `user_version` frozen at 18 for older builds; a refused file is checked
before the WAL switch, which would otherwise rewrite its header; `schema=` in the startup
line moved here from E77.7b, with the table it reads.

## Milestone E77.7b — Feed events and latency per package (18/12/2026, enhancement 77)

**Goal:** the second of E77.7's three steps (tdv2.md, "Logging"): each feed event
says which package and app wrote it, each package declares its own kinds, and an app shows
its own events.

**Built:**
- `core:store/feed_events.py`: `EventKind` (label, problem, the market whose feed went
  silent, and a gap's `edge`), `FeedEventRow`, core's kinds, and `FeedEventLog` (moved from
  `core:store/ticks.py`), which writes `source` and the app.
- The kinds are declared where they are written: nse's `feed_gap*`, `backfill`,
  `next_chain` (`NseModule.event_kinds`), bullion's `bullion_gap*`, upstox's `logout`
  (`ConnectorDeclaration.event_kinds`). `core:modules.py:event_kinds()` gathers every
  installed package's and refuses a kind declared twice.
- The writers name their package. The session writes a re-centre under the market that
  asked for it, a gap's backfill under the market whose minutes it put back, and a logout
  under the exchange connector.
- Core's `003_events_per_package.sql`: `feed_events.source` and `app`,
  `latency_samples.app`, and the old rows given their package by kind and detail.
- `core:api/logs.py` pairs and names the events from the declarations (`GAP_EDGES`,
  `PROBLEMS` and NSE's special case gone). It pairs before filtering, then shows the app's
  packages' rows and core's rows of this app or from before the split; `all_apps` shows
  every row. Each row carries `label`, `source` and `app`; the drawer shows the label, and
  its own list of names is gone.
- Each latency summary records its app.
- Tests: pairing, labels and the filter on made-up kinds (`core/tests/test_feed_events.py`);
  the real kinds and the endpoint's filter (`apps/full/tests/test_logs.py`); every kind
  written is declared once (`test_feed_event_kinds.py`); the old rows' packages
  (`test_schema.py`); each writer's source (gap, re-centre, backfill, MCX gap and backfill,
  prune, logout); the app on latency rows; the equivalence test now cut at the baselines.

**Status (18/12/2026):** `make check` green (1,370 backend tests, 714 frontend). On a copy
of `live.sqlite` every row was kept and the 3,439 old events got their packages: nse 1,348
(171 backfills, 899 gap edges, 237 re-centres, 26 NSE backfills, 10 next chains, 1 late
gap), bullion 1,722 (1,585 gap edges, 17 metal re-centres, 120 MCX and spot backfills),
upstox 6 logouts, core 363. End to end in the running app (replay of 17/12, the built
page, one copy opened by each app in turn): the full app's Logs → Feed events showed every
event under its package's label, its own start at the top; the bullion app's showed MCX
gaps, metal re-centres, MCX and spot backfills, logouts, its own start and the history from
before the split, and no NSE event nor the full app's start and stop of a minute before;
`all_apps=true` brought those back. No error in either run.

**Builder's calls:** a row's source is the market it was written for; kinds from every
installed package; pairing before filtering; the drawer's "All apps" switch waits for
E77.9, with the App log's.

## Milestone E77.7c — Cleanup per app (18/12/2026, enhancement 77)

**Goal:** the last of E77.7's three steps (tdv2.md, "Data cleanup" and "Views
across markets"): each app lists and prunes only its own markets' raw ticks, a row two
markets share goes only when the last of them lets it go, a day's instrument files go with
their exchange's last ticks, and the bank says which of its rows are the app's own.

**Built:**
- Tick stores, declared by each package (`AppModule.tick_stores`): nse's "NSE ticks"
  (`ticks`), bullion's "MCX bullion ticks" and "Spot ticks", macro's "Macro ticks" (all in
  `bullion_ticks`, by key prefix). `core:modules.py:tick_stores()` gathers the installed
  ones and refuses an id declared twice.
- `core:store/owners.py`: the last-owner rule as a pure plan over each key's ticks per IST
  day (`plan_prune`: what goes, every store's mark after, and each store's holding, what it
  deletes and what it keeps for whom), the reads, the batched delete through the
  `(key, ts)` index, the marks, and `TickOwners`, which records a side-market key's owners
  once per key and day as its ticks are written.
- The session asks the hub who wants a key (`ConnectionHub.owners`) and maps the hub's
  owner names to markets by each part's `owners`.
- Core's `004_tick_owners.sql`: `tick_owners`, `prune_marks`, and the ticks recorded before
  owners were given owners by segment (the owner's call: every MCX key both macro's and
  bullion's, erring toward keeping).
- `core:api/data.py`: `/data/usage` answers per store as well as in total (the groups counted on
  a read-only connection in a worker thread: about 3 s on live.sqlite, which on the shared
  connection would have held the feed's writes up); `/data/prune-ticks` deletes day by day in
  time order through the `ts` index (key by key was about nine times slower: 57 s against 6.5 s
  for one day's 2.79M rows), takes `stores`, refuses another app's with 422, moves the marks,
  and removes the instrument files of each past day it emptied of an exchange's ticks
  (`InstrumentSource.forget`, upstox's over its daily files), never on the synthetic feed.
- The bank statement's rows carry `own`: false on a trade of a market the app does not
  load. The plain-row look on the Bank page is E77.9's.
- The Data drawer's Delete old ticks… lists the app's stores with tick boxes, says per
  store what another market still needs ("Counting…" until the figures for the chosen
  date are in), sends the ticked ones, and names the files removed.
- Fixed on the way: a bullion-only database has no `ticks`, which the session's chart
  seeding read at start (an error logged since E77.7a, caught; nothing else broke).
- Tests: the rule table-driven (a sole owner, a shared key kept until both let go, an
  earlier mark counting, no owners, an uninstalled owner, spot and MCX apart; pruning every
  store equals one prune of everything) and the owner writer
  (`core/tests/store/test_owners.py`); the prune tests moved to the store API
  (`test_prune.py`); the old rows' owners (`test_schema.py`); in the running apps, owners
  from the hub (the gold near future both macro's and bullion's), every hub owner one
  market's, the bullion app's stores and its prune leaving NSE's ticks and macro's shared
  gold, a full prune, 422, and the instrument files (`apps/full/tests/test_data_cleanup.py`);
  upstox's `forget`; `own` in the NSE-only app; the Storage tab.

**Status (18/12/2026):** `make check` green (1,403 backend tests, 718 frontend). On a copy
of `live.sqlite` (14/12 to 18/12, 12M ticks) the migration took about 4 s and gave 412
bullion and 400 macro owner rows; the per-store figures matched SQL counts (every store up
to 15/12: 5,133,097 rows, both tables; bullion's stores alone: 3,326,500 MCX rows kept for
macro). End to end in the running apps (replay of 17/12, the built page, one copy opened
by each app in turn): the bullion app's Data drawer listed MCX bullion, Spot and Macro
ticks and no NSE store; with Macro unticked, a prune of 14/12 deleted the 273,038 spot
ticks and kept the day's 1,640,524 MCX ticks ("still needed by macro"), the NSE ticks and
both instrument files; its bank statement marked the 48 NIFTY rows not its own and ended
at the full balance. The full app then deleted the rest of 14/12 (2,070,930 rows: NSE,
the MCX rows macro let go of, the currency futures) and that day's two instrument files.
That run showed two things, fixed: deleting key by key was slow (about 40 s for that day
during the replay; now about 10 s for 15/12's 2,789,129 rows, its files removed too), and
the preview showed the last answer while the next was still counting (several seconds
during a replay); it now says "Counting…". No error in any run.

**Builder's calls:** marks per store, not per market (bullion's two stores are pruned
apart); owners recorded for `bullion_ticks` only (`ticks` is nse's alone); a day with no
owner rows goes with any pruned store that holds its key; an uninstalled owner never lets
go; instrument files only for days the prune emptied, and never on the synthetic feed
(its database shares `data/` with the live one); usage counted off the shared connection.

## Milestone E77.8 — App gates (18/12/2026, enhancement 77)

**Goal:** tdv2.md decision 14, backend half: every `make check` proves the
NSE-only and bullion-only apps carry no import of a package they leave out, in an
environment that holds only their own packages. *Demo:* `.venv-bullion` has no
`tradedisha.nse`, and its gate is green.

**Built:**
- `tradedisha-testsupport` depends on core alone. `testsupport/app.py` keeps the core
  helpers (`app_state`, `feed_session`, `publish`, `wait_until`, `eventually`); the NSE
  ones moved to a new `testsupport/nse.py`, `bullion_of` / `bullion` / `metal_contract` to
  `testsupport/bullion.py`, `macro_of` to `testsupport/macro.py`, and `full_params` beside
  `FullSettings` in `testsupport/settings.py`, the full app's module. The plugin imports
  `FullSettings` only when a test asks for `settings`. `testsupport/apps.py:app_settings`
  builds an app's own settings class with the test defaults; the lean apps' tests use it.
- A smoke test per lean app (`apps/<app>/tests/test_<app>_smoke.py`): `create_app` on the
  synthetic feed loads the app's modules, serves routes from its own packages only, names
  exactly its packages in the startup line, sends a `hello` then a market frame (`chain`,
  `bullion`), and, in the gate, holds no left-out package in `sys.modules` (skipped where
  one is installed).
- `nse` and `bullion` app pyprojects carry a dev group (testsupport, pytest,
  pytest-asyncio, mypy, hypothesis) for their gate's environment.
- `tradedisha.testsupport.gate` and `scripts/app-gate.sh`: `uv sync --package
  tradedisha-app-<app>` into `backend/.venv-<app>`, then: no left-out package installed;
  mypy with the workspace's settings over the app's packages only (their sources the only
  ones on `mypy_path`); `pytest --collect-only` over the app's packages' tests; the app's
  own tests. `scripts/check.sh` runs both gates after the full suite; `make gate APP=…`
  runs one.

**Found while building:** mypy silences errors in any folder an editable install names,
testsupport's source among them, so a helper that the tests only reach through imports was
never checked: an `import tradedisha.nse` in `testsupport/app.py` passed mypy and only
collection caught it. The gate now lists as files the testsupport modules the app's tests
reach (an AST walk of their imports), and mypy catches it.

**Status (18/12/2026):** `make check` green (1,414 backend tests, 718 frontend), the two gates
adding about 4 s (NSE: 216 files typed, 655 tests collected, 8 run; bullion: 195, 533, 9).
`.venv-bullion` cannot import `tradedisha.nse`, nor `.venv-nse` `tradedisha.bullion` or
`tradedisha.ctrader`. Leak probes, each put back straight after: `import tradedisha.nse` in
bullion's tracker, in a bullion test, and in `testsupport/app.py` each failed the bullion gate
at mypy, and the one in the test failed collection as well. End to end: the bullion app started
from `.venv-bullion` itself (synthetic feed, a temp home, the built page) came up live with
modules bullion and macro, a startup line naming core, bullion, macro, upstox and ctrader
(schema core:4, ctrader:1, upstox:1), `/api/instruments` 404, the four MCX tabs and no NSE tab,
GOLD's price, options chain and chart live; no warning in its log, no console error. The page
still shows the NIFTY tickers and the empty index and chain panels: one page for every app until
E77.9's per-app bundles.

**Builder's calls:** the gate's `mypy_path` lists the app's own sources (the installed set;
`explicit_package_bases` needs them to name the modules), never every `packages/*/src`;
the gate runner lives in testsupport, so the full gates lint and type it; lint runs once,
in the full environment; testsupport helpers no test of the app reaches (`nse.py` in the
bullion gate) are left to the full gates.

## Milestone E77.9a — Frontend seams (18/12/2026, enhancement 77)

**Goal:** tdv2.md E77.9, first of three steps (the owner's call): the
frontend gets the backend's module seam with every file where it was, so E77.9b's move is
mechanical. The full app's behaviour is unchanged. *Demo:* the full app as before; the
full page against a bullion backend opens on GOLD with no NSE tab, rate or chain.

**Built:**
- `lib/modules.ts`: `FrontendModule` (name, hello part, frame handlers and their
  Sent-to-browser lines, a `MarketContribution` for a market) and `FrontendConnector`
  (top-bar control, Tools entries); `loadedModules` (filtered by `health.modules`),
  `moduleFor` (the market claiming a name, else NSE, the market for the rest),
  `ModulesContext`, `useModules`, `useFactorScopes`, `useTradeGroups`.
  `lib/registry.ts` lists the full app's modules and connectors in the backend's order.
- The modules: `lib/nse/module.ts`, `lib/bullion/module.ts` (with their rates, tickers,
  views and summaries beside them), `lib/macro/module.ts`; the connectors
  `lib/connectors.ts` (Upstox's login control in `components/UpstoxAccount`, cTrader's
  drawer and chip). Their components: `components/Live/NseLive.tsx` and
  `BullionLive.tsx` (the bullion chart's source and sessions preferences moved there).
- One store per module: core's `useMarketStore` keeps the name-keyed generic slices and a
  `tabs` record; `useNseStore` and `useBullionStore` hold the markets' own. One tab rule
  in core (`settleTab`) replaces the two fallbacks.
- `api/ws.ts`: core's frames in the switch, the markets' through `frameRoutes`; `hello`
  runs core's part, each module's, then the tab rule. The frame log records each frame's
  owner. `api/types.ts` keeps core's types; `nseTypes.ts` and `bullionTypes.ts` hold the
  markets'.
- The shared files take the focus market's contribution instead of branching on metals:
  the banner, TopBar's pill and account slot, the rates strip (each market's part; the
  separators in CSS), tickers, ToolsMenu (the connectors' entries), signalBias, factors,
  tradeStats, TradeChart's underlying, App's close block and trade markets.
- Tests: `resetStores`, `WithModules`, `makeHealth`, `makeHello`; the registry and the
  filter (`lib/modules.test.ts`), frame-route ownership and uniqueness (`ws.test.ts`), the
  tab rule (`store.test.ts`), and a bullion-only `App` test.

**Status (18/12/2026):** `make check` green (backend unchanged; frontend 89 files, 730
tests). The `App` re-render checks hold. End to end on the synthetic feed (a temp home,
the built page served by the backend): the full app as before on NIFTY (pill, tickers,
rates strip, tiles, chain, market view) and on GOLD (MCX pill, card, MCX options, the
chart's source, sessions and bias); the bullion app's page opened on GOLD with only the
MCX tabs and GOLD and SILVER on the strip, and a manual GOLD paper trade opened and
closed, the Trades page's market filter listing the four contracts alone. No console
warning, no warning in either log.

**Builder's calls:** see tdv2.md "Builder's calls", Frontend seams (E77.9a).

## Milestone E77.9b — Frontend layout and per-app builds (18/12/2026, enhancement 77)

**Goal:** tdv2.md E77.9, second step: the frontend in tdv2's layout, its
boundaries enforced, and each app's page built with that app's markets and connectors
only. *Demo:* the bullion page carries no NSE code, the NSE page no cTrader; each builds
through the guard.

**Built:**
- The move (221 files, `git mv`, imports rewritten by a script): `src/core/` (App, the
  socket, client, core's store, shared components and lib, `test/`), `src/modules/{nse,
  bullion,macro}/` (each module's declaration, store, types, components, fixtures),
  `src/connectors/{upstox,ctrader}/` (each connector's `index.ts`, its REST calls in
  `api.ts`; cTrader's types), `src/apps/{full,nse,bullion}.ts` (each an `AppDefinition`).
- `main.tsx` imports the app from `@app/modules` and renders `<App app={APP}/>`.
  `vite.config.ts` points the alias at `apps/${TRADEDISHA_APP}.ts` (else the repo `.env`'s,
  else full; any other name fails), and `flavourGuard` fails a build whose bundle holds a
  module or connector the app file does not import. `make dev`, `make frontend` and
  `make start` pass `APP` on.
- ESLint's local rule `boundaries/folders` (`eslint.config.js`): core imports no module,
  connector or app (its tests the full app's list and `apps/test`); a module core, macro
  and itself; a connector core and itself; only `main.tsx` names `@app/modules`.
- Tests: each module's own moved into it (rates, summaries, views, store, banner, pill,
  fixtures); the ones across markets into `apps/` (`full.test.tsx`, `full.hello.test.ts`,
  `full.rates.test.ts`, `full.tickers.test.ts`); Upstox's login and logout in the top bar
  to its connector. New: `apps/nse.test.tsx` and `apps/bullion.test.tsx` (each page's
  tabs, strip, panels and Tools), `apps/apps.test.ts` (each list against `backend/apps`).
- `scripts/app-gate.sh` builds the app's page through the guard and runs its page tests.

**Status (18/12/2026):** `npm run check` green (104 files, 740 tests). Bundles: full
259.4 kB, nse 234.9 kB, bullion 240.5 kB (JS, before gzip). The bullion bundle holds no
`max pain`, no next-chain socket; the nse bundle no `/api/ctrader`. Leak probes, each put
back at once: a bullion file importing an NSE file, NSE's importing bullion's types, macro
importing NSE's store, core importing a module or `@app/modules`, a connector importing the
other or a module, and a core test importing a module's fixtures were each refused by the
rule with its reason; the bullion build with an NSE import and the NSE build with a cTrader
import each failed in `flavourGuard`, naming the file; the app list test failed when the
NSE app listed cTrader. End to end on the synthetic feed (a temp home), each backend serving its own
page built with `TRADEDISHA_APP`: the full app as before (NSE and MCX tabs, NSE's flow
line, GOLD's card, MCX options and chart source, Tools → cTrader opening its drawer on its
own API, the latency overlay's NSE, MCX and Spot sections); the bullion page opened on
GOLD with the MCX tabs alone, GOLD and SILVER on the strip, the overlay's MCX and Spot
sections only, Tools → cTrader, and a manual GOLD short opened and closed, the Trades
filter listing the four contracts; the NSE page showed NIFTY alone, NIFTY and SENSEX on
the strip, the overlay's NSE section only, and Tools without cTrader. No console warning,
no warning in any of the three logs.

**Builder's calls:** see tdv2.md "Builder's calls", Frontend layout and builds (E77.9b).

## Milestone E77.9c — Views across apps (18/12/2026, enhancement 77)

**Goal:** tdv2.md E77.9, third step: the page uses what the backend already
gives for a database shared by apps. *Demo:* the NSE page's Logs show the bullion app's
lines and events with All apps, and its Bank shows a GOLD trade as a plain row.

**Built:**
- Logs drawer: an "All apps" switch in both tabs (`all_apps`), held by the drawer, with an
  app column while on; the App log's package filter (`pkg`): the app's own packages from
  its `AppDefinition`, then any other seen. `LogQuery` gains `pkg` and `allApps`,
  `fetchFeedEvents` `allApps`.
- Bank page: a statement row with `own` false (another app's market's trade) shows its
  trade as plain text, no link to the Trades page; its money as any row.
- Tests: the drawer's tabs and switch, the query strings (`core/api/client.test.ts`), the
  plain row, and each lean app's package list (`apps/nse.test.tsx`,
  `apps/bullion.test.tsx`).

**Status (18/12/2026):** `npm run check` green (105 files, 749 tests); `make check` green.
End to end on the synthetic feed, the bullion app (:8001) and the nse app (:8002) running at
once on one temp home, each serving its own page: a GOLD short opened and closed by hand
in the bullion page (net −₹2,921.64); the nse page's Bank showed its Blocked and Settled
rows as plain "GOLD FUT short" with no link and that title, and the balance
₹24,97,078 as the bullion app's. The nse page's Logs listed core, nse, macro, upstox (then
uvicorn, seen); All apps added the app column, "every app's log", the bullion app's
lines (the trade's open and close) and `bullion` to the list, whose filter kept only
bullion's line; on Feed events the switch was still on, showing both apps' starts and
bullion's re-centres, and off, the nse start alone. No console warning, no warning in
either log.

**Builder's calls:** see tdv2.md "Builder's calls", Views across apps (E77.9c).

## Milestone E77.10 — Bundles and the home folder (18/12/2026, enhancement 77)

**Goal:** tdv2.md E77.10, local only (the owner's call: the Linux server,
systemd, Caddy and the two-machine day are not planned for now). *Demo:* an app's bundle,
copied out of the repo, runs on a fresh home folder, and an upgrade keeps the home's data
and config edits.

**Built:**
- `scripts/build.sh <app>` (`make build APP=…`) writes `dist/<app>/`: the app's wheels
  and its packages' (from `uv export`'s workspace lines), the page built through the
  guard, the default config files the app reads (`core:tools/config_files.py`: its
  sections' seeds and its settings' files), the app's `.env.example`, a `pyproject.toml`
  naming each wheel as its source and pinning every library to `uv.lock`
  (`constraint-dependencies`), `run.sh`, `MANIFEST` and a README. `--run` runs it:
  `make start APP=…`, with the repo as home (`TRADEDISHA_HOME` when set).
- `run.sh`: the home is `TRADEDISHA_HOME`, else `~/tradedisha`; each default config file
  the home lacks is copied in, never over one already there; `uv sync`; then the app,
  with `TRADEDISHA_APP` fixed to the bundle's and its own page.
- Health's `app` is the app's name (it was the constant `tradedisha`); the page shows a
  red band when the server runs another app.
- One app per host at a time is documented (spec §3.1, README, CLAUDE.md), not enforced.

**Status (18/12/2026):** `make check` green (backend 1419 passed; frontend 105 files, 751
tests). Bundles: full 7 wheels (412 kB) + page 704 kB, 51 settings keys; nse 5 wheels
(328 kB) + 680 kB, 45 keys, no ctrader wheel; bullion 6 wheels (312 kB) + 688 kB, 42 keys,
no `tradedisha/nse` in any wheel and no NSE `params.toml` (only macro's
`nse-holidays.txt`). The bullion bundle, copied out of the repo, on a fresh temp home
(synthetic, port 8001): `./run.sh` copied the six config files, health gave
`app: bullion`, the page opened on GOLD (MCX tabs only, no banner), a manual GOLD short
opened and settled in the bank, the log was `tradedisha-bullion.log`, and the 25
installed libraries equal the pins (and only the six bullion-app packages are
installed). Upgrade: an edited `config/bullion/us-events.txt` in the home, a rebuilt
bundle in place of the old: nothing copied over it, the edit read (1 release), parameters
still v1, the trade kept. `make start APP=nse` (a temp home, port 8002) built and ran the
NSE bundle (`app: nse`). The bullion page served by the NSE server showed "This page is
the bullion app's, but the server runs the nse app…". `build.sh ..` and `build.sh gold`
are refused. End to end, `make start APP=full` on a temp home (port 8003): the bundle's
seven packages started, health `app: full` with no banner, the NIFTY and four MCX tabs and
NIFTY, SENSEX, GOLD and SILVER on the strip, a NIFTY 24600 CE paper trade opened from the
chain and closed (settled in the bank), the GOLD tab's ticket, Tools with cTrader, and the
Logs package list core, nse, bullion, macro, upstox, ctrader. No console warning, and no
warning in any log.

**Builder's calls:** see tdv2.md "Builder's calls", Bundles, as built (E77.10).

## Milestone E77.11a — intent.md brought up to date with E77 (18/12/2026, enhancement 77)

**Goal:** tdv2.md E77.11, first of four steps: intent.md says what the apps
do as built, and the owner gets every requirement changed.

**Changed in intent.md** (before → after):
- **The server.** "Runs on the trader's own computer or on a cloud server, opened from
  anywhere" (Purpose, Who it is for, a success criterion, The apps, Before it can run
  live) → runs on the trader's computer; a cloud server is wanted later and not planned
  for now, listed under "Considered and left for later", with its prerequisites (the
  domain, a second broker API application) kept as "for later".
- **Success.** "Gold and silver on a server through the evening beside the index app" →
  either app on its own, switching between them on one computer with the whole history.
- **One app at a time** → the same, and nothing stops a second one starting: keeping to
  one is the trader's part, with why (prices recorded twice, settings undone).
- **New in The apps:** each app has its own page (its markets' tabs, rates, panels,
  tools; it opens on its first market); an app comes as a folder copied onto the machine,
  its history, settings and edited lists kept apart, so a newer folder keeps them.
- **Apps on different machines:** "at the same time, the index on the computer and gold
  and silver on a server" → independently, each with its own history.
- **The bank's plain line:** "(date, contract, result)" → its date, contract and side,
  and its money like any line, without its detail or a way to open it.
- **Deleting ticks:** an app deletes only its own markets' ticks; ticks more than one
  market reads are kept until each has let them go, and the app says what is kept and for
  whom. The Data drawer shows one set of figures per market.
- **Log and feed events:** each app keeps its own log, and every entry names the app and
  the part that wrote it; the Logs drawer narrows to one part and shows every app's
  entries at a switch.
- **Tools:** the spot-price provider's credentials only in an app with gold and silver.
- **Versions:** the list shows only the versions that changed something the app uses.
- **Latency:** shown for each market the app runs.
- **Defaults:** "the log keeps 10 MB a file and five older files" → each app's log does.

**Not changed:** the ETF lines (the rates strip, NSE's read-only instruments). Their
removal is enhancement 78, which stays in enhancements.md until the owner merges it.

**Status (18/12/2026):** `make check` green.

## Milestone E77.11b — spec.md in parts, renumbered (18/12/2026, enhancement 77)

**Goal:** tdv2.md E77.11, second of four steps: spec.md laid out by package, in
seven parts, renumbered once, with every citation rewritten in the same change.

**Built:**
- **spec.md in seven parts** (decision 8): I. The suite (§1–4), II. Core (§5–13), III.
  Connectors (§14–15), IV. Macro (§16), V. NSE (§17–22), VI. Bullion (§23–27), VII.
  Quality (§28–31). Each section opens with its package and code root. The text was moved,
  not rewritten (a script took every line of the old file exactly once): old sections
  that mixed packages were split at their bullets (old §6.1, §6.6, §6.8, §8.6, §9a, §12.1's
  route table, §13.2's components, §14's logging), with a joining line where a section
  now opens differently, and three citations of a section to itself turned into "above"
  or "below".
- **Citations rewritten** from the map below: 531 in 140 files (spec.md itself, code
  comments and tests in every package, the page's sources, the parameter guides' `SPEC`
  entries, signal.md, developer.md, dd.md, README, CLAUDE.md, strike_ladder_analysis.md).
  The 236 citations of a split section were each chosen from their context, 65 of them
  by hand. Two old
  comments were also wrong and are corrected: "spec §13" (the frontend) where the log was
  meant, now §13, and `core:market/quotes.py`'s mention of the removed NSE ETFs.
- **`core:tests/test_spec_citations.py`:** every `§` citation in code, tests, the page and
  the living docs names a heading of spec.md, or of signal.md when it says so; a list
  keeps its document across commas and a line break (`signal.md §7, §13`); a made-up
  `§99.9` fails. plan.md and tdv2.md are history and not read.
- **CLAUDE.md** restates the numbering rule: the numbers are fixed from now on, and a new
  topic is a new subsection at the end of its section.

**Old → new.** Milestones before this one cite the old numbers; this is how to read them.

| Old | New | Old | New |
|---|---|---|---|
| §1, §1.1 | §1, §1.1 | §8 (intro: results, evidence) | §7.1 |
| §2 | §2.1 | §8.1–8.3 | §20.1–20.3 |
| §3, §3.1 | §3, §3.1 (bundles, one app: §2.3) | §8.4 | §7.2 |
| §3.2 | §3.2 | §8.5 | §19.4 |
| §4 | §14.1 | §8.6 | §16.2 (GIFT Nifty gap: §20.4) |
| §4.1 | §15.1 | §9.1 | §21.1 |
| §5.1, §5.2 | §17.1, §17.2 | §9.2 | §7.3 |
| §5.3, §5.4 | §18.1, §18.2 | §9.3 | §21.2 |
| §6.1 | §6.1 (apps and markets: §2.2; synthetic: §6.2) | §9.4 | §8.4 |
| §6.2 | §14.2 (India VIX: §19.3) | §9.5, §9.6 | §21.3, §21.4 |
| §6.3 | §6.3 | §9a | §25 (bias), §26 (signals, desk, US releases), §23.2 (recording) |
| §6.4 | §5.1 | §10.1–10.3 | §8.1–8.3 |
| §6.5 | §5.3 | §10.4 | §9.2 |
| §6.6 | §23 (contracts, hours: §23.1, §23.2), §24.1 (MCX options), §27.1 (API) | §10.5–10.7 | §8.5–8.7 |
| §6.7 | §12 | §11 | §9.1 |
| §6.8 | §16.1 (macro data), §19.5 (GIFT Nifty), §15.2 (the cTrader stream), §24.2 (world spot prices) | §12.1 | §10.1 (routes: Upstox §14.3, cTrader §15.3, NSE §22.1, bullion §27.1) |
| §7.1 | §5.2 | §12.2, §12.3 | §10.2, §10.3 |
| §7.2–7.4 | §19.1–19.3 | §12.4 | §18.3 |
| §13.1, §13.3, §13.4 | §11.1, §11.3, §11.4 | §13.2 | §11.2 (IndexTiles, OptionChain: §22.2; MCX tabs, BullionCards, BullionOptions: §27.2; cTrader drawer: §15.3) |
| §14 | §4 (logging, startup line, secrets, feed events: §13.1) | §14a | §13 (§13.2–13.5) |
| §14b, §15 | §28, §29 | §16, §17 | §30, §31 |

**Status (18/12/2026):** `make check` green.

## Milestone E77.11c — signal, developer and dd docs for the suite (18/12/2026, enhancement 77)

**Goal:** tdv2.md E77.11, third of four steps: the three explaining documents
read as the suite is built.

**Built:**
- **signal.md** opens with a new section 1, **What the markets share**: votes into one
  bias (with which groups give their weight back while idle), the evidence kept, one
  active signal per market and how it ends, ATR-sized levels in whole rupees, paper
  trades and hints, parameter sections, the factor switches (moved here from the index
  bias step, which now points to it) and a table of the shared code. **Part A, NIFTY**
  is the index engine (sections 2 to 13, ending with "Where the NIFTY code is", whose
  wiring row now names `nse:market/part.py`). **Part B, Gold and silver** is the old
  section 13 with its subsections made sections (14 to 24, ending with "Where the bullion
  code is", which now names `bullion:market/part.py` for MCX liveness and the restore).
  The contents list both parts.
- **Citations of signal.md rewritten** from the map below: 131, of which 108 are the
  parameter guides' `SIG` entries (the Config editor's help), with the frontend's
  ConfigDrawer test and the backend's config API test; the worded "section N" references
  inside signal.md likewise. The two that cited the whole of the old section 13 were chosen
  by hand: §20 for `core:indicators/levels.py`, §23 for the bullion guides' heading.
- **developer.md** gains section 0, **How the suite is put together**: the packages (what
  each holds and may import), apps, the module seam (`AppModule`, `MarketPart`), connections
  and roles (`ConnectorDeclaration`, `Connection`, capabilities, the hub), start-up in order,
  bundles and the page's mirror of the layout; and section 2, **Checklists** for adding a
  market and adding a connector. Section 1 already walked the signal tick → connection →
  hub → bus → market part → engines → WebSocket → browser with `pkg:path` paths; a
  leftover "BANK NIFTY" and a wrong home for `bullion_weights` are corrected.
- **dd.md:** the suite's terms added to its architecture section (app package, bundle,
  connector, core, frontend module and connector, last-owner rule, market package,
  schema versions), beside those already there (app, app gate, home folder, market module,
  market part, session, role, capability, connection hub, tick store, tick owner, prune
  mark); the section sorted alphabetically again, and the second "Tick store" (the writer)
  renamed `TickStore`. The table list gains an **Owner** column, from the migration files.

**signal.md, old → new.** Earlier milestones cite the old numbers.

| Old | New | Old | New |
|---|---|---|---|
| (new) | §1 What the markets share | §8, §9, §10 | §9, §10, §11 |
| §1, §2 | §2, §3 | §11, §12 | §12, §13 |
| §3, §3.1–3.4 | §4, §4.1–4.4 | §13, §13.1 | §14, §14.1 |
| §4 (the factor switches: §1) | §5 | §13.2–13.4 | §15–17 |
| §5 | §6 | §13.5–13.8 | §18–21 |
| §6, §6.1–6.6 | §7, §7.1–7.6 | §13.9–13.11 | §22–24 |
| §7 | §8 | | |

**Status (18/12/2026):** `make check` green. End to end (the full app, synthetic, a home of
its own): the Config editor shows 132 help lines, each naming the new section that explains
it (the bullion lots §22, the evaluation offset §18, the index weights §5).

## Milestone E77.11d — README, CLAUDE.md and the closing notes (18/12/2026, enhancement 77)

**Goal:** tdv2.md E77.11, the last of four steps, and so the last of
enhancement 77: the entry documents read as the suite is built, and the plan is closed as
a record.

**Built:**
- **README:** "What it does" opens with the three apps, what each carries and what all
  three share (paper trading, the bank, Config, Data, Logs, the macro data); the
  Documents table describes spec.md's seven parts, signal.md's two, developer.md's
  sections 0 to 2 and dd.md's table owners, and tdv2.md as a record (it still said the
  per-app pages and bundles were to come, and named a cloud server); Stack names the uv
  workspace; Layout is the packages, the apps, the page's folders, `config/` per package,
  the three scripts, `data/` and `dist/`. Setup, run and build per app were already
  current (E77.9, E77.10); the server stays not planned for now.
- **CLAUDE.md:** tests per package and the whole-app tests among the commands; the
  frontend test path moved with E77.9 (`src/core/components/…`); a "where a new thing
  goes" list (core, a market package, macro, a connector, an app) after the layering; the
  things easy to get wrong grouped as core, NSE, bullion and connectors (the index's
  liveness and frozen prices under NSE; Upstox's quote and candle quirks and cTrader's
  prices-only stream under connectors); the documents line describes the docs as they now
  are.
- **plan.md:** a note under the title on reading older entries: the single-package paths
  before E77.2 (tdv2's "Target structure" and the E77.2 entry), and the old spec.md and
  signal.md numbers before E77.11b and E77.11c (their entries' maps).
- **tdv2.md:** a line at the top: a record, with spec, intent and plan holding where they
  differ. The status table is final. `make clean` (cleanup rule 8) is marked not built:
  `make build` replaces `dist/<app>/` whole and `make gate` syncs its `.venv-<app>`, so
  nothing builds up.
- **strike_ladder_analysis.md:** its paths in the packages (`nse:engine/signals.py`,
  `core:engine/paper.py`, …) and the new table as a migration of nse's.
  **bias_research.md** already gave the current commands, checked against the tool.
- **Two citations the E77.11b rewrite missed**, because it did not read `scripts/`:
  `scripts/app-gate.sh` cited the old §15 (now §29, testing) and `scripts/build.sh` the old
  §2 (now §2.3, bundles). `test_spec_citations` now also reads `scripts/*.sh`, the
  Makefile and the page's build config.

**Status (18/12/2026):** `make check` green. Enhancement 77 is complete.

## Milestone E79 — What each app costs to run (18/12/2026, enhancement 79)

**Goal:** compare the full, NSE and bullion apps' CPU, memory, disk and latency on the same
market, and say what machine each needs.

**Built:**
- `testsupport:bench.py` and `testsupport:bench_usage.py` (spec §13.6), with
  `make bench-fixture`, `bench`, `bench-attach` and `bench-docker`; `scripts/bench.Dockerfile`;
  `scripts/build.sh` takes `TRADEDISHA_DIST`.
- `TickStore.iter_day`: a replay reads its day a few seconds at a time.
- Tests: `core/tests/test_bench.py`, and `iter_day` in `core/tests/store/test_ticks.py`.

**Measured** (M3 Pro, 18/12/2026 10:23:30 to 12:49:00 replayed, the bullion app live beside it):

| | Full | NSE | Bullion |
|---|---:|---:|---:|
| Market speed: CPU, % of one core | 5.8 | 3.2 | 2.7 |
| Market speed: memory settled / peak, MB | 134 / 354 | 140 / 326 | 95 / 348 |
| Market speed: tick to frame sent p95, ms | 13 | 13 | 14 |
| Flat out: times faster than the market | 259 | 629 | 788 |
| Flat out: CPU s per market hour | 13.9 | 5.7 | 4.5 |
| Container, 1 CPU: 192 MB / 256 MB | killed / passed | killed / passed | killed / passed |

Bullion live for ten minutes: 3.7% of one core, 136 MB, 438 MB at its peak, 71 MB a minute
written to disk (before the fix below). Flat runs repeated twice agreed within 1% on
instructions.

**One commit per batch (79.1):** `core:store/db.py:transaction`, used by every multi-row
save, with tests in `core/tests/store/`. The full app recording the synthetic feed (about
120 ticks a second, one page open), three five-minute runs of each:

| | Before | After |
|---|---:|---:|
| Disk written, MB a minute | 161 to 173 | 68 to 72 |
| Event-loop lag p95, ms | 8 to 11 | 4 to 5 |
| NSE tick to frame sent p95, ms | 13 | 13 to 14 |
| MCX tick to frame sent p95, ms | 42 to 43 | 41 to 46 |
| Instructions, billion | 38.7 to 40.6 | 34.0 to 34.5 |
| CPU, % of one core | 7.5 to 9.2 | 8.1 to 8.9 |

The MCX figure is the 20 frames a second limit, which coalesces its steady synthetic ticks.
On the live feed the bullion app went from 71 to 45 MB a minute while its ticks rose from
about 43 to 54 a second, with MCX tick to frame sent at 14 ms p95 (budget 50).

**A late restart (79.2):** rebuilding both option chains from the 18/12/2026 recording as of
21:30 took 11.2 s and 832 MB at its peak from every tick, and 1.0 s and 115 MB from the minute
ends; the chart's reload went from 186 to 18 MB. Compared at nine restart times, every reading
of the rebuilt minutes is the same with the window placed at start, as the live app does when
the series is on the near future. With it not yet placed, the recording's first minute can
keep one strike the old way dropped (an option tick in the same millisecond as the future's
first).

Live, the bullion app restarted at 21:51 took 4.9 s to start and peaked at 363 MB, against
14.7 s and 810 MB at 21:08. Over ten minutes it then held 134 MB (315 MB before) and 4.9% of
one core, wrote 38 MB a minute to disk, and sent an MCX tick's frame in 13 ms p95.

**Left:** `make bench-attach` on the full and the NSE app in market hours, then the README's
requirements are final.

## Milestone E80.1 — Paper trades behind a seam, inside core (19/12/2026, enhancement 80)

**Goal:** one folder of core holds the paper trades, the bank and the hints, and the markets
reach it only through an interface. No behaviour changes.

**Built:**
- `core:engine/trading.py`: `BookSpec`, `TradeBook`, `Trading`, `NoTrades`, `TradeRules` (was
  `PaperRules`) and `MarketTrading`, which replaces four hooks of `MarketPart`.
- `core:trade/`: `trades`, `bank` and `hints` (from `engine/`), `desk.py` (`TradeDesk`, which
  took the bank and the trade listeners from `Session`) and `api/` (the routes, and
  `TradeFrames`, which took the `paper_trade` and `bank` frames from the hub).
- `METALS` is gone from core: `nse:instruments/resolve.py:INDEX_NAMES` and bullion's
  `CONTRACTS` say whose a name is.
- Tests: `apps/full/tests/test_trade_seam.py`, and the import rule in `test_boundaries.py`.

## Milestone E80.2 — The trade package (19/12/2026, enhancement 80)

**Goal:** paper trades are a package an app lists, or leaves out. The three apps behave as
before, and no saved parameter changes.

**Built:**
- `backend/packages/trade`: `core:trade/` moved, with `module.py` (`TradeModule`) and
  `parameters.py`. `AppDeclaration.features` lists it (`("trade",)` in all three apps);
  `AppModule.trading` gives the session its `Trading`. Core's last imports of it are gone.
- The `trade` parameter section: `hints` and `bank`, out of core's. Older versions, flat ones
  and an old home's seed file are read through `MOVED_FROM_CORE`; the first load saves the
  result as a version tagged `trade split out`. `ParamSection.shared` says what a revert
  leaves alone, and the Config drawer reads it from the API.
- Tests: the conversion (`core:tests/test_parameters_trade_split.py`), the layering, and
  `test_no_orders.py` over `trade` (no order call, no connector, no network library).
  `test_paper.py` and `test_trade_hints.py` moved to `apps/full/tests`.

**Upgrading a home that several apps share:** back up the database and replace every bundle
together. An older build run after the move reads the default hints and opening balance.

## Milestone E80.3 — The page's trade module (19/12/2026, enhancement 80)

**Goal:** everything on the page about paper trades and the bank is one module, which core and
the markets reach only through an interface. The three pages look and behave as before.

**Built:**
- `frontend/src/modules/trade/`: the Bank and Trades pages, the open trades panel, the ticket,
  the trade chart, the levels editor and what goes under a signal (`SignalActions`), with their
  store, types, REST calls, sums and fixtures, out of core.
- `core/lib/modules.ts:TradingContribution` and `useTrading()`; the top bar's pages, the hash
  and the panels come from it. Without it there are no trade controls, and the saved panel order
  keeps the panel's place.
- The apps list `trade` after their markets; `apps.test.ts` checks it against the backend's
  `features`. ESLint's boundary rule already kept markets and features apart; a feature's tests
  may load the full app, as core's may.
- Tests: the module and its parts, `apps/full.test.tsx` for a backend without trades, and that a
  trade or bank frame does not re-render the page.

**Changed on screen:** the open trades panel puts each hint on its own line and keeps a gap
between the figures, which ran together on gold's prices.

## Milestone E81 — The bank inside Trade, and the Admin menu (19/12/2026, enhancement 81)

**Goal:** one Trade button in the top bar for the trades and the bank, and Tools renamed Admin.

**Built:**
- `modules/trade/components/TradePage`: the bank strip, then the trade log or the statement by
  hash (`core/lib/view.ts:useHash`; `PageEntry.also` lists a page's other hashes). `BankPage`
  became `BankStatement`.
- `core/components/AdminMenu`, which was `ToolsMenu`; its entries are unchanged.

## Milestone E82.1 — Real prices and hours (20/12/2026, enhancement 82)

**Goal:** a paper trade fills as a real one would, while its market is still open.

**Built:**
- `core:engine/trading.py:Price` carries the quote: `to_open` and `to_close` by side. Fills, the
  target, live P&L and hints use it; a stop is still set off by the last price.
- `TradeRules.closes` gives a contract's closing time (`nse:config.py:derivatives_close`, MCX's
  close), and `trade.settlement.square_off_before_close` caps the square-off before it.
- `Session.hold`: an open trade's contract is wanted under `nse_held` / `bullion_held`. Before,
  a re-centre that moved the window past a strike unsubscribed it with a trade still open.
- A square-off with no price since a restart looks for the last recorded one before falling back
  to the entry price.
- The ticket shows the price it opens at under the price now.

## Milestone E82.2 — Real charges (20/12/2026, enhancement 82)

**Goal:** a paper trade pays what a broker and the exchange would charge for it.

**Built:**
- `trade:charges.py`, pure: an order's charges line by line from `Rates`, and the closing order's
  as a flat part and a percentage for the page. `trade.charges` holds the rates.
- `TradeRules.charges` (`option` or `future`) took the place of the `cost` function.
  `nse.paper.cost_per_trade`, `bullion.cost_fixed_per_lot` and `cost_pct_of_value` are gone; a
  stored version that has them still loads.
- Core's `005_trade_rates.sql`: `paper_trades.rates`. A trade without rates keeps its flat cost.
- `modules/trade/components/Charges` on the ticket and in a trade's details; `lib/pnl.ts:netAt`
  charges the closing order on the price it closes at.
- `nse:research/scoring.py` keeps ₹60 as a constant, so past research stays comparable.

## Milestone E82.3 — Real payments (20/12/2026, enhancement 82)

**Goal:** money leaves and reaches the paper bank when it would at a broker.

**Built:**
- `trade:payments.py`, pure: what opening and closing a trade moves at once, holds, and brings in
  later. `TradeRules.margin` took the place of `block`; None is a contract paid for in full.
- Core's `006_trade_payments.sql`: `opening_cash`, `closing_cash`, `arriving` and `arrives_on` on
  `paper_trades`. All NULL on a trade from before, which settles as it did. The trade's product
  (intraday or carry) is left to E82.4, which first needs it.
- `MarketClock.next_trading_day`; `PaperBank` takes the market clock's day, so money arrives in a
  replay as it did live. `reserve` is told whether the money is for an option.
- The bank's summary has the money arriving by day and what is free for options; the statement has
  Premium paid, Option sold, Margin held, Margin freed and Money arrived. The `bank` frame is also
  sent when the day changes.
- The page: the bank strip, the statement's two groups of columns, "Money in" on an open trade,
  "Needed to open" on the ticket, and when a closed trade's money reaches the bank.
- On a copy of the live database the bank, its statement and all 191 trades read the same before
  and after.

## Milestone E82.4 — Carry (20/12/2026, enhancement 82)

**Goal:** a trade can be held overnight, and is settled and ended as a broker would.

**Built:**
- `paper_trades.product` (core's `007_trade_product.sql`), chosen on the ticket and the signal
  card, and switched on an open trade by `PATCH /paper-trades/{id}/product`.
- `trade:settlement.py`, pure: an evening's settlement and what an option is worth at expiry. The
  trade package's first table of its own, `paper_trade_marks`, has one row per trade and day.
- `PaperTradeManager` goes through each day not yet over, in order: the trades that end, the
  evening settlement, the margin check. Start-up does the same for the days the app was off.
- `TradeRules.last_carry` (bullion: before the delivery period) and `TradeRules.expiry_price`
  (NSE: the index's last half hour; `NseMarket` fetches minutes it lacks while
  `TradeBook.expired` names an option waiting for them).
- Exits `EXPIRY`, `DELIVERY` and `MARGIN_CALL`; `trade.settlement.margin_call_minutes`,
  `trade.charges.exercise_tax_pct` and `bullion.delivery_days`.
- A tick outside the contract's hours sets off no target or stop, and a close by hand needs the
  market open and a price from that day: both matter once a trade lasts the night.
- The page: the choice, a carry badge and a switch, the margin-call notice, and the evening
  settlements in the statement and in a trade's details.
- The trade chart draws a trade carried for days: its points are then two minutes or more apart,
  which it used to read as a gap at every point.
- On a copy of the live database the bank, its statement and all 191 trades read the same before
  and after.

## Milestone E83 — No freeze after a long silence (20/12/2026, enhancement 83)

**Goal:** the app acts on prices within a couple of seconds of the Mac waking.

**Built:**
- `ChartBars._send` takes every bar that closed together, from what `CandleBuilder.apply` and
  `flush_stale` return, and works the chart's lines out once. Eight silent hours on one chart took
  5.2 s and now take 0.03 s; the whole app's longest pause after 13 hours is under 2 s, most of it
  the bullion bias going through the minutes carried over.
- `WsHub` sends one `hello` when more frames than `SLOW_CLIENT_LIMIT` fall due at once.
- `withGapBreaks` ends the line at the last point before a gap. The chart library joins the points
  either side of an empty slot, so the slots alone never broke it.

## Milestone E84 — The Mac's parameters are the defaults (20/12/2026, enhancement 84)

**Goal:** a new database starts with the parameters the owner runs. Part 1 of deploy.md.

**Built:**
- `config/{core,nse,bullion}/params.toml` and the sections' models carry the values of version 22
  of the Mac's database. The trade section already matched.
- BANKNIFTY's `expiry_points` are dropped from a saved version as it is read.
- The engines' worked-example tests keep the numbers they were written for, through
  `testsupport:nse_params.py` and `bullion_params.py`, so a change of default no longer touches
  them.
- Tests of a late signal on the shipped times: shown but not tradable on NIFTY's expiry day from
  15:20 and in MCX's last ten minutes.

**Checked:** end to end on a new database and the synthetic feed: version 1 equals the Mac's
version 22, bar BANKNIFTY, also after a restart; signals fire, lapse and trade on the new values.

## Milestone E85 — A choice of Upstox login (20/12/2026, enhancement 85)

**Goal:** the live feed can run for a year on Upstox's read-only Analytics Token, with no morning
login, and can be switched back at any time. Part 2 of deploy.md.

**Built:**
- upstox: migration 002 (`upstox_login`), the method and token in `AuthService`, `valid_token`
  following the choice (the token until one is made), `UpstoxConnection.try_token`, and the
  routes in `upstox:api/admin.py`. A refusal that comes back after a switch no longer marks the
  new login expired.
- core: `Connection.login_kind()`, the health's `login` and the `token_*` banner codes;
  `AppState.renew_session` and `watch_new_day`, which start each day on a token. `masked()` moved
  from ctrader to `core:logs.py`, as both connectors use it.
- Page: the Upstox drawer and chip, no Login or Logout on the token, the two banners (first on the
  MCX tabs too), and the Feed pill's tooltip.
- A start that Upstox refuses marks the Analytics Token refused itself (found end to end: until
  then only another request's refusal did).
- A change of login is announced even with neither made, so the page's banner and Login button
  follow it at once (also found end to end, on an empty database).

**Checked:** end to end with a real Analytics Token, prices and stream, on a Sunday. A trading day
and the 08:45 start are still to be seen live.

## Milestone E87 — Trade analytics (22/12/2026, enhancement 87)

**Goal:** the trade summary on a tab of its own, with the best and worst trades and the patterns by
day and time.

**Built:**
- Page: the Analytics tab (`TradeAnalytics`, `lib/tradePatterns.ts`), the filters shared by it and
  Trades (`TradeFilters`, in the trade store), and the summary moved out of `TradeLog`, whose fold
  went with it.
- Server: `expiry_when` on each paper trade (the contract's expiry day, the trading day before, or
  neither), from its own market's clock.

**Checked:** on a separate copy of the app with 199 closed trades from the live database: the
weekday figures match SQL, the filters carry between the tabs, light and dark, 800 and 1440 px.

## Milestone E88 — The holiday lists, fetched and kept (22/12/2026, enhancement 88)

**Goal:** both exchanges' holidays come from Upstox and are kept in the database.

**Built:**
- core: migration 008 (`market_days`), `MarketDays`, the `MarketDaySource` capability, and
  `AppState.refresh_market_days`. `MarketClock` reads a live `MarketCalendar`, which now has early
  closes and weekend sessions.
- upstox: `market/holidays.py`, the list from `/v2/market/holidays`.
- The scoring and research tools read the stored list too.
- Every closure of 2026 in both holiday files; MCX's Christmas corrected to shut all day.

**Checked:** the live list through the new code, 36 days: every closure agrees with the files. A
start on the live feed and the hourly refresh are still to be seen running.

## Milestone E89 — The expiry week's chart (22/12/2026, enhancement 89)

**Goal:** the ten middle strikes of an expiry over its week, fetched once, kept, and refreshed on
demand.

**Built:**
- core: `CandleSource.days`, a range of past days, an expired contract's included. upstox serves it.
- nse: migration 002 (`option_contracts`, `option_candles`, `option_charts`), `OptionCharts`,
  and the routes `/option-chart/{index}` and its `/refresh`.
- Page: the chart button on the option chain and its drawer (`OptionWeek`). The chain panel is
  given the theme.

**Checked:** real contracts of two expiries fetched through the new code into a scratch
database, and the page looked at on it, dark and light, 800 and 1440 px. Refresh pressed on the
live feed is still to be seen.

## Milestone E90 — The expiry week's chart by day (22/12/2026, enhancement 90)

**Goal:** tell the ten strikes apart by colour, see where each day starts and what it did, and
look at one day by itself.

**Built (page only):** `strikeColours`, `daysOf`, `onDay` and `levelsOf` in
`modules/nse/optionWeek.ts`; the days' bands, dates and prices (`dayBands.ts`, drawn on the
chart); the marks, the day buttons and the boxes' open, high, low and close in `OptionWeek`.

**Checked:** looked at with the real candles of the 22/12 expiry, calls and puts, dark and
light, 800 and 1440 px, the week and one day.

## Milestone E91 — The index on the expiry week's chart (22/12/2026, enhancement 91)

**Goal:** NIFTY's own line with its strikes, over the week and over a day, with a switch.

**Built:**
- nse: the index as a row of `option_contracts` (side `IDX`), fetched and stored like a strike;
  `index_line` in the `/option-chart/{index}` answer. No new table.
- Page: the "NIFTY line" switch, its reading, and the line in a strip over the strikes
  (`OptionWeek`).

**Checked:** the index's candles fetched from Upstox into a scratch database that held the chart
without them, and the page looked at on it, dark and light, 800 and 1440 px, the week and one
day.

## Milestone E92 — Targets and stops on the exchange's tick (22/12/2026, enhancement 92)

**Goal:** type an option's target and stop with their paise, at prices the exchange would take.

**Built:**
- core: `round_to_tick`, `round_levels` and `rescale_levels` on a tick (`engine/signal_common.py`);
  `TradeRules.tick`.
- nse and bullion: `OPTION_TICK` (0.05) and `FUTURE_TICK` (1).
- trade: typed and changed levels on the market's tick; `tick` on the ticket and the trade.
- Page: the boxes step by the tick, and the notes and the P&L under them use it.

**Checked:** in the browser on the synthetic feed, with a scratch database: a NIFTY option
typed, stepped, changed and refused, a gold future kept in whole rupees, a signal's fired and
live levels and the trade from it, and a target on the trade's chart.

## Docs compaction (22/12/2026)

**Goal:** the enhancements built since the last merge become requirements, and every document
says what the app is today, starting from the requirements.

**Changed in intent.md** (before → after), with the enhancement each comes from:
- **Paper trades fill, pay and are paid as at a broker** (82): the last price, one flat cost
  and money back at once → the bid or the ask, a broker's charges, sale money and gains the
  next working day, the exit at the latest ten minutes before the contract stops trading. New:
  carrying a trade overnight, the evening settlement, the margin call, an option held to its
  expiry, and a future closed before its delivery period.
- **One Trade page** (81, 87): the Bank and Trades pages → one page with three tabs, Trades,
  Analytics (the summary, the best and worst trades, the patterns by day and time) and Bank
  statement. The Tools menu → Admin.
- **The broker's login** (85): a login every day → the trader's choice of a read-only token
  that lasts a year, the default, or the daily login; on the token each day starts by itself.
- **Holidays** (88): lists kept by hand → fetched from the broker and kept, with days of other
  hours; a list kept by hand still wins for its day.
- **New: the expiry week's chart** (89, 90, 91), the ten strikes nearest NIFTY over the week.
- **Levels on the exchange's tick** (92): whole rupees → ₹0.05 for an option, ₹1 for a future.
- **The NSE gold and silver ETFs** (78): on the rates strip → out of scope for now.
- **An app without paper trades** (80) is possible: they are a part of their own.
- **New quality: the cost to run is known** (79), measured by a benchmark kept with the code.
- **Acting on live prices within a couple of seconds of waking** (83), and gaps on a trade's
  chart drawn as gaps.
- **Defaults** (84): the first build's values → those the trader runs, among them a view of
  0.65 to recommend on NIFTY, weights 50/30/20, a range over 25 minutes, fixed percentages of
  +20/−15 on an option and 1/1 on a future, recommendations up to the market's close,
  headlines every 15 minutes.
- **The server** (86): wanted later → planned, opened after one username and password.

**Also done**, documents and comments only, no code changed:
- `enhancements.md`: items 78 to 85 and 87 to 92 taken out as merged (their text is in
  `e915199`). It keeps the server (86), the questions waiting for the owner, what is still to
  be seen live, and the deferred ideas. Numbering carries on from 93.
- `spec.md`, `signal.md`, `developer.md`, `dd.md`: values and wording that the enhancements had
  left behind (the headings' weights, the offset, a future's charges in the worked example, the
  trades' parameters, the glossary's defaults); the glossary put in order and its double entries
  merged.
- `plan.md`: the table at its top brought up to date, enhancement 53's task list cut to an entry
  like the others, dates written one way.
- `README.md`, `CLAUDE.md`, `tdv2.md`: point at [deploy.md](deploy.md), the server's plan.

## Milestone E93 — FII and DII activity (23/12/2026, enhancement 93)

**Goal:** what foreign and domestic institutions did the day before, in NIFTY's macro group.

**Built:**
- core: `InstitutionDay` (`market/institutions.py`) and the `InstitutionSource` capability.
- upstox: `/v2/market/fii` and `/v2/market/dii` (`market/institutions.py`), read back from the
  latest day; Upstox's page describes `from` and the amounts wrongly (spec §19.6).
- nse: the table `institution_days` (`003_institutions.sql`), the morning's fetch
  (`market/institutions.py`), the votes `fii_activity` and `dii_activity`
  (`indicators/institutions.py`), their switches (off at first) and four parameters. The replay
  tools copy the figures.
- The research tool lists a factor that holds one value all day, which it used to leave out.
- Page: the two factors' names and explanations.

**Checked:** the real fetch into a scratch database (181 days, 01/04 to 22/12/2026). Two pulled
days rebuilt with the votes off give every bias minute and signal exactly as without the
figures; switched on, the bias moves by up to 0.10 (a rebuild has no rupee, crude or gold, so
they carry the whole macro share there; live, 2% each). Neither vote foretells the next session
(spec §20.5).

## Milestone E96 — Today on the Analytics tab (23/12/2026, enhancements 94 to 96)

**Goal:** today's trades, their profit or loss and the day's cash in one place.

**Built:**
- trade: `GET /paper-trades/day` (spec §8.11): `PaperTradeStore.held_between` and
  `PaperBank.day_cash`. The statement's end is now left out, as the trades' is: a statement up to a
  day used to list the next day's arrivals.
- Page: `TradeDay` and `lib/tradeDay.ts`, first on the Analytics tab.
- Two small page changes: the bank statement's last column reads "Balance" (94), and the browser's
  tab names the view (95).

## Milestone E97 — Whether gold and silver prices are live (23/12/2026, enhancement 97)

**Goal:** a gold or silver price that has stopped is seen at once, wherever it is shown.

**Built:** page only: `core/lib/liveness.ts` and `PriceDot`, bullion's limits and hours
(`modules/bullion/liveness.ts`), on the rates strip and the top bar's tickers (spec §11.2).

## Milestone E98 — World gold and silver futures, and MCX against the world price (23/12/2026, enhancement 98)

- `bullion:indicators/parity.py`, `WorldOut` on each contract's snapshot, `MacroMarket.usdinr`,
  `bullion.import_duty_pct`, and the line on an MCX tab's card (`modules/bullion/worldPrice.ts`).
  Spec §24.3.
- The `coinbase` connector (public futures quotes, no login) on a new role, `metal_futures`, beside
  cTrader's `spot_metals`; a second `WorldTracker` in bullion; the strip, the top bar, the chart
  source and the card; `bullion.world_price`, spot at first. Spec §24.4.
- Next: compare the vote on spot and on the futures over about five recorded days.

## Milestone E99 — The rates strip in groups (23/12/2026, enhancement 99)

- `Rate.family` and `RateGroup` (`core/components/RatesStrip`): the indices, gold and silver, each
  hidden or shown by its own switch; the gold and silver theme colours in `index.css`. Spec §11.2.

## Milestone E100 — Code clean-up and one vocabulary (23/12/2026, enhancement 100)

- The code speaks in intent.md's words: the trades summary (once the journal), margin held,
  `appGuard`. Comments cite the spec, not enhancement or milestone numbers.
- Stale file references corrected, unused code removed. What the app works out is unchanged.

## Milestone E101 — NIFTY's IV in percent (24/12/2026, enhancement 101)

- `core:indicators/greeks.py:iv_percent` and `LegState.iv_pct`: the ATM IV, the page's chain and the
  Black-Scholes delta read percent; ticks and `chain_minutes` keep the feed's fraction. The
  synthetic feed sends a fraction on every market. Spec §19.2.

## Milestone E102 — The greeks (24/12/2026, enhancement 102)

- **Stage 1, recorded (built).** `gamma`, `theta`, `vega` and `rho` on `Tick` and `LegState`;
  columns on `ticks`, `chain_minutes` and `signal_outcomes` (nse migration 004) and `bullion_ticks`
  (core 009). Spec §19.2.
- **Stage 2, shown (built).** The OI / Greeks switch on the option chain, the signal card's line
  (`delta` and `theta` on `LiveLevels`), the Data drawer; `core:indicators/greeks.py:black76_greeks`,
  which the synthetic feed sends. Spec §19.2.
- **Stage 3, in the signals (built), off.** `max_decay_pct` with the no-fire reason `decay_fast`;
  `level_greeks = all` for target and stop from delta, gamma and decay; `decay_minutes`; the greeks
  worked out where the feed sends none; `gamma_used` and `decay_used` on `signals` (core
  migration 010). Spec §21.5. `research rebuild --set` takes a parameter newer than the app's
  last saved version.

**Tried by replay (24/12/2026):** NIFTY's live rule over 26 days, one lot a signal, net of ₹60 a
trade: the 22 rebuilt days of 16/11 to 16/12 and the recorded 18, 21, 22 and 23/12.

| | Signals | To 05/12 | After 05/12 | All |
|---|---|---|---|---|
| Both off | 134 | −₹3,749 | +₹8,017 | +₹4,268 |
| Decay limit 1 % | 62 | +₹7,030 | +₹6,414 | +₹13,443 |
| Decay limit 3 % | 75 | +₹6,047 | +₹2,232 | +₹8,279 |
| Decay limit 5 % | 93 | +₹2,670 | +₹1,227 | +₹3,897 |
| Levels with all the greeks | 134 | +₹2,160 | +₹9,157 | +₹11,317 |

- *The decay limit* does better in the first half and worse in the second. It is close to "no
  signals on expiry day": 1 % and 3 % gain on five of the six expiry days (all rebuilt), and are
  ₹7,000 to ₹7,800 worse on the sixth, 22/12, the only one recorded live.
- *The levels* are ahead in both halves, but one day (23/11) gives ₹7,514 of the ₹7,049 gained; the
  other 25 days lose ₹465 between them. On the four recorded days they are ₹696 behind, and ₹2,298
  behind on the shadow rule's 68 signals.
- A rebuilt day's prices inside a minute are a guess, which matters most to a near target or stop.
- Of 83 NIFTY signals on record (10 live, 73 shadow), the 38 on expiry days, where decay is
  fastest, did better (24 targets, 10 stops) than the 45 others (8 and 24): a decay limit would have
  cut the better ones. The sample is small.

So both stay off, to be tried again once more expiry days have been recorded live.

## Milestone E103 — Paper trading NSE shares (24/12/2026, enhancement 103)

Seven stages, each with something to look at. The owner's decisions, the builder's calls and the
sources of each rule are in item 103 (`git show 6181b43:docs/enhancements.md`).

- **Stage 1, app lists (built).** `APP=nse,bullion` for the backend, page, bundle and gate:
  `core:apps.py:find_app` joins the declarations in the order of their `position`,
  `core:tools/app_name.py` gives the scripts the name and its file name, `apps/join.ts` and
  `apps/choose.ts` do the same for the page, and `vite.config.ts` writes the module that joins them.
  Spec §2.2, §2.3, §11.4. Proved against `full`: the same modules, connectors, bindings, settings
  keys, routes, `hello` and page modules, and a bundle with the same files but for the app packages.
- **Stage 2, see shares (built).** The `shares` app and package (spec §32): the list, search,
  adding a share, live prices, circuit limits, five-level depth, 1-minute and daily charts, every
  tick recorded in `share_ticks`. No trades. In `full` too, and in a list (`nse,shares`).
  - Core gained a third tick table, `Tick.depth`, daily candles, and one frame for a page's own
    socket (spec §10.4), which the next expiry's chain now uses too.
  - Measured on the synthetic feed with 218 shares, 100 seconds with and without them: NIFTY's
    ingest to send p95 27 ms without, 29 ms with; event-loop lag p95 4 ms and 16 ms (budget 20); CPU
    7 s and 16 s; memory 84 MB and 89 MB; about 200 bytes a tick on disk.
  - Not measured: a live day. The benchmark's recording (spec §13.6) has no shares, so the README's
    figures for `full` are from before them.
- **Stage 3, buy and sell (built).** A share book beside the trade manager (`trade:shares/`, spec
  §8.12): delivery and intraday buying, market and limit orders, part fills, averaging, part sales,
  charges, settlement, target and stop, the square-off, holdings, positions, orders, analytics.
  - Core gained the seam (`core:engine/share_book.py`, `Trading.open_share_book`), the settlement
    day and the banks' holidays; `upstox` the day's intraday margins; `shares` its parameter
    section. `trade` has five tables of its own (migration 002) and `trade.share_charges`.
  - `PaperTradeManager` and `paper_trades` are as they were; the bank adds the shares' moves to
    its balance, statement and day view.
  - The page has the ticket, the buttons under a share, and the Trade page's Shares view.
  - Not measured: fills and charges beside Upstox's own calculator on a live day.
- **Stage 4, company events (built).** Dividends, bonuses and splits on the ex-date, for whoever
  held the evening before; the rest waits for the trader, who can correct a holding (spec §8.13).
  - `upstox` reads them (`market/company.py`, tested on real answers), `shares` asks for the shares
    held (§32.5), and `trade:shares/events.py` does them. Table `share_events` and
    `share_lots.event_id` (trade migration 003), parameters `trade.share_events`.
  - The page has the Company events box on the Shares view, and the events in the day view,
    Analytics and the statement.
  - Not seen live: an event on a share held on its ex-date.
- **Stage 5, short selling (built).** Intraday, sold first and bought back; the auction for what
  nobody sells back (spec §8.14).
  - `trade:shares/` has a short as a lot with `short` set (trade migration 004), with the product
    `AUCTION` for one that waits; parameters `trade.share_auction` and
    `trade.share_charges.auction_penalty_pct`. Core's seam gained `BuyIn`, and `shares` asks for
    the auction day's prices (§32.5).
  - The page has Sell short and Buy back on the ticket, and the shares that wait for the auction on
    the Shares view.
  - Not seen live: when Upstox lists a day's candle after the close, and a share locked at its
    limit.
- **Stage 6, margin funding (built).** Shares bought to keep with a part of the price borrowed:
  interest, pledge fees, the margin every evening, margin calls and the sale when one is not met,
  and paying a loan off (spec §8.15).
  - `trade:shares/` has the product `MTF`, `loans.py` and `funding.py` (trade migration 005);
    parameters `trade.share_funding` and `trade.share_charges.pledge_fee`. `upstox` reads the day's
    list of the shares it lends on, through `ShareMargins` (was `IntradayMargins`).
  - The page has MTF on the ticket, the shares bought with borrowed money on the Shares view, and
    what is borrowed in the bank's strip.
  - Not seen live: the charges and the interest beside Upstox's own on a real contract note.
- **Stage 7, auctions (built).** Orders placed at night for the next day, the opening auction, the
  closing auction of the F&O stocks, and the session at the closing price (spec §8.16).
  - `core:engine/share_sessions.py` says which session a moment is in; `trade:shares/auctions.py`
    reads how an auction ended and shares it out (trade migration 006: `note`, `entered`). The feed's
    auction figures are recorded (shares migration 002). Parameters `shares.sessions`.
  - The evening's margin on borrowed money moved from the close to the end of the last session, so
    it uses the closing price. Yesterday's close is now looked for before the pre-open, whose auction
    already trades at today's prices.
  - The page's ticket says what an order would wait for, the share shows what an auction would trade,
    and orders show their day and why they lapsed. The synthetic feed acts the auctions out when its
    hours are enforced.
  - Not seen live: how Upstox's feed shows a share in the closing auction, and any share in the
    pre-open (NIFTY's future was used to learn it).
- **Code review (built, 25/12/2026).** The seven stages read again, and the faults found put right,
  each with a test that failed first: fills at midnight and from volume already gone, a purchase's
  charges lost to a sale on the same tick, levels lost when buying more, the app's own orders open
  to change. A property test now checks that waiting orders never get more than was there for them.

## Docs compaction (25/12/2026)

**Goal:** enhancements 93 to 103 become requirements, and every document says what the app is
today, starting from the requirements.

**Changed in intent.md** (before → after), with the enhancement each comes from:
- **A third market, NSE shares** (103), with a section of its own ("5. NSE shares"): bought and
  sold on paper by hand, for delivery, intraday, short or with borrowed money, with the exchange's
  auctions, company events, charges and settlement. Delivery and the depth of the order book in
  paper trading: out of scope → still so for options and futures, but part of it for shares.
- **Four apps, and lists of them** (103): the full suite, the index or the metals → those and
  shares, and any of the three together (`nse,shares`).
- **What institutions did the day before** (93): FII and DII dealing out of scope → evidence in
  NIFTY's view, switched off at first. New: evidence of unknown worth starts switched off.
- **The world's gold and silver futures** (98): the spot price alone → futures from a third source
  beside it, on the strip, the card and the chart; the contract against the world price in
  rupees; a choice of which one the metals' view reads.
- **Whether a gold or silver price is live** (97): dimmed when old → a dot of its own on each.
- **The rates strip in three groups** (99), each metal's prices together, each group hidden at a
  click; before, one row with the spot prices last.
- **Today first on Analytics** (96), "Balance" on the bank statement (94), and the view's name in
  the browser's tab (95).
- **The greeks** (102) on the option chain and the recommendation, and two choices that bring time's
  cost into NIFTY's recommendations, both off. Implied volatility is in percent (101).
- **Defaults**: those of shares, the prices' liveness, the import duty and the institutions' votes.

**Also done**, documents and comments only, no code changed:
- `enhancements.md`: items 93 to 103 taken out as merged (their text is in `6181b43`). What they
  left to decide or to see live is under "Open". Numbering carries on from 104.
- `plan.md`: the 22/12/2026 compaction put in its place before E93, the headings of E98 to E103
  dated with their enhancement, and the figures of the replay behind E102 brought in from item 102.
- `spec.md`: the layout (§2.1) has the share book, the upstox package's newer files and the gate's
  scripts; macro is in every app but `shares` (§16); the largest modules (§28), the share orders'
  tests (§29) and five open items (§31).
- `dd.md`: the entries from before shares and Coinbase (apps, roles, connections, tabs, tickers,
  clocks, the instrument file), three abbreviations, and the terms put back in order.
- `signal.md`: says that shares have no signals, and that `world_metal` can read either world price.
- `developer.md`: shares, Coinbase and the newer capabilities in the opening sections.
- `deploy.md`: a note on what came after it: the `shares` app, app lists, and that 100 GB is too
  small a disk for `full` with the shares' ticks. Its plan and decisions are as they were.
- `README.md`: shares in the introduction, the tabs and the layout; what is still open as a list.
- `CHANGELOG.md`: "Unreleased" says what E103 brings, for the next release.
- `CLAUDE.md`: the owner name of the world futures' keys.

## Milestone E104 — Run only the tests a change needs (25/12/2026, enhancement 104)

**Goal:** a change to the code runs the tests it needs and no others, and the full check repeats
nothing. No behaviour of the app changes: no migration, setting, parameter or route. The findings,
the figures and the proof are in [refactor.md](refactor.md).

**Stages**, each with `make check` green and a commit of its own:
1. **Picking, and a leaner check.** `make test` (`testsupport:affected.py`, `also.py`,
   `imports.py`; pytest-testmon and pytest-xdist in the root `dev` group), the backend tests of
   `make check` in parallel, and the app gates down to what only they can show (spec §29.1). On the
   way: 42 writes in tests moved to the app's loop, as they made a test fail at random.
2. **Each test runs the smallest app that can run it.** The tests of `apps/full/tests` that need one
   market move to its lean app or its package (spec §29.2): 751 tests there become 238. The `client`
   and `settings` fixtures start the app whose folder the test is in, and `affected.py` counts a
   lean app's tests as reaching only that app's packages. On the way: the bullion-only app's 10 s and
   30 s charts did not follow the price, as only NSE's part gave the charts their ticks. The session
   does now, for every market (spec §5.2).
3. **The costly files split**, with no re-export left behind. `core:connections.py` becomes the
   package `core:connections/` (`sources.py`, `connector.py`, `stand_in.py`, `hub.py`).
   `trade:trades.py` keeps the manager and gives up `paper_trade.py`, `trade_store.py` and
   `trade_stats.py`; `trade:bank.py` gives up `statement.py`. `trade:shares/book.py` gives up its
   checks (`refusals.py`, plain functions now) and what is held at the prices now
   (`positions.py`). The check that paper trades reach no connection covers the whole package.

**Demo:** change one function and run `make test`: it runs that function's tests in a few seconds.
Change a default in a `config.py`: it runs every test that can read it.

## Milestone E106 — A licence and a footer (25/12/2026, enhancement 106)

**Goal:** the repository says how it may be used, and the page names its author.

- `LICENSE`: PolyForm Noncommercial 1.0.0, word for word, under a `Required Notice:` line; a
  "Licence" section in README.md.
- `core/components/Footer/Footer.tsx`, drawn by `App` under every page (spec §11.1).

**Demo:** open any app: the foot of the dashboard and of the Trade page reads "TradeDisha by Anuj
Jain" with a link to the licence.

## Milestone E107 — A disclaimer to accept each day (25/12/2026, enhancement 107)

**Goal:** nobody uses the app on a day without accepting that they do so at their own risk.

- Core's migration 011 (`disclaimer_acceptances`), `core:disclaimer.py` and its route; the refusal
  on every `/api` router in `create_app`; the `hello` key and the `disclaimer` frame (spec §10.5).
- `core/components/Disclaimer/Disclaimer.tsx` around the page (spec §11.2): first an opaque cover,
  then, at the owner's word, a panel in the middle of the window with the app in sight behind
  it, and a button that does not accept and closes the page.
- `make accept` and a bundle's `./run.sh accept`.
- Tests: the `client` fixtures accept through the real route, and a test that starts its own app
  calls `testsupport:app.py:accept_disclaimer` before it changes anything.
- On the way: the lean apps' smoke tests check whose routes an app serves
  (`testsupport:apps.py:route_packages`), but found none since FastAPI began to nest the routers it
  includes, and so always passed. The walk goes into them now, and fails if it finds none.

**Demo:** open the app: the disclaimer lies over it, and a trade sent to the API answers 403. Tick,
accept, and the page is there; a second tab opens by itself. The next day it is asked again. Do not
accept, and the app closes.

## Milestone E108 — Sign in with an authenticator code (25/12/2026, enhancement 108)

**Goal:** an app on the internet answers nobody but the people its owner has added.

- Core's migration 012 (`users`, `users_seeded`, `user_sessions`, and whose each acceptance of the
  disclaimer is), `core:codes.py` (TOTP and the waits after wrong codes), `core:users.py`,
  `core:api/session.py`, and `core:api/signed_in.py`, the check in front of every route and socket.
  Settings `sign_in` and `users`; `ConnectorDeclaration.open_paths` for Upstox's way back (spec §10.6).
- The disclaimer is per user: the hub keeps whose each page is, and tells that user's pages alone.
- `make user-new`, `user-add`, `user-list`, `user-reset` and `user-remove`, and a bundle's `./run.sh user`. One
  new library, `segno`, draws the QR code.
- Page: `Gate`, `SignIn` and `UserMenu`; every API call goes through `send`, which finds a 401.
- Written afresh from the `user-login` branch's code, which is not merged.
- deploy.md's Part 3: the app's sign-in in place of Caddy's password.
- Tests: RFC 6238's own codes, the waits, a user removed or given a new key, two users with a disclaimer
  each, and every route and socket of the full app refused to a stranger
  (`testsupport:apps.py:route_paths`).

**Demo:** `make user-add NAME=...`, scan the QR code, start with `TRADEDISHA_SIGN_IN=true`: the page asks for
the name and a code, and then for the disclaimer. Sign out, and the API answers 401.

**Checked:** end to end on a new home and the synthetic feed, from source and from a bundle, with a real
phone and authenticator app. Found by it: scanning the QR code looked like the last step, though nothing is
saved until a code is typed at the command, which now says so. Still to be seen: HTTPS behind Caddy and a
real server (E86).

## Milestone E109 — Fixes from a review (26/12/2026, enhancement 109)

**Goal:** late news of a split or a dividend is counted right, and no other website can use the app.

- Trade's migration 007 (`share_levels.target_day`, `stop_day`). `ShareStore.put_levels` keeps the day of
  each level that changed, `divide_levels` changes only those from before the ex-date, and
  `levels_paid_off` moves them with their days when a loan is paid off (spec §8.13).
- `trade:shares/actions.py:as_they_were`: the shares a late dividend is paid on.
- `core:api/signed_in.py:OwnSite` in front of every app, taken out of the sign-in's check (spec §10.7).
- Tests: `test_events.py` (news that comes after the ex-date) and the NSE app's `test_other_sites.py`.

**Demo:** with a share held over a 1:5 split that is not listed yet, set a target at the new price; the
split is listed, and the target stands. From a page of another site, a socket to `/ws` is refused.

## Milestone E110 — The Data view: sources, and more room (26/12/2026, enhancement 110)

**Goal:** each broker tick says where it came from, and the table has room for its columns.

- The hub stamps each tick with its connection's name (`StampedTick.source`), and the raw feed sends
  it (`RawTickOut.source`, spec §10.3); a source column in Broker ticks.
- `Drawer`: a third width, `full`, for Data, and room in the header for a control (`actions`).
- `DataView`, taken out of `DataDrawer`, is also core's own page at `#data` (`DataPage`, spec §11.2),
  opened in a new browser tab from the drawer.

**Demo:** Admin → Data shows `upstox` beside NIFTY and `ctrader` beside XAUUSD. "Open in a new tab"
shows the same view over a whole tab, and a reload keeps it.

## Milestone E111 — The app and its deployment kept apart (26/12/2026, enhancement 111)

**Goal:** the same app on the Mac, on a server or behind a tunnel, and tests that keep it so.

- `/api/up` lists every open market (`open_markets`), from each market's own clock
  (`core:main.py:market_clocks`), where it told the first market's hours only.
- Tests: the app reached directly, by a domain over HTTPS and by a tunnel's name and port, through
  uvicorn's own handling of a proxy's headers; and a scan that the app's code names no cloud, proxy or
  tunnel.
- deploy.md: the rule and the three types side by side, and the Mac over Tailscale as Part 4.

**Demo:** at 18:00 on a trading day the full app's `/api/up` answers `"open_markets": ["bullion"]`.

## Milestone E112 — Signal accuracy: the analysis and its report (26/12/2026, enhancement 112)

**Goal:** know how the recorded signals turned out and what would improve them, in a form the next
analysis can rerun and add to.

- `research signals` (`nse:research/signal_report.py`): the recorded signals by slice. An index's
  options signals take the app's outcomes; a metal's futures signals are walked over 1-minute
  candles. Options: `--rebuilt`, `--shadow`, `--from`, `--to`, `--horizon`, `--stop-pct`,
  `--reward-risk`, `--one-at-a-time`, `--cost`, `--brief`.
- The rebuild and the metals' factor tables no longer need the instrument files that pruning
  removes (`plan_for(kept=...)`, `signalled_contracts`).
- NIFTY's history pulled to 24/12: 28 days replayed, with trials of the threshold (0.50, 0.75), a
  last signal at 13:00 and the VWAP vote off.
- [signal_accuracy.md](signal_accuracy.md): Part A, NIFTY; Part B, MCX gold and silver; the faults
  found; a log for the next analysis.
- Tests: `nse/tests/research/test_signal_report.py`, `nse/tests/tools/test_research_signals.py`,
  and a pruned day in `nse/tests/research/test_pull.py`.

**Found:** NIFTY's 0.50 threshold lost ₹135 a signal over 389 replayed signals and 0.65 made ₹224
over 53; afternoon signals and those of the day before expiry lost in every look. Gold's signals
carry no information; silver's gain a little with a stop of 0.4% and more; in both metals the
strongest readings did worst.

**Demo:** `uv run python -m tradedisha.nse.tools.research signals --index SILVER --cost 1100
--stop-pct 0.5 --reward-risk 2` prints silver's 617 signals by bias, session and the votes on their
side.

## Milestone E113 — A range for the entry bias (26/12/2026, enhancement 113)

**Goal:** a signal fires only with |bias| between each market's threshold and its ceiling, and what
the ceiling holds back is still recorded and scored.

- `bias.entry_ceiling` and `bullion.entry_ceiling`, 1.0 by default: no upper limit.
- The gate `above_ceiling` in both engines; NIFTY's trigger rule sets no side up above it.
- A second engine in each market (`NseMarket.ceiling_signals`, `BullionDesk.ceiling_signals`) fires
  on the readings above the ceiling alone. Its signals are stored with `shadow` and the new column
  `above_ceiling` (core migration 013), and a paper trade from one is refused.
- The page: "bias above the entry ceiling" on the card; greyed "over limit" rows in Signals today,
  counted and scored apart.
- The scorecard has an `above_ceiling` row, and `research signals --above-ceiling` reports them.
- Tests first: the range as a table for each engine and rule, the lifecycle of a signal above the
  ceiling, the default changing nothing, and the page's rows.

**Demo:** with `bullion.entry_ceiling` at 0.80 and gold's bias at 0.90, the GOLD card reads "bias
above the entry ceiling", Signals today has a greyed row tagged "over limit", and that row cannot be
paper-traded.

## Milestone E114.1 — What happens when something fails (27/12/2026, enhancement 114)

**Goal:** a write that fails, two restarts at once, or one market that cannot load leaves the app
running and agreeing with its database.

- **The options book** writes first: `PaperTradeManager._save` stores, then adopts, then publishes;
  an opening writes the trade and its first levels in one transaction (`TradeStore.with_levels`) and
  marks the signal traded after it; a close is stored before the trade leaves memory (spec §8.1).
- **The share book**: a fill that cannot be written reloads the book from the store; `EventDesk.due`
  always reads the events again, so a dividend done before a failed split is not paid twice. The
  harness's `check()` compares the book's lots and open orders with the store after every step.
- **A sale by hand waits** while its share is left alone, as the stops do, at an opening auction's
  share-out too (spec §8.13).
- `with conn:` is gone from the app's connection (10 places): one statement is a plain `execute`,
  several a `transaction` (spec §28). Money and prices in a request are finite and a price above zero.
- **The hub** takes one connection's restarts one at a time and opens nothing once closed (spec §6.1).
  A subscription change that fails is logged and the next one applied.
- **A market that cannot load**: the first fails the start; any other is undone, logged, and the app
  starts without it (`Session._load_soft`). NIFTY's candle builder is made in `_clear()`, so a start
  tried again wires the bias once.
- **The US releases file**: a line that cannot be read is left out, logged and listed in bullion's
  status (`release_errors`); the others' pauses hold (spec §26).
- **A prune** deletes 5,000 rows at a time and gives the space back 100 pages at a time, and after
  each batch leaves the loop to everything else for as long as the batch took (spec §9.2). On a
  copy of the live database (3 GB, 11.6 million rows pruned, 1.7 GB given back) the page's frames
  came at most 0.4 s apart and the API answered within 30 ms; with one turn of the loop a batch it
  was 1.6 s and 4.1 s.
- **A request that cannot be read** is a 422 that says what was sent, an infinite number as text;
  it was a server error, as the reply could not be written as JSON (`core:api/invalid.py`,
  spec §10.1). Found by the end-to-end run.
- **The bind address**: the app does not start on an address other machines can reach with the
  sign-in off, unless `open_bind` says so (the benchmark's container; spec §10.7).
- **cTrader**: a refused token is refreshed once for a stream and only when it was the token; refreshes
  go one after the other; only the row in force keeps its secret and tokens (ctrader migration 002;
  spec §15.1, §15.2).
- **Upstox**: a socket given up on is closed, and the wait before a reconnect starts again only once
  a price has come (spec §14.2). Why a stream dropped is logged with what the error said
  (`core:logs.py:why`).
- Tests first, each seen to fail: writes refused by a trigger (`testsupport:faults.py:refused_writes`)
  at an open, a close, a change of levels and a fill; two restarts at once; a second market that
  raises; two cTrader servers that refuse; two refreshes at once; a frame that cannot be read.

**Run end to end** (27/12/2026, from source on ports 8001 to 8003, temporary homes): a trade opened,
changed and closed by hand, a gold future sold and bought back, and a share bought, each the same in
the API and the database; the typo in the releases file reported; the start refused on `0.0.0.0`; and
the prune above. Not run: cTrader's stream, which needs the owner's credentials (its tests use a
fake server).

**Demo:** in Admin → cTrader, save twice quickly: one stream is open. With a typo in
`config/bullion/us-events.txt`, the other releases still pause the signals and the log names the
line. With `TRADEDISHA_BIND_HOST=0.0.0.0` and the sign-in off, the app does not start and says why.

## Milestone E114.2 — Three signal faults (27/12/2026, enhancement 114)

**Goal:** a signal is worked out on the minute it is about, with prices of that minute.

- **The minutes an outage left fire nothing.** The first tick after an outage closes every minute
  missed and each gets its bias; none fires, reverses or sets up a signal (gate `feed_down`). NIFTY:
  a minute worked out more than the liveness age after it closed, or whose index candle is carried
  forward (`SignalEngine._missed`). Bullion: more than its liveness age after the minute was due
  (`signal_common.py:caught_up`; spec §5.3, §21.1, §26).
- **The premium votes follow one strike.** Each closed minute keeps every strike's call and put
  price (`ChainSnapshotMinute.premiums`); `premium_momentum` and `premium_confirmation` compare the
  strike at the money now with itself at the start of the window, and wait when it had no price
  then. The rise that is a full confirmation is the parameter `premium.confirmation_full_rise`
  (10 %, as it was; spec §20.3).
- **The future's minute by time.** `vwap_position` reads the future's close of the minute evaluated,
  its candle still open or not, and the VWAP up to that minute (`CandleBuilder.upto`,
  `vwap(key, upto=...)`; spec §20.1). In the recorded ticks the index ticks before the future at
  the start of about 85 % of minutes (22 to 24/12: 841 of 996), so the vote was mostly reading a
  future close one minute old.
- **Expiry day:** an option with a delta of 0, or none, gets percentage levels; they were one tick
  either side of the entry (spec §21.2).
- **A fast replay closes a metal's minute by the clock**, on each tick, as the housekeeping does
  live: a contract that does not trade for a while into the next minute is worked out at its
  offset, not at its own next tick (`BullionDesk.on_tick`; spec §26).
- Tests first, each seen to fail: late minutes by the second for both markets and a replay with
  ticks withheld; a re-centre inside the premium window; the index ticking before the future, and
  minutes closed together; a zero delta on expiry day; a quiet contract in a fast replay.

**Scored before and after** (read-only; the control with every fix switched off gives the "before"
row exactly, in both tables).

The five days with recorded ticks, 18 to 24/12/2026 (`nse:tools/score`), the live rule:

| Fixes in force | Signals | Target / stop / neither % |
|---|---|---|
| None (before) | 20 | 50.0 / 35.0 / 15.0 |
| Missed minutes only | 19 | 52.6 / 31.6 / 15.8 |
| Premium votes only | 23 | 47.8 / 39.1 / 13.0 |
| Future by time only | 27 | 40.7 / 33.3 / 25.9 |
| All (after) | 30 | 40.0 / 36.7 / 23.3 |

The shadow rule: 95 signals, 36.8 / 42.1 / 21.1 before; 105, 35.2 / 45.7 / 19.0 after.

The 28 replayed days, 16/11 to 24/12/2026 (`research rebuild`, `research signals --rebuilt --cost
60`, in a copy of the research folder), the live rule:

| | Signals | Days | Target / stop / neither % | ₹ a signal | PF |
|---|---|---|---|---|---|
| Before | 53 | 16 | 35.8 / 45.3 / 18.9 | +224 (± 202) | 1.50 |
| After | 57 | 17 | 33.3 / 47.4 / 19.3 | +174 (± 240) | 1.37 |

- The bias reacts a minute sooner on the VWAP vote and is no longer held down after a re-centre,
  so it crosses the threshold more often: ten more signals on the five days, of which two reached
  the target, four the stop and four neither.
- Neither difference is evidence of a worse or a better rule: the replay's is a quarter of its
  error, and five days are thirty signals. The replay makes its ticks from 1-minute candles, so the
  order of the index and the future inside a minute is its own; the five days are the real order.
- **For the owner:** the entry threshold of 0.65 was chosen on the votes as they were. It is worth
  measuring again on the corrected ones (signal_accuracy.md, A9) before changing it.

**Run end to end** (27/12/2026, from source on ports 8001 and 8002, temporary homes, each on a copy
of the recorded database; the day replayed flat out is 22/12/2026):

- The NSE app with ten seconds withheld either side of 12:19, 12:44 and 14:45, minutes whose bias
  was −0.685, −0.728 and +0.745: no signal is stamped inside a withheld range, the three bias rows
  are stored, the signals before the first range are those of the undisturbed run, and the next
  minute on time fires (12:20, 12:46).
- The control, the same run with the rule switched off in that process: signals stamped 12:19:00
  and 12:44:00, inside the withheld ranges, and one at 14:43:00, where the recorded feed itself was
  silent from 14:41:50 to 14:43:13. No run with the rule has that one.
- The bullion app, undisturbed, with the rule and without: the same 34 signals (GOLD 2, GOLDM 7,
  SILVER 6, SILVERM 19), so in a fast replay the rule holds back nothing of the metals'.

**Demo:** a replay with `TRADEDISHA_REPLAY_DROP=["10:01:00-10:05:30"]` and a strong bias: the bias
chart has every minute, Signals today has none fired between 10:01 and 10:05:30, and the first
fires at 10:06.

## Milestone E114.3 — Two classes split (27/12/2026, enhancement 114)

**Goal:** the same behaviour from less code that says a thing once.

- **The share book's ledger** (`trade:shares/ledger.py:FillLedger`). What a fill writes (the order,
  its lots, every order's charges it touches, the bank's move, the targets and stops) left
  `ShareOrders` with its transaction, and so did the delivery of intraday shares left open. The
  ledger reads the database alone and hands back what it wrote (`Written`); the book takes it once
  the transaction is through (`_adopt`). `book.py` went from 1,534 lines to 1,286, and the reload
  after a fill that failed is gone: nothing is in memory before the commit (spec §8.12).
- **One watch for a silent feed** (`core:market/gap_watch.py:GapWatch`, spec §4.2) in place of the
  three markets' copies: whether the ticks are fresh, an outage by the half-second timer, and one
  only the next tick shows. Each part holds one (`gaps`) with its own hours, age, event kinds and
  hooks. MCX and the shares gain the tick's side, which only NIFTY had (`bullion_gap`,
  `share_gap`); `BullionMarket.listen` puts a tracker on the bus behind its liveness.
- **Between two connections** (`core:feed/reconnect.py`, spec §6.4): one `Backoff` and one
  `close_quietly` for Upstox's, cTrader's and Coinbase's streams, each with its own longest wait.
  `upstox:rest.py` holds the one "a 401 means log in again" (`check`, `data_of`, `bearer`), in
  place of a private copy the other modules imported and three written out.
- **Gone:** the metals' bias engine's history of chart lines, which nothing read.
- Tests first, each seen to fail: the ledger alone (a part filled, the last part, a sale that
  makes a purchase cheaper, the levels, shares left open, and each table refusing its write: with
  the transaction taken out, seven tests fail); the watch on a made-up market (twelve cases); a
  silence seen on the next tick for the shares and for MCX (with the rule off they fail, and so
  does NIFTY's replayed outage); the wait and the close; Upstox's answers.

**What changed for the trader:** nothing in a trade or a signal. In Admin → Logs an MCX or shares
outage that only the next tick showed is now a row ("MCX feed silent, seen late"), and the app's
log names the market in its gap lines.

**Demo:** `uv run pytest packages/trade/tests/shares/test_ledger.py
packages/core/tests/market/test_gap_watch.py`; in a flat-out replay of the bullion app, Admin →
Logs shows the day's MCX silences.

## Milestone E114.4 — The page (27/12/2026, enhancement 114)

**Goal:** the page says one thing in one way, says why a call failed, loses no edit to a stray
key, and draws less each second.

- **One rule for profit not yet taken** (`modules/trade/lib/summary.ts:liveTotal`, `openPnl`): a
  dash until every trade in the total has a price. The bank's strip, the open trades' hover card,
  "Open now" on the Trade page and the Analytics summary each had their own sum, and three of
  them added up the trades that had a price as if they were all.
- **R against the first stop** (spec §8.3). `PaperTradeOut.first_stop` is the stop a trade opened
  with (`TradeStore.first_stop`, read only for a trade whose levels were changed);
  `modules/trade/lib/risk.ts` is the one `riskReward`, `riskTaken` and `inR`, for the trade's
  detail and the average R, which had measured against the stop as moved and disagreed for a stop
  on the wrong side of the fill.
- **A ticket that was refused asks again** every 5 seconds while the refusal shows (TradeTicket),
  as the share ticket does every second.
- **One failed answer** (`core/api/client.ts:refusalOf`): the server's reason when it gave one,
  for a read as for a change; the cTrader calls and the trade module's ticket use it, and their
  copies are gone.
- **A drawer asks before it loses work** (`Drawer`'s `unsaved`; Config sets it), whichever way it
  is closed; Escape in a box with text leaves the box first. Config's editor stays while another
  of its tabs shows.
- **Said, not hidden:** the stored figures that could not be read (Data → Storage), and a chart
  that failed to load now has Retry. The lines of the US releases file that could not be read
  are a banner on the MCX tabs (`modules/bullion/banner.ts`).
- **The list of shares** asks the server once however often Add or the cross is clicked
  meanwhile.
- **Fewer redraws:** each share's row reads its own price, so the list is not worked out again
  each second; the top bar's clock and feed age are a piece of their own (`LiveStatus`,
  `StatusStrip`), so the tabs, tools and account stand still; the closed trades keep one list
  while only an open trade's price moves (`useTradeRows`), so the day totals and the Analytics
  tables are not summed again each second; the chart gives a share's four line series nothing,
  places a bias bar only where there is one, and is filled again when it is built anew for a
  volume pane; the bias bar is not redrawn by the crosshair; the headlines read the clock twice
  a minute.
- **Backend:** `ChartBars` sends nothing while nobody takes its bars (`wanted`), so a scoring
  replay does not work the chart's lines out. Seeding a chart "by key" needed no change: the
  database already reads it through the `(key, ts)` index (measured: 0.7 s for two keys of a day
  of 2.3 million ticks).
- Tests first, each seen to fail: the two money rules in their libraries and in the four
  components; the stop kept through two changes of levels and a close (API); the ticket asking
  again and stopping; a read and a config save carrying the server's reason; the drawer's
  question by each way of closing, and Escape in a box; Storage's failed read; Retry; the double
  click and the row's own redraw; the closed list's identity; the top bar not drawn by the
  clock; the headlines' clock; the chart's stub now keeps the series it makes, with a table of
  what the chart is given (one bar more, its last bar moved, fewer, others) and the three faults
  beside it; no bar and no line for nobody.

**What changed for the trader:** an unrealised total is a dash until it is whole; a trade whose
stop was moved keeps the R of the risk it opened with; a refused ticket opens by itself once it
can; a failed call says why; Config asks before dropping changed values; a bad line in the
releases file is on the MCX tabs.

**Demo:** in the browser, change a value in Admin → Config and press Escape; open a trade, move
its stop to the fill, close it and read its R in the Trade page's detail; `npx vitest run
src/modules/trade/lib/risk.test.ts src/core/components/Drawer`.

**Run end to end** (27/12/2026, from source on port 8001, a temporary home, the synthetic feed, the
built page in a browser): two option trades opened by hand, and the bank's unrealised figure was the
open rows' total on the dashboard and on the Trade page; a stop moved from 60 to 120 left
`first_stop` at 60, and the closed trade's result in R names the risk from the fill to 60 (₹6,773),
not to 120; in Config a changed value survived a look at the Factors tab, the first Escape left its
box, the second asked "Close and lose 1 changed value?", a third kept editing, and the Close button
asked too before dropping it; a bad line in the releases file was on the GOLD tab as "US releases
file"; the shares list and the open share's book moved, and Data's stored figures read. Not run: the
chart's Retry and the ticket's asking again, which need a call that fails.

## Milestone E114.5 — Tests and tooling (27/12/2026, enhancement 114)

**Goal:** the tests sit where the code they test is, are type-checked without exceptions, and
the tools around them do not get in the way of an app that is running.

- **The book's own life, tested in `trade`.** `testsupport:trade_book.py` has `HandSignals`, what
  a book needs of a signal engine with no market behind it (a call or a put at one strike, the
  target 30 % above the price and the stop 15 % below), and `BookHarness`, a manager built as
  the app builds it, with its bank. 28 of NIFTY's 33 paper-trade tests moved to
  `trade:tests/test_book.py` on it (entry, target, stop, the square-off, a feed that stops, a
  restart, the five writes that fail), with three of the bank's: it pays at the open and is paid
  the net at the close, and a write that fails moves no money. `apps/nse/tests/test_paper.py`
  keeps the five that need NIFTY's engine, chain or parameters.
- **The paper harness has a bank**, as the app always has (`testsupport:paper.py`): every trade
  the NIFTY tests open is paid for and settled. The two tests of a trade from before the bank ask
  for `funded=False`.
- **Whose page a request came from** is a table in core before a stand-in app
  (`core:tests/test_own_site.py`, 24 cases: a machine only it reaches, one that others reach, a
  socket, a POST, the page's files); `apps/nse/tests/test_other_sites.py` keeps the app's own
  routes, its three sockets and the rules for starting.
- **No `type: ignore` in the tests** (68 to 0; `core:tests/test_typed_tests.py` keeps it so).
  Sides, products, groups and qualities are annotated as the literals they are; helpers that took
  `**kw: object` have real parameters, a `TypedDict`, or a whole object changed with
  `dataclasses.replace`; `testsupport:app.py` gained `fastapi_app` (the app behind a test client),
  `stand_in` (one thing put in place of another on an object made for the test) and `connected`
  (a session whose feed reads as connected), which took the place of nine patched methods and
  two copies of a stub.
- **`DTZ`** is on: ten places made a date or a time without its zone. The one outside the tests
  that mattered, `nse:tools/research.py`, took the machine's day for today; it takes India's. The
  dead `per-file-ignores` line is gone.
- **`make test` sees two more kinds of change:** how a registered function is called (its
  arguments, its return type, `async` or not: `testsupport:definitions.py`), and a test that reads
  the packages' folder through testsupport's `PACKAGES` (`apps/full/tests/test_api_threads.py`
  is now in `READS`).
- **Each package declares what it imports**, and nothing else
  (`core:tests/test_boundaries.py::test_every_package_declares_what_it_imports_and_no_more`).
  `httpx` left `nse`, `shares`, `bullion` and `macro`; `starlette` joined core and testsupport,
  `fastapi` ctrader, upstox and testsupport, `pydantic` macro, upstox and testsupport.
- **A build that fails leaves the bundle that is there** (`scripts/build.sh`): it builds in
  `dist/.<app>.XXXXXX` and moves the result in at the end, the old one out of the way first and
  back again if the new one never takes its place. A build that succeeds still replaces the
  bundle, so it is not for an app that is running from it.
- **`make dev` stops its backend when the frontend ends.** Ctrl-C already stopped both; Vite's
  own `q`, or a frontend that failed to start, left the backend running. The backend's command
  now takes its shell's place (`exec`), so the signal reaches it.

**Checked:** each new test seen failing first where it guards something new (the four
definitions cases, the reads scan, eight packages' declarations, a planted `type: ignore`); the
moved tests against changed code (no bank: one fails; `OwnSite` letting every origin through: six
fail). The build into a folder outside `dist/`: a good one, one whose page build fails and one
whose last move fails (each time the first bundle is still there, nothing left beside it), a good
one again. `make dev` from source on port 8001 with a temporary home, ended both ways.

**Reviewed:** the whole of enhancement 114 was then read by a reviewer who had not built it. Two
faults it found were fixed, each with a test seen failing first:

- A trade whose signal could not be marked traded was stored and paid for but never watched: the
  mark ran between the trade's write and its tracking. The trade is now tracked, held on the feed
  and sent first, and the signal marked last (`trade:trades.py:_opened`, spec §8.1).
- The watch for a silent feed took MCX's price from before the open and its first trade at 09:00
  as an outage, every morning: a `bullion_gap` row, the open trades marked and a repair asked
  for. Both ticks must now be in the market's hours (`core:market/gap_watch.py`, spec §4.2).

The build script's wording and its last step were corrected (above), a metal's quiet minute is
described as it behaves (spec §26), and four smaller findings are under "Deferred" in
enhancements.md.

**Run end to end** (27/12/2026, from source with temporary homes): on the synthetic feed a NIFTY
signal was taken; the trade was stored open with its entry levels, the signal stored as traded and
off offer, the bank counted it, and with its levels drawn in the ticks closed it at its target.
A replay of 24/12/2026 in the bullion app on a copy of the recorded database logged no
`bullion_gap` for the open, where the same replay with the watch's old rule logged one of
884,146 ms (the price sent at 08:45:16, the first trade at 09:00:00); both logged the morning's
two real silences (09:24:52 to 09:34:49, 09:34:54 to 09:42:39).

**Demo:** `cd backend && uv run pytest packages/trade/tests/test_book.py
packages/core/tests/test_own_site.py packages/core/tests/test_typed_tests.py`; `make dev`, then
`q` and Enter in Vite: the backend's port is free.

## Milestone E115 — The books in a file of their own, backed up daily (27/12/2026, enhancement 115)

**Goal:** what cannot be made again is small, apart from the ticks, and copied every day.

- **Two files on one connection** (`core:store/db.py`, spec §9.1): the books (`db_path`) and the
  recorded file beside them (`<name>.recorded.sqlite`), attached as `recorded`. Each package
  names its recorded tables (`Schema.recorded`); a shipped migration still creates them in the
  books and each is moved over while empty. No statement changed: SQLite finds a plainly named
  table in either file. The prune's pragmas name the ticks' file; the readers (the Data drawer's
  count, score, research, the benchmark's fixture) open both through `read_only`.
- **`make split`** (`core:tools/split.py`): an existing database is divided once, the app
  stopped. The file that is there becomes the recorded one, the books are copied out and counted,
  then dropped from it with their pages overwritten. Until then the app runs on the one file as
  before and says so.
- **The backup** (`core:store/backup.py`, spec §9.3): at the start and every hour the books are
  copied to `data/backups/<name>-YYYY-MM-DD.sqlite` with SQLite's backup, off the event loop,
  written whole before it takes the day's name; 14 days kept. `make backup` takes one now.
  Settings `backup_dir`, `backup_keep_days`, `backup_minutes`.
- `make compact` does both files. A rebuilt research day is made afresh, both files (it kept
  the first run's ticks), and a folder of rebuilt days lists each once.
- The cloud server's copy off the machine is a step of its own part (deploy.md, Part 3).

**Checked:** the two-file tests and the split's seen failing first (no such module), the rebuild's
on the fault (9,280 ticks for 4,640); the backup's tests against three deliberate breaks (a
one-file database not refused: two fail; old days never removed: one; the app's task not started:
one). The eight tests that looked tables up in `sqlite_master` themselves now ask both files.

**Run end to end** (27/12/2026, from source on port 8001, a temporary home on a copy of the
recorded database, 3.0 GB): `make split`'s tool divided it in 1.2 s into books of 11 MB (23
tables) and a recorded file of 2.9 GB (16); every one of the 39 tables had the rows it had
before, and none of the nine logins and keys in the books was to be found in the recorded
file's bytes; run again it did nothing. The full app then replayed 24/12/2026 on the two files
with no warning and no error of its own: the day's backup was there within seconds of the
start (11 MB, checked, the 213 trades and 2,167 signals in it, no tick table), Admin → Data's
count, a trade's chart from 23/12 and the bank answered, a prune of 18/12 took 3.2 million
rows out and 479 MB off the recorded file while the replay went on, and `make backup`'s tool
wrote the day's file beside the running app.

**Demo:** `make dev`, then `ls data/`: `tradedisha.sqlite`, `tradedisha.recorded.sqlite` and
`backups/tradedisha-<today>.sqlite`; `make backup` prints the file and its size.

## Docs compaction (27/12/2026)

**Goal:** enhancements 104 to 115 become requirements, and the documents agree with them.

**Changed in intent.md** (before → after), with the enhancement each comes from:
- **Signing in** (108), a section of its own: no sign-in in the app, and a password asked in front
  of a server → a sign-in by authenticator code, off on the trader's own computer, with users made
  on the command line, all equal. "Who it is for" and "Out of scope" follow: one trader's own use
  still, but no longer "no other users".
- **An app other machines can reach with the sign-in off does not start** (114), and **the app
  answers only its own page** (109).
- **The licence and the disclaimer** (106, 107), a section of its own: the non-commercial licence
  naming the author, the footer, and the disclaimer accepted each day, on the page or the command
  line.
- **One app for every way of running it** (111): a cloud server planned → that, or the trader's
  computer over a private network; the app never asks which.
- **The books and the recorded data in two files, and a daily backup of the books** (115). A copy
  off the machine is out of scope until the cloud server.
- **An upper limit on the view** (113) beside the lower one, with what it holds back listed as
  "over limit"; **minutes worked out late issue nothing** (114); premiums compared on one strike
  (114); **the analysis of how recommendations turned out** (112), rerun by a command.
- **Paper trades** (114): the result in multiples of risk is against the first stop; closing stays
  one click; an unrealised total with a price missing is a dash; a refused ticket asks again.
- **Shares' company events** (109): levels set since the event's day are not divided again; a late
  dividend is paid on the shares as they were on its day. A sale by hand waits while a share is in
  doubt (114).
- **The screen** (110, 114): the Data view's connection column, width and own tab; a panel with
  unsaved changes asks before closing; the footer.
- **Failing well** (114): one market that cannot start, or one unreadable line in the US releases'
  list, no longer takes the rest with it; deleting ticks does not hold up the prices.
- **Qualities** (104, 105): a change runs only the tests it needs; the repository tells a new
  developer how to work on it.
- **Defaults**: the backup's hours and days kept, the sign-in's, the upper limit, the late minute
  and the refused ticket.

**Also done**, documents only, no code changed:
- `enhancements.md`: items 104 to 115 taken out as merged (their text is in `ed20db4`). Item 86,
  not built, stays, with what 108, 111 and 115 decided for it. New under "Open": what the signal
  analysis recommends (112.1) and the live database still in one file (115.1); under "Still to be
  seen live": the sign-in on a server, the disclaimer read by a lawyer, the hourly backup; under
  "Deferred": another website reading by a plain GET. Numbering carries on from 116.
- `plan.md`: the status table has E105 to E107, E109, E110, E114 and E115.
- `CHANGELOG.md`: "Unreleased" has the sign-in, the two files and the backup, and what E114
  changed and fixed.
- `tdv2.md`, the plan of enhancement 77, is removed. What only it held (the owner's
  decisions, the builder's calls and what was found while building) is in a section before
  Milestone E77.1; the rest was already in spec.md, intent.md and the E77 milestones.
- `spec.md` (§1), `developer.md` and `CLAUDE.md` said "one SQLite file": now one database in two
  files. The rest of them, the dictionary, the signal and deployment documents and README.md were
  brought up to date with each milestone and needed no change.

**The live database divided (27/12/2026).** With the app stopped: a copy kept in
`data/before-split/`, the split rehearsed on a second copy and the app started on that pair (a
replay; signals and trades read from the books, the chain from the recorded file, a backup made
at the start), then `make split` on `data/live.sqlite`. It took about a second: the books are 23
tables and 11 MB, `live.recorded.sqlite` 16 tables and 2.9 GB. All 39 tables have the rows they
had (17,255,177), each in one file, and both files pass SQLite's integrity check. `make backup`
made the first backup, `data/backups/live-2026-12-27.sqlite`. The live app has not run on the
pair yet, and the copy in `data/before-split/` is the owner's to delete.

## Milestone E116 — The option chain reads its parameters (27/12/2026, enhancement 116)

**Goal:** the chain's width and re-centring distance are what the Parameters tab says, with no
restart.

- `ChainManager` and `NextExpiryChains` take the `chain` parameters as a callable in place of two
  numbers, and `_maybe_recenter` reads them at each tick of the index: it makes a new window when
  the ATM has moved `recenter_strikes`, or when the width the window was made with is no longer
  `strike_window`. `NseMarket.load` makes the day's first window with the width in force.
- The settings `strike_window` and `recenter_strikes` are removed (`nse:config.py`,
  `.env.example`).
- Tests: a saved distance re-centres at the next tick; a saved width re-windows once, without a
  move, with the keys added or dropped (`nse/tests/market/test_chain_manager.py`). The tests' apps
  ran a window of 2 by the setting; they now run the seed's 8, and the three health tests that
  counted strikes read the width in force.
- Found on the way: `test_a_closed_minute_reaches_the_sessions_bias_listeners` (the bullion app)
  failed whenever it ran after 12:02 IST, when the app's own timer closes the test's second
  minute too. It now checks the first bias heard.
- The owner's database has 8 saved and ran at 10: the chain narrows at the first start on this
  build.

**Demo:** from source on a replayed day, save `chain.strike_window` in Config: the chain panel
shows the new number of strikes at the next tick and the log has a `recentre` line.

## Milestone E117 — The trade window as at a broker (27/12/2026, enhancement 117)

**Goal:** no signal is shown that cannot be taken, and trades open and close when a broker's
would: intraday until the broker's square-off, to carry until the contract stops trading.

- **One sum** (`core:engine/trading.py`): `TradeRules.before_close` and
  `TradeRules.intraday_ends(p, clock, expiry, day)`, the market's square-off time or, if earlier,
  its minutes before the contract stops on that day. `PaperTradeManager._square_off_ms` is that.
- **Parameters:** `nse.paper.square_off_time` 15:45 → 15:25, new
  `nse.paper.square_off_before_close` (5) and `bullion.square_off_before_close` (30);
  `trade.settlement.square_off_before_close` removed and dropped from a stored version.
- **Signals:** both engines take the trades' rules and `within_hours` is false from the end of
  the intraday day (gate `outside_hours`); `NseMarket` and `BullionDesk` hand them over. NIFTY's
  outcome tracker follows a signal to the same end.
- **Trades:** `_entry_gate` takes the product. Intraday is refused from the end of the intraday
  day; a trade to carry opens while the contract trades. The ticket's quote has
  `intraday_refusal`, and the page disables Intraday with the reason.
- **Tests:** the book's two windows on both kinds of day, the market's own minutes, the ticket's
  quote (`trade/tests/test_book.py`); a stored version with the retired key; each engine's last
  minute (`nse/tests/test_signals.py`, `bullion/tests/test_signals.py`); the shipped times in the
  NSE and bullion apps; the ticket on the page. The tests of the ten-minute rule are rewritten.
- The owner's database keeps its saved `paper.square_off_time` (15:45): save 15:25 there.

**Demo:** from source with hours enforced, a signal fires at 15:24 and the gate reads "outside
hours" from 15:25; a trade by hand then has Intraday disabled and opens as Carry; an open
intraday trade closes `SQUARE_OFF` at 15:25.

## Milestone E118 — Earlier days' market data moved to day files (27/12/2026, enhancement 118)

**Goal:** SQLite holds the day being recorded; a finished day's ticks and bias minutes are moved
into a Parquet file a tenth of the size and read from there, through DuckDB, by the same readers.

- **Day files** (`core:store/day_files.py`): `<name>.days/<table>/<day>.parquet` beside the
  database, for `ticks`, `bullion_ticks`, `share_ticks` and `bias_minutes`; ordered by key and
  time, zstd, the tick's rowid kept as `seq`, a version in the metadata; written under another
  name, compared with SQLite row by row, then renamed. One in-memory DuckDB a process, one
  thread, `day_files_memory_mb`.
- **Readers:** `TickStore` and `BiasStore` answer each read from where the day is; `BiasStore.
  read_day` returns `BiasMinute`s and `read_evidence` the breakdowns a day at a time;
  `stored_rows` for what copies ticks elsewhere (`nse:tools/score.py`, `testsupport:bench.py`).
- **The move** (`core:store/move.py`): `copy_days` in a child process
  (`core:tools/move_market_data.py --copy-only`), `delete_day` in the app in a prune's batches;
  `core:main.py:move_earlier_days` once a day from the move's time on (`move_time`: the
  `storage.move_time` parameter, else the `move_market_data_time` setting, 08:00 IST), never in
  a replay. The parameter is a time that may be left empty (`FieldSpec.optional`), not stored
  while it is.
  `make move-market-data` by hand with the app stopped, compacting after.
- **Prune and usage:** `read_groups` counts a moved day from its file, `delete_groups` takes its
  keys out; `/data/usage` has `day_files_bytes`, the Data drawer "Earlier days".
- **A migration that changes stored rows:** `VERSIONS`, `STEPS`, `ROW_CHANGES`; a test over every
  migration file; a file of another version rewritten by the move and refused by the readers.
- **Settings:** `move_market_data` (on; off in the tests' settings), `day_files_memory_mb` (256).
  Feed events `market_data_moved`, `market_data_move_failed`. DuckDB 2.0 is a library of core.
- **Tests:** every reader the same from a moved day as from SQLite, on both tick tables; a share
  day with its book; bias minutes read and written again; a copy that differs not kept; a move
  stopped before its delete; versions and steps; the move through its child process; the prune
  of a moved day; the tool by hand; the app moving yesterday's ticks after its start.
- **On a copy of the live database:** 2,859 MB became 35 MB of SQLite and 227 MB of day files in
  2 min 46 s; every table's rows equal, the score tool's rows for 22/12 and 24/12 the same.
- The live database is not moved yet (enhancements.md, open item 118.1).

**Demo:** from source on a copy of the live database, the app starts, the log says each earlier
day moved, the Data drawer shows the database small and "Earlier days" beside it, a trade's chart
of a moved day opens, and a replay of a moved day plays.

## Milestone E119 — A failed move is tried again, and says what to do (28/12/2026, enhancement 119)

**Goal:** a move of earlier days that fails does not wait for the next day, and the admin sees what
to do about it without opening the log.

- **The loop** (`core:main.py:move_earlier_days`): a look every 300 s (`MOVE_CHECK_S`); the day is
  done only after a move in which nothing failed, else it is tried again 30 minutes on
  (`MOVE_RETRY_S`, `next_try`). A feed event that cannot be written no longer ends the move.
- **Reasons** (`core:store/move.py:reason_of`): disk_full, not_writable, memory, mismatch, stopped,
  other; found in the copy's process and sent with the day. A DuckDB error fails its day alone.
- **Alerts** (`core:ops_alerts.py`, `AppState.alerts`, `AlertsChanged`): one for each reason, in
  `/health` and the `health` frame.
- **Information** (`level` info, `AppState.move_done`): a file that did not match, and the last move
  that went well with what it moved; in the pane, not in the number.
- **Page:** the number on the Admin button and on Ops; the Ops drawer.
- **Tests:** each reason from the errors of the system, SQLite and DuckDB; the second try after a
  raise and after a failed day, and none after a success or before its time; a full disk that cannot
  write its feed event either; the count and the pane following the health frame.

**Demo:** with the disk full the Admin button shows 1 and Ops says to free space; with space made,
the next try moves the day and the number goes.

## Milestone E120 — A Storage pane, and Data renamed Live Feeds (28/12/2026, enhancement 120)

**Goal:** the page shows everything the app keeps on disk, and what else is in its folder, adding up
to one total.

- **Sizes** (`core:store/disk_use.py`, `GET /data/disk`): the data folder walked once, each file in one
  line; the backup and log folders when they are outside it; the program's folder
  (`program_folders`). Three groups: your data, app files, other files. Connectors declare the files they
  download (`ConnectorDeclaration.data_files`).
- **Page:** `StorageDrawer` (`DiskUse`, `StoredTicks`, `DeleteTicks`, on one `useLoad`), the delete form
  moved from the Data drawer with its rules; `DataDrawer` is `LiveFeeds`, its page `#feeds`.
- **Tests:** every kind of file in its line and the sums equal to the folder's bytes; folders outside;
  links; many items; the declared names against those downloaded; each part's own failure.
- **On the live data folder:** 4,426,029,937 bytes, the same as `find` and `stat` give.

**Demo:** Admin → Storage shows the total, the app's data and the other files, and the ticks when they
are counted; Admin → Live Feeds streams as before.

## Milestone E121 — NIFTY's pre-open in its price cards (28/12/2026, enhancement 121)

**Goal:** from 09:00 to 09:15 the Spot and Fut cards say what their prices are and how far they are from
yesterday's close, and until 09:45 how the day opened.

- **Reading** (`nse:market/pre_open.py`): each key's state and gap, from the pre-open's own ticks; in
  the index's stats, so no new frame, route, table or setting.
- **GIFT Nifty** is read every two minutes in the pre-open for the card (`GiftNifty.peek`), in memory;
  the vote's stored reading is fetched as before.
- **Page:** `Price` takes a `note`; `PreOpenNote` in the two cards.
- **Tests:** every state of both prices, a stale previous close, a late start, days without a
  pre-open, and a morning replayed through the session.
- **On the four recorded mornings** (21 to 24/12/2026) the spot settled between 09:09:06 and 09:10:58,
  each time at its first price of 09:15. The future's auction price was within 10 points of its own.

**Demo:** a replay of a recorded morning: both cards go from waiting to the auction's prices, then to
how the day opened, and are plain again at 09:45.

## Milestone E122 — The live app apart from development, and quick releases (28/12/2026, enhancement 122)

**Goal:** development cannot touch the live app or its data, and a commit goes live with one command.

- **The move** (10:30 to 10:32, the app stopped by the owner): the live `.env`, both database files,
  the day files, backups, logs and instrument files to `~/apps/tradedisha`; `config/` copied; the
  repository's `.env` made a development one; the books as they were kept in `data/before-move/`.
- **Releases** (`deploy/mac/live.sh`): built in a git worktree at the commit; a bundle per app in
  `releases/<time>-<commit>/`; `current`; a backup before each switch; back to the one before when
  the new one does not answer; a launchd agent.
- **In the app:** `build` in `/health` and `hello`, and the page's reload on another build; a
  database newer than the build's migrations is refused; the tests' downloads go to a temporary folder.
- **`make try`** (`scripts/try.sh`): the app from source in a throwaway home, a recorded day cloned
  from the live home, the page from Vite on 5174 (its proxy's port from `TRADEDISHA_BIND_PORT`).
- **Development's port** is 8001 (the repository's `.env`; the page's proxy follows it), so `make dev`
  and `make start` run beside the live app, and `make try` on 8011 beside both.
- **Rehearsed** in a throwaway home on port 8002: a first release 20 s with its libraries, a second
  12 s; a switch to `nse` and back; a rollback to a named release; a release that does not start
  (the one before ran again); a rollback past a schema upgrade (refused). It found two faults: the
  backup before a switch from a lean app asked for the full app, and the app started by the script
  kept the script's output open.

**Demo:** `make release` after a commit; `make releases`; `make try DAY=2026-12-24 APP=nse`.

## Milestone E123 — Admin → App: what runs, its updates, and an Upgrade button (28/12/2026, enhancement 123)

**Goal:** the owner sees in the app what runs and what a push brought, and installs it with a click.

- **The seam** (spec §2.6): `updates.json`, written by the deployment and read by the app
  (`core:updates.py`, tolerant of any file), and `requests/`, where the app leaves an upgrade or a
  rollback (`core:api/app_info.py`: `GET /app`, `POST /app/upgrade`, `POST /app/rollback`). The
  `update` state in `/health` and the `health` frame, followed by `watch_updates`.
- **The page:** `AppDrawer` (App, Update, Last updates, Changelog), the question while a market is
  open, and the mark on the Admin button and on App.
- **The updater** (`deploy/mac/updates.py`, `live.sh tick`, `updates.plist.template`): fetches
  GitHub's `main`, writes the file, carries out a request. `build/` is a clone of GitHub; one lock
  for every build and switch; each release keeps its own copy of the scripts, run through `live`.
- **Tests:** the reader and the refusals; the routes; the updater's writer against a throwaway
  repository standing in for GitHub (what waits, forwards only, a migration, the history, the way
  back, the source not reached), read back through the app's own reader; the pane and the mark.
- **Rehearsed** in a throwaway home on port 8002 with a bare repository as GitHub: a release of an
  unpushed commit (nothing offered, one commit ahead); the push (nothing to do); a second pushed
  commit (offered with its title); Upgrade through the API (the updater built and switched in
  about 25 s); an update that does not start (the one before ran again, the pane said why); Roll
  back; a stale request (dropped); a second command under the lock (refused). It found two faults:
  a release that never ran was listed among the updates and kept, and a failed step inside the
  upgrade did not stop it.
- **Not rehearsed:** the updater as a launchd agent (enhancements.md, Open).

**Demo:** Admin → App; push a commit, wait for the mark, press Upgrade.

## Milestone E124 — Latency as a pane of the Admin menu (28/12/2026, enhancement 124)

**Goal:** the latency figures read at a glance, in a pane like the Admin menu's others.

- **The pane** (`LatencyDrawer`, spec §11.2): a card per market with the budgeted hops added up
  against 250 ms; each market's hops with samples, p50, p95, p99, the worst and a bar against the
  budget; the app's event-loop lag; this browser's newest frame; the last minute or the last 15.
- **Shared with the overlay:** the hops, budgets and sums are pure functions in
  `core/lib/latencyHops.ts`, and both read `/metrics` through one hook.
- **The menu:** Latency is an entry that opens the pane, after Logs; the overlay is on with
  `?debug=1` alone.
- **Tests:** the sums and the marks; the pane's parts, the period switch, the reads every 2 s and
  a failed read; the menu.

**Demo:** Admin → Latency; switch to the last 15 minutes.

## Milestone E125 — Performance: the first quick wins (28/12/2026, enhancement 125)

**Goal:** the page loads less and wakes less, after measuring where the time goes.

- **The page's files** (`core:api/page.py`, spec §13.3): sent compressed with the larger answers
  (from 1 kB), a file named by its content kept by the browser for good, the others checked at
  each load.
- **The store:** a write that changes nothing gives back the state itself, so no reader is woken
  (the tabs at every `bullion` frame, a live level for no active signal, a fetch overtaken).
- **The chart:** the net volume pane takes its last bar, and the whole set only for other data.
- **Loaded when first opened:** core's Admin panes, the connectors' and the option week's chart;
  the app's own code at the first load 431 kB to 355 kB (101 kB compressed).
- **Tests:** the files' headers and compression; the store's readers; the volume pane's calls;
  the menu's and the page's wait for a pane.

**Demo:** `make try`, the browser's Network tab: the files compressed, none asked for at a
reload but `index.html`; Admin → Logs fetches its own file.

## Milestone E126 — Performance: the start (29/12/2026, enhancement 126)

**Goal:** the app starts without waiting for the day's recorded ticks to be read back.

- **A key's ticks through its index** (`TickStore.iter_key`, `mark`; spec §13.3): the columns
  wanted, each row straight into a `Tick`, a few thousand at a time.
- **The charts' bars beside the app** (`Session.seed_chart`, `ChartBars.hold` / `seeded` /
  `release`, `CandleBuilder.adopt`): read in a thread on a read-only connection, the live ticks
  following; `/chart` at 10 s and 30 s waits for them. 4.9 s of the start on the day measured.
- **The bullion book** from each near contract's own ticks and `RESTORE_COLS` alone; `merge_tick`
  in one pass, at half its time.
- **The broker's answers together:** NIFTY's, each metal's, each macro contract's.
- **Each step timed in the log** (`core:logs.py:timed`).
- **Tests:** the read by key from SQLite and from a day file, and up to a mark; the bars read
  apart equal to a seed's, with ticks meanwhile and with a read that failed; a session started
  on a recorded morning, and stopped mid-read; the restore from narrow ticks equal to the whole.

**Demo:** restart the live app late in the day; the log's `start:` lines add up to the start.

## Milestone E127 — Performance: one drawing per screen refresh (29/12/2026, enhancement 127)

**Goal:** the page draws once per screen refresh however many frames came, and only the rows
that moved.

- **Frames applied together** (`core/lib/frameBatch.ts:FrameBatch`; spec §13.4): the main socket
  and an open share's buffer what comes and apply it at the next animation frame, in order; at
  once in a hidden tab, after 100 ms when no paint comes. The paint is timed once they are drawn
  (`ClientLatency.painted`).
- **Rows that keep their object** (`core/lib/keep.ts`): `keepSame` in the stores of core (quotes),
  `nse` (prices, chains, flow, statistics) and `bullion` (the snapshot, the options); a write
  that moved nothing returns the state. The bullion option rows take their values, not the
  chain; a rate on the strip is compared by what it reads.
  Each side of a strike is memoised by itself, in NIFTY's chain and the metals'.
- **Tests:** the batch (one paint's frames together and in order, no paint, a hidden tab, a frame
  that fails, dropped, the paint's time); the socket (frames between two paints, stopped with
  frames waiting); `keepSame`; each store keeping what did not move and waking nobody. The
  tests' `FakeSocket` applies what it feeds at once (`applyWaiting`), `arrive` leaves it waiting.

**Demo:** `make try DAY=2026-12-24 SPEED=20`, the React profiler on the NIFTY tab: one commit per
refresh, and in the chain only the strikes that moved.

## Milestone E128 — Performance: the Trade page in a file of its own (29/12/2026, enhancement 128)

**Goal:** the dashboard does not wait for code it does not show.

- **Parts loaded later** (`core/lib/later.tsx`; spec §13.4): `later` makes a component of a file
  of its own, drawn at once when the file is here; `loadLaterParts`, two seconds after the page
  shows (`core/App.tsx`), fetches them all.
- **The Trade page, a trade's chart and the ticket** are such parts (`modules/trade/module.ts`,
  `TradeLive.tsx`). The page's live pieces moved to `TradePage/TradePageLive.tsx`; what both
  read of the store is `TradeLive/hooks.ts`.
- The dashboard's code: 356 kB to 247 kB (102 kB to 74 kB compressed).
- **Tests:** a part suspends until its file comes, shows at once when fetched ahead, and is asked
  for again when the file did not come; the page's tests wait for the Trade page and the chart.

**Demo:** `make build`, then the files under the bundle's `assets`: `TradePage`, `TradeChart` and
`TradeTicket` beside `index`.

## Milestone E129 — Performance: the work each tick sets off (29/12/2026, enhancement 129)

**Goal:** the event loop back inside its budget in NSE's hours, with the shares streamed.

- **The chart's lines a bar at a time** (`core:indicators/chart.py:LineRun`,
  `ChartBars._new_lines`; spec §13.3): a third of the feed's time on the day profiled.
- **Kept between ticks:** the metals' option keys (`bullion:market/chain.py`); the day's hours
  in the clock (`MarketClock._day`), the calendar found by a string (`core:market/days.py`).
- **`/chart` beside the loop** (`core:api/analysis.py`, `ChartBars.series`).
- The recorded 28/12/2026 replayed flat out to 12:00: 135 s of processor time to 72 s.
- **Tests:** a run's points equal the whole series' on random bars, taken a few at a time with
  the volume bars behind; changed bars or settings are not followed; every bar sent has the
  line a reload gives it, at each interval, and after the bars are read in again; one clock
  through a change of day and of calendar.

**Demo:** after a release, Admin → Latency in NSE's hours: the loop's lag (p95) against 10 to
24 ms on 28/12/2026.

## Milestone E130 — The shares' tab, Equity, under NSE (29/12/2026, enhancement 130)

**Goal:** the dashboard's tabs grouped by exchange alone: NSE with NIFTY and Equity, then MCX.

- **One group per exchange** (`core/lib/tabs.ts:tabGroups`; spec §11.2): markets that name the same
  exchange share its group. The shares module names NSE, and its tab Equity.
- The browser's title takes the tab's name on the bar (`tabLabel`), not its id.
- **Tests:** two markets on one exchange, side by side and not; the shares hidden with NIFTY, and
  the open tab moved to MCX; the title.

**Demo:** `make try`: NSE shows NIFTY and Equity; its label hides both.

## Milestone E131 — Quicker trials of a change (29/12/2026, enhancement 131)

**Goal:** a trial that is at the moment to be looked at within seconds, with real books.

- **A replay from a time** (`replay_from`, `core:feed/replay.py`; spec §6.3): flat out until then.
- **The books in a trial** (`core:tools/copy_books.py`; spec §9.3), without a login.
- **`scripts/try.sh`**: `FROM=`, `BOOKS=1`; a replay is started again by `watchfiles`, from the data it
  began with; the home is removed once the backend has stopped, a second Ctrl-C included.
- **Books without their recorded file** open (`core:store/db.py`), found by the first trial.
- **Tests:** the waits of a replay from a time; no secret's bytes in a copy; the backup chosen for a
  day; the recorded tables made again, and a later migration on them. The script has no automated
  test; it was run by hand: 28/12/2026 with the books was at 11:00 in some 20 s, and an edit gave the
  same 2,180 signals, none twice.

**Demo:** `make try DAY=2026-12-28 FROM=11:00 BOOKS=1`.

## Milestone E132 — A trial beside the live app, on its prices (29/12/2026, enhancement 132)

**Goal:** unreleased code used on live prices and real books, with the live app untouched.

- **A replay that goes on** (`replay_follow`; `core:feed/replay.py`, `TickStore.read_new`; spec §6.3).
- **`make try LIVE=1`**: today, the last backup's books, the live app's kept files of the day.
- A trade's chart reads the session's recorded ticks (`Session.recorded_ticks`), wherever they are.
- **Tests:** rows recorded during the catch-up and after it, once each and by time; the clock never
  back; the table emptied by the morning's move; a column missing; a whole session following a second
  database, which refuses a write.
- **Beside the live app** on 29/12/2026: its prices are 0.3 to 1 s old, as the live app's are 0.3 to
  0.7 s; GOLD read the same on both pages; no more connections to Upstox. Caught up at 22:12 in 98 s,
  in 121 s with the shares. That day has few ticks (below): 28/12 whole takes 150 s without them.
- **The day's signals against the live app's:** NIFTY's four the same. Of the metals' 59, 39 the same
  to the minute, the rest mostly a minute or two apart. The Mac slept from 10:20 to 19:37, and the live
  app then fetched the missing candles, which a replay has not got. The votes behind the signals both
  raised differ by 0.03 at most on average.

- The shares are in every trial (`REPLAY_SHARES=0` leaves them out), and MCX's hours are the live
  app's: the first try of it by the owner had no Equity tab, and would have closed MCX at 23:30.

**Demo:** `make try LIVE=1` with a market open, beside http://localhost:8000.

## Milestone E133 — A year of days for every share, and the list ranked (29/12/2026, enhancement 133)

**Goal:** the Equity tab's list says which shares to look at: the movers, the gaps, the heavy
volume and those at a 52-week high or low.

- **`share_days`** (`shares:store/days.py`, migration 003, in the recorded file): a year of each
  listed share's days; a start asks for the days since, and afresh when the broker restated them.
- **The year** (`shares:market/year.py`): the 52-week range, a usual day's volume, the day before's
  levels. Read for the whole list in the background, paced (`SharesMarket.load_years`; spec §32.6).
- **The list** carries each share's year and the day's session; the `shares` frame the day's open,
  high and low.
- **The page** (`modules/shares/views.ts`, `ShareList.tsx`): a sort choice and a button that turns
  it round; the order taken every five seconds; the ranking figure in each row.
- **Tests:** the year from its candles; days kept, the days since asked for, nothing asked with
  yesterday's kept, a restated history read afresh, a share not answered for named, no year in a
  replay; each ranking figure, the unknown last, the order held between passes.

**Demo:** `make try APP=shares`: Sort by Volume or 52w high on the Equity tab's list.

## Milestone E134 — Lines on the share chart (30/12/2026, enhancement 134)

**Goal:** a share's chart that can be used to time an entry.

- **The lines** (`shares:indicators/lines.py`; spec §32.7): VWAP and two exponential averages on the
  minutes, two plain averages on the days; the periods in the shares' `chart` parameters.
- **On the share's socket** (`shares:api/watch.py`): every line with the day, then each closed
  minute's; worked out once a minute. The days route returns its lines.
- **`PriceChart`**: `levels` (dashed, named on the price scale) and `lineNames`.
- **The panel** (`SharesLive.tsx`): the lines, the day before's high, low and close, and a switch.
- **Tests:** the plain average against its definition (hypothesis); the minute and day lines; the
  socket's lines beside its bars; the page keeping its lines for a frame that brings the same; the
  levels drawn and taken off; the legend naming only the lines there are.

**Demo:** `make try APP=shares`: the Equity tab's chart, 1 min and Day, and the Lines switch.

## Milestone E135 — Watchlists (30/12/2026, enhancement 135)

**Goal:** the shares the trader follows in named lists of their own.

- **The tables** (`shares:store/watchlists.py`, migration 004; spec §32.8): the lists and their
  shares, in the books; the earlier picks become "My list".
- **The market** (`SharesMarket.watch_on`, `unwatch_on`, `delete_watchlist`, `_unlist`): a share is
  streamed while any watchlist, futures and options, a holding or an order keeps it.
- **Routes** under `/share-lists`; the list carries the watchlists.
- **The page**: the list's choice of what it shows, Add onto the watchlist shown, the cross off it,
  the open share onto another, and the watchlists' own manager.
- **After the owner tried it**: a field that finds a share as it is typed (`SharePicker.tsx`), and
  the Watchlists pane as a tab for each watchlist with its shares' day and Buy and Sell, which
  open the ticket (`WatchlistTabs.tsx`; the trades' buttons in a small form).
- **Tests:** the store (order, a symbol under an older key, names, moves, the migration twice);
  the stream following the watchlists, a deleted list, a share held; the routes and their
  refusals; the page's choice, its fallback, and each change's request.

**Demo:** `make try APP=shares`: Lists, a new watchlist, a share found and added, Show → it.

## Milestone E136 — Headlines and company events for the open share (30/12/2026, enhancement 136)

**Goal:** what is being said of the open share, and what its company is about to do.

- **The market** (`SharesMarket.headlines`, `.events`; spec §32.9): read from the exchange
  connection, kept a quarter of an hour and a day; made up on the synthetic feed, none in a replay.
- **Routes**: `GET /shares/{symbol}/news` and `/events`.
- **The page** (`ShareNews.tsx`): two groups under the open share's figures.
- **Tests:** the routes; one request while kept and another after; no login, a replay; the
  page's rows, their order, the empty and refused cases.

**Demo:** `make try APP=shares`: open HDFCBANK or TCS for a dividend to come.

## Milestone E137 — The Equity menu and the portfolio (30/12/2026, enhancement 137)

**Goal:** the shares held now in one place, under a menu of the shares' own.

- **Core** (spec §11.5): `FrontendModule.menus` and `ModuleMenus.tsx`, a menu on the top bar for
  each name the modules give; a narrow `Drawer`; `MarketContribution.show` and `useShowInMarket`.
- **Shares**: the Watchlists pane, and `show`, which opens a share by its symbol.
- **Trade** (spec §8.17): `lib/portfolio.ts` (return, today's move, weight, the sort) and the
  Portfolio pane, on the `share_book` frame.
- **Tests:** the menus and `needs`; the portfolio's figures, order and totals; the pane; the
  shares page (the menu, a share opened from the portfolio), the NSE page (no such menu).

**Demo:** `make try APP=shares`: buy two shares, Equity → Portfolio, click a symbol.

## Milestone E138 — Portfolio performance (30/12/2026, enhancement 138)

**Goal:** how the shares kept have done, beside NIFTY 50.

- **The maths, test-first** (`trade:shares/performance.py`; spec §8.18): an evening from the
  lots, the chained return, the index over the same days, the largest fall.
- **The evenings** (`trade:shares/portfolio.py`, `share_portfolio_days`, migration 008): written
  once from the book's evening work, missed ones at the next start, the index's close when known.
- **The market** gives closing prices and the index from the daily candles (`ShareBookSpec.close`,
  `.benchmark`; the `shares_benchmark` setting).
- **Route** `GET /share-book/performance`; **the page**: the Performance pane, its chart and table.
- **Tests:** the maths by hand and by property; the evenings with the share book's harness (once,
  sales and dividends, missed days, waiting for a price, a split either side); the market's
  closes; the route; the chart's geometry and the pane.

**Demo:** `make try APP=shares`, shares bought, then two evenings: Equity → Performance.

## Milestone E139 — The tax report (30/12/2026, enhancement 139)

**Goal:** a tax year's sales of shares as a return asks for them.

- **The rules, test-first** (`trade:shares/tax.py`; spec §8.19): the year, the three groups,
  twelve months to the day, bonus shares, the charges taken off and the transaction tax apart,
  short sales, dividends and the rest.
- **Route** `GET /share-book/tax?year=`, the transaction tax from each order's stored rates.
- **The page**: the Tax report pane in the Equity menu, and its CSV, made in the browser.
- **Tests:** the rules table by table; the route on a day's purchase and sale; the pane, the
  year chooser and the file.

**Demo:** `make try APP=shares`, a share bought and sold: Equity → Tax report, Download CSV.

## Milestone E140 — Past expiries in NIFTY's option chain (30/12/2026, enhancement 140)

**Goal:** choose a past expiry in the option chain and see how it closed.

- **Upstox**: an expired expiry's contracts, and their minutes with open interest
  (`ExpiredOptionSource`; spec §6.1).
- **The closing chains** (`nse:market/past_chain.py`; spec §18.5): the recorded one first, else
  fetched once and kept in `expiry_closes`; the past expiries' dates, moved for a holiday.
- **Routes** `GET /past-chains/{index}`, `GET /past-chains/{index}/{expiry}` and its `fetch`.
- **The page**: a "Past, at the close" group in the expiry drop-down, the same table with no trade
  buttons, and Try again after a failed fetch.
- **`make try DAY=`** copies what the past expiries need.
- **Tests:** the dates over a holiday and past midnight, a recorded close, one that stopped early, a
  fetch that fails in part, two pages at once; the routes; the panel, and a late answer dropped.

**Demo:** `make try DAY=2026-12-29`: choose 22/12/2026 in the option chain.

## Milestone E141 — The OI change measured from the right close (30/12/2026, enhancement 141)

**Goal:** the option chain's OI change is since the last close, whenever the app started.

- **The opening OI is read again at the open** (`nse:market/part.py`; spec §5.3), until it comes.
- **A past expiry recorded with the old figure** is put right as it is read (spec §18.5).
- **Tests:** a start at 08:45 through the open, a read that fails and is tried again, a start after
  the open that asks once; a past close with the old opening OI and with the right one.

**Demo:** the live app through an open: the log's "opening OI of NIFTY" line just after 09:15.

## Milestone E86 — A cloud server (planned)

An app on a server of the owner's own, opened from anywhere after the app's own sign-in (E108).
The plan, the owner's decisions and the steps are in [deploy.md](deploy.md), Part 3.

## Milestone S3 — Switch on, on evidence (planned)

- After at least five live sessions recorded with S2, compare the two scorecard rows and
  tune the flow parameters and `setup_threshold` with the headless tool.
- If the trigger reaches target first more often and fires earlier, set
  `signal.entry_mode = "trigger"`; the minute-close rule then runs as the shadow. If not,
  nothing has changed for the trader.
- Signal card: texts for the new gate reasons; entry shown as the ask, with the spread
  (already built with S2).

---

## After the first version

Not planned in detail; listed so the design keeps room for them. Ideas looked at and left
for later are under "Deferred" in [enhancements.md](enhancements.md).

1. **News** as an additional evidence group with its own slower poller. (FII and DII activity is
   in NIFTY's macro group since E93, switched off.)
2. **Replay and tuning tools**: step through a past day, change weights, see how signals
   would have changed. (Partly there: `nse:tools/score.py` replays recorded days with trial
   parameters and prints the scorecard.)
3. **Back-testing** over the stored history.
4. **Signals for shares**, which are traded by hand (E103) and recorded meanwhile.
5. **Further instruments**: FINNIFTY, MIDCPNIFTY, SENSEX, BANKEX, then stock options. (MCX
   gold, silver and their minis are markets of their own, E4 to E29, and so are NSE's shares.
   SENSEX is a rate only.)

## Working agreements

- Each milestone starts with a short written note of what will be built and ends with a
  demo against the goal above; anything that fails the demo is fixed before moving on.
- Defaults (weights, thresholds, strike width, charges) live in the
  parameter model with a description each, so they are visible and easy to change in the
  app's config editor; each section's `config/<section>/params.toml` seeds a new database
  with them.
- No real-order code path is ever added, even behind a flag.
