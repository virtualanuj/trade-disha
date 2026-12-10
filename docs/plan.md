# TradeDisha — Development Plan

Requirements live in [intent.md](intent.md), with its companion
[enhancements.md](enhancements.md) for enhancements not yet merged into it. This plan is
the build history: the milestones the product was built in, in the order they were built.
Milestones 0 to 6 made version 1.0.0; the E, C and S milestones, and a few passes that
were not milestones, followed as the enhancements came in. Every milestone ends with
something that runs and can be looked at, so the direction can be corrected early rather
than at the end.

Every milestone is kept short here: its goal, what was built and how it stands. The full
notes as they were written, with each milestone's file-by-file list, tests and demo, are
in git: `git show b5d2d13:docs/plan.md` for those before E20, and
`git show f06ba34:docs/plan.md` for E20 to E31.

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
| Tunability | every signal-shaping parameter editable in the app, validated, applied at the next minute and kept as numbered versions (`config/params.toml` only seeds a new database) | Milestone 3 (file and reload), replaced by C1 (versions in the database) |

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
- Layout: `backend/` and `frontend/` under the repository root; `docs/` for intent, plan,
  spec, signal walkthrough, enhancements and the data dictionary.

Planned at the start and **not adopted**: orjson, SQLAlchemy Core, numpy, TanStack Query,
TanStack Virtual, import-linter, Playwright and OpenAPI-generated types. Each turned out
unnecessary at this size (the chain is 21 rows; the indicator windows are a few hundred
bars).

## Prerequisite (owner: Anuj)

Open an Upstox account and register an API application to obtain an API key, secret, and
redirect URI. Milestone 1 can be built without these, but cannot be verified live. (Done:
the live feed has been in daily use since 2026-11-13.)

## Milestones at a glance

In the order they were built; the sections below follow the same order.

| Milestone | What | Built | Status |
|---|---|---|---|
| 0 | Skeleton that runs | 2026-11-12 | built |
| 1 | Live feed on screen, and recorded | 2026-11-12 | built on the synthetic feed; the Upstox parts came with 5 |
| 2 | Option chain panel | 2026-11-12 | built |
| 3 | Candles, chart, and market view | 2026-11-12 | built |
| 4 | Signals | 2026-11-12 | built |
| 5 | Paper trading and journal, and the live Upstox feed | 2026-11-13 | built; version 1.0.0 |
| 6 | Hardening for daily use | 2026-11-13 | built; demo and full-day soak run by the owner |
| E1 | Layout, dates and index details | 2026-11-13 | built; checked on the live feed |
| E2 | Minimisable panels | 2026-11-13 | built; checked on the live feed |
| S1 | Signal yardstick and order-flow recording | 2026-11-13 | built; order-flow fields recorded live |
| S2 | Order-flow trigger, in shadow | 2026-11-14 | built; shadow data being collected |
| E3 | Re-ordering the main column | 2026-11-16 | built; checked on the live feed |
| C1 | Editable, versioned config | 2026-11-16 | built; checked in a browser |
| E4 | BULLION tab | 2026-11-16 | built; checked on the live feed |
| E5 | NSE and MCX hours apart | 2026-11-16 | built; checked on the live feed |
| E6 | Bullion signals and paper trades | 2026-11-16 | built; checked live, signal trades live since 17/11/2026 |
| E7 | Live signal levels | 2026-11-16 | built, with unit tests |
| E8 | Net volume per candle | 2026-11-16 | built, with unit and replay tests |
| E9 | One Market view panel | 2026-11-16 | built; checked in a browser |
| E10 | Headlines | 2026-11-17 | built, with unit tests |
| E11 | Sector indices, ATM in Details | 2026-11-17 | built, with unit tests |
| E12 | Macro evidence: dollar, crude, gold | 2026-11-18 | built; weights to be tuned on recorded weeks |
| E13 | Futures OI, order flow and the other metal in the bullion bias | 2026-11-18 | built; replayed on 16–18/11 |
| E14 | GIFT Nifty opening gap in the NIFTY bias | 2026-11-19 | built; checked against Upstox |
| E15 | Factor switches in the Evidence panel | 2026-11-19 | built; superseded the same day by E16 |
| E16 | Factor switches in the versioned config | 2026-11-19 | built; checked by the owner in the app |
| — | Config drawer (not a milestone) | 2026-11-19 | built; checked by the owner in the app |
| E17 | Paper bank account | 2026-11-20 | built; checked end to end on the synthetic feed |
| E18 | Pause bullion around US data releases | 2026-11-24 | built, with unit tests |
| — | Logout (not a milestone) | 2026-11-24 | built, with unit tests |
| E19 | Executed paper trades page | 2026-11-25 | built; checked by the owner in the app |
| — | Top bar redesign (not a milestone) | 2026-11-25 | built; checked by screenshot |
| — | Performance pass (not a milestone) | 2026-11-25 | built; `make compact` not yet run on the live database |
| — | Review fixes (not a milestone) | 2026-11-26 | built, with tests |
| — | Frontend review fixes (not a milestone) | 2026-11-26 | built, with tests |
| E20 | Paper trades opened by hand, whole-rupee levels | 2026-11-26 | built, with unit tests |
| E21 | Gold BeES and Silver BeES | 2026-11-26 | built; accepted without an end-to-end check |
| E22 | Rates strip under the top bar | 2026-11-26 | built; accepted without an end-to-end check |
| E23 | Hover previews on Trades, Data and Latency | 2026-11-27 | built; accepted without an end-to-end check |
| E24 | GOLDM and SILVERM, and lots per contract | 2026-11-27 | built; accepted without an end-to-end check |
| E25 | Tabs by exchange: NSE and MCX | 2026-11-27 | built; accepted without an end-to-end check |
| E26 | The Journal as the bank statement; the summary on Trades | 2026-11-27 | built, with unit tests |
| E27 | Chart intervals: 10 s, 30 s, 1 m, 5 m | 2026-11-27 | built, with unit tests |
| E28 | Open trades stand out on the Trades page | 2026-11-27 | built, with a unit test |
| E29 | GOLDM and SILVERM: markets with their own signals | 2026-11-27 | built, with unit tests |
| — | Config drawer, wider (not a milestone) | 2026-12-09 | built, with unit tests |
| — | Bank page (not a milestone) | 2026-12-09 | built, with unit tests |
| E30 | US prices for bullion (GLD, SLV, UUP) | 2026-12-09 | built; run live since 09/12/2026 |
| E31 | Real yields and miners in the bullion bias (TIP, GDX, SIL) | 2026-12-09 | built; run live since 09/12/2026 |
| — | Hiding an exchange's tabs (not a milestone) | 2026-12-09 | built, with unit tests |
| — | MCX and US latency (not a milestone) | 2026-12-09 | built, with unit tests |
| — | US quote filter (not a milestone) | 2026-12-09 | built, with unit tests; to be re-measured in US hours |
| — | NSE hours and a new day (not a milestone) | 2026-12-09 | built, with unit tests; review fixes 2026-12-10 |
| — | A smaller hello (not a milestone) | 2026-12-09 | built, with unit tests |
| — | Frontend review fixes (not a milestone) | 2026-12-10 | built, with unit tests; one question waits for the owner |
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

**Status (2026-11-12):** built and demoed on the synthetic provider. The Upstox parts (the
login, the real instrument master, the websocket adapter) came with Milestone 5, behind the
same interfaces.

## Milestone 2 — Option chain panel

**Goal:** the right-hand panel of the final screen, live.

**Built:** chain state per index from ticks and the option-chain snapshot; ATM, PCR, OI
change since open and since the previous minute, max pain and build-up classes;
`chain_minutes` once a minute; re-centring with live subscribe and unsubscribe; the chain
table with ATM highlighted and OI heat; `/api/chain/{index}` and the `chain` frame.

**Status (2026-11-12):** built on the synthetic provider. Both open questions were settled
later on the live feed: IV comes from the feed and delta is computed when absent; opening
OI is backfilled (Milestone 6).

## Milestone 3 — Candles, chart, and market view

**Goal:** the main area shows the index chart and a live bullish/bearish meter with its
evidence.

**Built:** the 1-minute candle builder with gap fill; `candles_1m` and `bias_minutes`;
nine indicators as pure functions with unit and property tests; the weighted aggregator
with expiry-day reweighting; `config/params.toml` with validation (the reload button was
replaced by C1); the chart with overlays, the bias meter and the evidence table.

**Status (2026-11-12):** built on the synthetic provider. By design the bias is worked out
at every minute close whatever the market status (signals are what the hours gate), and
indicators recompute over the stored window rather than incrementally.

## Milestone 4 — Signals

**Goal:** the app issues recommendations with entry, target, stop, and reasons.

**Built:** the signal engine (fire, lapse, reverse, traded; open trades never gate; the
re-arm knob, off by default; hours and feed-live gates); expiry-day point targets through
the feed's delta or Black-Scholes; the `signals` table; REST and WS frames; a gate reason
per index; the signal card with countdown, chart markers and the day's history.

**Status (2026-11-12):** built on the synthetic provider.

## Milestone 5 — Paper trading and journal

**Goal:** one-click paper trades tracked to exit, with a journal that answers "is this
worth real money?"

**Built:** `PaperTradeManager`, opening only from the Paper trade button at the current
price and closing on target, stop, square-off or by hand, with fill quality (`live`,
`after_gap`, `stale`); net P&L with a per-trade cost; trades left open across a restart
picked up again; open trades on the dashboard with live P&L and the bias-reversed flag;
the Journal with summary cards. The live Upstox feed (login, instrument master, websocket)
came in the same milestone.

**Status (2026-11-13):** built; this completed version 1.0.0. The click-through from a
trade to its signal's evidence came later, with the Trades page (E19).

## Milestone 6 — Hardening for daily use

**Goal:** the app survives a real trading week without babysitting.

**Built:** one `banner` in `/api/health` for every degraded state, shown under the top bar
with last-known data dimmed; the late start (today's candles seeded, opening OI from the
chain snapshot, each part failing on its own); feed gaps detected, logged to
`feed_events` and marking open trades `after_gap`; fault injection on replay
(`TRADEDISHA_REPLAY_DROP`); tick pruning with the Data panel; `make start`, the backend
serving the built page.

**Status (2026-11-13):** built. The demo and the full-day soak were run by the owner, and
the backfill is in daily use.

---

## Enhancements

Built after release 1.0.0. Each request, with what was decided and the items left for
later, is documented in [enhancements.md](enhancements.md), the companion to
[intent.md](intent.md), and merged into intent.md from time to time. Merged items are
taken out of enhancements.md; the "enhancement N" cited below for items 1 to 47 is in
`git show f06ba34:docs/enhancements.md`.

## Milestone E1 — Layout, dates and index details

**Goal:** the screen fits how the trader works: panels sized to taste, dates in the
familiar format, and the day's key index facts one click away.

**Built:** dates as DD/MM/YYYY everywhere (`fmtDate`); dragged dividers for the chain
width and chart height, remembered and clamped; a hideable option-chain column; India VIX
and the 52-week range per index; the index details view. Previous close is stored with
recorded ticks, so a replay shows change on the day. Design: spec §6.2, §6.5, §7.4, §12,
§13.2–13.4.

**Status (2026-11-13):** built, and checked by the owner on the live feed, including the
52-week figures against NSE's and India VIX ticking.

## Milestone E2 — Minimisable panels

**Goal:** the trader can tuck any panel away so the others get the room, and bring it back
where it was, without missing a signal or an open trade.

**Built:** one `PanelFrame` around every panel, minimising to its title bar with a
one-line summary; a minimised signal or open-trades panel opens itself for a new signal or
trade; "Restore panels" in the top bar; the open paper trades panel always on the page.
Design: spec §13.2 (PanelFrame, SidePanel).

**Status (2026-11-13):** built, with unit tests; checked in a browser, and on a live day
by the owner.

## Milestone S1 — Signal yardstick and order-flow recording

**Goal:** know how good the signals are, and start recording what the trigger will need,
without changing a single signal.

**Built:** the order-flow fields of the `full` feed recorded with every tick; every signal
followed to target, stop or neither, with best and worst move and lateness (§9.5); the
scorecard (`GET /api/signals/scorecard`, the outcome column, a day line) and
`tools/score.py` to replay recorded days. Design: spec §6.2, §9.5, §11, §12.1, §13.2.

**Status (2026-11-13):** built. The order-flow fields are recorded live, and table growth
is watched from the Data panel (spec §17).

## Milestone S2 — Order-flow trigger, in shadow

**Goal:** see, on real days and without risk, whether "setup, then trigger" beats the
minute-close rule.

**Built:** a flow score per index from the future's book and trades and the ATM call and
put; the trigger rule (a setup from the last minute's bias, then order flow agreeing,
inside the minute); a shadow engine running whichever rule is not live, its signals scored
the same way, greyed on the page and never tradable; the scorecard split by rule and the
flow line under the evidence. Design: spec §8.5, §9.6, §12, §13.2.

**Status (2026-11-14):** built. The shadow rule has run on the live sessions since
16/11/2026; switching it on waits for S3.

## Milestone E3 — Re-ordering the main column

**Goal:** the trader can put the panels of the main column in the order that suits them.

**Built:** up and down buttons on each main-column panel; the order remembered, read
tolerantly, and reset by "Restore panels"; the index tabs and the option chain stay put.
Design: spec §13.2 (Panel order).

**Status (2026-11-16):** built, with unit tests; checked in a browser on the live feed.

## Milestone C1 — Editable, versioned config

**Goal:** the trader tunes the parameters in the app, can always get back to an earlier
set, and can see which set produced each signal.

**Built:** `config_versions` (migration 010), the highest version in force, a version
never rewritten (a revert is a new one); the edit form, the history with revert, and each
signal's `config_version` as a chip; the old reload button removed. Design: spec §3.2,
§12, §13.2 (Config control, ConfigVersionChip).

**Status (2026-11-16):** built, with unit tests; checked in a browser.

## Milestone E4 — BULLION tab

**Goal:** gold and silver on their own tab beside NIFTY and BANKNIFTY, with what Upstox
already provides.

**Built:** the MCX GOLD and SILVER near and next contracts picked each day from Upstox's
MCX file; a card per metal with the day's figures, liquidity, the contract's range and
limits, the next month and the gold/silver ratio. Display only at first (E6 added signals
and trades). Design: spec §6.6, §13.2.

**Status (2026-11-16):** built, with unit tests; checked by the owner on the live feed.

## Milestone E5 — NSE and MCX hours apart

**Goal:** bullion keeps MCX hours, and gold ticking never hides an index outage.

**Built:** index liveness from NSE ticks only; MCX hours and holidays (`mcx_open`,
`mcx_close`, `config/mcx-holidays.txt`); the bullion status (`live`, `stale`, `closed`,
`holiday`) in the health frame; the banner and the top bar following the tab; session
banners in amber. Design: spec §6.6 (Hours and liveness), §14.

**Status (2026-11-16):** built, with unit tests; checked on the live feed, including a
network drop while MCX was open.

## Milestone E6 — Bullion signals and paper trades

**Goal:** gold and silver get their own market view, signals and paper trades, on MCX
hours, without touching the index engines.

**Built:** the bullion bias (trend at first), buy and sell signals on the near future,
long and short paper trades priced by the contract's point value, GOLD, SILVER and bullion
rows in the Journal, `bullion_ticks` (migration 011) with a bullion replay, and the
bullion desk running `eval_offset_seconds` after each minute. Design: spec §6.6, §9a, §10,
§13.2.

**Status (2026-11-16):** built, with unit and replay tests. The bias, evidence and panels
were checked live; a live bullion paper trade is still to be seen.

## Milestone E7 — Live signal levels

**Goal:** while a signal waits for the trader, its entry, target and stop follow the
price, and a paper trade gets the levels that were on screen.

**Built:** the fired levels kept on the signal and the live ones worked out from the price
now, sent as `SignalOut.live` and a `signal_live` frame once a second; the card's Fired
and Live rows; a paper trade taking the live levels at its fill. Design: spec §9.3, §10.1.

**Status (2026-11-16):** built, with unit tests.

## Milestone E8 — Net volume per candle

**Goal:** see, minute by minute, whether buyers or sellers drove the traded volume.

**Built:** each tick's volume signed in the candle builder against the quote before it;
`bv` and `sv` on the candles and the near future's candles in the index response; a
net-volume pane under the price chart. Display only. Design: spec §7.1, §11, §12, §13.2.

**Status (2026-11-16):** built, with unit and replay tests.

## Milestone E9 — One Market view panel

**Goal:** the market view and the evidence that produces it in one full-width panel, with
the signal on its own row.

**Built:** "Market view" holding the meter with the evidence and the flow line under it;
the signal as its own panel; every panel moving on its own; an older stored layout carried
over. Design: spec §13.1, §13.2 (Panel order, PanelFrame).

**Status (2026-11-16):** built, with unit tests; checked in a browser.

## Milestone E10 — Headlines

**Goal:** a quick check on what is moving the market: Upstox headlines for the heaviest
NIFTY and BANK NIFTY stocks, newest first, under the option chain.

**Built:** the news poller (`market/news.py`) on Upstox's news API while logged in, from
the stocks in `config/news-stocks.txt`; the `news` frame; the Headlines panel under the
chain with its divider, day groups, unseen marks and index chips. Display only: nothing
reaches the bias or signals, nothing is stored. Design: spec §3.1, §6.7, §12.2, §13.1,
§13.2.

**Status (2026-11-17):** built, with unit tests.

## Milestone E11 — Sector indices, ATM in Details

**Goal:** see how the sectors behind the index are moving, beside spot and futures.

**Built:** the `sector_indices` setting (ten for NIFTY, three bank sub-indices for BANK
NIFTY), subscribed and recorded like VIX; `IndexStats.sectors`; the Sectors block on the
Index panel; ATM and the strike count moved into Details. Display only. Design: spec §3.1,
§7.4, §13.1, §13.2 (IndexTiles).

**Status (2026-11-17):** built, with unit tests.

## Milestone E12 — Macro evidence: dollar, crude, gold

**Goal:** the index and bullion biases take account of the dollar, the rupee, crude oil
and gold, live with a small weight.

**Built:** a dollar-index proxy rebuilt from NSE's currency futures; `MacroTracker` for
the currency futures and MCX crude; each market's move over `macro.window_minutes` scored
with its sign; a fourth evidence group, `macro`, with its own weight. Design: spec §3.2,
§6.8, §8.4, §8.6, §9a; signal.md §3.4, §4, §13.

**Status (2026-11-18):** built, with unit tests. The weights and full-strength moves are
starting values, to be tuned with `tools/score.py` on recorded weeks.

## Milestone E13 — Futures OI, order flow and the other metal in the bullion bias

**Goal:** the gold and silver bias reads more of what Upstox already sends for the near
future, not just its price.

**Built:** `futures_oi`, `net_volume` and `book_imbalance` in `indicators/futures.py`;
`BullionTracker.minute_book()`; the other metal's trend as `peer_metal`; a `flow` group
and `bullion_weights()`; a volume jump after a silence counted but not signed. Design:
spec §7.1, §8.4, §9a; signal.md §13.

**Status (2026-11-18):** built, with unit tests. Replayed on the MCX sessions of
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

**Status (2026-11-19):** built, with unit tests; checked against Upstox on 19/11/2026.
Replayed on 16–18/11/2026 it changed no signal: in the macro group it moves NIFTY's bias by
at most about 0.02, so real influence needs a weight of its own, which is the owner's call.

## Milestone E15 — Factor switches in the Evidence panel

**Goal:** the trader can leave any factor out of an index's or metal's bias with a switch
on its Evidence row; every factor is on by default.

**Built:** `aggregate(off=...)`, giving a switched-off factor weight 0 and its share to the
live ones, and switches on the Evidence rows. Design: spec §8.4; signal.md §4, §11.

**Status (2026-11-19):** built, and superseded the same day by E16, which moved the
switches into the versioned config.

## Milestone E16 — Factor switches in the versioned config

**Goal:** the factor switches are parameters, so each signal's config version says which
factors were on; they are flipped in the Config control and shown read only in Evidence.

**Built:** `factors.nifty`, `factors.banknifty`, `factors.gold`, `factors.silver` in the
model; `ParameterService.set_factor` and `PUT /api/parameters/factors/{scope}/{name}`, one
version per flip; the Factors tab; read-only switches in Evidence; a test keeping the
names equal to the engines'. Design: spec §8.4; signal.md §4, §11.

**Status (2026-11-19):** built, with unit tests; checked by the owner in the app.

## Config drawer (19/11/2026, not a milestone)

**Goal:** the config is easier to read and edit: more room than a dropdown, and every
value explained where it is shown.

**Built:** a drawer on the right with three tabs, Parameters (help text and allowed range
under each value), Factors (a one-line explanation each) and Versions (the one in force
marked), closing on its button, the backdrop or Escape. Design: spec §13.2 (Config
control).

**Status (2026-11-19):** built, with unit tests; checked by the owner in the app.

## Milestone E17 — Paper bank account

**Goal:** paper trades are funded by a fake bank account. A trade opens only if the bank
can block its money, and its net P&L is deposited or deducted when it closes. The opening
balance is a parameter.

**Built:** `bank.opening_balance` and the metals' margin rates; `PaperBank`, one for every
market; the money a trade blocks and settles; `bank_ledger` (migration 015) with deposits
and withdrawals when the opening balance changes; `GET /api/bank` and the `bank` frame;
the bank strip on the dashboard and the ledger in the Journal. Design: spec §10.5.

**Status (2026-11-20):** built, with unit tests; checked end to end on the synthetic feed,
including a withdrawal, a refused trade and the deposit back.

## Milestone E18 — Pause bullion around US data releases

**Goal:** no GOLD or SILVER signal fires in a window around a US data release (CPI,
payrolls), where a 1-minute trend signal is mostly noise. The releases are a hand-kept
file; the window and what else it stops are parameters.

**Built:** `config/us-events.txt` and its loader; the `event_pause` gate; the window
parameters and the two switches (end a waiting signal, refuse a trade by hand); the reason
on the signal card. Design: spec §9a; signal.md §13.6, §13.8–13.10.

**Status (2026-11-24):** built, with unit tests.

## Logout (24/11/2026, not a milestone)

**Goal:** end the Upstox login on demand instead of waiting for the 03:30 expiry, and log
in again without restarting the app.

**Built:** `POST /api/auth/logout`, revoking the token at Upstox (best effort), deleting it
and closing the feed socket until the next login; Logout in the top bar, asking once before
it acts. Design: spec §4, §12.

**Status (2026-11-24):** built, with unit tests.

## Milestone E19 — Executed paper trades page

**Goal:** a page of the paper trades, where each one opens to why it was taken and how it
went: levels and fills, P&L, the signal, what the instrument did after it, and the
evidence at the minute it fired. Display only; nothing new is stored.

**Built:** `GET /api/paper-trades/{id}` with the trade and its signal; the Trades page
(`#trades`) with filters, open trades first at the live price with a Close button, closed
trades by day, and each trade's detail; the Journal keeping the bank and the summary cards.
Design: spec §12, §13.2 (Trades page).

**Status (2026-11-25):** built, with unit tests; checked by the owner in the app.

## Top bar redesign (25/11/2026, not a milestone)

**Goal:** the owner found the top bar scrolling sideways (Logout hidden off the edge at
1440 px), the items after the feed's tick age jumping as the number changed width, and
every control looking the same.

**Built:** the bar in groups (the brand linking home, the status strip, the page tabs, the
dashboard's tools, the app's tools, Login or Logout on its own); a fixed-width tick age;
the Config button showing the version only; wrapping instead of scrolling. Design: spec
§13.1, §13.2.

**Status (2026-11-25):** built, with unit tests; checked by screenshot at 1440, 1280 and
1024 px, dark and light.

## Performance pass (25/11/2026, not a milestone)

**Goal:** the owner asked for a performance review with changes that keep behaviour and
look as they are. Measured on the running app first: the backend had headroom; the cost
was in the browser, plus two bugs.

**Built:** latency sampled with one animation-frame callback per paint; `App` no longer
reading the slices that change with the frames; one shared clock per interval; SQLite
incremental vacuum, with `make compact` for an older file. Design: spec §10.4, §11, §14a.

**Status (2026-11-25):** built, with unit tests. `make compact` is not yet run on the live
database (it needs the app stopped).

## Review fixes (26/11/2026, not a milestone)

**Goal:** the owner asked for a code review and its five most important issues, fixed.
Each fix started with a test that failed on the old code.

**Built:** routes made `async` so they run on the event loop; the chain closing its minute
before the candles drive the bias; a late tick no longer reopening a flushed candle;
Logout during a reconnect; the gate reasons sent with the bias of the same minute.
Design: spec §7.1, §12.1.

**Status (2026-11-26):** built, with tests.

## Frontend review fixes (26/11/2026, not a milestone)

**Goal:** the owner asked for a review of the frontend and its five most important issues,
fixed. Each fix started with a test that failed on the old code.

**Built:** market time on the page (`lib/marketClock.ts`, re-based on each frame's
`t_mkt`, so a replay reads as the recorded day); the config-version tooltip; busy state per
row; the "applies from" minute after a save; a price flash no longer stuck. Design: spec
§12.2.

**Status (2026-11-26):** built, with tests.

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

**Status (2026-11-26):** built, with unit tests.

## Milestone E21 — Gold BeES and Silver BeES on the BULLION tab

**Goal:** show the NSE gold and silver ETFs beside their metals (enhancement 25), display
only.

**Built:** the `bullion_etfs` setting; `market/etfs.py:EtfTracker` with its start quote
and 52-week range, each failing soft; the ETF ticks on the NSE path (`prices`, `ticks`);
the side markets' loading moved out of `_start` into `_load_side_markets`; an ETF card
with Details and a "NSE closed" note. On the way, two flaky tests were fixed
(`test_level_rounding`'s property test, `test_net_volume`'s volume baseline). Design: spec
§6.6 (Gold and silver ETFs), §13.2.

**Status (2026-11-26):** built, with unit tests; accepted by the owner without an
end-to-end check in the running app.

## Milestone E22 — Rates strip under the top bar

**Goal:** NIFTY, SENSEX, GOLD, SILVER, GOLDBEES and SILVERBEES with price and day change %
in a strip under the top bar on every page; a click opens the tab (enhancement 26).

**Built:** SENSEX subscribed (`BSE_INDEX|SENSEX`); `GET /api/quotes` and a throttled
`quotes` frame; `RatesStrip`, read through `LiveRatesStrip` so its frames never re-render
`App`. Design: spec §12, §13.2 (RatesStrip).

**Status (2026-11-26):** built, with unit tests; accepted by the owner without an
end-to-end check in the running app.

## Milestone E23 — Hover previews on Trades, Data and Latency

**Goal:** a read-only card on hovering the Trades tab (open trades), Data (stored data) and
Latency (latency numbers), with clicks unchanged (enhancement 27).

**Built:** one shared `HoverCard` (opens after 250 ms, keyboard focus too, Esc or a click
closes it), mounted only while open; `OpenTradesPeek`, `DataPeek` and `LatencyPeek`
reusing the panels' own data. Code comments' wrong enhancement tags on the ETF and rates
code were corrected. Design: spec §13.2 (TopBar, hover cards).

**Status (2026-11-26):** built, with unit tests; accepted by the owner without an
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

**Status (2026-11-27):** built, with unit tests; accepted by the owner without an
end-to-end check in the running app.

## Milestone E25 — Tabs by exchange: NSE and MCX

**Goal:** the dashboard's tabs grouped by exchange, NSE (NIFTY, BANKNIFTY, BULLION with the
ETFs) and MCX (one tab per metal), in place of one BULLION tab with a metal switch
(enhancement 32). Frontend only.

**Built:** `ETF_TAB` and `METAL_TABS` in the store, with a selected tab falling back when
its data goes; `lib/tabs.ts` and the grouped `IndexTabs`; NSE's BULLION as the ETF panel
alone with no chain; the metal switch removed; the rates strip opening the MCX tab or NSE's
BULLION. Design: spec §13.1, §13.2 (IndexTabs, MCX tabs, NSE BULLION tab, RatesStrip).

**Status (2026-11-27):** built, with unit tests; accepted by the owner without an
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

**Status (2026-11-27):** built, with unit tests.

## Milestone E27 — Chart intervals: 10 s, 30 s, 1 m, 5 m

**Goal:** the price chart can be drawn at 10 s, 30 s, 1 m or 5 m, on index and MCX tabs,
with its lines and net volume recomputed on those bars (enhancement 36). Display only.

**Built:** `CandleBuilder(bar_ms=...)`; `market/chart_bars.py:ChartBars`, 10 s and 30 s
bars from the tick bus, seeded from today's stored ticks at start (not in replay), 5 m
grouping the 1-minute candles; `indicators/chart.py` for the lines on any series;
`GET /api/chart/{name}?interval=` and the `chart_bar` frame; the interval buttons above the
chart, remembered in the browser. Design: spec §7.1 (Chart intervals), §12, §13.2
(PriceChart).

**Status (2026-11-27):** built, with unit tests. Seeding a recorded day (191,457 ticks over
six keys) takes about 1.2 s at start.

## Milestone E28 — Open trades stand out on the Trades page

**Goal:** the open trades in the Trades table are easy to notice (enhancement 37).
Frontend only.

**Built:** an open trade's rows tinted in the accent colour with an accent bar down the
left edge, and a pulsing dot before its name and on "Open now" (still under reduced
motion). Design: spec §13.2 (Trades page).

**Status (2026-11-27):** built, with a unit test.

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

**Status (2026-11-27):** built, with unit tests.

## Config drawer, wider (09/12/2026, not a milestone)

**Goal:** room to explain each parameter: what moving it does, where it started and where
it is explained, with the allowed range at the box.

**Built:** the drawer at about two thirds of the window, below the top bar and rates
strip; per parameter a Higher/Lower pair (`parameters/guide.py`, a test keeps it
complete), the params.toml default and the signal.md or spec.md section, sent by
`/parameters/schema`; the range hint under each input (`rangeHint` in `lib/config.ts`).
Enhancement 8c; design: spec §3.2, §13.2 (Config control).

**Status (2026-12-09):** built, with unit tests.

## Bank page (09/12/2026, not a milestone)

**Goal:** the Journal is called what it shows, the bank, and its statement reads either way.

**Built:** the Journal renamed Bank (tab, bank icon, `#bank`, with `#journal` still
opening it; component `BankPage`); the statement newest first by default, flipped from a
button or the Date header and remembered in the browser. Enhancement 39; design: spec
§13.1, §13.2 (Bank page).

**Status (2026-12-09):** built, with unit tests.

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

**Status (2026-12-09):** built, with unit tests; run live from the evening of 09/12/2026,
all six symbols recorded (the latency and quote-filter work below measured the feed).

## Hiding an exchange's tabs (09/12/2026, not a milestone)

**Goal:** a trader watching only MCX (or only NSE) can put the other exchange's tabs away.

**Built:** each exchange label in the tab bar shows or hides that exchange's tabs ("NSE ▸ 3"
when hidden), remembered in the browser; the last open exchange cannot be hidden; a hidden
selected tab moves to the first open one; a hidden exchange's rates leave the rates strip
too (US prices stay), and the strip lists the NSE ETFs before MCX. Display only. Enhancement 42; design: spec §13.2 (IndexTabs).

**Status (2026-12-09):** built, with unit tests.

## MCX and US latency (09/12/2026, not a milestone)

**Goal:** know whether MCX and US prices reach the page as fast as NSE's.

**Built:**
- The four price hops are kept per market: NSE as before, MCX and US suffixed.
- The backend times `bullion` and `quotes` frames an MCX or US tick set off and tags them;
  the browser times them too and posts them per market.
- The Latency hover card has NSE, MCX and US columns, and the debug overlay a section each.

Enhancement 43; design: spec §14a (Measurement).

**Status (2026-12-09):** built, with unit tests.

## US quote filter (09/12/2026, not a milestone)

**Goal:** stop US quote updates that no signal uses from loading the event loop and the
database.

**Built:** `feed/alpaca.py:TickMaker` sends every trade and every quote that moves the bid
or ask. A quote that moves only the sizes updates the symbol's state and is held back,
except a 10 s heartbeat that keeps thin symbols fresh. About 73% fewer US ticks and rows.
Enhancement 44; design: spec §6.8.

**Status (2026-12-09):** built, with unit tests; to be re-measured in US hours.

## NSE hours and a new day (09/12/2026, not a milestone)

**Goal:** no NSE work after the close, and no morning that opens on yesterday's session.

**Built:**
- The index candle builder and the chart's index bars keep to the NSE session
  (`MarketClock.in_session`): no evening or pre-open candles or fillers, so no evening
  NSE bias.
- A login on a later day replaces the running session with a fresh one
  (`AppState.start_session`, `FeedSession.fresh()`); the WS hub follows it.

Enhancement 45; design: spec §7.1, §4, §14.

**Status (2026-12-09):** built, with unit tests.

**Review fixes (2026-12-10):**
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

**Status (2026-12-09):** built, with unit tests.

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

**Status (2026-12-10):** built, with unit tests. Item 13 (what R means) waits for the owner.

## Monthly currency futures (10/12/2026, not a milestone)

**Goal:** the macro group's dollar and USD/INR have a price again. Upstox's NSE file lists
weekly currency futures too; from 26/11/2026 the nearest of them was picked as the near
month, never traded, and left Dollar and USD/INR on "no price" for the indices and bullion.

**Built:** `parse_currency_futures` skips rows marked `weekly`, so the near month is the
monthly contract (live and replay).

**Status (2026-12-10):** built, with a unit test.

## Evidence info on hover (10/12/2026, not a milestone)

**Goal:** each evidence row says where its data comes from and what of it there is.
Enhancement 48.

**Built:** `EvidenceInfo` on each indicator result (source, hours, first and last minute
of data, last tick), filled in by the engines and the session's macro and US reads, stored
with the bias; an info icon on each Evidence row with a hover card.

**Status (2026-12-10):** built, with unit tests.

## Bullion OI and order flow after a restart (10/12/2026, not a milestone)

**Goal:** a restart in MCX hours does not leave the OI and order-flow votes warming up for
half an hour. Enhancement 49.

**Built:** `BullionTracker.restore` rebuilds the per-minute book and the backfilled
minutes' buy/sell split from the day's `bullion_ticks`, called from
`FeedSession.restore_bullion` after the candle backfill; only recording that runs up to the
restart (parameter `bullion.restore_max_gap_minutes`, 5).

**Status (2026-12-10):** built, with unit tests and a dry run on the day's recording.

## Dollar index taken out (10/12/2026, not a milestone)

**Goal:** no dollar-index vote in the index or bullion bias. Enhancement 50.

**Built:** the `dollar_index` vote, `macro.dollar_full_pct`, its factor switches and the
EUR/INR, GBP/INR and JPY/INR subscriptions removed; stored versions with them still load.

**Status (2026-12-10):** built, with unit tests.

## A more compact chart (10/12/2026, not a milestone)

**Goal:** the price chart takes less height. Enhancements 51 and 52.

**Built:** default chart height 320 to 256 px; the interval switch and the legend moved to
a column left of the chart (`ChartSide`); the net-volume pane down from a fifth of the
chart to an eighth.

**Status (2026-12-10):** built, with unit tests.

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

Not planned in detail yet; listed so the design keeps room for them.

1. **News and FII/DII inputs** as additional evidence groups with their own slower pollers.
2. **Replay and tuning tools**: step through a past day, change weights, see how signals
   would have changed. (Partly there: `tools/score.py` replays recorded days with trial
   parameters and prints the scorecard.)
3. **Back-testing** over the stored history.
4. **Further instruments**: FINNIFTY, MIDCPNIFTY, SENSEX, BANKEX, then stock options. (MCX
   gold and silver were added in E4 and E6, and their minis in E24, markets of their own
   since E29; SENSEX is shown as a rate since E22, not traded. The US prices of E30 and
   E31 are inputs to the bullion bias, not instruments.)

## Working agreements

- Each milestone starts with a short written note of what will be built and ends with a
  demo against the goal above; anything that fails the demo is fixed before moving on.
- Defaults chosen by the builder (weights, thresholds, strike width, costs) live in the
  parameter model with a description each, so they are visible and easy to change in the
  app's config editor; `config/params.toml` seeds a new database with them.
- No real-order code path is ever added, even behind a flag.
