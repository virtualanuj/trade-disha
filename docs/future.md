# TradeDisha — Recommendations for later

What the builder found while the documents were checked against the code, and what is worth doing
next. Nothing here is built, and nothing here is a requirement: those are in [intent.md](intent.md),
and requests after version 1 in [enhancements.md](enhancements.md). An item is taken out when it is
fixed, built or turned down.

Each defect says what the trader sees, where it is in the code, and what would put it right.
"Reproduced" means it was seen to happen; "read" means the code says so and it was not run.

## 1. Defects

None of them places an order or loses a recorded tick, and only D5's second part touches the paper
bank, by the price of a part of a share. The first six are the ones to fix first.

### D1. A signal that was waiting when the app stopped stays "active" for ever

*Reproduced.* The signal engines start with nothing active (`nse:engine/signals.py`,
`bullion:engine/signals.py`), and nothing reads back or ends the rows of the run before. The live
database has 99 such rows, nearly all long over and the oldest from 16/11/2026. The signal history shows them as active, and
any count by status is off by them.

*Fix:* at the start, end every stored signal still active (or take up one whose time has not run
out), and close the old rows once. Test it by a restart with a signal waiting.

### D2. The tax report gives bonus shares a cost

*Reproduced.* The report's own words are that bonus shares "cost nothing"
(`frontend/src/modules/trade/components/ShareTax/ShareTax.tsx`, `trade:shares/tax.py`), but
`trade:shares/actions.py:rescale` spreads the purchase's cost over the old and the bonus shares, and
the report uses that. Ten shares bought at ₹1,000 with a 1:1 bonus, sold apart, show costs of ₹5,000
and ₹5,000 in place of ₹10,000 and nothing. The total gain is right; it lands in the wrong group
when one lot is long-term and the other short-term.

The same report also joins a bonus lot to its parent when one order sells both, because
`trade:shares/ledger.py:_joined` does not look at the event: one row, not marked as a bonus, held
from the purchase's date.

*Fix:* both together, with a test on lots made by `rescale`; today's test makes a lot at price 0 by
hand, which the app never does. Then spec §30.8.

### D3. A release that changes the database and then fails leaves nothing running

*Read.* `deploy/mac/live.sh` puts the earlier release back when the new one does not come up. If the
new one had already added its tables, the earlier build refuses the database (`core:store/db.py`),
so the live app stays down until someone acts. The Upgrade button in Admin → App takes the same
path. The books were backed up just before, and nothing is lost.

*Fix:* compare the database's version before going back; if it moved, put the backup's books back or
say plainly what to do. Until then, an upgrade that changes tables is best made while the markets
are shut.

### D4. A backup of the books that fails says so in the log alone

*Read.* `core:store/backup.py` logs the failure and tries again an hour later. A failed move of the
day's market data raises an alert in Admin → Ops (`core:main.py`); a failed backup does not, so
backups can stop without the trader knowing.

*Fix:* an Ops alert of its own, cleared by the next good backup.

### D5. Two sums in the share book leave cash out

*Reproduced.*

- **The performance return** (`trade:shares/portfolio.py`) leaves out the cash of a correction made
  by hand, and a dividend listed after its evening was written. A holding corrected to nothing with
  its full value received in cash reads as −80 %, though the bank lost only the charges.
- **Cash for a part of a share** (`trade:shares/events.py`) is too low when a bonus or split is
  listed after its ex-date: the last close is divided by the ratio though it is already the new
  price. In a 1:2 bonus, half a share pays ₹200 in place of ₹300.

*Fix:* count that cash on the evening it arrives; take the close from before the ex-date. Then spec
§30.7 and §30.2.

### D6. The research tool's `fit` command always stops with an error

*Reproduced.* `nse:tools/research.py:_app_bias_params` reads the bias parameters where they were
before the sections; they are under `nse`. No test runs the command.

*Fix:* read them through the section, and test the command. In the same tool, the count of signals
that "could not be scored" ignores `--from` and `--to`, and the instrument files are looked for in
the settings' data folder, not beside the `--db` given (research.md, section 1.9, has the way round
it).

### D7. Intraday and margin orders for shares can be refused all evening

*Read.* The lists of margins are read at the start, and again only with the poll of the circuit
limits, which rests while the market is shut (`shares:market/part.py:_quote_poll`). After an evening
start whose read failed, an intraday or margin-funded order for the next day is refused until the
pre-open.

*Fix:* ask again every few minutes until the lists are there, whatever the hour.

### D8. A replay without the day's instrument file uses made-up contracts

*Reproduced with `nse:tools/score.py`: "no signals", without a warning.*
`shares:market/part.py:_instruments` and `nse:market/part.py:_load_instruments` fall through to the
generated instruments without a word, so recorded ticks would play against the wrong contracts.
NIFTY's does the same when the day has no first tick of its spot. A replay of a synthetic recording
needs that path; a live day's does not.

*Fix:* say so in the log and on the page, and list no made-up share for a live recording.

### D9. The OI of strikes that enter late is not asked for again

*Read.* When the chain moves its centre, the opening OI of the new strikes is read once
(`nse:market/part.py:_baseline_new_strikes`). If that read fails after the open, their OI change is
measured from the first tick seen and the chain reads "partial" for the rest of the day.

*Fix:* let the poll that reads the opening OI at 09:15 cover them too.

### D10. A signal on an option past its expiry is not refused

*Read; seen once, on 18/11/2026.* Nothing in the gates of `nse:engine/signals.py` looks at the
expiry, so a session that is not replaced overnight could recommend yesterday's contract.

*Fix:* a gate that refuses it.

### D11. `make try` with a list of apps

*Read.* `scripts/try.sh` replays bullion only when the app is exactly `full`, so `make try
APP=nse,bullion DAY=...` has an empty MCX tab; and it looks for the list's settings file by its name
with commas, where the file is named with hyphens.

*Fix:* ask whether the app's list holds bullion, and make the file's name as the app does.

### D12. A rollback asked from the page after the app was changed

*Read.* After `make release APP=nse` over a full release, Admin → App offers a rollback
(`deploy/mac/updates.py`), but `deploy/mac/live.sh` looks for the earlier release's bundle of the
app that runs now, does not find it, and fails. Nothing breaks: `make rollback` without `TO=` works.

*Fix:* record and use the earlier bundle's own path in both.

### D13. A share that takes a new symbol cannot be taken off a watchlist

*Read.* A watchlist keeps the share's symbol and its key. When the company changes its symbol and
keeps its ISIN, the page shows today's symbol and the removal looks for that one, so no row goes
(`shares:market/part.py:unwatch_on`, `shares:store/watchlists.py:remove`). The share then stops
streaming until the next start, though it is still on the list.

*Fix:* remove by the row's own symbol or key, and bring the stored symbol up to date at the start.

### D14. Smaller faults

- **A NIFTY window of 60 minutes** silences its vote. The Config drawer accepts up to 60 for
  `oi.maxpain_drift_minutes`, `premium.premium_roc_minutes`, `premium.iv_change_minutes` and
  `premium.confirmation_minutes`, but each needs one minute more than its window and the chain keeps
  60 (`nse:market/chain.py`), so at 60 the vote reads "warming" for ever. 59 works; the defaults are
  15 and 5.
- **A build that fails** leaves an empty release folder, which counts among the six kept
  (`deploy/mac/live.sh`).
- **On an MCX tab** the disabled Levels and Close buttons say "Feed not live", where the market's
  own words are "Bullion prices not live"
  (`frontend/src/modules/trade/components/OpenTrades/OpenTrades.tsx`).
- **The Config drawer** always says that a save applies from the next minute close. That is so for
  the bias and the signals. The paper trades, the bank, the chain's width, the headlines' interval
  and the shares' settings apply at once, and the move time within five minutes.
- **The Live Feeds drawer** leaves out a share's three auction fields
  (`core:api/schemas.py:RawTickOut`), though it says it shows every field.
- **A re-arm distance** (`bias.rearm_hysteresis`) set at or above the threshold blocks a side until
  the other one fires; the check on a save allows it. It is off by default.
- **The hand-kept holiday files** are read once and kept until the broker's list changes
  (`core:market/days.py`), so a holiday added to one during the day waits for a restart. And a line
  that changes only the closing time overrides the broker's without a word in the log.
- **Storage**, on a database not yet divided, shows all of it as the books
  (`core:store/disk_use.py`).
- **cTrader**, when it refuses a token before its end date, shows it in the drawer alone; nothing
  beside Admin says so. Not certain.
- **A share on the list only because it is held** is reported as added by hand
  (`shares:api/shares.py`).
- **A small loss** reads "0.0 R" in a trade's detail, without its sign.
- **The log** fills with "Future exception was never retrieved" while the network is down (305 lines
  in the live log). Not traced.

### D15. Memory and database left apart by a write that fails

*Read; not on any ordinary path.* A signal is taken out of memory before its end is written (both
engines' `_end`), so a write that fails leaves the two apart until a restart. A hint's row is
written before its trade's, so while the trade's row cannot be written a hint row is added at every
pass. The rule everywhere else is to write first and adopt after (spec §31).

### Suspected and not confirmed

- Whether USD/INR still counts as fresh after its market shuts at 17:00.
- Whether cTrader credentials saved while a token refresh is on its way can be overwritten by it.
- One refusal (401) marks the Analytics Token as refused until a test in Admin → Upstox passes
  (`upstox:auth.py:mark_expired`). Whether Upstox ever answers 401 for another reason is not known.

## 2. Where version 1 does less than was asked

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
- **The tax report's bonus shares** and **the performance return**: D2 and D5 above.

## 3. Texts and comments that are wrong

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

## 4. Recommendations

### For the signals

In the order they would tell the trader most. The measurements are in [research.md](research.md),
Part 2.

1. **Decide on what is already measured**: the parameters exist, and only need setting (see "What
   the analysis of signal accuracy recommends" in enhancements.md).
2. **Score gold's and silver's signals live**, tick by tick as NIFTY's are, in place of the research
   report's 1-minute bars.
3. **Let `nse:tools/score.py` replay the other markets too**, so that a trial is judged on the bias
   the live app has: today it leaves the macro votes out.
4. **Read the premium factors at the true ATM strike**, not at the chain's centre, which can be one
   strike off.
5. **Small additions the research asked for**: no signal on the day before expiry as a parameter; a
   switch for gold's signals alone; group weights for each metal; a time stop; a gate against
   chasing a move already made; the option's price kept at the end of the horizon; 1-minute candles
   of the spot prices.

### For the shares

- **MCX's closing time**, 23:30 or 23:55, worked out from the US daylight saving dates in place of a
  setting changed by hand twice a year.
- **The hours a release asks about**: `/api/up` counts NSE as shut from 15:30, while options trade
  until 15:45 and the shares' closing session runs to 16:00. A release at 15:35 asks nothing.
- **A benchmark stretch with shares in it**: today's recording has none, so the shares app's figures
  say little (spec §12.6).

### For the running of the app

- **One check that the database's files belong together** (the books, the recorded data, the day
  files), so that a copy that misses one says so at the start.
- **A copy of the backups off this Mac.** They are on the same disk as the books.
- **If a cloud server is wanted**: deploy.md, Part 3, has the steps to do by hand. A script would
  add the machine itself, a copy of the database before a migration, and the backups' copy
  elsewhere.
- **`make` targets** for the live app's restart and removal, which `deploy/mac/live.sh` has and the
  Makefile does not.

### For the code

Each when its part is next changed for a feature, not before.

- **The settlement out of `PaperTradeManager`**, in the shape of the shares' `LoanDesk`; the share
  book's sessions and read-only views likewise.
- **One signal lifecycle for NIFTY and the metals**: the two engines share how a signal ends,
  expires and is re-armed. D1 and D15 are in both, and D10 would be asked in one place, which is the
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

## 5. Questions for the owner

1. **Which delta sets a waiting signal's levels?** With ATR levels the target and stop follow the
   price with the delta the signal fired with; on expiry day, with the option's current delta. The
   code's own comments say the current one for both. The documents describe what it does.
2. **Should a dividend that is listed late change an evening already written** (D5)? An evening's
   row is written once and never changed, which is a rule of its own.