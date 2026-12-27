# TradeDisha — Enhancements

The companion to [intent.md](intent.md): every improvement asked for after release
1.0.0, as it was asked, with what was decided, by whom and when, and where it was built.
The design is in [spec.md](spec.md) and the milestones in [plan.md](plan.md).

From time to time the owner compacts by hand: the enhancements are merged into intent.md
as if they had always been requirements, and the merged items are taken out of this file.
Until an item is merged, intent.md and this file together are the requirements. Wording
below such as "since", "now" or "superseded" is as of the request.

**Merged into intent.md and removed from here:** items 1 to 85 and 87 to 115. Their full
text, with the owner's decisions and the builder's calls, is in git:

| Items | Merged on | Read them with |
|---|---|---|
| 1 to 22 | 25/11/2026 | `git show f06ba34:docs/enhancements.md` |
| 23 to 32 | 27/11/2026 | the same |
| 8c, 33 to 47 | 10/12/2026 | the same |
| 48 to 76 | 16/12/2026 | `git show feef431:docs/enhancements.md` |
| 77 (the three apps) | 18/12/2026 | plan.md, "E77 — The owner's decisions"; its plan: `git show ed20db4:docs/tdv2.md` |
| 78 to 85, 87 to 92 | 22/12/2026 | `git show e915199:docs/enhancements.md` |
| 93 to 103 | 25/12/2026 | `git show 6181b43:docs/enhancements.md` |
| 104 to 115 | 27/12/2026 | `git show ed20db4:docs/enhancements.md` |

What each merge changed in the requirements is in plan.md ("Docs baseline", "Milestone E77.11a" and
the three "Docs compaction" entries). The numbers carry on, so a reference to an earlier item (in
plan.md or a commit) still names one request. The next is **118**.

## Requests

### 86. Run an app on a cloud server (20/12/2026)

**Asked:** the live app, opened from anywhere, running on a server of the owner's own.

**Decided (by the owner, 20/12/2026):**
- Oracle's cloud (OCI), in Mumbai, on a free account; the owner has a domain.
- The server runs the full app by default, or the NSE or bullion app instead, one at a
  time. It has an Upstox account of its own; the Mac uses another.
- The page is behind the app's own sign-in (item 108, 25/12/2026, built), which replaced one
  username and password asked by Caddy. No social login.
- The Mac reached over Tailscale is a second way beside it (item 111, 26/12/2026; deploy.md, Part 4).
  The app is the same bundle either way and never asks which it is.
- The server's backup of the books is copied off the machine as part of this work (item 115,
  27/12/2026; deploy.md, Part 3). The app's own backup stays on its machine.
- Everything is automated: Terraform for the cloud, scripts for the server, and
  `make deploy` to ship a new version from the Mac.

**To check first:**
- A sign-in is no permission to share. Upstox's API policy bars showing its data to others, and
  Coinbase's data (item 98) is for the owner's own use: showing either to anyone else needs
  permission.
- The plan is from before shares (item 103). Their ticks are an estimated 35 GB a month, too many
  for the disk it chose, and its commands do not know the `shares` app or a list of apps (the note
  at the top of deploy.md).

**Not built.** The plan is [deploy.md](deploy.md), Part 3; its first two parts were items
84 and 85. intent.md names it as planned ("The apps"). The sign-in, built, is still to be seen on
a real server.

### 116. The option chain reads its parameters (27/12/2026)

**Asked:** settle open item 8b. `chain.strike_window` and `chain.recenter_strikes` showed in the
Parameters tab and could be saved, but the chain took its width and re-centring from the process
settings `TRADEDISHA_STRIKE_WINDOW` and `TRADEDISHA_RECENTER_STRIKES` (10 and 2, restart needed),
so editing them did nothing.

**Decided (by the owner, 27/12/2026):** wire the chain to the parameters, rather than take them
out of the editor.

**The builder's calls:**
- The two settings are removed: one thing is set in one place. A `.env` that still has them is
  not refused; the keys are ignored.
- A save applies at the index's next tick, not the next minute close: a new width makes a new
  window around spot through the path a re-centre takes (the subscriptions change, strikes that
  stay keep their state), and a new distance decides from then on.
- The next expiry's chain follows the same two parameters.
- The parameter's saved value is 8 and the chain ran at 10, so the chain narrows to 8 at the
  first start on this build unless 10 is saved first. The chain's totals are then of 17 strikes,
  not 21 (signal_accuracy.md's log).

**Built:** `nse:market/chain_manager.py`, `nse:market/next_expiry.py`, `nse:market/part.py`;
spec §18.1, §3.2; plan.md, Milestone E116.

### 117. The trade window as at a broker (27/12/2026)

**Asked:** settle open item 84.1. Signals ran up to the market's close, but a trade was squared
off at the latest ten minutes before its contract stopped trading and none opened after that, so
a NIFTY signal from 15:20 on expiry day, and a bullion signal in MCX's last ten minutes, was
shown but could not be taken. The owner: check the real rules for when a trade can be made in
NIFTY and on MCX, and follow them.

**Found (27/12/2026):**

| | The contract stops trading | Intraday trades are squared off (Upstox) | The app before |
|---|---|---|---|
| NIFTY option | 15:45 | 15:25 | 15:35 |
| NIFTY option, on its expiry day | 15:30 | 15:25 | 15:20 |
| MCX gold and silver | 23:55 (23:30 in the US summer) | 30 minutes before the close | 10 minutes before |

- The exchange's hours are as the app had them. Upstox's times are from a comparison of brokers
  checked on 09/12/2026 (onetradejournal.com, "Auto Square Off Charges and Times at 13 Indian
  Brokers"), not from Upstox's own pages, which were not reached; Zerodha's are 15:26 and ten
  minutes before MCX's close. For the owner to check against Upstox's notice.
- After its intraday cut-off a broker still takes a position to carry, until the contract stops.
  That a broker refuses a new intraday order after its square-off is assumed; no page said so.

**Decided (by the owner, 27/12/2026):** signals follow the intraday window. They stop at the
intraday cut-off, intraday trades are squared off then, and a trade opened to carry is allowed
until its contract stops trading.

**The builder's calls:**
- One sum for the end of the intraday day, in core (`TradeRules.intraday_ends`): the market's
  square-off time, at the latest its own minutes before the contract stops. The trades and both
  signal engines read it, so they cannot disagree.
- The minutes are each market's: `nse.paper.square_off_before_close` (5) and
  `bullion.square_off_before_close` (30). `trade.settlement.square_off_before_close` (10, shared)
  is removed; a stored version that has it still loads.
- `nse.paper.square_off_time` ships as 15:25 (was 15:45). Bullion's stays 23:58, so the 30 minutes
  decide and follow MCX's close when it changes.
- A signal still on offer after the cut-off can be taken to carry. The ticket disables Intraday
  with the reason and never picks Carry by itself: carrying is the trader's choice.
- A trade by hand is still held to the signal cut-off (`last_signal_time`), to carry too.
- The outcome of a NIFTY signal is followed to the same end of the intraday day.
- Defaults seed a new database only. On the owner's, `paper.square_off_time` is 15:45 as saved,
  so NIFTY's intraday day ends at 15:40 (15:25 on an expiry day) until 15:25 is saved.

**Built:** `core:engine/trading.py`, `trade:trades.py`, `nse:engine/signals.py`,
`bullion:engine/signals.py`, the two `trade_rules.py`, the ticket (`TradeTicket.tsx`,
`Product.tsx`); spec §8.1, §21.1, §26; plan.md, Milestone E117. It supersedes what intent.md
says of the ten-minute rule and of a recommendation issued too late to be traded.

## Open

### 98.1. Which world price the metals' view reads

Raised with item 98 (23/12/2026). `world_metal` reads the spot price; `bullion.world_price` can
make it the world future, whose trades matched COMEX's where spot sat about 0.4 % lower. To
decide: after about five recorded days, compare the vote on each.

The import duty in the card's comparison (`bullion.import_duty_pct`, 15 %: 10 % customs duty and
5 % AIDC) is by press reports since 13/05/2026, for the owner to confirm.

### 102.1. Time decay and the greeks in NIFTY's signals

Built and off (item 102, 24/12/2026): `signal.max_decay_pct` and `signal.level_greeks`. Over 26
replayed days neither earned its place: the decay limit was worse in the second half, and one day
gave all the levels' gain (the figures are in plan.md, Milestone E102). Of the six expiry days,
where decay matters most, only one was recorded live. To decide: try both again once more expiry
days have been recorded.

`iv_change` is off too, and was about 100 times too weak until item 101 put NIFTY's IV in percent.
Switching it on is for a replay with `nse:tools/score.py` to argue.

### 103.1. The auction for a short sale nobody sold back

Raised with item 103 (24/12/2026). NSE's and NSE Clearing's own pages did not open that day, so the
rule is from brokers' pages and a search engine's reading of the clearing house's: the highest price
since the sale, or 20 % above the auction day's close, and a penalty of 0.05 %. To check
against NSE's own text; both figures are parameters (`trade.share_auction`,
`trade.share_charges`).

### 112.1. What the analysis of signal accuracy recommends

From item 112 (26/12/2026), in [signal_accuracy.md](signal_accuracy.md). None is applied; each is the
owner's to decide:

- NIFTY: keep the threshold at 0.65, stop new signals at 13:00, take none on the day before expiry.
- MCX: take no gold signal, leave silver's levels, pass over a strength of 0.80 and over, try a last
  signal time of 20:00, and list the US releases.

The upper limit that would pass over the strongest readings is built (item 113: `bias.entry_ceiling`,
`bullion.entry_ceiling`) and is 1.0, no limit, in both markets until the owner sets one.

Item 114 changed three signal sums on 27/12/2026 (minutes caught up after an outage, the premium
votes' strike, the future's minute), so days recorded from then do not compare exactly with the
earlier ones: signal_accuracy.md's log says where the series breaks.

### 115.1. The live database, still one file

From item 115 (27/12/2026). The owner's live database is from before the books and the recorded data
were two files: it runs as it was and takes no backup until the owner stops the app and runs
`make split`. Nothing checks that two files belong together, so a copy must take both.

### Still to be seen live

Built and tested, but not yet watched in the running app on a live market:

- the full and NSE apps' live figures (item 79): `make bench-attach` in market hours;
- a whole trading day on the Analytics Token, and the 08:45 start (item 85);
- a live start that fetches the holiday lists, and the hourly refresh (item 88);
- Refresh on the expiry week's chart, pressed on the live feed (item 89);
- the morning's fetch of the FII and DII figures (item 93);
- a live start with all three connections, Upstox, cTrader and Coinbase (item 98);
- shares (item 103): how often they tick, and so how fast the disk fills; Upstox's feed in the
  opening and the closing auction; fills, charges, interest and pledge fees beside a real contract
  note; a company event on a share held on its ex-date; a share locked at its circuit limit;
- the sign-in on a real server (item 108), and the app behind a proxy or Tailscale (item 111);
- the disclaimer's wording read by a lawyer, before anyone else relies on the app (item 107);
- the hourly backup on the live database, once it is divided (item 115).

## Deferred

### Strike ladder (ATM ±3)

Signals that recommend, and score, options from three strikes in the money to three out
of the money instead of the ATM strike alone. Analysed on 17/11/2026 in
[strike_ladder_analysis.md](strike_ladder_analysis.md) (complexity, performance and data
needs); nothing is built.

### Signals for shares

Decided with item 103 (24/12/2026): shares are traded by hand first, and signals for them come
later, as work of their own. Every share on the list is recorded meanwhile (`share_ticks`).

### Chart zoom buttons

Zoom-in and zoom-out buttons on the charts. Left for now (decided 13/11/2026).

Notes:
- The chart is `frontend/src/core/components/PriceChart/PriceChart.tsx` (lightweight-charts).
- A "reset" or "fit the day" button alongside is worth considering when this is picked up.

### More evidence for gold and silver

Left for later when US prices were added (09/12/2026, items 17, 40 and 41; the MCX options
on GOLD and SILVER were then built as item 53): daily candles with OI (multi-day
levels, a volatility-sized target and stop); a volatility gauge from GLD and SLV options'
implied volatility to size targets and stops, once bullion signals are scored (the free
options feed is rough); FXE and FXY to widen the US-hours dollar; Alpaca news on the page;
CPER for silver. COMEX's own feed is
paid (CME) and not planned; item 98 reads Coinbase's futures instead.

### Signal alternatives not chosen

From item 6 (13/11/2026), kept for when the shadow scorecard is read: order flow as a
fourth evidence group in the bias (it would still fire only at the minute close, and
averaging dilutes it); tuning persistence and thresholds on the existing inputs (fewer
false signals only by making them later). Also left out then: the 30-level order book.

### NSE gold and silver ETFs

Nippon India's Gold BeES and Silver BeES were shown as rates and taken out "for now"
(item 78, 17/12/2026). They can come back as an NSE display of their own; git keeps their
tracker, removed in Milestone E78.

### From the review of the code's quality (item 114)

Recommended on 26/12/2026 and not built, each with what would justify it:

- **The settlement desk out of `PaperTradeManager`** (about 250 lines, in the shape of `LoanDesk`), and
  the share book's other two seams (its sessions, its read-only views). When either class is next
  changed for a feature.
- **One signal lifecycle for NIFTY and the metals**: a `SignalBook` in core for what the two engines
  share (ending a signal, its expiry, the re-arm, the range). When a third market gets signals.
- **`Session`'s tick recorder and chart wiring** as units of their own.
- **Bullion signals scored live**, tick by tick as NIFTY's are, instead of on 1-minute bars in the
  research report. When the metals' signals are next analysed.
- **Chart lines kept as running state**, and **the bank's summary remembered** until the database
  changes. Both need a measurement first (`loop_lag` in `latency_samples`, `make bench`).
- **One reconnecting socket on the page** for `/ws`, `/ws/share` and `/ws/raw`, with a ping on the side
  sockets. It matters on a server, not on localhost.
- **The largest components split**: `TradeLog`, `TradeChart`, `OptionWeek`, `ShareBook`, `ConfigDrawer`;
  one hook for a form's submit, one shell for the tickets, and one IST helper in place of five copies
  of the offset sum.
- **Focus in drawers and tickets**: moved in, kept in, and put back on closing.
- **A narrow protocol for what `trade` is given**, so that "no network" is checked beyond its imports.
- **The rest of NIFTY's paper-trade tests moved to `trade`**: the bank, charges, levels, hints, lots,
  the day's end and carried trades are the book's own and need no market. `testsupport:trade_book.py`
  would need quotes, holidays and a settlement price first. When those tests are next changed.
- **A result in R that keeps its sign**: a small loss reads "0.0 R" in a trade's detail.
- **From the review of the data's storage (enhancement 115), not built**: ticks in a file per day
  (a prune becomes a file removed, one index in place of two), closed days archived to compressed
  Parquet and read back for a replay, to be measured on one day first; `bias_minutes` smaller (its
  breakdown compressed, or the votes as a narrow table); DuckDB over the files for the research
  tools, never in the running app; the page's reports read from daily roll-up rows written at the
  day's end. A server database (Postgres) only when more than one process or machine must write.
  Also left: a migration cannot yet add an index to a recorded table that already has rows (none
  does), and a failed backup shows in the log alone, not on the page.
- **Found by the review of the whole change, each small and none on the ordinary path**: a hint is
  written before its trade, so while the trade's row cannot be written a hint row is added at every
  pass; the future's candle "up to a minute" leaves out a bar still open from the minute before
  (`core:market/candles.py`, `upto`); a signal is taken out of memory before its end is written
  (both engines' `_end`), so a write that fails leaves the two apart until a restart; and, not
  confirmed, cTrader credentials saved while a token refresh is on its way may be overwritten by it.
- **Two suspicions not confirmed**: whether USD/INR still counts as fresh after 17:00, and whether one
  401 turns the Analytics Token off. Each needs its query or test first.
- Smaller: the session times written into `nse:research/stats.py`; entry points read once; the latency
  rows' cap of 20,000 samples; `vitest --changed` after a commit.

### Earlier days' ticks moved to DuckDB

Proposed by the owner on 27/12/2026, after item 115; discussed, not built. Ticks are written to
SQLite on the day they arrive. Outside trading hours, a finished day's ticks are moved to a DuckDB
(or Parquet) archive, which is far smaller, and the app reads an earlier day from there when it
needs one. Nothing writes and reads the archive at once, as the move is done while no market is open.

What reads an earlier day's ticks today, and so must read the archive: what fell due while the app
was off (the square-off, settlement and expiry of missed days, which move money), a trade's chart,
a replay, the score and research tools and the benchmark's fixture, and Admin → Data's figures and
its delete.

What it needs, as worked out then:
- the move also runs at the next start, for the days missed while the app was off;
- one place that reads ticks, from SQLite for today and from the archive for earlier days;
- a move that copies, checks the counts, and only then deletes, and can be run again safely;
- Admin → Data counting and deleting in both;
- DuckDB's memory held down, for a small server.

To do first: move one recorded day by hand, read-only on the live data, and measure its size, how
long the move takes and how long each reader waits. This replaces "closed days archived to Parquet"
and "DuckDB for the research tools" in the storage review's list above, should it be built.

### Another website reading by a plain GET

From item 109 (26/12/2026). An app only its own machine can reach takes its page from `localhost` or
a loopback address alone, and refuses another website's sockets and changes. A site that points its
own name at the machine can still read by a plain GET; closing that needs a list of the host names
the app answers to.
