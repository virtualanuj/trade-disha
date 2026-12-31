# TradeDisha — Enhancements

The companion to [intent.md](intent.md). Version 1 is what intent.md describes, designed in
[spec.md](spec.md) and built by [plan.md](plan.md). Every improvement asked for after it gets a
numbered item here, under "Requests": what was asked, what was decided (by the owner, and the
builder's own calls) and where it is built. intent.md is not edited for a request. Until the
owner merges an item into intent.md, intent.md and this file together are the requirements.

"Open" is what waits for a decision or for a look at a live market, some of it built and switched
off; "Bugs" is the defects known and not fixed, parked by the owner; "Deferred" is what was
considered and left for later, and is not built, the builder's own recommendations among it. An item
of these three is taken out when it is fixed, built or turned down.

The next request is **4**, and the next defect **D19**: a number is not used again.

## Requests

### 1. A failed upgrade goes back to the old release and its data

**Asked** (30/12/2026): how does the app deal with a failed upgrade, and what if the books have a
data migration? Take a backup of the data and release; if it fails, go back to the old release and
restore the database.

**Before.** The earlier release was started again without its data. After a change to the database
it refused to open it, and nothing ran. The backup taken before an upgrade held the books alone, and
the new release wrote over it within the hour.

**Decided** (spec §2.5; deploy.md, Part 5):

- Every switch sets the data aside first, with the app stopped: the books, the recorded file and the
  day files. A release that does not start is stopped, the data is put back and the earlier release
  runs again, whatever the migration did.
- The builder first proposed trying each release on a copy of the data while the live app ran, and
  comparing the rows a migration changed. The owner chose the simpler way above. A failed release so
  costs two to three minutes of the app, not its data.
- The builder's calls: the name each release already has (its time and commit) is what is gone back
  to, and git's `release-*` tags stay made by hand; after a change to the database the data from
  before is kept until the next release that starts, and `make rollback RESTORE=1` goes back to it,
  asking first; the page does not offer that, as one press would lose trades; a build that fails
  leaves no release folder.

**Built:** `deploy/mac/live.sh` (`set_aside`, `put_back`, `go_back`, `switch`, `restore`);
milestone 47.

### 2. The defects of version 1, one by one

**Asked** (30/12/2026): take up, one by one, the defects found while the documents were checked against
the code. They were listed in a file of their own, `future.md`.

**Decided:** in the file's order, each with its own tests and commit. The owner parked D7, D13 and
D18, and left D15 as it is: they are under "Bugs" below. When the rest was done (31/12/2026) the owner
had what remained in the file parked here, under "Open", "Bugs" and "Deferred", and the file deleted.

The owner had the statements of intent.md that D1, D2, D4 and D5 made untrue corrected in it
(31/12/2026); what the fixes add is here alone.

- **D1, a signal left waiting by a restart stayed "active" for ever** (spec §20.1; milestone 48). It
  is not on offer after a restart, as before, and the history now lists it as lapsed
  where it went on saying active. The builder's call: ending it, not offering it again for the rest
  of its time, since the next minute close issues a fresh one if the view still holds. The rows
  earlier runs left are ended by the same step at the next start.
- **D2, the tax report gave bonus shares a cost** (spec §30.8; milestone 49). In the report they now
  cost nothing, and the shares they came from carry the whole purchase, in a row of their own also
  when one order sells both. The holding spreads the cost over all of them, as before. The builder's
  call: the purchase's charges stay with the shares bought, as part of what buying them cost.
- **D17, a sale took bonus shares too early** (spec §30.1; milestone 50). Found with D2, and taken up
  after it. Bonus shares had the purchase date of the shares they came from, so they were sold before
  shares bought later that were in the account first. A sale now takes shares in the order they came
  into the account. This changes the profit the book shows for such a sale too, and never the total.
- **D4, a failed backup of the books was in the log alone** (spec §8.3; milestone 51). It is now an
  alert in Admin → Ops and in the number on the Admin button, until a backup is good. The builder's
  calls: it says how old the newest good backup is, which is what the failure can cost; books that may
  themselves be damaged have words of their own; and a database still in one file, which is never
  backed up, is an alert too.
- **D5, two sums in the share book left cash out** (spec §30.7, §30.2; milestone 52). The performance
  return now counts the money of a holding corrected by hand, and a dividend listed after its evening
  was written. And a part of a share is paid at the close from before the ex-date when its bonus or
  split is listed late. The builder's calls: an evening once written stays, and what comes after it
  is in the next one; a correction's cash is money put in or taken out, not a dividend, and its
  profit is realised, so the figures add up with the bank's. Found with it and put right too: shares bought and corrected on one
  day had read as a gain of their whole worth.
- **D6, the research tool's `fit` always stopped with an error** (spec §20.3; milestone 53). It reads
  NIFTY's bias parameters where they are stored now. The two faults beside it are put right too: the
  count that "could not be scored" is of the days asked for, and the instrument files are found beside
  the database given. The builder's calls: `score`, which had the second fault as well, finds them the
  same way, so a live day can be scored without copying files first; and `fit` prints how often its
  threshold and the app's are reached, since they cannot always be made equal.
- **D8, a replay without the day's instrument file used made-up contracts** (spec §6.3; milestone
  54). The page and the log now say that the day's contracts are not known, NIFTY's index is
  replayed without options, a future or signals, and no made-up share is listed. The builder's
  calls: a recording is taken for a synthetic one only when made-up contracts ticked in it; and a
  day with its file but no index tick keeps its own contracts, and picks its strikes by an earlier
  price. Found with it and put right too: a synthetic day replayed on a later day had that day's
  contracts, so once its expiry had passed its options had no prices.
- **D9, the opening OI of strikes that enter late was asked for once** (spec §5.3, §18.1; milestone
  55). When that read failed, their OI change was counted from the first tick for the rest of the day.
  It is now tried again every 5 seconds until it comes. Found with it and put right too: strikes that
  entered while the login had gone were not asked for at all, and the chain did not say so; it says so
  now, and they are read once there is a login. The builder's call: the poll that reads the opening OI
  at 09:15 does it, for every chain at once, so there is one way of asking again.
- **D10, a signal on an option past its expiry was not refused** (spec §20.1, §28.1; milestone 56). It
  happened on 18/11/2026: a session left running overnight signalled the put that had expired the day
  before, and a paper trade was opened in it at ₹0.05. Neither can happen now: no signal fires on an
  expired option, with the reason under the signal card, and no paper trade opens in an expired
  contract, from a signal or by hand, on any market. The builder's call: this holds on the synthetic
  feed too, where hours are not kept. How such a session comes about is a defect of its own, D18, under "Bugs" below.
- **D11, `make try` did not know a list of apps** (spec §2.1, §2.2; milestone 57). With `APP=nse,bullion` a
  replayed day, or today beside the live app, had empty MCX tabs, and the list's own settings file was
  not found. Both work now, whatever the order the apps are typed in. The builder's call: an app that
  cannot run is refused with the reason before anything is made for the trial.
- **D12, a rollback from the page failed after the app was changed** (spec §2.6; milestone 58). It looked
  in the earlier release for the app that runs now. It now goes back to the app that release last ran, as
  `make rollback` did. Found with it and put right too: where the earlier release held both apps, the page
  went back to the wrong one without a word. The builder's call: `make rollback TO=<release>` keeps the app
  that runs, as before, where that release has it.
- **D14, the smaller faults** (milestone 59), fourteen of fifteen. The builder's calls:
  - The log's "Future exception was never retrieved" was traced: uvloop does not end a name lookup when the
    connect it was for times out, and each such lookup then failed by itself. That one error is left out of
    the log, as the connection that failed is in it already (spec §12.1).
  - cTrader's refusal was certain after all: its login read as valid until the token's date. It has a chip
    beside Admin (spec §14.1).
  - A changed holiday file is looked at every half minute; one that cannot be read changes nothing (spec §4.1).
  - A re-arm distance has to be below the setup threshold, as both signal rules run, one of them in shadow. No
    version saved in the live home has one (spec §20.1).
  - A trial of the NSE app now goes on until MCX's close, as that app does live (spec §2.1).
  - Left, under "Bugs" below: a synthetic recording among live ones. The two share the index's key,
    so they are mixed before any replay.
- **D16, the updater of a second live home acted on the first one's app** (spec §2.6; milestone 60). It was
  told its home and not its service's name. It is told both now. Nothing changes for a Mac with one live
  home, whose updater need not be installed again.

### 3. The live app by a friendly name, set up as a server is

**Asked** (31/12/2026): a reverse proxy on the Mac, identical to the one planned for the cloud server,
to open the live app by a friendly name in place of `localhost:8000`, on the Mac and on the phone over the
home Wi-Fi; and how to go back if it does not work.

**Decided** (deploy.md, Parts 3 and 5): `https://tradedisha.local`, with the Mac keeping its own name, and
the sign-in turned on, which it was not. The builder's calls:

- One Caddyfile does for the Mac and a server: the certificate follows from the name.
- The name is announced by a small service of its own, which follows the Mac's address and passes over a
  VPN's, so neither the Mac nor the router is set up for it.
- The proxy is not installed in front of an app that asks for no sign-in, as anyone on the network could
  then use it.
- It is apart from the app and its releases: taking it out is one command and no restart, and
  `http://127.0.0.1:8000` works all the while.

**Tried** (01/01/2027), in a throwaway home: from the Mac all of it works, with a VPN on too. The phone
found the name only now and then, so the owner goes on with the Mac alone; the phone is under "Open" below.

**Built:** `deploy/proxy/Caddyfile`, `deploy/mac/proxy.sh`, `deploy/mac/announce.sh`; milestone 61.

## Open

### Performance: the stages still to build

Each change is judged for both places the app runs, the owner's Mac and a cloud server, and is
built to serve both: nothing that helps one at the other's cost, and no branch on where it runs
(spec §2.4). What a thread reads must come a piece at a time, never a day at once: a small
server has 1 to 2 GB. Each stage is measured in both: `make bench` and the page on the Mac,
`make bench-docker` for the smallest server that still passes (spec §12.6).

Built: compressed, kept files; the quick start; frames applied once per screen refresh and rows
that keep their object; the Trade page loaded apart; less work for each tick (spec §12.3, §12.4).

Still to read on the live app:

- the start's time in the log, against the 6 s aimed for;
- the event loop's lag in Admin → Latency in NSE's hours, against 10 to 24 ms (p95) before the
  tick work was reduced.

Measured small and left, to look at again when the numbers change:

- the first frame's minutes kept ready between minute closes (33 ms on the event loop when a page
  connects; the frame is about 1.1 MB, of which the four contracts' minutes are 0.9 MB);
- the signals' history in pages, the live signal's frame without its evidence, the log's errors
  while the link is down;
- what a page fetched kept, and long lists drawn only where they show (the Trade page opens in 4
  to 17 ms; worth another look when a book has thousands of trades);
- the chart kept across markets (a tab switch takes 25 to 38 ms) and the bias bar on a canvas
  (no late screen refresh with a whole day's 375 stretches).

For a server: the frames that send everything each time (`bullion`, the chains) sending only what
changed, about 24 kB a second per page, once what each page costs the server is measured.

### Which world price the metals' view reads

`world_metal` reads the spot price; `bullion.world_price` can make it the world future (spec
§23.4), whose trades matched COMEX's where spot sat about 0.4 % lower. To decide: after about five
recorded days, compare the vote on each.

The import duty in the card's comparison (`bullion.import_duty_pct`, 15 %: 10 % customs duty and
5 % AIDC) is from press reports, for the owner to confirm.

### Time decay and the greeks in NIFTY's signals

Built and switched off: `signal.max_decay_pct` and `signal.level_greeks` (spec §20.5). Over 26
replayed days neither earned its place: the decay limit was worse in the second half, and one day
gave all the levels' gain. Of the six expiry days among them, where decay matters most, only one
was recorded live. To decide: try both again once more expiry days have been recorded.

`iv_change` is off too. Switching it on is for a replay with `nse:tools/score.py` to argue.

### The auction for a short sale nobody sold back

The rule (spec §30.3) is from brokers' pages, not from NSE's or NSE Clearing's own text: the
highest price since the sale, or 20 % above the auction day's close, and a penalty of 0.05 %. To
check against NSE's own text; both figures are parameters (`trade.share_auction`,
`trade.share_charges`).

### What the analysis of signal accuracy recommends

From [research.md](research.md), Part 2. The threshold and silver's levels are the defaults already;
none of the others is applied, and each is the owner's to decide:

- NIFTY: keep the threshold at 0.65, stop new signals at 13:00, take none on the day before
  expiry.
- MCX: take no gold signal, leave silver's levels, pass over a strength of 0.80 and over, try a
  last signal time of 20:00, and list the US releases.

The upper limit that would pass over the strongest readings exists (`bias.entry_ceiling`,
`bullion.entry_ceiling`) and is 1.0, no limit, in both markets until the owner sets one.

### Two files that must stay together

The database is two files, the books and the recorded data (spec §8.1), and its earlier days are
day files beside them (spec §8.4). Nothing checks that they belong together, so a copy must take
all of them. The builder recommends one check at the start, so that a copy that misses one says so.

### Which delta sets a waiting signal's levels

With ATR levels the target and stop follow the price with the delta the signal fired with; on expiry
day, with the option's current delta. The code's own comments say the current one for both, and the
documents describe what it does. For the owner to choose.

### The live app by name on the phone

On the owner's Wi-Fi the phone's lookups of `tradedisha.local` mostly do not reach the Mac, though the phone
opens the Mac by its address and answers when asked directly. The router is the likely cause: another
device's messages to the whole network were lost in the same way. HTTPS, the sign-in and moving prices were
not seen on the phone. The ways on: the router's settings (client isolation, IGMP snooping), or a domain of
the owner's own pointed at the Mac, which the builder recommends, as it needs no certificate on the phone and
can move to a server (deploy.md, Part 5).

### Still to be seen live

Not yet watched in the running app on a live market, or on a real server (spec §34 has the fallback
for those of the market):

- the full and NSE apps' live figures: `make bench-attach` in market hours;
- Refresh on the expiry week's chart, pressed on the live feed;
- shares: orders in the opening and the closing auction; fills, charges, interest and pledge fees
  beside a real contract note; a company event on a share held on its ex-date; a share locked at its
  circuit limit;
- the opening OI read again at 09:15: an "opening OI of NIFTY" line in the log just after the
  open (spec §5.3);
- a past expiry's closing chain fetched from Upstox by the running app (spec §17.5);
- the sign-in on a real server, and the app behind a proxy or Tailscale;
- the disclaimer's wording read by a lawyer, before anyone else relies on the app;
- GIFT Nifty's move in the spot card before 09:15, which a replay cannot show;
- the service after a crash and after a login to the Mac.

## Bugs

### D7. Intraday and margin orders for shares can be refused all evening

Parked by the owner on 30/12/2026. The code says so; it was not seen to happen.

The broker's two lists of margins are read at the start, and again only with the circuit limits, which
are not asked for while the market is shut (`shares:market/part.py:_quote_poll`). If both reads fail
when the app is started in the evening, an intraday or margin-funded order for the next day is refused
until the pre-open. Orders for delivery are not touched. Until it is fixed, starting the app again
reads the lists again.

*Fix:* ask again every few minutes until the lists are there, whatever the hour.

### D13. A share that takes a new symbol cannot be taken off a watchlist

Parked by the owner on 31/12/2026. The code says so; it was not seen to happen.

A watchlist keeps the share's symbol and its key. When the company changes its symbol and keeps its
ISIN, the page shows today's symbol and the removal looks for that one, so no row goes
(`shares:market/part.py:unwatch_on`, `shares:store/watchlists.py:remove`). The share then stops
streaming until the next start, though it is still on the list. Until it is fixed, deleting the
whole watchlist and making it again takes the share off.

*Fix:* remove by the row's own symbol or key, and bring the stored symbol up to date at the start.

### D14. A synthetic recording in the folder of a live one

The code says so; no such day is kept in the live home. It replays on the real contracts where that folder has the day's
instrument file (`nse:market/part.py:_load_instruments`, the shares' the same), so its options have no
prices. The two recordings share the index's key, so they are mixed already when that happens.

*Fix:* none is worth it. Keep the synthetic feed's database apart (`TRADEDISHA_DB_PATH`).

### D15. Memory and database left apart by a write that fails

Left as it is by the owner on 31/12/2026.

The code says so; it is not on any ordinary path. A signal is taken out of memory before its end is written (both
engines' `_end`), so a write that fails leaves the two apart until a restart. A hint's row is
written before its trade's, so while the trade's row cannot be written a hint row is added at every
pass. The rule everywhere else is to write first and adopt after (spec §31).

### D18. A session left running overnight still gives signals after its login has ended

Parked by the owner on 31/12/2026. The code says so; what came of it was seen once, on 18/11/2026.

The daily login ends at 03:30, and a socket that is open then stays open. The next morning, until
somebody logs in, the feed counts as live (`nse:market/part.py:live` asks for a connection and a fresh
tick, not for a login), so signals fire and paper trades open on the day before's session, where the
design says that neither happens (spec §4). That session also takes an expiry day for an ordinary one
when it began the day before: its signal hours, weights and levels are then not the expiry day's. An
option past its expiry is refused. On the Analytics Token the app starts each day itself, so this is the
daily login's alone. Until it is fixed, log in before the market opens, or use the Analytics Token.

*Fix:* count the feed as not live while the login is not valid, or the session is an earlier day's.

### Suspected and not confirmed

- Whether USD/INR still counts as fresh after its market shuts at 17:00.
- Whether cTrader credentials saved while a token refresh is on its way can be overwritten by it.
- One refusal (401) marks the Analytics Token as refused until a test in Admin → Upstox passes
  (`upstox:auth.py:mark_expired`). Whether Upstox ever answers 401 for another reason is not known.

### Texts and comments that are wrong

What the trader reads:

- **Config → bullion**: "Bullion has no option chain, so its bias rests mostly on trend"
  (`bullion:parameters.py`). MCX options are a group of its bias.
- **Config → NSE**: the help of `weights.expiry_oi_weight_factor` says that trend and premium take
  the OI group's share on expiry day; the macro group does too.
- **A gold or silver signal's tooltip** names "the contract set in Config, Bullion"
  (`frontend/src/modules/trade/components/SignalActions/SignalActions.tsx`). There is no such
  setting.
- **Config → bullion**: the help of `event_block_trades` says that it refuses trades opened by hand;
  it refuses a signal's trade too. And `config/bullion/us-events.txt` gives the end of bullion's
  signal hours as 22:45; it is 23:00, or 23:25 when MCX closes at 23:55.
- **A trade's chart** with no ticks sends the trader to "Data, Delete ticks"
  (`frontend/src/modules/trade/components/TradeChart/TradeChart.tsx`); it is Admin → Storage.
- **The trades summary** says R is "from fill to stop"; it is measured from the stop the trade
  opened with.
- **The last-signal times** (NIFTY's 15:30, bullion's 23:55) fall after the end of intraday trading,
  so they limit only trades opened by hand. Their help does not say so.

What a developer reads (no effect on what the app does):

- `core:engine/bias_common.py` and `core:engine/signal_common.py` name files that are each market's
  own (`nse:engine/bias.py`, `bullion:engine/signals.py`).
- `bullion:engine/signals.py` (levels as a percentage), `bullion:engine/bias.py` (no world price)
  and `bullion:indicators/futures.py` (no option chain) describe less than there is.
- `core:apps.py`, `core:modules.py`, `core:parameters/model.py` and
  `frontend/src/core/lib/modules.ts` leave the shares out of the markets; `macro:config.py` and
  `macro:module.py` say that macro is in every app.
- `core:main.py` and `core:app_state.py` say that every installed connector is opened; only the
  app's are.
- `core:clock.py` says that `epoch_ms_now` is only for latency; `core:engine/evidence.py` and
  `core:api/schemas.py` speak of US rows and hops.
- `macro:indicators/votes.py` points to a file of the bullion package as its own;
  `nse:research/stats.py` says that NIFTY is judged after the close.
- `trade:trades.py` and `trade:api/trades.py` speak of choosing a metal's mini; `trade:hints.py`
  gives the square-off as 15:35.
- On the page, `frontend/src/core/lib/frameBatch.ts` speaks of a signal's sound, and comments in
  `frontend/src/core/lib/panels.ts`, `frontend/src/core/components/Live/Live.tsx` and
  `frontend/src/core/components/Drawer/Drawer.tsx` of panels closed and a Data view.

Code that nothing uses: `AppDeclaration.bindings` (the settings decide, not the app:
`core:apps.py`); `NOT_TAKEN_MS` in `core:updates.py`; the headlines' and the chain's summaries for a
minimised panel, which is never drawn; the retired parameter names that `bullion:parameters.py`
still accepts; the table `share_picks`.

## Deferred

### A cloud server

The app does not know where it runs (spec §2.4), people can sign in (spec §9.6) and
[deploy.md](deploy.md), Part 3, has the steps to set up a server by hand; none has been set up. A
script would add the machine itself, a copy of the database before a migration, and the backups' copy
elsewhere.

### Strike ladder (ATM ±3)

Signals that recommend, and score, options from three strikes in the money to three out of the
money instead of the ATM strike alone. Analysed in [research.md](research.md), Part 3
(complexity, performance and data needs); nothing is built.

### Signals for shares

Shares are traded by hand. Signals for them are work of their own; every share on the list is
recorded meanwhile (`share_ticks`).

### Chart zoom buttons

Zoom-in and zoom-out buttons on the charts
(`frontend/src/core/components/PriceChart/PriceChart.tsx`, lightweight-charts). A "reset" or "fit
the day" button alongside is worth considering when this is picked up.

### More evidence for gold and silver

Daily candles with OI (multi-day levels, a volatility-sized target and stop); a volatility gauge
to size targets and stops, once bullion signals are scored; a wider reading of the dollar in US
hours; a copper price for silver. COMEX's own feed is paid (CME) and not planned; Coinbase's
futures are read instead (spec §23.4).

### Signal alternatives not chosen

Kept for when the shadow scorecard (spec §20.3, §20.4) is read: order flow as an evidence
group of its own in NIFTY's bias (it would still fire only at the minute close, and averaging
dilutes it);
tuning persistence and thresholds on the existing inputs (fewer false signals only by making
them later). Also left out: the 30-level order book.

### NSE gold and silver ETFs

Gold BeES and Silver BeES as an NSE display of their own.

### Another website reading by a plain GET

An app only its own machine can reach takes its page from `localhost` or a loopback address
alone, and refuses another website's sockets and changes (spec §9.7). A site that points its own
name at the machine can still read by a plain GET; closing that needs a list of the host names
the app answers to.

### Where version 1 does less than was asked

The requirements once said more than the app does. intent.md now says what is built; these are the
differences, for the owner to accept or to ask for.

- **Waking from sleep.** Asked: live prices within a couple of seconds. Built: within about a
  minute. A socket that died while the computer slept is noticed only by the library's own ping (20
  seconds, and 20 more to give up), as `upstox:feed/client.py` sets none of its own. *To do:* notice
  the jump in the clock, or a silence in market hours, and connect again at once.
- **A start after the open.** Asked: the whole view is valid at once. Built: the chart and the price
  trend are; the votes that compare the chain, open interest or order flow over minutes gather them
  again, as the chain's history is in memory alone. *To do:* read it back from the recorded chain
  minutes.
- **A gap in the shares' feed.** Missed minutes are fetched for the share that is open, and for
  another when it is opened; not for the whole list.
- **A share in doubt after a company event.** Asked: a sale by hand is taken and waits. Built: it is
  refused until the doubt is cleared.
- **Scores for every recommendation.** Only NIFTY's are followed live after they fire. A metal's are
  worked out afterwards by the research tool.

### Recommendations for the signals

In the order they would tell the trader most, after deciding on what is already measured (under "Open"
above, "What the analysis of signal accuracy recommends"). The measurements are in
[research.md](research.md), Part 2.

1. **Score gold's and silver's signals live**, tick by tick as NIFTY's are, in place of the research
   report's 1-minute bars.
2. **Let `nse:tools/score.py` replay the other markets too**, so that a trial is judged on the bias
   the live app has: today it leaves the macro votes out.
3. **Read the premium factors at the true ATM strike**, not at the chain's centre, which can be one
   strike off.
4. **Small additions the research asked for**: no signal on the day before expiry as a parameter; a
   switch for gold's signals alone; group weights for each metal; a time stop; a gate against
   chasing a move already made; the option's price kept at the end of the horizon; 1-minute candles
   of the spot prices.

### Recommendations for the shares and the running of the app

- **MCX's closing time**, 23:30 or 23:55, worked out from the US daylight saving dates in place of a
  setting changed by hand twice a year.
- **The hours a release asks about**: `/api/up` counts NSE as shut from 15:30, while options trade
  until 15:45 and the shares' closing session runs to 16:00. A release at 15:35 asks nothing.
- **A benchmark stretch with shares in it**: today's recording has none, so the shares app's figures
  say little (spec §12.6).
- **A copy of the backups off this Mac.** They are on the same disk as the books.
- **`make` targets** for the live app's restart and removal, which `deploy/mac/live.sh` has and the
  Makefile does not.

### Recommendations for the code

Each when its part is next changed for a feature, not before.

- **The settlement out of `PaperTradeManager`**, in the shape of the shares' `LoanDesk`; the share
  book's sessions and read-only views likewise.
- **One signal lifecycle for NIFTY and the metals**: the two engines share how a signal ends,
  expires and is re-armed. D15 is in both, and D10 would be asked in one place, which is the
  argument for it.
- **One reconnecting socket on the page**: `MarketSocket`, `OwnSocket` and `RawFeedSocket` each have
  their own.
- **The largest components split**: `TradeLog` (926 lines), `TradeChart`, `OptionWeek`, `ShareBook`,
  `ConfigDrawer`; one hook for sending a form, one shell for the tickets, one helper for IST in
  place of three offsets.
- **Focus in drawers and tickets**: moved in, kept in, and put back on closing.
- **A transaction where one is meant**: `nse:tools/score.py` and `nse:research/rebuild.py` use
  `with` on a connection that opens none.
- **A narrow protocol for what `trade` is given**, so that "no network" is checked beyond its
  imports; and the rest of NIFTY's paper-trade tests moved to `trade`.
- **An index on a recorded table that already has rows** cannot be added by a migration. None needs
  it yet.
- **A test that holds dd.md against the schemas**: nothing says when a new table or column is
  missing from it.
- **The citation test** reads no SQL and no configuration file, so a wrong section number there is
  not caught.
