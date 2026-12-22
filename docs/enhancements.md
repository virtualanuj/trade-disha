# TradeDisha — Enhancements

The companion to [intent.md](intent.md): every improvement asked for after release
1.0.0, as it was asked, with what was decided, by whom and when, and where it was built.
The design is in [spec.md](spec.md) and the milestones in [plan.md](plan.md).

From time to time the owner compacts by hand: the enhancements are merged into intent.md
as if they had always been requirements, and the merged items are taken out of this file.
Until an item is merged, intent.md and this file together are the requirements. Wording
below such as "since", "now" or "superseded" is as of the request.

**Merged into intent.md and removed from here:** items 1 to 76 (items 1 to 22 compacted
25/11/2026, 23 to 32 on 27/11/2026, 8c and 33 to 47 on 10/12/2026, 48 to 76 on
16/12/2026). Their full text, with the owner's decisions and the builder's calls, is in
git: `git show f06ba34:docs/enhancements.md` for items 1 to 47 and
`git show feef431:docs/enhancements.md` for items 48 to 76. On 16/12/2026 spec.md was also
rewritten as one clean design of the app as built.

**Request 77** (the apps: full, NSE only, bullion only, deployed on the Mac or a cloud
server) is recorded in intent.md ("The apps") and planned in [tdv2.md](tdv2.md). The
numbers carry on from 78, so a reference to an earlier item (in plan.md or a commit)
still names one request.

## Requests

### 78. The NSE gold and silver ETFs removed (17/12/2026)

**Asked:** "Get rid of GOLDBEES, SILVERBEES ETF for now", while E77.5 (the module seam)
was being planned. The ETFs were NSE instruments that rode in the bullion frame, so they
crossed the line between the NSE and bullion markets.

**Decided:**
- Gold BeES and Silver BeES are no longer subscribed, tracked or shown. The rates strip
  reads NIFTY, SENSEX, GOLD, SILVER, then the spot prices. This supersedes intent.md's
  rates strip ("Gold BeES and Silver BeES (NSE)") and its read-only list ("the NSE gold
  and silver ETFs").
- "For now": they can come back later as an NSE display of their own. git keeps the
  tracker (`nse/market/etfs.py`, removed in this change).
- The ETF ticks already recorded in `ticks` stay. A replay no longer subscribes them, so
  it does not play them.

**Builder's calls:**
- The `bullion_etfs` setting goes. An `.env` that still sets it is ignored, as any
  unknown key is.
- `etfs` leaves `GET /api/bullion` and the `bullion` frame, and the ETF group leaves the
  Data drawer.
- Built as its own milestone, before E77.5a, so E77.5a's "the full app is unchanged"
  can still be checked against recorded replays.

**Built:** Milestone E78 (plan.md).

### 79. What each app costs to run (18/12/2026)

**Asked:** "how to find out the performance, system requirements, resource requirements
to contrast app running in full, nse and bullion mode."

**Decided (with the owner):**
- A benchmark kept in the repository and run again after changes, not a one-time
  measurement.
- For both targets: this Mac, and a small cloud Linux server (found in Docker under CPU
  and memory caps).

**Builder's calls:**
- All three apps replay the same recorded stretch, since live hours on different days do
  not compare. A live app is measured separately, read-only, for what a replay leaves out.
- The replay now reads the day as it plays it, instead of holding it all in memory, which
  would have hidden the app's own use.
- The benchmark is in `testsupport`, so no app ships it, and it builds its bundles apart
  from `dist/`.
- A server's memory is the live peak with half as much again.

**Built:** Milestone E79 (plan.md); spec §13.6; the README's system requirements. The full
and NSE apps' live figures are still to be taken in market hours.

**79.1. Each recorded tick was its own commit (fixed 18/12/2026).** The benchmark found the
live bullion app writing 71 MB a minute to disk for about 0.4 MB of data.
`TickStore.flush` meant to write its batch in one transaction, but the connection is in
autocommit mode, where `with conn:` opens none, so every row committed alone (about 43 a
second). The owner asked what batching would do to signals, paper trades and live prices,
then approved it: nothing live reads the tick tables, and the buffer already waited half
a second, so only the commit changed. `core:store/db.py:transaction` now makes one commit
of each multi-row save (ticks, backfilled candles, chain minutes, latency, owners). A save
that fails partway now loses its whole batch, at most half a second of recording. The
measurements are in plan.md (Milestone E79).

**79.2. A late restart held the day's ticks in memory (fixed 18/12/2026).** The live bullion
app's start peaked at 438 MB at 17:13 and 810 MB at 21:08. The owner asked why it needs 1.13
million ticks to rebuild the option chains: it does not. A chain keeps each strike's last
reading of a minute, for 121 minutes, so a restart now reads only those ticks
(`TickStore.minute_ends`, about 38,000), with the silence rule still judged on every tick
(`TickStore.unbroken_since`). The chart's bars are rebuilt from a stream. The futures' book
still reads every tick of its contracts, as their buy and sell volume is worked out tick by
tick.

### 80. Paper trades and the bank as a module of their own (19/12/2026)

**Asked:** "what it takes to make bank and paper trade a separate module for a clean
architecture"; then, after an evaluation, a plan for both steps, with the module called
`trade`, not `paper`.

**Decided (with the owner):**
- Step 1 tidies the code inside core. Step 2 makes it a package (`trade`) and a module of
  the page, which an app can leave out.
- The full, NSE and bullion apps behave exactly as before.

**Builder's calls:**
- Only the module is called `trade`. "Paper trade" stays on the screen, in the API and in the
  tables: it tells the trader that no real money is involved.
- The markets do not import the module: core holds a small interface between them, so an app
  without trades does not ship it.
- The tables stay in core's first migration, which has shipped.
- The hints and the bank are a parameter section of their own, `trade`. The values saved so
  far move to it by themselves, as one new version that changes none of them. A revert still
  leaves them alone unless the shared settings are asked for.
- Core no longer names the metals. Each market says which names it trades, and the trade
  summary tells options from futures by the trade's direction.
- On the page, the module gives its pages, the open trades panel, the ticket and what goes
  under a signal. Without it the page has none of them, and nothing else moves.
- In the open trades panel each trade's hint is on a line of its own, because long prices (gold,
  silver) ran together in one row.

**Built:** Milestones E80.1 to E80.3 (plan.md); spec §8, §11.4.

### 81. The bank inside Trade, and Tools renamed to Admin (19/12/2026)

**Asked:** "Include bank in Trade in UI. no separate bank menu item on top bar, accommodate it
inside Trade. Rename Tools to Admin"; then "rename Trades to Trade in menu".

**Builder's calls:**
- The bank's figures are on top of the Trade page and stay in view. Under them are two tabs,
  Trades and Bank statement.
- The button opens the Trades tab; the page's hash stays `#trades`.
- Old `#bank` and `#journal` links open the Bank statement tab.
- The two page headings are gone, since the tabs say the same. The bank strip on the dashboard's
  open trades panel stays.
- The Trades table keeps a gap between its figures in a narrow window, where they ran together.

**Built:** Milestone E81 (plan.md); spec §11.2, §11.4.

### 82. Paper trades settle and pay like real ones (20/12/2026)

**Asked:** "Create an enhancement to modify the trade settlement and payment close to reality."

**Decided with the owner:**
- Each trade is Intraday or Carry. A carried trade can be held overnight and up to expiry.
- Money moves as at a broker. Profit arrives the next working day; option sale money can buy
  other options the same day; losses and charges are taken at once; margin is freed at once.

**Builder's calls:**
- A trade buys at the ask and sells at the bid. A target needs the bid to reach it; a stop is set
  off by the last price and sells at the bid.
- Index options trade until 15:45, and until 15:30 on their expiry day (NSE, from 07/12/2026).
  The square-off keeps its set time but is never later than 10 minutes before the contract
  stops trading (a parameter). The index's candles, bias and signals still end at 15:30.
- An open trade's contract stays on the feed when the option chain moves away from its strike.
- Charges are worked out per order as a broker's contract note does: ₹20 brokerage, the tax on the
  sale, exchange and SEBI fees, stamp duty on the purchase, GST, and ₹50 when the app squares a
  trade off. The rates are parameters, from a discount broker's published list (20/12/2026). A
  trade keeps the rates it opened with. They replace the flat cost, whose parameters are gone.
- Money arrives at the start of the next working day of the trade's own market (its holiday
  file). A future's closing charges are paid at once even when its profit comes later. Cash can
  read below zero when options are bought with sale money still on its way.
- Trades from before keep their figures; one open across the update settles the old way.
- A new trade is Intraday unless Carry is chosen. An open one can be switched either way; switched
  back after the square-off, it is squared off the next working day.
- A carried future is settled every evening at its last traded price, since MCX's official
  settlement price is not on the feed. A day with no recorded price goes into the next evening.
- A margin call counts money arriving by the next open. An hour after that open, carried futures
  are closed, largest margin first, until the rest are covered. One missed while the app was off
  closes at the next live price.
- An option held to its expiry is settled against the mean of NIFTY's 1-minute closes from 15:00
  to 15:30. Without them it waits 15 minutes, then closes at its own last price.
- A carried bullion trade is closed on the trading day before its contract's last 3 (a parameter).
- What fell due while the app was off is done at the next start from recorded prices. Targets and
  stops crossed meanwhile are not looked for: the first live price decides.
- A replay cannot carry a trade and leaves the database's carried ones alone.
- Left out: physical delivery, option selling, market depth, intraday margin calls, income tax.

**Built:** Milestones E82.1, prices and hours, E82.2, charges, E82.3, payments, and E82.4, carry
(plan.md); spec §8.1, §8.8, §8.9, §8.10.

### 83. No freeze after the Mac wakes, and real gaps on the trade chart (20/12/2026)

**Asked:** yes to fixing the two faults the end-to-end test of enhancement 82 found.

**Found:**
- When prices came back after hours of silence, the app stood still for up to a minute or more. The
  chart's lines were worked out over the whole day again for each bar filled in. A square-off due
  meanwhile was late and filled at an old price.
- The trade chart said its line breaks at a gap, but drew straight across it.

**Builder's calls:**
- The lines are worked out once for all the bars filled in together.
- A page is sent one fresh snapshot in place of more updates than it may have waiting, which used
  to disconnect it.
- A gap on the trade chart is shown as empty room of one width, however long it was. A single price
  between two gaps is a short dash, so it is not lost.

**Built:** Milestone E83 (plan.md); spec §8.7, §13.

### 84. The Mac's parameters are the defaults (20/12/2026)

**Asked:** "modify the current defaults with the present config values", so that a new install (the
server planned in [deploy.md](deploy.md) first of all) starts as the owner runs the app.

**Decided:** the values in force on the Mac (version 22) are now what a new database starts with.
The full list is in deploy.md, Part 1; those that change the signals most:

| | NIFTY | Gold and silver |
|---|---|---|
| \|bias\| needed to fire | 0.50 → 0.65 | 0.60, as before |
| Signals until | 15:00 (13:00 on expiry day) → 15:30 | 22:45 → 23:55 |
| Fallback target / stop | 30 % → 20 % / 15 % | 0.40 % / 0.20 % → 1 % / 1 % |
| ATR and supertrend bars | 14 and 10 → 25 and 20 | the same |

**Builder's calls:**
- A database that exists keeps its own parameters: nothing changes on the Mac.
- BANKNIFTY's expiry-day points, the last of its parameters, are dropped when a saved version is
  read, as the app no longer has that index. They leave the Config drawer, and the next save has none.

**Found:** some late signals can be seen but not traded. A trade closes ten minutes before its
contract stops trading, and none opens after that, while signals now run on to the close: NIFTY on
its expiry day from 15:20, gold and silver in MCX's last ten minutes. The Mac already behaves so.
Whether signals should stop there too is the owner's call.

**Built:** Milestone E84 (plan.md); spec §3.2.

### 85. A choice of Upstox login: daily, or the Analytics Token (20/12/2026)

(86, the server, is planned in [deploy.md](deploy.md) and not built.)

**Asked:** "Admin gets a choice of Upstox login: the daily login as today, or Upstox's Analytics
Token." It came from the plan for a server, where a login every morning is a chore.

**Decided:** both are kept and the choice is made in Admin → Upstox. The **Analytics Token is the
default** (the owner's call, after it passed with a real token): an app where nothing was chosen asks
for a token. A choice once saved is kept across restarts.

**Builder's calls:**
- Switching keeps both logins and takes effect without a restart. The app never ends the token at
  Upstox: Upstox's logout would finish it for good, so on the token there is no Login or Logout.
- The morning login is also what loads the day's contracts. On the token the app does that itself
  from 08:45, and tries again if it fails.
- Test tries prices and the live stream apart, and saves nothing. One Upstox user reports the
  stream refusing this token, so the app's message for that refusal names the token too.
- A token is taken to last a year from when it was saved, as Upstox does not say when it was made.
  A refused one stays refused until another is saved or a test of it passes.

**Checked on 20/12/2026** with a real Analytics Token on the live feed, on a Sunday: Upstox takes it
for prices and for the stream. Switching both ways, a restart, a refused token and forgetting it
work. The test found one fault, now fixed: a wrong token saved before the feed had started could go
on reading as valid. Still to be seen live: a trading day on the token, and the 08:45 start.

**Built:** Milestone E85 (plan.md); spec §14.4.

### 87. Trade analytics on a tab of its own (22/12/2026)

**Asked:** "on trade page move the summary table in its own tab with detailed analytics", to show the
top gaining and losing trades and the patterns by time of day and by day: Monday, Friday, expiry.

**Decided:** the Trade page gets a third tab, **Analytics** (`#analytics`), between Trades and Bank
statement. From the top it has:
- the filters: market, dates, exit and fill;
- the summary's figures, moved as they are;
- the five **top gainers** and five **top losers** by net, each opening its chart;
- tables **by weekday**, **by expiry** (expiry day, the day before, other days), **by entry time**
  (each hour) and **by time held** (under 5 min, 5–15, 15–30, 30–60 min, 1–3 h, over 3 h), each row
  with its days, trades, hit rate, net and net per trade, and a bar for the net;
- the by-market table, moved as it is.

Approaches considered:

| | For | Against |
|---|---|---|
| **Fixed sections worked out on the page (the owner's choice)** | every pattern in view at once; moves with the filters | a longer page |
| One table with a "group by" picker | compact | each pattern has to be looked for |
| The same sections from the server | could later split by signal strength | a wait at each filter; the sums kept in two places |

**Builder's calls:**
- The filters are shared by Trades and Analytics: set on one tab, they hold on the other. They clear
  when the page is reloaded.
- Trades keeps its filters and list. Its "Hide the trades" button goes, as it was there to leave the
  summary alone on the screen.
- Only closed trades count in the tables. Weekday, hour and expiry are those of the entry, in IST.
- Expiry is the trade's own contract's. The day before is the last trading day before it on the
  trade's own market, holidays counted (item 88); the server works it out.
- The days are shown because one bad day can make a pattern: 11/12/2026 lost more than all Fridays
  together. Hovering a row names its best and worst day.
- Trades opened by hand count with the rest, and keep their own row in the by-market table.

**Not included:** splits by signal strength, and any advice drawn from the patterns.

**Built:** Milestone E87 (plan.md); spec §11.4, §8.3.

### 88. The holiday lists, fetched and kept (22/12/2026)

**Asked:** "Get the list of market holidays and store in meta data for all markets we deal with
today, NIFTY and MCX."

**Decided:** the app fetches both exchanges' lists from Upstox itself and keeps them in the
database (the owner's go-ahead). The two holiday files stay, as the fallback and for corrections.

**Builder's calls:**
- A line in a file wins over the fetched list for its day; when they disagree the log says so.
- The list is asked for before the feed starts and then hourly, on the live feed only. It needs no
  login. If Upstox does not answer, the app starts on what it has.
- Days with other hours are kept too: MCX's evening-only days, its morning-only 1 January and
  special sessions such as Diwali's. Trades then square off, and candles stop, at that day's close.
- A clearing or bank holiday on which the exchange trades as usual is left out.

**Found while doing it:**
- The MCX file had Christmas as an evening session. MCX is shut all day on 25/12/2026; corrected.
- Both files now have every closure of 2026 that Upstox lists. The two Sunday sessions (Budget day,
  01/02/2026, and Diwali, 08/11/2026) are only in the fetched list.
- 2027 is not published yet by NSE or MCX. The app picks it up once Upstox serves it.

**Built:** Milestone E88 (plan.md); spec §4.1, §9.1.

### 89. A chart of the middle ten strikes over the expiry week (22/12/2026)

**Asked:** "view the chart for the 10 middle option prices strike prices for the expiry week", and
whether it needs stored ticks. Then: "When user views the chart the pulled data should be stored.
Data shouldn't be fetched every time the chart is viewed. Have an on-demand refresh mechanism."

**Found:** no ticks are needed. Upstox serves each contract's 1-minute candles with volume and OI
for the days before today, and today's apart. Tried on 22/12/2026 for ten strikes, calls and puts, of
two expiries: 40 requests each, all answered, in 10 and 2 seconds, 390 candles for each past day of
the contracts looked at. The app's own ticks and `chain_minutes` cover only the minutes it was running.

**Design:**
- **Where:** a chart button on NIFTY's option chain opens a wide drawer. It has the expiry (the
  nearest by default), Calls or Puts, and Refresh with "Data to HH:MM on DD/MM/YYYY".
- **The chart:** ten lines, one a strike, from the first trading day after the previous expiry. The
  lines run light to dark by strike, each named at its end. A click on a strike shows its candles
  and volume alone; another goes back.
- **The strikes:** the ten nearest NIFTY's price when the data was pulled, five either side.
- **The first view of an expiry** pulls its data and stores it. **Every later view reads only the
  database**, also after a restart.
- **Refresh** alone fetches again: today's candles and any day stored before it was over. A finished
  day is never fetched twice. It also takes the ten strikes nearest the price now; a strike new to
  the chart gets its whole week, and the others' candles stay stored.
- **Storage:** a table of the nse package, `option_candles`, about 40,000 rows a week, and a record of
  which contract and day is complete. An expired week stays viewable from it.
- When some contracts fail, what came is stored and shown, and the page names the missing ones.

Approaches considered:

| | For | Against |
|---|---|---|
| **Pull on the first view, store, refresh by hand (the owner's rule)** | whole weeks, also when the app was off; nothing fetched unasked | today's prices stand still until Refresh |
| Store ticks for the ten strikes all week | finer than a minute | holes when the app is off; far more data; the strikes must be known before |
| Fetch on every view | nothing stored | a wait each time; what the owner ruled out |

**Not included:** live movement of today's candles, bars finer than a minute, and MCX options.

**Checked on 22/12/2026** on the Analytics Token and real contracts: a week's first fetch takes about
half a second, a refresh a quarter, a stored view 0.02. An expired week (08/12/2026) comes too.

**Found while building:** Upstox gives an expired contract's number to a later one, so the candles are
kept by contract, not by number. A strike has no candle for a minute in which it did not trade.

**Builder's calls:** on the next expiry the chart shows the week that is on, as its own has yet to begin. The
strikes' newest prices and change over the chart stand above it, or those at the hovered minute.

**Built:** Milestone E89 (plan.md); spec §18.4, §22.2.

### 90. The expiry week's chart: a colour per strike, and its days (22/12/2026)

**Asked:** "color each strike price differenly to have a clear identification in the chart. Show the
transition to each day clearly on the chart (day open, day close, day high, day low), ability to zoom into
one individual day (chart fills with that day only)".

**Decided:**
- Ten colours in place of the shades of one blue. A strike keeps its colour when a refresh moves the ten.
- The days are shaded in turn, parted by a line and a gap, and dated. Every line has a mark at each day's
  open, high, low and close.
- A click on a day in the chart, or its button, shows that day alone, over the whole chart; Week goes
  back.

**Builder's calls:** the prices of 10 strikes over 5 days (200 of them) are not all written on the chart.
Pointing at a strike, or showing it alone, writes its prices under each date, and a day shown alone
has every strike's in its box. A day still going has no close yet.

**Built:** Milestone E90 (plan.md); spec §22.2.

### 91. The index on the expiry week's chart (22/12/2026)

**Asked:** "show the nifty index line (provide switch to show/hide) for nifty options weekly chart and day
chart".

**Decided:** a "NIFTY line" switch on the chart, for the week and for one day. The browser remembers it.

**Builder's calls:**
- On until it is turned off.
- The line has a strip of its own above the strikes, with its scale on the left. Drawn through the
  strikes it was lost among them.
- The index's minutes come from the broker with the strikes' and are stored with them, so days the
  app was off are there. A chart stored before this gets them the next time it is opened, once.

**Built:** Milestone E91 (plan.md); spec §18.4, §22.2.

### 92. Targets and stops on the exchange's tick (22/12/2026)

**Asked:** "ability to provide rates upto two decimal numbers in target stop in an order window", then
"Use NSE option and MCX rule for tick in decimal places".

**Decided:**
- Every target and stop is on the exchange's price step: ₹0.05 for a NIFTY option, ₹1 for the MCX gold and
  silver futures and their minis. So an option's stop of 95.45 is kept, and a future's stays in whole rupees.
- It holds for every level, not only typed ones: a signal's as fired and live, a trade's at its fill, and
  the ticket's.
- This replaces intent.md's "Targets and stops are whole rupees" and "Rounding to the rupee" (item 24).

**Builder's calls:**
- A typed price between two steps goes to the nearest one, half up, and is not refused: 95.43 becomes 95.45.
- A worked-out level that would land on the entry moves one step out (it was a rupee).
- The arrows of the Target and Stop boxes move one step, as in a broker's order window.
- The step is one constant per market, checked in tests against the exchange's instrument file. A
  trade carried overnight may outlive its contract's place in the loaded file, so it is not read from there.
- Signals and trades already stored keep their levels. A replay of an old day can score a NIFTY signal
  a little differently, its levels having moved by up to about 50 paise.

**Built:** Milestone E92 (plan.md); spec §8.1, §21.2.

## Open

### 8b. Chain parameters that are not read

Found in the docs review of 2026-11-19: `chain.strike_window` and
`chain.recenter_strikes` are parameters, so they show in the Parameters tab and can be
saved, but no code reads them. The option chain takes its width and re-centring from the
process settings `TRADEDISHA_STRIKE_WINDOW` and `TRADEDISHA_RECENTER_STRIKES` (defaults 10
and 2, restart needed). Editing them in the app does nothing.

To decide: wire the chain to the parameters (re-centring could take a new value at the
next minute close; the window width changes the subscriptions), or remove them from the
parameter model and `config/nse/params.toml` so the editor stops offering them.

### 47.13. What R means

Raised in the frontend code review of 2026-12-10 (item 47). The trades summary
(`modules/trade/lib/tradeStats.ts`) takes the risk as `|entry − stop|`. The trade detail takes it signed
by side and shows no R when it is not positive. They agree for every normal trade and
differ only for one whose stop is on the wrong side of its entry (a typed stop, or a fill
past the stop). Which one is meant is the owner's call.

## Deferred

### Strike ladder (ATM ±3)

Signals that recommend, and score, options from three strikes in the money to three out
of the money instead of the ATM strike alone. Analysed on 2026-11-17 in
[strike_ladder_analysis.md](strike_ladder_analysis.md) (complexity, performance and data
needs); nothing is built.

### Chart zoom buttons

Zoom-in and zoom-out buttons on the charts. Left for now (decided 2026-11-13).

Notes:
- The chart is `frontend/src/core/components/PriceChart/PriceChart.tsx` (lightweight-charts).
- A "reset" or "fit the day" button alongside is worth considering when this is picked up.

### More evidence for gold and silver

Left for later when US prices were added (2026-12-09, items 17, 40 and 41; the MCX options
on GOLD and SILVER were then built as item 53): daily candles with OI (multi-day
levels, a volatility-sized target and stop); a volatility gauge from GLD and SLV options'
implied volatility to size targets and stops, once bullion signals are scored (the free
options feed is rough); FXE and FXY to widen the US-hours dollar; Alpaca news on the page;
CPER for silver. COMEX futures are paid (CME) and not planned.

### Signal alternatives not chosen

From item 6 (2026-11-13), kept for when the shadow scorecard is read: order flow as a
fourth evidence group in the bias (it would still fire only at the minute close, and
averaging dilutes it); tuning persistence and thresholds on the existing inputs (fewer
false signals only by making them later). Also left out then: targets and stops sized
from theta, gamma and vega, and the 30-level order book.
