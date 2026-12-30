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
plan.md or a commit) still names one request. The next is **125**.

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

### 118. Earlier days' market data moved to day files (27/12/2026)

**Asked:** DuckDB as part of the stack for persistence, an active participant in it: the app
moves each day's data out of SQLite after market hours to save disk, and reads it from there,
read-only, for charts and settlement. First proposed after item 115 and measured before it was
decided.

**Measured on 27/12/2026**, one day moved by hand, the live data only read. The day is 24/12/2026,
the fullest recorded: 2,134,228 rows of `ticks` and 3,067,155 of `bullion_ticks`. SQLite is that
day alone in a file with both indexes; DuckDB is 2.0; each archive is ordered by key and time and
keeps the row's number, which a replay orders by. Every key's count and sums came back equal.

| | SQLite | DuckDB file | Parquet (zstd) |
|---|---|---|---|
| Size of the day | 829 MB (rows 594 MB, indexes 235 MB) | 112 MB | 73 MB |
| The move, DuckDB as it comes | | 4.2 s, 1.5 GB of memory at its peak | 4.2 s, 1.8 GB |
| The move, held to 256 MB and one thread | | 9.1 s, 0.34 GB | 10.5 s, 0.35 GB |
| The whole day in order (a replay, the score tool): NIFTY / bullion | 3.4 s / 5.9 s | 1.4 s / 2.6 s | 1.4 s / 2.7 s |
| One key over 30 minutes (a trade's chart): NIFTY / bullion | 25 ms / 7 ms | 9 ms / 3 ms | 11 ms / 6 ms |
| The last tick of a key by a moment (a missed square-off) | under 0.1 ms | 2 ms | 5 to 7 ms |
| The last tick of every key: NIFTY / bullion | 190 ms / 285 ms | 84 ms / 127 ms | 95 ms / 143 ms |
| Count, first and last time (Admin → Data) | 69 ms / 101 ms | under 1 ms | under 1 ms |

The times are the middle of five in a running process; the first read in a new process takes about
50 ms more in DuckDB, most of it loading the library. On the live file the two tick tables and
their indexes are 2.56 GB of 2.86 GB; at the day's ratio they would be about 225 MB in Parquet and
350 MB in DuckDB. A month of days like the four full ones recorded (about 575 MB each in SQLite)
is about 12 GB in SQLite and 1.1 GB in Parquet.

**Decided (by the owner, 27/12/2026):**
- DuckDB is the engine, and the data is one Parquet file per table per day (a **day file**), not
  a DuckDB database: a column added to SQLite then needs no migration of the files, a day is
  deleted by removing its file, and no process holds a lock on it.
- A day is moved only after everything due on it is settled, so settlement reads SQLite and the
  day files serve charts, replays, the tools and Admin → Data.
- The words: this is a **move of market data**, not an archive, as the moved days stay in daily
  use. A finished day is moved into its day file; nothing is "in DuckDB".
- Shares and `bias_minutes` move too. Nothing technical stopped them; the shares' saving is to be
  reported after the first live share day.
- A migration that changes rows already stored must be made to rewrite the day files as well,
  and the build must make sure of it.

**The builder's calls:**
- **Two halves.** The copy only reads SQLite and runs in a process of its own
  (`tradedisha.core.tools.move_market_data --copy-only`), so its memory and CPU are outside the
  app; the delete is the app's, in a prune's batches. DuckDB never opens the SQLite file: its
  `sqlite` extension has to be downloaded and brings a second copy of the SQLite library, which
  is unsafe on a file the app has open in the same process. Python reads the rows and hands them
  over as a temporary CSV.
- **Every row is compared**, every column, before a day's file takes its name, and the day is
  deleted only after. Slower than counts and sums, and it cannot pass by luck.
- **When** (owner, 28/12/2026): at a set time of day, 08:00 IST unless set, for every day before
  today. The time is in the `.env` file (`TRADEDISHA_MOVE_MARKET_DATA_TIME`) and in the
  configuration (Admin → Config, `storage.move_time`), and the configuration's wins when both
  have one. An app started after the time, or a time set inside market hours, moves as soon as
  it can, markets open or not (the owner's choice over waiting for every market to close).
  Never in a replay. `TRADEDISHA_MOVE_MARKET_DATA=false` turns it off.
- Builder's calls on the time: the configuration's is empty until one is saved, which is how
  it says it has none, and an empty one is not stored, so older versions read as unchanged; the
  editor has a time box that may be left empty and says what applies then. Turning the move
  off stays a setting alone. It first ran as soon as the day's session started (08:45 on the
  Analytics Token), so that a start's settlement always read SQLite; now a settlement that
  falls due after its day moved reads the day file, with the same answer (every reader is
  tested both ways).
- **Where:** `<name>.days/` beside the database, not a setting: a synthetic and a live database
  use the same keys and must not share a folder.
- **A prune covers the day files**: a moved day's pruned keys are taken out of its file.
- **A bias minute written again** (a replay of a moved day stores its bias) is read from SQLite
  until the next move folds it into the day's file.
- **Three guards for a migration that changes stored rows:** the day files carry a version, with
  a step per version that rewrites them; a test reads every migration file and fails on a
  statement that changes a moved table's rows unless it is named with its step; and a file of
  another version is rewritten before it is read and refused until then. SQL run by hand is
  outside all three.
- **`make move-market-data`** does both halves with the app stopped, every pending day at once.
  The owner's "move-markets-data", with "market data" in the singular as the code has it.
- Not done, of the plan: `database_files` does not list the day files' folder. Nothing that
  removes a database with it ever has day files beside it (the benchmark's fixture and the
  research's rebuilt days never move).

**Measured after the build (27/12/2026), on a copy of the live database**, 22 recorded days of
bias minutes and 9 of ticks (16.8 million ticks, 74,680 bias minutes), moved with
`make move-market-data`'s tool:

| | Before | After |
|---|---|---|
| The recorded file | 2,859 MB | 35 MB |
| The day files | | 227 MB (ticks 102 MB, bullion ticks 102 MB, bias minutes 23 MB) |
| Together | 2,859 MB | 262 MB |

It took 2 min 46 s for all of it, each row compared. One full day (24/12) takes about 30 s to
copy and 17 s to compare: slower than the 4 to 10 s measured with DuckDB's extension, as Python
writes the CSV, and outside the app. Every table's rows, SQLite's and the day files' together,
equal the count before; the recorded file's integrity check is ok; and the score tool gives the
same rows for 22/12 and 24/12 before and after (live rule 24 signals, shadow 58), in the same
three minutes.

**Built:** `core:store/day_files.py`, `core:store/move.py`, `core:tools/move_market_data.py`,
`core:store/ticks.py` and `core:engine/bias_common.py` (the readers), `core:store/owners.py`
and `core:api/data.py` (the prune and the usage), `core:main.py` (the daily task),
`nse:tools/score.py`, `testsupport:bench.py`; the Data drawer's "Earlier days" figure; spec
§9.4; plan.md, Milestone E118. DuckDB is a library of core.

### 119. A failed move is tried again, and says what to do (28/12/2026)

**Asked:** the app looks for the day's move every 300 seconds instead of every 20; a move that did
not succeed is tried again after 30 minutes; and a failed move raises an alert with what the admin
should do, such as making space when the disk is full.

**Decided (by the owner):**
- The row-by-row comparison already in the move is its verification; there is no other.
- The alert is a number on the Admin button, with the details in an Ops pane in its menu, not a band
  on the page.
- A file that did not match the database is information in the pane, not an alert, and so is a move
  that went well.

**The builder's calls:**
- Information is not in the number. A move with nothing to move says nothing.
- The number counts things to do, not days: a full disk that holds up four tables is one alert.
- It is tried again every 30 minutes until it succeeds, with no daily limit.
- An alert cannot be dismissed, and is held in memory, so a full disk cannot stop it.
- An error of DuckDB's fails its own day alone, where it ended the whole copy and hid its reason.

**Built:** `core:main.py` (`move_earlier_days`, `move_once`, `next_try`), `core:store/move.py`
(`reason_of`), `core:ops_alerts.py`, `/health`'s `alerts`; `OpsDrawer`, `AdminMenu`; spec §9.4,
§11.2; plan.md, Milestone E119.

### 120. A Storage pane, and Data renamed Live Feeds (28/12/2026)

**Asked:** the Data pane's figures left out much of what is on disk: its "Database" was the recorded
file alone, with no total. Show the data the app uses, and the other items in the data folder
separately as information, so that they add up to the total.

**Decided (by the owner):**
- All of what is stored is a pane of its own, **Storage**, not a strip in the Data pane.
- What is left of the Data pane, the prices as they arrive, is named **Live Feeds**.
- The app's own files are a group apart from the data, with the app itself among them: the bundle it
  runs from, its libraries and page.

**The builder's calls:**
- Sizes and tick counts are two reads: the sizes come at once, the count takes seconds.
- Other files are listed by name, the largest ten, and cannot be deleted from the page.
- Another database in the folder is among the other files: the app that runs does not use it.
- The page's address is `#feeds`; `#data` still opens it.

**Built:** `core:store/disk_use.py`, `GET /data/disk`, `ConnectorDeclaration.data_files`;
`StorageDrawer`, `LiveFeeds` (was `DataDrawer`); spec §9.5, §11.2; plan.md, Milestone E120.

### 121. NIFTY's pre-open in its price cards (28/12/2026)

**Asked:** is it useful to see the market's pre-open data in the app? Then: show it as part of NIFTY's
spot and future cards.

**Decided (by the owner, 28/12/2026):** in the Spot and Fut cards themselves, not a strip of its own;
display only.

**The builder's calls:**
- The spot is an estimate until it has stood still for a minute after 09:08, then the expected open.
  In the four recorded mornings (21 to 24/12/2026) that value was the first price at 09:15.
- The future's price is its last trade until the auction gives one, and the card says so.
- For half an hour after the open the cards keep how the day opened.
- GIFT Nifty's overnight move is beside the spot's; the vote still waits for its own reading.

**Left for later:** the shares that move most in the pre-open, on the shares' tab; a pre-open vote in
NIFTY's bias, which needs many more recorded mornings to argue for it.

**Built:** `nse:market/pre_open.py`, `nse:market/gift.py`, `IndexStatsOut`; `PreOpenNote`; spec §19.7;
plan.md, Milestone E121.

### 122. The live app apart from development, and quick releases (28/12/2026)

**Asked:** take the live app on this Mac out of the development folder, so that development and
testing are quicker and a feature can go live several times a day. A test in the browser needed a
whole app built in a temporary folder.

**Decided (by the owner, 28/12/2026):**
- The live home is `~/apps/tradedisha`, so that other apps can be hosted beside it in `~/apps`.
- A launchd service runs it. A release is built from committed code only.
- One app at a time, switchable: a release keeps the app that runs unless another is named.
- Research and benchmark data stay in the repository.
- Code not yet committed is tested on the synthetic feed or a replayed day, on a port of its own;
  never on the live feed or the live database.
- Done in market hours, on the day it was asked: the live state was moved first, then the tools built.

**The builder's calls:**
- A rollback past a release that upgraded the database is refused, not helped with a restored backup:
  the backup is of the books alone, and would not match the recorded file. The app itself now refuses
  a database newer than its own migrations.
- An open page reloads itself when another build answers.
- `make try` has no "start from 09:00": a replay waits through withheld ticks as through a silence.
  A setting for a replay's first minute is left for later.
- The release script has no automated test; it was rehearsed in a throwaway home (plan.md).

**Built:** `deploy/mac/` (`live.sh`, `service.plist.template`, `move-home.sh`), `scripts/try.sh`;
the `build` setting; spec §2.5; deploy.md, Part 5; plan.md, Milestone E122.

### 123. Admin → App: what runs, its updates, and an Upgrade button (28/12/2026)

**Asked:** an App pane under Admin with the application's details (its flavour, the current version
and the changelog of the last 5 updates), an Upgrade button, and a mark on Admin when a new update
is available; a click on Upgrade brings the app to the latest version.

**Decided (by the owner, 28/12/2026):**
- An update is any new commit on `main` on GitHub: only pushed commits count.
- The changelog is the commit titles of each of the last 5 updates, with `CHANGELOG.md`'s
  Unreleased section and its last release.
- Upgrade asks first while a market is open.
- Two ways to release: from development with `make release`, pushed or not; and from the page
  after a push, when the app sees that GitHub has commits it lacks. The page upgrades forwards
  only: nothing is offered while the live app runs commits GitHub does not have.
- A Roll back button, to the release that ran before.
- What is pushed is trusted: no further gate before the page installs it. The risks accepted with
  that are in deploy.md, Part 5.

**The builder's calls:**
- The app runs no command and does not know its deployment (spec §2.4): a second launchd agent does
  the work, and the two meet in a file and a folder in the home (updates.json, requests).
- A request names the commit the pane showed and only that one is installed; one older than 10
  minutes is dropped; the buttons are refused when the updater has not looked for 15 minutes.
- The releases are built in a clone of GitHub, no longer a worktree of the working folder, so the
  live side writes nothing into the development repository.
- A release that does not start is removed, so it is neither listed nor gone back to.
- The version shown is the last release's name and the commits past it (`2.1.1 + 5 commits`).
- The question before a restart names the open markets and says what an open paper trade risks,
  without their number: core cannot count a feature's trades.

**Built:** `core:updates.py`, `core:api/app_info.py`, the `updates_file` and `requests_dir`
settings, `update` in `/health`; the page's `AppDrawer` and the Admin menu's mark;
`deploy/mac/updates.py`, `updates.plist.template`, `live.sh` (`tick`, the lock, the clone); spec
§2.6; deploy.md, Part 5; plan.md, Milestone E123.

### 124. Latency as a pane of the Admin menu (28/12/2026)

**Asked:** improve the latency display and make it a regular pane, like the other panes of the
Admin menu.

**The builder's calls:**
- Admin → Latency opens a drawer; the entry is no longer a switch. It sits with core's panes,
  after Logs.
- What the pane adds to the old table: per market, the three budgeted hops added up against the
  250 ms total, with how it stands; a bar for each hop's p95 against its budget; the worst sample;
  the last 15 minutes beside the last minute (`/metrics` already had both); plain names for the
  hops; this browser's newest frame as a table of its own; why a read failed.
- The small overlay stays for watching the figures while the page is used, with `?debug=1` in the
  address alone.
- Nothing changes in what is measured or stored.

**Built:** the page's `LatencyDrawer` and `core/lib/latencyHops.ts`; the Admin menu; spec §11.2
and §13.5; plan.md, Milestone E124.

### 125. Performance: what was measured, and the first quick wins (28/12/2026)

**Asked:** the app feels degraded (its start, moving about the page, its general feel): analyse it
and recommend what would improve its performance and what it uses, on this Mac and on a server.

**Measured** on the live app (read only, late on 28/12/2026, MCX alone open) and by reading the code:
- A price from the app taking its tick in to the page painting it is within the budget (the app's
  own part 16 ms p95, the page's paint 8 ms, the event loop's lag 3 ms). The steady path is not
  the cause.
- The start takes 14 to 22 s, about 13 s of it the day's recorded ticks read back one by one on
  the event loop (the charts' bars, the bullion book, the bullion options), so a later start is a
  slower one; some 20 calls to the broker are made one after another.
- The page's first frame is 1.4 MB, 1.18 MB of it the four MCX contracts' minutes; its code was
  868 kB in files all loaded at once, sent as they are and asked for again at every load.
- On the page each frame is drawn by itself (up to about 60 a second in market hours), a row's
  memory of its last drawing is lost with each frame's new objects, a change of market builds the
  chart anew, and a write that changes nothing still woke every reader of core's store.
- The link to the brokers dropped many times that day (about 900 failed connections): not the
  app's doing, and each one ends in the whole first frame sent again.

**Decided with the owner:** the work in four stages, each a milestone: the quick wins (this item),
the start, the page's feel, and what still runs on the event loop (item 125.1 in Open).

**The builder's calls, in this stage:**
- The app sends the page's files and its larger answers compressed, and tells the browser to keep
  a file named by its content for good and to check the others at each load. In the app, not in
  what stands in front of it, so every deployment has it.
- A write that changes nothing wakes no reader.
- The net volume under a chart is given its last bar as that bar moves, as the candles are.
- Each Admin pane, each connector's and the option week's chart is loaded when first opened.
- Left as it is: the broker calls in the log (one a minute, and they are what showed the start's
  order), and the Storage pane's count of the day's ticks (seconds, off the event loop, in a pane
  seldom opened).

**Built:** `core:api/page.py` and `core:main.py`; the page's `core/state/store.ts`, `PriceChart`,
`AdminMenu`, the connectors' entries and `NseLive`; spec §13.3 and §13.4; plan.md, Milestone E125.

### 126. Performance: the start (29/12/2026)

**Asked:** go ahead with the second stage of item 125: the start, which took 14 to 22 s.

**Measured** on the live home's recorded day of 28/12/2026, read only (578,000 chart ticks,
138,000 of the four near contracts):

| Step | Before | Now |
|---|---|---|
| The charts' 10 s and 30 s bars | 4.9 s of the start | 2.9 s, beside the app: none of the start |
| The bullion book's read | 1.0 s | 0.6 s |
| Laying each tick over the last (`merge_tick`) | 1.16 s for 221,000 ticks | 0.55 s; live ticks gain the same |
| The event loop while the bars are read in | held for the whole read | lag of about 12 ms, 18 ms at most |

The start as a whole can only be timed on the live app (it needs the broker), so its new time is
not yet measured: the log now gives each step's, at the next start.

**The builder's calls:**
- The charts' bars are read in a thread after the start, since they are display only; a chart at
  10 s or 30 s asked for in those seconds waits for them. What the bias reads (the bullion book,
  the options' minutes) is still read before the start goes on, only faster: no signal sees less
  than it did.
- A market's calls to the broker at the start are made together (NIFTY's four, each metal's two,
  each macro contract's), each still failing by itself.
- Each step of the start is logged with its time.
- **For both places it runs** (item 125.1): the thread holds a few thousand ticks at a time, so a
  small server's memory is not asked for a day of them, and its slower cores gain more from the
  start not waiting.
- Not built: each instrument file read once in place of three times. Kept in memory between the
  reads it is some 150 MB for a third of a second saved, which a 2 GB server cannot spare. The
  options' restore is left as it is: 0.7 s at most on that day.

**Built:** `core:store/ticks.py` (`iter_key`, `mark`), `core:market/chart_bars.py` (`hold`,
`seeded`, `release`), `core:market/candles.py` (`adopt`), `core:market/session.py`,
`core:market/quotes.py`, `core:logs.py` (`timed`), `core:api/analysis.py`; the `backfill` of
`nse`, `bullion` and `macro`; spec §5.2 and §13.3; plan.md, Milestone E126.

### 127. Performance: one drawing per screen refresh (29/12/2026)

**Asked:** go ahead with the third stage of item 125, the page's feel. It is built in parts; this
is the first, the one felt in market hours.

**What it was:** each frame from the server was put in the stores and drawn by itself, up to some
sixty drawings a second in market hours, and each chain or snapshot came as new objects, so the
rows marked to be left alone while unchanged were all drawn again each time.

**The builder's calls:**
- Frames are still read and logged as they come, and applied together at the next screen
  refresh: every one of them, in the order it came. None is dropped or merged, so the page shows
  what it showed, at most one refresh (16 ms) later, which the latency already counted as the
  wait for the paint.
- A hidden tab applies each frame as it comes: it paints nothing and the browser slows its
  timers, and a signal's sound must not wait for the tab's return. A window that is shown but
  not painted applies them after 100 ms.
- The open share's socket does the same.
- A chain, the bullion snapshot, the quotes, an index's prices, flow and statistics keep the
  object of every part that did not move; a frame that moved nothing wakes nobody.
- **For both places it runs** (item 125.1): this is the browser's work, the same gain wherever
  the app is. Over a real link frames come in bursts, which one drawing per refresh absorbs.
  Nothing changes in what the server sends.
- Each side of a strike is also left alone while it reads the same, so a call that moved does
  not draw its put again.

**Measured** in the browser on the synthetic feed (24 frames a second, a 120 Hz screen), 10 to
15 s a tab: NIFTY 242 frames in 193 drawings, GOLD 238 in 137, the shares tab with a share open
252 in 126; no long task, no refresh missed (17 ms at most between two); receive to paint 7 to
13 ms. The feed here is slow and the screen fast, so few frames share a refresh; the gain grows
with the rate and on a 60 Hz screen, and is not yet measured in NSE's hours. The rows' gain
cannot be read from the synthetic feed, where every strike moves each half second. On the
recorded 24/12/2026, 10:00 to 11:00, half of the 34 busiest NIFTY contracts moved in a half
second (the middle value: 17), so about half of the chain's sides are left alone at each frame.

**Built:** `frontend/src/core/lib/frameBatch.ts`, `core/lib/keep.ts`, `core/api/ws.ts`,
`core/api/ownSocket.ts`, `core/lib/latency.ts` (`painted`), the stores of core, `nse` and
`bullion`, `BullionOptions.tsx`, `RatesStrip.tsx`; spec §13.4; plan.md, Milestone E127.

### 128. Performance: the Trade page in a file of its own (29/12/2026)

**Asked:** the third stage of item 125 (the page's feel), its second part.

**What it was:** the dashboard's file held the whole Trade page (the log, the analytics, the
shares, the statement), a trade's chart and the ticket, all read by the browser before the first
paint though none of them shows on the dashboard.

**The builder's calls:**
- The Trade page, a trade's chart and the ticket are files of their own. The dashboard's code is
  247 kB in place of 356 kB before it shows (102 kB to 74 kB compressed); the Trade page's file is
  86 kB.
- They are fetched two seconds after the page shows, not at the first click, so each still opens
  at once: a part already here is drawn like any other, with no wait. Opened before that (a
  reload on `#trades`), the page shows as soon as its file comes.
- **For both places it runs** (item 125.1): less to parse before the first paint here; on a
  server also 28 kB less to send before it, and the later files are kept by the browser like the
  others (item 125).
- **Measured** on a production build served by the app: the three files are asked for 2.06 s
  after the page shows; from the dashboard the Trade page opens in 17 ms, its analytics and
  statement in 4 and 6 ms, the ticket in 4 ms, a trade's chart in 55 ms; a reload on `#trades`
  asks for the page's file at 26 ms and shows it by 46 ms.
- Measured and left as they are: a switch between NIFTY, an MCX tab and the shares took 25 to
  38 ms (item 125's run), so the chart is not kept across markets for now.

**Built:** `frontend/src/core/lib/later.tsx`, `core/App.tsx`, `modules/trade/module.ts`,
`modules/trade/components/TradeLive/` (`hooks.ts`), `TradePage/TradePageLive.tsx`; spec §13.4;
plan.md, Milestone E128.

### 129. Performance: the work each tick sets off (29/12/2026)

**Asked:** go ahead with the fourth stage of item 125: what runs on the event loop.

**Measured first**, on the live home, read only. The event loop's lag, a minute at a time
(`latency_samples`), by hour: before the shares were recorded (22 to 24/12/2026) its p95 in NSE's
hours was 5 to 7 ms; on 28/12/2026, the first day with them, it rose through the day from 10 ms
at 09:00 to 24 ms from 13:00, past its 20 ms budget, with a p99 of 26 to 57 ms. In the evening,
MCX alone, it was 2 ms. Item 125's figures were taken in the evening and missed this. The stalls
of seconds that day were its thirteen starts (item 126).

The whole of 28/12 (7.1 million ticks, the shares' among them) was then replayed flat out
through the app under a profiler, in a throwaway home:

| Where the time went | Share | What it was |
|---|---|---|
| The chart's lines at each closed bar | 33 % | worked out over the whole day again for every 10 s, 30 s and 5 m bar of every chart: longer with each bar, and many charts' bars close in the same instant |
| The metals' option keys | 11 % | the set of them built again at every tick, twice |
| Whether a market is open | about 13 % | asked several times a tick, each time from the calendar and the date |

**The builder's calls:**
- A bar's lines come from where the chart's lines had got to (the EMAs, the supertrend and the
  VWAP are each carried on from the bar before), and equal the whole series' to the last digit
  (tested on random series). Bars read in again, or an earlier one changed, start them again.
- The option keys are worked out when the series or the window changes; the clock keeps the
  hours of the day it was last asked about, until the day or the calendar is another.
- A chart asked for over the API (a tenth of a second for a day at 10 s) is put together
  beside the loop.
- **Measured after:** the same replay to 12:00 takes 72 s of processor time in place of 135 s.
  What it does to the live app's lag in NSE's hours can only be read after a release, in Admin →
  Latency.
- **Tried in the app** (24/12 replayed, a throwaway home): some 9,000 bars as they were sent,
  on NIFTY, the four MCX contracts and the world's prices at 10 s, 30 s, 1 m and 5 m, each
  carried the EMAs and the supertrend a reload gave it. NIFTY's VWAP differs from a later
  reload on most bars, as it did before: the index bar is sent before the future's bar of the
  same stretch closes, so its VWAP is the one known then (a test holds the bar to what a reload
  gives at that moment). Left as it is.
- **For both places it runs** (item 125.1): the same work saved on either; on a server's
  slower cores the loop was further past its budget, and it holds every user's page.
- Looked at and left: the first frame's minutes (33 ms at a page's connect, now the smallest
  of these); the signals' history, the bank statement and the trades (8 to 10 ms each); the
  storage counts (seconds, but already beside the loop: the app answered in 1 ms meanwhile);
  the delete after a move (already a batch at a time, the loop free between); the log's
  errors while the link is down (some 300 lines on such a day, no time).

**Built:** `core:indicators/chart.py` (`LineRun`), `core:market/chart_bars.py`, `core:clock.py`,
`core:market/days.py`, `core:api/analysis.py`, `bullion:market/chain.py`; spec §13.3; plan.md,
Milestone E129.

### 130. The shares' tab, Equity, under NSE (29/12/2026)

**Asked:** does it make sense to rename shares to equity, and to house them in the NSE tabs?

**Decided with the owner:** the group Shares, with its one tab "NSE shares", goes. The tab is
"Equity", in the group NSE beside NIFTY. Only the dashboard's tab is renamed: the Trade page's
Shares view, the bank's filter and wording such as "Shares held" stay, as do the code, the tables
and the app's name (`shares`).

**The builder's calls:**
- The NSE label hides NIFTY and Equity together; the shares can no longer be hidden alone. An app
  with NSE and shares but no MCX has one group, which cannot be hidden.
- A browser that had the group Shares hidden shows the tab again.
- The browser's title says "TradeDisha · Equity", where it said the tab's id.

**Built:** `core/lib/tabs.ts`, `core/App.tsx`, `modules/shares/module.ts`; spec §11.2 and §32.3;
plan.md, Milestone E130.

### 131. Quicker trials of a change (29/12/2026)

**Asked:** would a home kept for testing, updated only where the code changed, be better than a
throwaway copy; and what else makes testing more efficient?

**Measured first:** `make try` has its page up in 2 to 6 s; the day files are cloned, not copied, and
nothing is built, so a kept home would save nothing. The wait was the replay: from the day's start at
10x, two hours of market take 12 minutes. `make check` takes 73 s.

**Decided with the owner:** the home stays a throwaway one. A replay can start from a time (left for
later in item 122), and a trial can have the live app's books.

**The builder's calls:**
- The hours before `FROM` are played, not skipped: a signal at 11:00 depends on the morning.
- A replay's books are the last daily backup from before its day, not today's with rows taken out:
  a trade or a holding that spans the day could not be wound back. So a day from before the first
  backup (27/12/2026) has none, and the script says from which day on there are.
- No login goes into a trial: every table a connector owns is emptied, by who owns it, not by name.
- Found on the way: a change to the Python code during a replay played the day again into the same
  database, so its signals were there twice (34 became 68). It now begins from a clean copy.
- Found on the way: a backup put back without the recorded file did not start. It does.
- Not built: a scripted walk through the page in a browser; to be decided.

**Built:** `scripts/try.sh`, `core:tools/copy_books.py`, `core:feed/replay.py`, `core:store/db.py`,
`core:store/backup.py`; spec §6.3 and §9.3; plan.md, Milestone E131.

### 132. A trial beside the live app, on its prices (29/12/2026)

**Asked:** can unreleased code be used with the live database, read only?

**Decided with the owner:** not on the live files themselves, as the app writes from its first second.
The owner's idea: the books are a copy, and the trial reads the live feed's recording, read only, as
the live app writes it. So it takes no second connection from the two Upstox allows, and has no login.
A change to the tables is no obstacle: it is made in the copy.

**The builder's calls:**
- It is a replay of today that goes on, so the new code works out the whole day's bias and signals.
- The books are the last backup's from before today, or today's signals and trades would be there
  twice. Trades made in the live app today are not in it.
- The shares are played in every trial, `LIVE=1` and `DAY=` alike (the owner; the builder had left them
  out, and the Equity tab was missing without a word). `REPLAY_SHARES=0` leaves them out for a quicker
  start: 28/12 is at 11:00 in 25 s in place of 48.
- A trial of recorded or live prices takes MCX's hours from the live app's `.env`.
- Prices are about a second behind, for what the live app streams; no headlines. After an outage the
  trial has the gap that the live app filled over REST, so its signals can differ.

**Built:** `core:feed/replay.py`, `core:store/ticks.py`, `core:market/session.py`, `scripts/try.sh`;
spec §6.3; plan.md, Milestone E132.

### 133. The Equity tab: what to build next, and the list ranked (29/12/2026)

**Asked:** ten features for the equities app in order of value to the trader; of them the owner
chose the movers list, lines on the chart, headlines and events for the open share and the tax
report, and added watchlists, a portfolio of what is held and its performance. They are items 133
to 139, built one after another.

**Decided with the owner:**
- The sector view is left out: the app has nothing that says which sector a share is in.
- Volume against a usual day's is scaled by the part of the session gone.
- **For this run only** the seven are built without stopping between them and without a commit:
  each is built, tested and tried, and the builder's assumptions are reported together at the end.

**This item, the list ranked:** by the day's move, the gap at the open, volume against a usual day's,
and nearness to the 52-week high or low, from a year of days kept for every listed share.

**The builder's calls:**
- The year's days are kept in the recorded file (`share_days`), so a restart asks for the days
  since. A history the broker restated is found by its last kept close and read afresh.
- Three requests at once and a second's pause: Upstox's limits as the builder knows them (50 a
  second, 500 a minute, 2,000 in 30 minutes) leave room for the list's quotes. Not checked against
  its documents from here.
- A usual day is the mean of the last 20 days the share traded on; a constant, not a parameter.
- The order is taken every five seconds, and a button turns it round. Within "Added by you" and
  "F&O stocks" apart, until the watchlists (item 135) give the list its chooser.
- A replay has no year, so only % change ranks there.

**Built:** `shares:store/days.py`, `shares:market/year.py`, `shares:market/part.py`,
`modules/shares/views.ts`, `ShareList.tsx`; spec §32.6; plan.md, Milestone E133.

### 134. Lines on the share chart (30/12/2026)

**Asked:** indicator lines on a share's chart (item 133's list).

**Decided with the owner:** the average price (VWAP) with the 9- and 21-minute moving averages on
the minute chart, the 20- and 50-day averages on the daily one, and the day before's high, low and
close marked across; the periods are parameters.

**The builder's calls:**
- The minute chart's averages are exponential, as NIFTY's are; the daily chart's are plain
  averages, which is what a "20-day average" usually means.
- The lines stop at the last closed minute: the minute in progress has no point.
- The average price is worked out from the minutes (close times volume), as NIFTY's is, not taken
  from the exchange's own figure, so the two can differ by a few paise.
- A switch, Lines, hides them; on by default.
- No supertrend on a share's chart.

**Built:** `shares:indicators/lines.py`, `shares:api/watch.py`, `shares:parameters.py`,
`core/components/PriceChart/PriceChart.tsx` (levels, line names), `SharesLive.tsx`; spec §32.7;
plan.md, Milestone E134.

### 135. Watchlists (30/12/2026)

**Asked:** the ability to create watchlists; as many as the trader wishes.

**The builder's calls** (the owner set only the number of lists):
- Watchlists take the place of "Added by you": the shares added so far become the first one, "My
  list". A share is streamed and recorded while any watchlist has it; off its last it leaves the
  list, unless it is an F&O stock, held or on order.
- An F&O stock can be put on a watchlist too, to keep the ones watched together.
- The list shows one thing at a time: every share, the F&O stocks, or one watchlist. The two
  groups one under the other are gone.
- No limit on the number of watchlists; the whole list still holds at most 1,200 shares.
- A watchlist's id can be given again after the newest one is deleted; a browser that remembered
  the deleted one then shows the new one.
- `share_picks` is left in the database, unread, as a shipped table is never dropped.

**Asked after trying it:** while making a watchlist, a shortlist that completes a company name
or symbol as it is typed, for correctness and ease.

**The builder's calls:** a new watchlist opens at once in the watchlists pane with a field for
its shares; any watchlist's count opens it the same way, with its shares and a cross on each.
The field lists the eight closest matches on NSE, symbol and company, and only one of them can
be picked (pointer, or arrows and Enter), so a name typed wrong adds nothing.

**Asked next:** each watchlist is a tab on the watchlists pane, showing its stocks' detail with
a one-click Buy and Sell.

**Decided with the owner:** the tabs are in the Equity menu's Watchlists pane (the share list on
the Equity tab keeps its chooser); one click on Buy or Sell opens the order's ticket, and places
nothing by itself.

**The builder's calls:** the pane is a wide drawer; a last tab, Manage lists, holds making,
renaming, ordering and deleting. A row shows price, change, open, high, low, previous close,
volume and the 52-week range. The share's name opens it on the Equity tab. The tab chosen is
remembered in the browser. An app without trades shows the rows without the buttons. Escape
closes the ticket and leaves the pane open.

**Built:** `shares:store/watchlists.py` (migration 004), `shares:market/part.py`,
`shares:api/shares.py`; `ShareList.tsx`, `Watchlists.tsx`, `SharePicker.tsx`, `WatchlistTabs.tsx`;
spec §32.8; plan.md,
Milestone E135.

### 136. Headlines and coming events for the open share (30/12/2026)

**Asked:** the open share's headlines and its coming events.

**Decided with the owner:** they show in the Share panel.

**The builder's calls:**
- "Coming events" are the dividends, bonuses, splits and the like the broker lists: it has no
  dates of results or board meetings. The past year's are shown under those to come.
- Asked for when the share changes, not on a timer; headlines are kept a quarter of an hour and
  events for the day. Six of each at the most.
- Core's Headlines panel is left as it is.

**Built:** `SharesMarket.headlines`, `.events`, `shares:api/shares.py`; `ShareNews.tsx`,
`useShareNews.ts`; spec §32.9; plan.md, Milestone E136.

### 137. The Equity menu and the portfolio (30/12/2026)

**Asked:** a portfolio: what the trader is holding right now.

**Decided with the owner:** an Equity item on the top bar with the equity panes, each a wide
drawer; the Trade page's Shares view stays as it is.

**The builder's calls:**
- The menu is the modules' own: the shares give Watchlists, the trades give Portfolio, and an app
  with trades but no shares has no such menu.
- The portfolio is what is kept from day to day (delivery and bought with borrowed money, in one
  table); intraday positions are counted in a line under it, not in the totals.
- Return is the net P&L (after the charges of selling now) on the cost; weight is by worth.
- A click on a symbol closes the pane and opens the share on the Equity tab. No buy or sell in
  the pane.
- The watchlists can be managed in two places: this menu and the list's own "Lists".

**Built:** `core/components/ModuleMenus/`, `core/lib/showInMarket.ts`, `FrontendModule.menus`;
`modules/trade/components/SharePortfolio/`, `modules/trade/lib/portfolio.ts`;
`modules/shares/components/WatchlistsDrawer/`; spec §11.5, §8.17; plan.md, Milestone E137.

### 138. Portfolio performance (30/12/2026)

**Asked:** the portfolio's performance.

**Decided with the owner:** shares only, against NIFTY 50; the record starts from the first
evening it runs, and nothing is rebuilt for earlier days.

**The builder's calls:**
- The return leaves out the timing of money: a day's purchases count from its start and its
  sales to its end. Charges count as a cost; dividends on their ex-date, before tax.
- It is the return of the shares themselves: borrowed money is shown and not taken off, and
  interest is not in it. Intraday shares and short sales are not part of it.
- The first evening is where the lines start, at nothing made.
- NIFTY's close arrives with the next day's candles, so the last evening's is shown as the one
  before until then. The index is a setting, `shares_benchmark`.
- A missed evening is written at the next start from the daily closes. Across a bonus the app
  was down for, the evenings before its ex-date are understated; a split is right.
- The chart is drawn by the page itself (an SVG), with the days as a table under it.

**Built:** `trade:shares/performance.py`, `trade:shares/portfolio.py`, migration 008,
`GET /share-book/performance`; `SharesMarket.close_on`, `.benchmark_on`;
`modules/trade/components/SharePerformance/`; spec §8.18, §32.5; plan.md, Milestone E138.

### 139. Tax and holding-period report (30/12/2026)

**Asked:** a tax and holding-period report for the shares.

**Decided with the owner:** the figures a return is filled in from, each sale in its group,
with a CSV; no tax owed is worked out.

**The builder's calls:**
- Intraday is every lot bought and sold the same day, whatever its product, with short sales and
  the exchange's buy-ins. Long-term is sold after the same date a year on.
- Shares a bonus gave cost nothing and are held from their allotment.
- The gain takes off every charge but the transaction tax, which is shown apart with the
  interest on borrowed money. That tax is worked out again from each order's stored rates.
- A short sale is in the year it was bought back.
- Dividends are in the year they are paid, with the tax held back. Cash for a part of a share
  and corrections by hand are listed under "Other".
- The year chooser offers the years with a sale or a company event, and the present one.
- The CSV is made by the page from the report's rows; the server has no file route.
- No exemption, set-off of losses or grandfathering is applied: the report classifies and adds
  up, and the return does the rest.

**Built:** `trade:shares/tax.py`, `GET /share-book/tax`, `charges.py:transaction_tax`;
`modules/trade/components/ShareTax/`, `lib/tax.ts`; spec §8.19, §11.5; plan.md, Milestone E139.

### 140. Past expiries in NIFTY's option chain (30/12/2026)

**Asked:** the option chain's expiry drop-down to have the previous expiry dates too, for analysis.

**Decided with the owner:** a past expiry shows in the same view as the current chain, with no
choice of a day or a time; what the app did not record is filled in from Upstox.

**The builder's calls:**
- The chain shown is the closing one of the expiry day, so only that is filled in, not the gaps
  earlier in the day. When this was built one expiry needed it (08/12/2026).
- Every expiry since the first recorded day is listed, not the last alone.
- To view only: no trade buttons, and the panel opens on the current expiry as ever.
- What is fetched is stored apart from the recorded minutes, which the research reads as what the
  app saw. It has no IV and no greeks, as Upstox's history has none.
- The chart button works for a past expiry whose week's chart was stored.
- `make try DAY=` copies the past expiries' chains and charts into its home, read only.

**Built:** `nse:market/past_chain.py`, `nse:store/past_chain.py`, `nse:api/past_chain.py`, table
`expiry_closes`, `ExpiredOptionSource` in core and Upstox; `modules/nse/usePastChain.ts`,
`ExpirySelect`; spec §18.5, §22.2; plan.md, Milestone E140.

### 141. The OI change measured from the right close (30/12/2026)

**Found** while building item 140: on a day the app started before the market opened and was not
started again, the option chain's OI change was measured from the close before last. On 29/12/2026
the 25400 call showed −43.2 lakh in place of about −15.5 lakh. Upstox moves its "previous" OI on to
the last close only between about 09:08 and 09:12. The bias and the signals do not read this figure.

**Decided with the owner:** fix it, by reading the opening OI again once the market opens.

**The builder's calls:**
- The settled figure from Upstox is used, not the last OI on the feed, which is about 0.5% off it.
- A past expiry recorded with the old figure is put right as it is read, from the OI the app
  recorded before that day's open; nothing stored is changed.

**Built:** `NseMarket._opening_oi_poll`, `nse:store/past_chain.py`; spec §5.3, §18.5; plan.md,
Milestone E141.

## Open

### 125.1. Performance: the stages still to build

From item 125 (28/12/2026). **The owner's rule (29/12/2026): each change is judged for both
places the app runs, this Mac and a cloud server,** and is built to serve both: nothing that helps
one at the other's cost, and no branch on where it runs (spec §2.4).

| What | On this Mac | On a server (2 slower cores, 2 GB, a network disk, a real link) |
|---|---|---|
| Compressed, kept files (built, item 125) | little: no link to cross | most of the first load: 868 kB to about 250 kB, and nothing at a reload |
| The start | 14 to 22 s to under 6 s | more: the same reading is slower there, and every deploy is a start |
| One drawing per screen refresh, rows that keep their object | the main gain in feel | the same gain (the browser's work), and frames come in bursts over a link |
| A smaller first frame | 1.4 MB to parse | more: sent again at every reconnect, which a link has more of |
| Work off the event loop | rare stalls | each stall is longer, and holds every user's page at once |
| Frames that send what changed | no gain | about 24 kB a second per page, compressed per page by the server |

The order: the start, then the page's feel, then the event loop, for this Mac; a server going
live moves the event loop to second. What a thread reads must come a piece at a time, never a
day at once: the server has 2 GB. Each stage is measured in both: `make bench` and the page here,
`make bench-docker` for the smallest server that still passes.
- **The start** is built (item 126); its time on the live app is to be read from the log at the
  next start, against the 6 s aimed for.
- **The page's feel** is built as far as measuring called for: frames applied once per screen
  refresh and rows that keep their object (item 127), the Trade page loaded apart (item 128).
  Measured on 29/12/2026 and left as they are:
  - *The chart kept across markets:* a tab switch takes 25 to 38 ms.
  - *The bias bar on a canvas:* with 375 stretches (NIFTY's day) a three-second pan placed them
    290 times and no screen refresh was late (10 ms at most between two, none over 17 ms).
  - *The first frame with the open tab's minutes alone:* the live app's first frame is 1.08 MB,
    of which the four contracts' minutes are 0.89 MB; the browser reads it in 2 ms and it comes
    33 ms after the socket opens. That 33 ms is the server putting it together on the event
    loop, so it goes to the event loop's stage below, as the minutes kept ready between minute
    closes, with no change to what a page is sent.
  - *What a page fetched kept, long lists drawn only where they show:* the Trade page and its
    views open in 4 to 17 ms; to look at again when a book has thousands of trades.
- **The event loop** is built as far as measuring called for (item 129): the work a tick sets
  off is about half what it was. To read after the next release, in NSE's hours: the loop's lag
  in Admin → Latency, against 10 to 24 ms (p95) on 28/12/2026. Left, each measured small: the
  first frame's minutes kept ready (33 ms at a page's connect), the signals' history in pages,
  the live signal's frame without its evidence, the log's errors while the link is down.
- **For a server:** the frames that send everything each time (`bullion`, the chains) sending
  what changed, once what each page costs the server is measured (`make bench-docker`).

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

### 115.1. Two files that must stay together

From item 115 (27/12/2026). The owner's live database was divided with `make split` on 27/12/2026
(plan.md, Milestone E115), and its books are backed up from then on. Nothing checks that two files
belong together, so a copy must take both.

### 118.1. The live database's first move, and the shares' saving

The live database (`data/live.sqlite`) still holds every day in SQLite. Its first move is by
hand, with the app stopped, after a safety copy: `make move-market-data`. From then on the app
moves each new day by itself. To report after the first live share day: what a day of
`share_ticks`, with its five levels, takes as a day file.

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
- the hourly backup on the live database, once it is divided (item 115);
- GIFT Nifty's move in the spot card before 09:15, which a replay cannot show (item 121);
- the service after a crash and after a login to the Mac, and a release in market hours (item 122);
- the updater as a launchd agent: that a request left in the home wakes it, and that it can fetch
  from GitHub there, where the login keychain may not answer (item 123).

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
  (a prune becomes a file removed, one index in place of two) and closed days in compressed
  Parquet, read through DuckDB: both built as item 118, which also made `bias_minutes` smaller.
  Still not built: the page's reports read from daily roll-up rows written at the day's end. A server database (Postgres) only when more than one process or machine must write.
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

### Another website reading by a plain GET

From item 109 (26/12/2026). An app only its own machine can reach takes its page from `localhost` or
a loopback address alone, and refuses another website's sockets and changes. A site that points its
own name at the machine can still read by a plain GET; closing that needs a list of the host names
the app answers to.
