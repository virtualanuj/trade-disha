# TradeDisha — Enhancements

The companion to [intent.md](intent.md): every improvement asked for after release
1.0.0, as it was asked, with what was decided, by whom and when, and where it was built.
The design is in [spec.md](spec.md) and the milestones in [plan.md](plan.md).

From time to time the owner compacts by hand: the enhancements are merged into intent.md
as if they had always been requirements, and the merged items are taken out of this file.
Until an item is merged, intent.md and this file together are the requirements. Wording
below such as "since", "now" or "superseded" is as of the request.

**Merged into intent.md and removed from here:** items 1 to 47 (items 1 to 22 compacted
25/11/2026, 23 to 32 on 27/11/2026, 8c and 33 to 47 on 10/12/2026). Their full text, with
the owner's decisions and the builder's calls, is in git:
`git show f06ba34:docs/enhancements.md`. The numbers carry on from 48, so a reference to
an earlier item (in plan.md or a commit) still names one request.

## Requests

### 48. Where each piece of evidence comes from

Asked for (2026-12-10), after the silver tab's macro rows were seen greyed out (the
weekly currency futures picked as the near month, fixed the same day, and the US ETFs
outside US hours): an info icon against each evidence row that shows, on hover, the
row's source and the time range of data it has.

Status: built, with unit tests. Design in [spec.md](spec.md) §8 and §13 (EvidenceTable);
noted in [plan.md](plan.md).

Decided with the owner on 2026-12-10: the card shows both when the data can exist (the
market's trading hours) and what this reading had (its first and last minute of data, and
the last tick).

Builder's calls:
- The backend fills it in (`EvidenceInfo` on each `IndicatorResult`), since only it knows
  the contracts in use (e.g. `USDINR FUT 29 DEC 26`); it is stored with the bias, so the
  history and a signal's evidence show it too. Biases stored before have no icon.
- Source names the instrument and the feed (Upstox market feed, Alpaca IEX feed, Upstox
  REST for GIFT Nifty). Hours: the exchange's session from the clocks (NSE, MCX with
  `TRADEDISHA_MCX_CLOSE`), 09:00 to 17:00 for NSE currency futures, and the US session in
  New York time with its IST times for that day (they move with US summer time).
- The data span is the minutes the series had up to the minute worked out, not only the
  window the reading used (the note already says that window). The dollar's span is the
  minutes all four currencies have, and its last tick the stalest of the four.
- A loaded contract with no price yet still shows its source and hours, with "Data: none
  yet". A row whose source is not loaded at all (no currency contracts) has no icon.
- Times on the card are IST; a span or tick on another day than the reading is dated.

### 49. OI and order flow ready after a restart

Asked for (2026-12-10), after the SILVER tab's Open interest and Order flow sections
showed no data for half an hour after a restart: rebuild today's per-minute OI, order
book and volume from the ticks already recorded in `bullion_ticks`.

Status: built, with unit tests; dry run on 10/12/2026's recording: 12,328 ticks of the
four near contracts read and restored in about 0.1 s, and every metal's OI and book votes
reading at once. Design in [spec.md](spec.md) §9a; [signal.md](signal.md) §13; noted in
[plan.md](plan.md).

Builder's calls:
- Live starts only, after Upstox's candle backfill; a replay feeds the same ticks itself.
- The book is rebuilt the way live builds it (each tick merged into the last, the last
  reading of each minute kept). The candles stay Upstox's (their OHLC and volume); only
  the buy/sell split comes from the recorded trades, for the minutes that have them. A
  minute nothing was recorded in (the app was off) keeps no split, so net volume never
  reads across a gap.
- Ticks of the minute in progress at the restart are left out: live finishes that minute.
- Decided with the owner on 2026-12-10: recorded data is used only if it is recent enough
  for the indicators to stay accurate. Each contract's recording counts only if its last
  tick is within `bullion.restore_max_gap_minutes` (default 5, the OI vote's own gap
  tolerance) of the restart, and only the unbroken stretch since its last longer silence.
  After a longer stop the votes warm up afresh, as before. (Without this, the book lean,
  which averages its last 30 readings by count, would mix readings from before a gap.)
- Fails soft: if the read fails, the votes warm up as before.

### 50. The dollar index taken out of the evidence

Asked for (2026-12-10): remove the dollar index from the evidence and the signal
calculations. It had shown "price not live" all day: it was rebuilt from four NSE
currency futures that all had to tick within 3 minutes, and JPY/INR trades only a few
times a day.

Status: built, with unit tests. Design in [spec.md](spec.md) §6.8 and §8.6,
[signal.md](signal.md) §3.4 and §13; noted in [plan.md](plan.md). Supersedes what item 48
says of the dollar row's info.

Builder's calls:
- Gone for the indices and the metals: the `dollar_index` vote, its strength
  `macro.dollar_full_pct` and its factor switches. USD/INR stays, and so does the US
  dollar (UUP, `us_dollar`) for the metals in US hours: a different reading, live.
- EUR/INR, GBP/INR and JPY/INR were subscribed only for it, so they are no longer loaded.
- A version saved with the retired fields still loads: they are dropped on reading
  (`RETIRED_MACRO`, `RETIRED_FACTORS`), so the values in force are kept. A Factors-tab
  switch of it that was off no longer matters.
- Biases and signals stored before keep their dollar row; the Evidence panel labels it
  "Dollar index (proxy, retired)".

### 51. A shorter chart

Asked for (2026-12-10): reduce the height of the chart by 20%.

Status: built. `DEFAULT_LAYOUT.chartHeight` in `frontend/src/lib/layout.ts` (and
`PriceChart`'s own default) goes from 320 to 256 px.

Builder's calls:
- Only the default changes; the chart's height divider still drags from 200 to 700 px. A
  height already dragged and saved in the browser is kept: double-click the divider to
  take the new default.

### 52. Chart controls and legend beside the chart

Asked for (2026-12-10): move the chart's controls and legends to the left to reduce the
vertical space needed, and reduce the height of the bottom bar (the volume).

Status: built, with unit tests. Design in [spec.md](spec.md) §13.2 (PriceChart).

Builder's calls:
- One column, 6 rem wide, left of the chart (`components/ChartSide`): the interval
  buttons on top, two to a row, then the legend one item a line; net volume shows as
  three lines (net, buy, sell). The row that held the buttons above the chart is gone.
- The net-volume pane goes from a fifth of the chart's height to an eighth (stretch 7:1).
- The time axis under the chart is the chart library's own and is left as it is.

### 53. MCX gold and silver options as evidence

Asked for (2026-12-10): build options for MCX gold and silver like NSE's, and use their
data for better signals.

Status: built, with unit tests (2026-12-10). Design in [spec.md](spec.md) §6.6 (MCX
options), §9a (the `options` group), §12.2 (`bullion_chain`) and §13.2 (BullionOptions);
[signal.md](signal.md) §13.3, §13.4 and §13.10; noted in [plan.md](plan.md). The builder's
calls made while building are listed under "Built" below.

Decided with the owner (2026-12-10):
- **Evidence only.** The options feed the bullion bias and show in a panel; signals and
  paper trades stay buy or sell of the near future. Trading the options was not chosen.
- **A bullion chain of its own**, written for options on futures, not the NSE chain code
  (`ChainState`, `ChainManager`) reused. Polling Upstox's option-chain REST endpoint was not
  chosen either.
- **Scored from the start**, with a share of the bias, rather than shown and not scored
  until a few sessions had been read.

Why the NSE code is not reused: MCX options are on a future, not on a spot index; each
series expires days to weeks before its future (SILVER's December options on 28/12, the
future on 05/03) and some series are written on a later future (GOLD's February options
on the April future). The NSE chain is keyed by index and runs on the NSE clock.

The design (the builder's calls, for the owner to check):

**Contracts.** A chain for GOLD and one for SILVER. GOLDM and SILVERM read their metal's
chain: their own options are likely too thin for clean OI changes, and the chain's
reading is about the metal, not the contract.

**Which series and strikes** (`market/bullion_chain.py`, new):
- From the MCX instrument file already cached each day (`load_contracts` reads it): the
  CE/PE rows of the metal (`underlying_symbol`), nearest expiry first.
- The series in use is the nearest whose expiry is more than
  `bullion.option_roll_days` (default 2) calendar days away; inside that it rolls to the
  next one at the next minute close. Expiry week is when OI is closed out, not opened, so
  it says least about direction.
- Strikes are read on the series' own underlying future (`underlying_key`), not the tab's
  future: the two differ by carry when a series is written on a later future. If that
  future is not already subscribed, it is subscribed for its price alone.
- ATM ± `bullion.option_strike_window` strikes (default 10: ±5,000 on GOLD's 500 step,
  ±10,000 on SILVER's 1,000 step), so 42 option keys a metal, 84 in all.
- Re-centred when the underlying's ATM moves `bullion.option_recenter_strikes` (default 3)
  from the window's centre: subscribe the new keys, unsubscribe those that fell out.
- The strike step is taken from the file, not assumed.

**Data.**
- The option ticks arrive on the same socket. They are `MCX_FO|` keys, so they are
  already a side market: never the index candles or liveness. They are recorded in
  `bullion_ticks` (which already has `oi` and `iv`), so replay with `replay_bullion` sees
  them; the replay picks the same series and strikes from the cached file.
- The near-future candles in `BullionTracker` must ignore them: the tracker keeps reading
  only its futures' keys.
- Per strike and side the chain keeps last price, OI, bid/ask and IV, and closes a minute
  snapshot (OI and IV per strike, the underlying's price) at each minute close, for the
  windowed votes. Up to 120 minutes kept in memory.
- IV is the feed's when it sends one. If Upstox sends none for MCX options, it is worked
  out from the premium with Black-76 (options on a future; `indicators/greeks.py` gets a
  `black76_iv` solver), using the days to the option's expiry.
- After a restart, today's recorded option ticks rebuild the minute snapshots, with the
  same rule as E49 (only a recording that runs up to the restart, within
  `bullion.restore_max_gap_minutes`).

**Votes** (`indicators/bullion_options.py`, new; pure functions, test-first, with
property tests that every score stays in −1..+1). Each warms up until it has its window.
1. `option_pcr`: put OI ÷ call OI over ATM ± `bullion.option_pcr_strikes` (default 5).
   Read on its change over `bullion.option_window_minutes` (default 30), not its level:
   MCX's resting PCR is not NSE's 1.0, and nobody here has seen it yet. Rising PCR
   (puts written under the price) reads bullish. Full score at a change of
   `bullion.option_pcr_full_change` (default 0.15).
2. `option_walls`: the call wall is the strike above the price with the most call OI; the
   put wall, the strike below with the most put OI. Over the window, a put wall moving up
   or a call wall moving up reads bullish, and either moving down bearish, each move scored
   in strikes, full at `bullion.option_wall_full_strikes` (default 2). A price that closes
   beyond a wall it started inside counts as a full vote that way (a breakout). The note
   names both walls: "support 129,000 (put OI 1,240), resistance 132,000 (call OI 980)".
3. `option_skew`: ATM call IV minus ATM put IV (the average over ATM ± 1). Its change over
   the window: calls bid up against puts reads bullish. Full at
   `bullion.option_skew_full_pts` (default 1.5 IV points).

**Weight.**
- A new group, `options`, labelled "Options (MCX)" in the Evidence table, with the three
  votes sharing it equally.
- Its share is `bullion.options_weight` (default 0.15); trend has what OI, flow, macro and
  options leave (0.45 with today's defaults). The check that the shares stay under 1 takes
  it in.
- While it warms up, or when the options are not loaded, its share goes to the live groups
  like any idle group (`BULLION_IDLE`).
- Each vote has a factor switch in the Config drawer's Factors tab (`option_pcr`,
  `option_walls`, `option_skew`, under the bullion factors), on by default.
- The NSE index bias is untouched: `Group` gains `options`, which the index never uses.

**Evidence info (E48).** Each row names the series and strikes:
"SILVER options expiring 28/12/2026, strikes 230,000 to 250,000 around ATM 240,000 · Upstox
market feed", with MCX hours, the minutes in its window and the last option tick.

**Panel.**
- The MCX tabs' right column, empty today, gets an "MCX options" panel
  (`components/BullionOptions`).
- It shows the series in use and its expiry, the underlying future and its price, and one
  row per strike: call OI, call ΔOI over the window, call LTP and IV, the strike, then the
  same for puts.
- The ATM row and both walls are marked. A summary line gives PCR and its change, and the
  skew.
- A mini's tab shows its metal's chain, titled with the metal.
- Fed by a new WS frame, `bullion_chain`, throttled like `chain` (once a second at most),
  with the same data in `hello`. `api/types.ts` mirrors it.

**Where it fails soft.** If the options cannot be resolved (no rows, a new file format) or
never tick, the bullion pipeline starts as today: the options group stays idle and hands
its share on, and the panel says "No option data for GOLD". Nothing in it can stop the
index feed or the bullion futures.

**Docs when built.** spec §6.6 and §9a (the chain, the votes, the parameters table),
signal.md §13 (the bullion evidence and the weights), dd.md (the `bullion_chain` frame,
the new evidence rows), plan.md, the README's summary. The "More evidence for gold and
silver" note under Deferred loses its MCX-options line.

**Left to the builder.**
- The exact snapshot structure.
- The wording of notes.
- How the panel lays out on a narrow column.
- The Black-76 solver's tolerances.

**Built** (calls made while building):
- The window is placed on the future's first price and re-centred at a minute's turn, on
  ticks alone, so a flat-out replay reads it too; housekeeping then subscribes what
  changed. A futures key a tab trades is never unsubscribed by the options. A replay
  subscribes every strike of the series.
- After a restart the chain's recording is judged as a whole (not strike by strike, as a
  quiet strike's last OI is still its OI).
- IV from Black-76 is undiscounted and runs to 23:30 IST on the expiry day; a premium at or
  below intrinsic has none.
- IV is kept in percent. Upstox sends it as a fraction, so the feed's IV is multiplied by
  100 and can sit next to a Black-76 one (`market/bullion_chain.py:feed_iv_pct`).
- `option_recenter_strikes` + `option_pcr_strikes` must not exceed `option_strike_window`,
  so the PCR's strikes stay inside the window between re-centres.
- A vote with no readings (no call OI, no wall, no pair of IVs) is `warming`, so the group
  hands its share on and the bias is what it would be without the options.
- The panel's OI change is over the votes' window (30 minutes), not since the open.

### 54. The gold and silver card across the panel

Asked for (2026-12-10): use the available space for the SILVER and GOLD main card.

Status: built, with unit tests. Design in [spec.md](spec.md) §13.2 (BullionCards).

Builder's calls:
- On an MCX tab the contract's card spans the panel (it sat in a two-column grid with the
  right half empty). The gold/silver ratio moves from its own row under the card into the
  card's price row, beside Buy and Sell.
- The card's Details lays out its four groups (Today, Liquidity, Contract, Next month) in
  one row on a wide screen, instead of two by two.
- With no tab's contract (every contract at once) the cards stay two to a row with the
  ratio below; the NSE BULLION tab's ETF cards are unchanged (they already fill the row).

### 55. Target and stop sized from the ATR

Asked for (2026-12-10): suggest target and stop-loss calculations that protect losses
from sudden highs and lows.

What the recorded trades showed (17/11 to 10/12/2026): 20 silver stops lost ₹4.4 lakh.
With fixed-percentage levels a 0.2 % stop sat 1.2–4 one-minute ATRs away, and the three
stopped trades that then reached their target all had stops near 1.2 ATRs; at 1 % every
stop cost ₹25–53k in a quiet market. Index signals almost never reached +30 % in 30
minutes. Offered: ATR-sized levels, a spike guard on stops, no stacking with a cooldown
after a stop, break-even and trailing stops.

Decided (owner): ATR-sized levels, for both the bullion futures and the index options.
After the replay below, the owner chose the defaults: bullion 10 ATRs, target 2 × the
stop, stop held between 0.4 % and 1.2 % of the price; index options 3 index ATRs through
the option's delta, target 1.5 × the stop, held between 8 % and 25 % of the premium.

Status: built, with unit tests. Design in [spec.md](spec.md) §9.3 and §9a; the rule and
its examples in [signal.md](signal.md) §7 and §13.7.

Builder's calls:
- One switch per market, `signal.levels` and `bullion.levels` (`atr` or `pct`), on by
  default; `pct` brings back `target_pct` / `stop_pct`, which also apply until today's
  candles give an ATR (14 closed minutes) and, for an option, while there is no delta.
- Wilder's ATR over `atr_period` (14) of today's 1-minute candles: the index's spot, or
  the contract's own future (`indicators/levels.py`).
- Expiry day keeps its index points (`signal.expiry_points`).
- Stored as a new `target_basis`, `atr`, in the existing columns (no migration): index
  points and the delta for an option, rupee distances for a future. A live level and a
  paper trade's fill re-apply them: an option's points through its current delta, a
  future's rupees on its side. Trades opened by hand take the same rule.
- The signal card tags them "ATR levels" with the two distances.
- The defaults came from replaying the recorded trades, each left to its levels until the
  square-off on 1-minute candles (a candle touching both counts as the stop):
  - bullion, 107 trades: a 3-ATR stop is inside the noise and made ₹3.6 lakh against
    ₹14.8 lakh for the fixed 1 % / 1 % in force; 10 ATRs at 2 : 1 made ₹16.0 lakh with
    the worst single loss halved (−₹67k against −₹1.30 lakh). 12 ATRs made more (₹19.6
    lakh, worst −₹80k) but mostly at the cap, so it was not chosen. One trending month of
    silver; read again as more days are recorded.
  - index, 97 scored signals: every rule loses within 30 minutes (the entries, not the
    levels); 3 ATRs at 1.5 : 1 is a little less bad than +30 % / −15 % and reaches its
    target (11 against 2). Replaying 10/12 through `tools/score.py`, NIFTY signals now end
    at target or stop (16.7 % each) instead of all "neither".
- Not built (offered, not chosen): a spike guard (a stop confirmed for a few seconds, with
  a hard stop further out), no stacking and a cooldown after a stop (13 of the 20 silver
  stops were repeats in the same direction on the same day), break-even and trailing
  stops (a wash on these trades).

### 56. Tools menu, and a Data drawer with the raw data

Asked for (2026-12-11): a right-hand drawer like Config to view the stream of raw data;
then, the same day, Latency moved into the Tools menu.

Decided with the owner on 2026-12-11:
- "Raw data" means the broker's ticks: each tick as the feed sent it, with every field
  (exchange time, LTP, LTQ, volume, OI, bid and ask with their quantities, IV, delta, ATP,
  the day's candle), which never reached the page: the page is sent throttled summaries.
- They travel on a socket of their own, `/ws/raw`, open only while they are on screen, so
  their load cannot slow or drop the main socket's frames and the hub stays as it is.
  (Asked why not the main socket: it carries no raw ticks, only summaries; sharing it
  would need per-page state in the hub, and batches queued ahead of signal frames.)
- A new top-bar menu, **Tools**, a plain button, holds Config and Data; the version in
  force and "applies from" move into the Config drawer.
- Latency moves into the Tools menu too (asked the same day): the item turns the
  latency overlay on or off, ticked while it is on.
- The Data pop-over and the raw data merge into one **Data** drawer: the stored figures
  (and deleting old ticks) across the top, then two tabs, **Broker ticks** and **Sent to
  browser** (the frames the page's main socket received).

Status: built, with unit tests. Design in [spec.md](spec.md) §12.3 and §13.2 (Tools menu,
Drawers, Data drawer, Config drawer); noted in [plan.md](plan.md).

Builder's calls:
- A tick is shown as the provider decoded it (`Tick`), not the Upstox protobuf, so the
  tab works the same for synthetic, replay, Upstox and Alpaca.
- The server keeps the last 2,000 ticks, so the tab opens full; it sends every 250 ms, at
  most 500 ticks a frame (the rest counted as skipped); the page keeps 1,000 rows. A page
  more than 16 frames behind is dropped.
- Filters (group chips: each index with its future and options, MCX, ETF, Macro, US,
  Other; text on the name or key) are applied by the server, so only what is shown is
  sent. Pause freezes the list and counts what arrives; Clear empties it.
- The lag column (arrival minus exchange time) is hidden in a replay, whose exchange
  times are the recorded day's.
- The Broker ticks socket is open only while its tab shows, not the whole time the
  drawer is open.
- Sent to browser reads a log of the last 500 frames kept from page load outside the
  store, so the tab opens with history and recording re-renders nothing; it redraws at
  most four times a second and builds a frame's JSON only when its row is opened.
- The stored figures are read as the drawer opens and on ↻, not on a timer (counting the
  ticks is not cheap). The Data and Latency hover cards are dropped (a menu item has no
  hover preview): the figures are one click away, in the drawer or the overlay.
- The menu opens over an open drawer, and choosing there swaps the drawers; Escape then
  closes only the menu.

### 57. London and US sessions on the bullion chart

Asked for (2026-12-11): show the open and close times of the major exchanges on the
bullion chart.

Decided with the owner on 2026-12-11:
- The sessions are **London** and the **USA**.
- Shown as faint **shaded bands with labels** behind the bars.
- A **Sessions** checkbox in the chart's side column turns them off; it is on by default
  and remembered in the browser.

Status: built, with unit tests. Design in [spec.md](spec.md) §13.2 (PriceChart); noted in
[plan.md](plan.md).

Builder's calls:
- London is 08:00–16:30 London time (the LSE/LBMA trading day), with the LBMA gold-price
  auctions at 10:30 and 15:00 as dashed lines marked AM and PM. The USA is the US stock
  market, 09:30–16:00 New York time (when US money moves gold; COMEX's 08:20 start was
  the alternative).
- Hours are worked out in each city's own time zone, so daylight saving, and the weeks
  when the UK and US change clocks on different dates, need no hand edits. Saturdays and
  Sundays have no band; foreign holidays are not known.
- MCX tabs only, at every bar size; the legend gives the day's hours in IST. Display
  only: nothing reaches the server, the bias or signals.

### 58. P&L at the target and the stop

Asked for (2026-12-11): show the profit and loss on the buy/sell and trade views, based
on the stop loss and the target.

Status: built, with unit tests. Design in [spec.md](spec.md) §13.2 (OpenTrades,
TradeTicket, Trades page); noted in [plan.md](plan.md).

Builder's calls:
- Shown as **net** P&L, after the trade's round-trip cost, and side-aware (a sold future
  gains as the price falls): the server's own formula, worked out on the page.
- The **Buy / Sell ticket** shows it under the Target and Stop boxes, following what is
  typed, priced as if filled at the price now (the real fill may differ). A typed level
  counts as the server will keep it, to the nearest rupee.
- **Open paper trades** gets two columns, At target and At stop, from the fill; the
  **Levels** editor shows them as the new levels are typed.
- A trade's **detail** on the Trades page shows "Net at target / stop" beside its risk :
  reward, for closed trades too (the levels it ended with).
- The signal card does not show it: a signal has no quantity or cost until it is traded.

### 59. The chart's last bar moves while it forms

Asked for (2026-12-11): the chart only updates once a minute is over; update the current
candle every 5 seconds and conclude it once the minute is over.

Status: built, with unit tests. Design in [spec.md](spec.md) §7.1 (chart intervals),
§13.1 (`chart_forming` frame) and §13.2 (PriceChart); noted in [plan.md](plan.md).

Builder's calls:
- The bar in progress comes from the **server**, which already holds it in its candle
  builders, so its open is right even on a page opened mid-minute. A `chart_forming`
  frame carries every chart's open bars every 5 s, and only when one has moved.
- It applies at **every interval** (10 s, 30 s, 1 m, 5 m), on the index and MCX tabs, with
  the volume bar under it. A 5-minute bar in progress is its closed minutes plus the
  minute in progress.
- The lines (EMAs, VWAP, Supertrend) stay on closed bars: they are drawn to the last
  closed bar, as the bias reads them.
- Display only: the bias, signals and paper trades still run on the minute's close. The
  close replaces the forming bar with its final values.

### 60. A log file, and a Logs drawer

Asked for (2026-12-11): where does the app log errors, and what are the top ones? It
logged only to the terminal it was started from, so nothing was kept once that window
closed; the one lasting record was `feed_events`, whose gaps (about two hours a day of
NSE silence) all began as the computer woke from sleep. Offered a rotating log file, or a
log in the database with a view in the Tools menu; the owner took the recommendation: the
file, with the view built on it.

Decided with the owner on 2026-12-11:
- The log goes to a **rotating file** as well as the terminal, not to the database: the
  file still works when the database is the fault or before it opens, and keeps log
  writes off the shared connection the ticks use.
- A **Logs** drawer in the Tools menu shows it in a readable form, beside the feed's
  events from `feed_events`.

Status: built, with unit tests. Design in [spec.md](spec.md) §3.1 (`log_dir`), §12.1
(`/logs`, `/logs/feed-events`), §13.2 (Tools menu, Logs drawer) and §14 (the log);
noted in [plan.md](plan.md).

Builder's calls:
- The file is `data/logs/tradedisha.log` (`TRADEDISHA_LOG_DIR`), 10 MB a file with five
  older ones kept, INFO and up. Each line is one JSON record (time, level, module,
  message, traceback), so a traceback stays on one line and the drawer reads it reliably.
  The terminal keeps the plain text it showed before.
- The app sets the log up when it runs for real (`make backend`, `make start`); tests
  leave the process's logging alone. The server's own errors (uvicorn's "Exception in
  ASGI application") reach the file; its access lines do not.
- **App log** tab: warnings and errors to start with (Errors · Warnings · Everything), a
  search on message, module or traceback, newest first, at most 200 rows (it says when
  older ones also match); a row opens to the whole message and traceback. Read when the
  tab opens, on a change and on ↻, not on a timer: the log is not market data and is not
  pushed.
- **Feed events** tab: `feed_events` in words, newest first. A gap's start and end are one
  line ("NSE feed silent · 8m from 14:23:01 until the feed came back"). A gap noted more
  than 30 s after its last tick was noted when the app ran again, so the line says the app
  was not running (the computer was probably asleep). Problems (gaps and logouts) to start
  with, All for starts, stops, backfills, re-centres and prunes; a line sums the gaps
  shown.
- Keeping the computer awake while the app runs (the cause of the gaps) is not part of
  this item.

### 61. BANK NIFTY removed

Asked for (2026-12-14): remove the BANK NIFTY tab, its option chain and its stored data;
on NSE keep only NIFTY.

Decided with the owner on 2026-12-14:
- Every stored BANK NIFTY row is deleted, its two closed paper trades included (net
  −₹627 together, so the paper bank's balance rises by ₹627).
- Both databases are cleaned: the live recording (`data/live.sqlite`) and the older
  synthetic one (`data/tradedisha.sqlite`).
- Headlines: the bank-only stocks leave the stock list and the BANK NIFTY chip colour
  goes; a chip is NIFTY or other.

Status: built. Design in [spec.md](spec.md) §3.1 (`indices`, `sector_indices`), §5.2,
§6.7, §8.4 and §13.2; noted in [plan.md](plan.md).

Builder's calls:
- The code stays index-generic: `Settings.indices` decides, now `["NIFTY"]`. BANKNIFTY is
  gone from the defaults and lookup tables (spot name, synthetic master, expiry points,
  sector indices, factor switches), so listing it again would need those back.
- A stored config version with `factors.banknifty` still loads; the switches are dropped.
  An old version's `signal.expiry_points.BANKNIFTY` is kept as it was and read by nothing.
- The stored data was deleted by a one-off script, not a kept tool: rows keyed `BANKNIFTY`
  (chain, bias, signals, outcomes, paper trades and their levels) and the ticks and
  candles of its spot, future and options (keys from the cached instrument files) and of
  the Nifty Pvt Bank sector index. A copy of the live file was kept beside it first.
- `NB` stocks in `config/news-stocks.txt` became `N`; the `B` and `NB` codes are refused.
- Test fixtures that used BANKNIFTY only as a second index name now use FINNIFTY, so the
  multi-index code stays covered.

### 62. No BULLION tab on NSE

Asked for (2026-12-14): remove the BULLION tab from the NSE group too, so NSE is NIFTY
alone. The same day the owner asked to see GOLDBEES and SILVERBEES on the top price bar
with the other rates; they were already there (E26).

Status: built. Design in [spec.md](spec.md) §6.6 (gold and silver ETFs), §13.1 and §13.2
(rates strip, IndexTabs); noted in [plan.md](plan.md).

Builder's calls:
- GOLDBEES and SILVERBEES stay on the rates strip with their price and day change, hidden
  with NSE's other rates. With no tab to open, they are no longer buttons, like SENSEX.
- The ETF cards and their Details (open, high, low, liquidity, 52 weeks) went with the
  tab (`EtfTilesPanel`, `EtfCards`, `etfSummary`, `ETF_TAB`), since nothing else showed
  them. The backend is unchanged: it still subscribes to the ETFs, records their ticks and
  sends them in the bullion snapshot, which the strip reads.
- A browser that had the BULLION tab selected falls back to the first tab.

### 63. Bias on hover

Asked for (2026-12-14): show the bias number on hover for each minute bar in the chart.

Status: built. Design in [spec.md](spec.md) §13.2 (PriceChart) and the REST table; noted
in [plan.md](plan.md).

Decided with the owner:
- A small card beside the cursor (`Bias +0.42 Bullish · 42`), gone when the mouse leaves;
  not a line in the legend.
- The 1-minute chart only: the bias is worked out per minute, so the 10 s, 30 s and 5 m
  charts show none.

Builder's calls:
- The points are today's stored biases (`bias_minutes`), so a reload or reconnect shows
  the earlier minutes too; they ride on the candle answers and `hello` rather than a new
  request, and each `bias` frame adds the next. The same for the MCX contracts.
- A minute with no stored bias (backfilled candles, the bar still forming) shows no card.
- The card is coloured by the label and moves to the left of the cursor near the chart's
  right edge.

### 64. Trade hints

Asked for (2026-12-14): monitor trades and give a hint for each, book profit, minimise the
loss or hold the trade, shown in every view where a trade is shown.

Status: built. Design in [spec.md](spec.md) §10.6 and §11; noted in [plan.md](plan.md).

Decided with the owner:
- The hint comes from the trade's P&L against its target and stop, the bias (does it still
  back the trade?), how much of its best move it has given back, and the time to the
  square-off. The thresholds are parameters (`hints.*`) in Config. Order flow is not used.
- Advice only: a hint never closes a trade or moves its levels.
- Every change of hint is stored, so it can be judged later what following the hints would
  have made; a closed trade shows the hint it closed under and what the first Book profit
  or Cut loss would have netted.
- The "bias reversed" flag folds into the hint: one badge per trade, with the bias
  reversal as one of its reasons.

Builder's calls:
- The hints are Book profit, Cut loss and Hold; "in profit" is after cost. The order of
  the reasons is spec §10.6's table. Defaults: book past 80% of the way to target, cut past
  60% of the way to the stop, book after giving back 50% of a best move that reached 40%
  of the way to target, and book (or cut, with the bias Neutral) within 10 minutes of the
  square-off.
- A reason names the threshold crossed, not the live figure ("Past 80% of the way to
  target"), so it changes, and is stored, only when the situation does.
- Worked out on the paper manager's twice-a-second pass and at each bias; not while the
  feed is silent. Index and bullion trades alike, each against its own market's bias.
- The stored `warning` column stays as it was (spec §9.4); only the page stopped showing
  it on its own.
- Shown on the Open trades panel, the open-trades peek and the signal card's open trades
  (each with the reason beside the badge), and the Trades page rows and detail (with the
  history). Asked the same day to make it easy to spot: the badge is bold, bordered and
  12 px, and Hold is blue rather than grey. The 1-minute chart's bias tooltip (E63) went
  from 11 to 13 px at the same request. Then the Trades hover card was made 30% wider
  (42rem rather than 32rem), with each row kept on one line. The Bank page
  shows no trades one by one, so it has no hint.

### 65. Spot gold and silver from cTrader

Asked for (2026-12-14): the owner opened a cTrader account and wants its bullion data, the
US market's gold and silver, in TradeDisha.

Status: built. Design in [spec.md](spec.md) §4.1, §6.8, §9a, §11, §12.1 and §13.2, and
[signal.md](signal.md) §13.3; noted in [plan.md](plan.md).

Decided with the owner:
- The spot prices, XAUUSD and XAGUSD, are a new bullion macro vote, `world_metal` (spot
  rising is bullish), beside the US ETF votes, which are unchanged. It has its own factor
  switch and full-strength parameter.
- The demo server (a demo account), with prices only.
- The credentials are entered in the app, Tools → cTrader, where the tokens from cTrader's
  Playground can be pasted and refreshed without a restart. (An in-app OAuth login was
  planned first; the owner chose this instead, since the app's only registered redirect URI
  is the Playground's.)
- XAUUSD and XAGUSD are on the rates strip, after GLD, SLV and UUP.

Builder's calls:
- Market data only, by construction: the client can send only seven message types (auth,
  accounts, symbols, spot subscription, trend bars, heartbeat), and a test checks that no
  order, position, deal or margin type is among them and that no other host is addressed.
  The token's scope is whatever the Playground gave; it is shown in the drawer.
- JSON over a WebSocket (port 5036), an asyncio client of our own, rather than Spotware's
  Twisted-based SDK.
- The price is the mid of bid and ask (a broker's CFD quotes, no real volume); the
  previous close is the last closed daily bar; the first connect backfills up to 900
  1-minute bars.
- The vote uses the US window (`macro.us_window_minutes`, 15) with full strength at 0.25%.
- A pasted token is dated 30 days from its save; the app refreshes it within three days of
  expiry (hourly check), on request, and once when cTrader refuses it mid-stream.
- The client id and secret default to `.env` and are not copied into the database unless
  changed in the app. Secrets are masked to their last four characters on the page.
- `CT|<symbol>` ticks are a side market recorded in `bullion_ticks`, so a bullion replay
  has them; the Data drawer shows them under a cTrader group.
- While the token is missing or expired, a chip beside Tools opens the drawer.

### 66. Alpaca removed

Asked for (2026-12-14): clean up Alpaca, now that cTrader gives the spot prices (E65).

Status: built. Design in [spec.md](spec.md) §3, §6.8, §9a, §13.2, §14a and §16, and
[signal.md](signal.md) §13.3; noted in [plan.md](plan.md). This takes back E30 and E31
(the US ETFs and their votes) and the US part of E43 (US latency).

Decided with the owner:
- All four US votes go with Alpaca: `us_metal` (GLD, SLV), `us_dollar` (UUP),
  `us_real_yield` (TIP) and `us_miners` (GDX, SIL). `world_metal` is the bullion bias's
  only read from abroad; after the NSE currency market shuts it has no dollar vote.
- The metal's card shows its spot price (XAUUSD or XAGUSD) and day change where it showed
  the US ETF with TIP and the miners.

Builder's calls:
- The retired factor switches and macro tunables (`us_window_minutes` and the four
  `us_*_full_pct`) are dropped when an older config version is read, so every stored
  version still loads; the spot vote's window is now `macro.world_window_minutes` (15).
  Biases stored with US rows still show them, labelled "retired".
- `US|` stays a side-market segment: days recorded with the US ETFs keep those ticks in
  `bullion_ticks`, and a bullion replay plays them without their reaching the index
  pipeline. Nothing reads them.
- The "us" latency market is now "spot" (cTrader's ticks): hops `*_spot`, the frame's
  `lat: "spot"`, the browser's post `spot`. Stored `*_us` rows stay as they were.
- The Data drawer loses its US group; the rates strip shows XAUUSD and XAGUSD after the MCX
  metals. The `TRADEDISHA_ALPACA_*` keys in `.env` are now ignored and can be deleted.
- The `world_metal` factor's label and help text on the page (`lib/factors.ts`), missing
  from E65, were added.
- intent.md still describes the US prices; it is left for the owner's next compaction.

### 67. Chart source: MCX or spot

Asked for (2026-12-15): a dropdown at the top left of the chart to view the bullion metals'
chart from MCX (Upstox) or from cTrader.

Status: built. Design in [spec.md](spec.md) §6.8, §12 (the REST and WS tables) and §13.2
(PriceChart); noted in [plan.md](plan.md).

Decided with the owner:
- cTrader gives spot XAUUSD and XAGUSD (a broker's quote in USD/oz with no volume), not
  COMEX futures; spot is what the second option shows: **MCX · Upstox** or **Spot XAUUSD ·
  cTrader**.
- The spot chart keeps the session bands and the bias on hover (the contract's bias, on
  the 1-minute bars); it has no signal arrows.
- One choice for all four metal tabs, remembered in the browser like the interval.

Builder's calls:
- GOLD and GOLDM show XAUUSD; SILVER and SILVERM show XAGUSD.
- No net-volume pane on the spot chart, and no VWAP line (no volume); EMA and Supertrend
  are worked out over the spot bars.
- The dropdown sits at the top of the chart's side column, on MCX tabs only. The spot
  option is disabled (its title says why) until the symbol has a quote; until then the MCX
  chart is shown.
- Each symbol is a chart of its own on the server (`XAUUSD`, `XAGUSD`) at every interval;
  its 1-minute closes are sent as `chart_bar` frames, since it has no `candle` frame, and
  the housekeeping now closes a quiet spot minute on time.
- With spot shown, the chart panel's summary reads `XAUUSD · cTrader` rather than a price.
- Display only: the bias, signals and trades still come from the MCX future.

### 68. Next expiry in the option chain

Asked for (2026-12-15): a dropdown in the option chain where its expiry date is shown,
with the current and the next expiry; the next expiry's chain comes up only when it is
chosen.

Status: built. Design in [spec.md](spec.md) §5.2, §5.3, §12.2, §12.4 and §13.2
(OptionChain); noted in [plan.md](plan.md).

Decided with the owner:
- NIFTY's Option chain panel only; the MCX options panel is unchanged.
- The dropdown takes the place of the expiry date beside the index name, and lists the
  two expiry dates only, as DD/MM/YYYY (16/12/2026, 23/12/2026).
- The next expiry is for viewing: no paper-trade buttons on its rows. The bias, signals,
  flow, outcomes and paper trades stay on the current expiry.
- Its strikes are subscribed only while the next expiry is shown on some open page, and
  dropped when the last one switches back or closes.
- The panel opens on the current expiry after every reload (not remembered).
- It comes over a socket of its own, `/ws/next-chain/{index}`, open only while the next
  expiry is shown (like the Data drawer's `/ws/raw`), so the main socket is untouched.

Builder's calls:
- The next expiry is the second options expiry on or after today; its window is ATM ±
  `chain.strike_window` around the index spot and re-centres like the current one.
- When it opens, the chain is baselined from Upstox's option-chain call, so OI change is
  since the open; strikes that enter on a re-centre are baselined the same way.
- Nothing of it is written to `chain_minutes`, and (asked the same day, once the owner
  learnt they were recorded but never read) its ticks are not written to `ticks` either:
  it is a live view only.
- A replay cannot subscribe, so there the next date is disabled ("live feed only").
- The panel's summary reads `next expiry · PCR … · max pain …` while it is shown.
- The dropdown sits where the date was, beside the index name, on the left of the panel's
  header (the time of the last update is on the right).
- If the server cannot show it ("Feed not started", say), the panel says so under the
  dropdown, which stays, so the current expiry is one click away.
- The synthetic feed lists the next expiry's options too, so it can be tried and tested
  without the market.

### 69. Backfill after a feed gap

Asked for (2026-12-15): the owner asked whether the app backfills the data missed while
the stream was disconnected. It did not, except at start: each minute of the outage stayed
a carried-forward candle (flat, no volume) until the next restart, and EMA, Supertrend
and the bias windows ran over them.

Status: built. Design in [spec.md](spec.md) §6.5, §6.8, §7.1, §12.2 and §14; noted in
[plan.md](plan.md).

Decided with the owner:
- NSE and MCX: once the Upstox feed is back, the minutes it missed are fetched and put in
  place of the carried-forward ones.
- Spot XAUUSD and XAGUSD too: when cTrader's stream reconnects, the minutes missed since
  each symbol's last tick are fetched from cTrader.

Builder's calls:
- Upstox: the repair runs 5 s after a gap ends (so the candle API has the last minute),
  from Upstox's intraday candle API (the call the start-up backfill uses), and once more
  60 s later for any minute still missing. An NSE gap repairs the index spot and future;
  an MCX gap the four bullion contracts. The currency and crude contracts share the
  socket, so either gap repairs them. One repair per exchange at a time; a gap that ends
  while one runs is repaired after it. A gap shorter than a minute carried nothing forward
  and needs none.
- A minute Upstox has no candle for (nothing traded) stays carried forward.
- The repaired index and bullion minutes replace their rows in `candles_1m`; the index
  chart's EMA and Supertrend lines are redrawn from the gap on, each point keeping its
  VWAP.
- Each repair is a `gap_backfill` row in `feed_events` (Tools → Logs), and every open page
  gets a fresh `hello`, so its candles and charts reload with the real minutes.
- Not repaired: the biases and signals stored for the gap's minutes (they are what the app
  saw at the time; the bias from the next minute on reads the real candles), the 10 s and
  30 s chart bars and the raw ticks (there is nothing below a minute to fetch; a replay of
  the day still shows the carried-forward minutes), and option OI (a running total, so
  only the per-minute change across the gap is missing).
- Replay and the synthetic feed do nothing: they have no candle API.

### 70. Tab tickers in the top bar

Asked for (2026-12-15): while the login is valid, the Logout button is green, otherwise it
is the Login button; take the login indicator off the top bar's status strip; in the space
that frees, show the open tab's tickers prominently (on the SILVER tab, SILVER on MCX and
XAGUSD); highlight a ticker when it hits the day's high or low, and when it is on a roll,
in a way that is easy to read.

Status: built. Design in [spec.md](spec.md) §4, §6.8, §7.4 and §13.2; noted in
[plan.md](plan.md).

Decided with the owner:
- The tickers are a pair per tab: on NIFTY, NIFTY spot and the NIFTY future; on an MCX
  tab, the contract and its metal's spot price (SILVER or SILVERM with XAGUSD, GOLD or
  GOLDM with XAUUSD).
- "On a roll" is a fast move: the price has moved at least a set share in the last five
  minutes.

Builder's calls:
- The thresholds, per kind of instrument: 0.20 % for NIFTY (spot and future), 0.25 % for
  gold, 0.40 % for silver; a move of twice that is a strong one. They are display only, so
  they are constants in `lib/tickers.ts`, not parameters.
- The fast move is shown as a chip on the ticker, `▲ +0.42% · 5m` (green up, red down),
  tinted from the threshold and solid with a double arrow (`▲▲`) from twice it; its hover
  says the move and the thresholds.
- "Five minutes ago" is the close of the newest 1-minute candle that had ended by then
  (`market/stats.py:price_ago`), worked out on the server for every ticker the same way.
  When that minute is more than two minutes older (a gap, or the market was shut) there
  is no reference and no fast move, so an open or a reconnect never reads as one.
- At the day's high or low: the ticker gets a green (high) or red (low) ring and a
  `DAY HIGH` / `DAY LOW` badge while its price is at or past it (the price can be ahead of
  the frame that carries the range). The mark is held for 15 s of market time after the
  last touch, outlined instead of solid, so a price that touches and falls back is not
  missed and does not flicker. Nothing is marked before the day has a range.
- The day's high and low: NIFTY spot as on its panel (today's candles and the latest
  tick); the future the same way from its own candles; an MCX contract as on its card
  (the feed's day candle). Spot XAUUSD and XAGUSD over the spot market's own day, as the
  owner set it: 18:00 to 17:00 the next day, New York time, so 04:30 to 03:30 IST while
  the US is on standard time (November to March) and 03:30 to 02:30 IST on daylight time
  (March to November). The change of clocks is followed from the New York time zone, not
  set by hand. Days open Sunday to Thursday; in the hour's break and over the weekend the
  day just ended stays on show. The range comes from the spot tracker's 1-minute candles
  and the minute in progress; the day is 23 hours, so the tracker keeps, and fetches at
  connect, 1,440 minutes (900 before), and a restart keeps the whole day. A replay reads
  it the same way, from the first spot tick recorded. (Built first on the UTC day, then
  on the MCX session; both changed the same day to this.)
- The future's day change is against its own previous close.
- A spot price with no recent tick is dimmed, as on the rates strip.
- With no login needed (the synthetic and replay feeds) there is neither a pill nor a
  button. The green Logout still turns red on hover and amber while it asks to confirm.

### 71. No Restore panels button; a note on the Dashboard tab

Asked for (2026-12-15): remove the top bar's Restore panels button, which is not needed,
so the top bar stays on one line; when a panel is minimised or closed, show an indicator
on the Dashboard button.

Status: built. Design in [spec.md](spec.md) §13.2; noted in [plan.md](plan.md).

Builder's calls:
- The indicator is a small count on the Dashboard tab, an amber outline (so it is not
  taken for the Trades tab's solid open-trade count), with the panels' names on hover:
  "2 panels minimised: Price chart, Headlines". It shows on every page, not only the
  dashboard.
- It counts every panel minimised, the option chain and headlines included. (Built with
  the headlines taken off the page counted as closed; E72 removed that state.) A panel
  only moved is still on show and is not counted.
- Nothing restores every panel at once any more: each is expanded from its own frame, or
  from the right-hand strip (E72). The default order comes back by moving the panels; the
  stored order is kept as it is.

### 72. Minimised headlines in the right-hand strip; no Headlines button

Asked for (2026-12-15): when Headlines is minimised, keep it in the right-hand vertical
strip as the options are; no need for a Headlines button on the top bar.

Status: built. Design in [spec.md](spec.md) §13.1 ("Right column with headlines") and
§13.2; noted in [plan.md](plan.md).

Builder's calls:
- The strip on the right edge holds every minimised right-hand panel, a button each with
  its name written down it: "option chain" (or "MCX options" on a metal tab), then
  "headlines". Each button expands its own panel only. With one panel minimised the other
  fills the column beside the strip; with both minimised the strip is all there is.
  Before, a minimised panel kept its title bar in the column, and the strip (one button
  expanding both) appeared only with nothing expanded.
- The Headlines button is gone from the top bar, and so is the headlines' hide (×): with
  no button to bring them back, a closed state would have no way out. Minimised is their
  only hidden state. A browser that had them taken off the page sees them minimised, in
  the strip, once (the old `tradedisha.newsHidden` key is read and removed).
- In the strip a minimised panel shows its name only, not its one-line summary (the new
  headlines count and the newest heading, or the chain's ATM line).
- The panel frame's hide (×) button, used only by the headlines, is removed.



### 73. Lots on every paper trade

Asked for (2026-12-16): an option to enter the quantity of lots while paper trading.

Decided with the owner: lots can be typed both on the signal card and on an option's ticket
from the chain (a future's ticket already had them, E28). On the signal card it is a
**Lots** box beside Paper trade, filled with the default; one click still opens the trade,
with no confirm step.

Status: built. Design in [spec.md](spec.md) §10.1 and §13 (SignalCard, TradeTicket); noted
in [plan.md](plan.md).

Builder's calls:
- Lots are a whole number from 1 to 100, as on a future's ticket. Anything else disables
  Paper trade, with the reason beside the box; the server refuses it too (409, "lots must
  be 1 to 100") and the signal stays active. A trade the paper bank cannot fund at those
  lots is refused as before.
- The box starts at the lots the market (NIFTY, GOLD, GOLDM, ...) last opened a trade with,
  else the default in Config (`paper.lots`; a bullion signal's contract,
  `bullion.<contract>_lots`). The signal card and the ticket share that memory. It lasts
  until the page reloads and is not stored: the Config default stays the lasting setting,
  and its help text now says the card and a ticket can change it.
- Lots are sent only once typed (or remembered). A box left at the default sends none, so
  the default in force at the fill applies, as before.
- The card shows the quantity the lots make (`qty`), and a bullion signal's "trades GOLDM
  ×3" follows the lots typed.

### 74. A chart of each trade

Asked for (2026-12-16): an icon on the trades to view a chart of the trade for the time it
was active, for open and closed trades.

Decided with the owner: the chart opens in a **drawer** (as Config and Data do), not a
pop-up, so no window gets lost or blocked. It draws the traded option's or future's price
with the entry and exit, and the **underlying alongside**, on a scale of its own. As first
built it also drew the target and stop as stepped lines and a marker at each hint change;
the owner had those taken off the chart (2026-12-16).

Status: built (approved 2026-12-16). Design in [spec.md](spec.md) §10.7 and §13.2
(TradeChart, TradeChartButton); noted in [plan.md](plan.md).

Builder's calls:
- The icon (a small line-chart, "Chart of this trade") is on every trade row on the Trades
  page, open and closed, and on each row of the dashboard's Open paper trades panel.
- The drawer is wider than the others (76% of the window, against 66%), and the chart fills
  the height under the facts, down to its notes; the price line is the boldest line (the
  owner's asks).
- Boxes over the chart, Underlying and Hints, show or hide each (the owner's ask); both
  on by default, remembered in the browser like the price chart's Sessions box.
- The window runs from two minutes before the entry to two minutes after the exit; an open
  trade's runs to now and grows once a second from the live trade frames (no polling).
- The server reads the instrument's recorded ticks (`ticks` for an option, `bullion_ticks`
  for a future) in `GET /api/paper-trades/{id}/path`, as the last price of each step: the
  smallest of 1 s, 2 s, 5 s, 10 s, 15 s, 30 s, 1 m, 2 m, 5 m that keeps the window under
  1,200 points. Ticks still waiting to be written are written first.
- The underlying: the index spot for an option (NIFTY spot), the metal's world spot for a
  future (XAUUSD, XAGUSD from cTrader), when recorded; the drawer says when there is none.
  Live, it grows from the index prices or the rates strip's spot quote.
- The entry price is a dashed line, with markers for the entry and the exit (with its
  reason). The underlying is a bolder line, its latest value labelled on the left scale,
  coloured by the owner's rule: light green while it moves towards the target, light red
  while towards the stop (an accent blue and then a plain soft gold were tried first).
  Decided with the owner: "moving" is the move over the minute before each point, so the
  colour holds steady rather than flickering at every tick; gold until it first moves. A
  call or long future is helped by the underlying rising, a put or short future by it
  falling. At the owner's request the right scale carries a pill each for the entry, the
  target, the stop and, once closed, the exit, the levels with no line across the chart:
  an open trade's as they are now, a closed one's as they ended. The hints, taken off with
  the target and stop lines at first, came back at the owner's request where the hint
  changes, never the same hint twice in a row, each a pill raised into a band above the
  lines with an arrow down to the point (the owner's ask: easy to pick out, pinpointed);
  pills that would overlap stack in rows: a Hold whose reason changes stays
  one Hold marker. An open trade's new hint is marked where it first showed. Hovering shows the time,
  the price, the underlying and the net P&L had the trade closed there
  (`lib/pnl.ts:netAt`).
- A running bar of the market's bias along the top of the chart (the owner's ask): each
  minute's bias from its close to the next, red for Bearish, grey for Neutral, green for
  Bullish, deeper the larger |bias| (a quarter strength at 0, full at ±1); hovering a
  stretch tells the close's time, the exact bias, label and strength. Builder's calls: it
  is the bias stored at each minute close (`bias_minutes`, the same as the 1-minute chart's
  hover), held for at most two minutes so a silent engine is not painted across; an open
  trade's bar grows from the bias frames; a third box, Bias, shows or hides it (on by
  default), and the hint pills sit just under it. Then (the owner's ask) the bar stamps the
  bias number where it moves 10% from the previous number. Builder's calls: 10% is read as
  0.10 of bias (ten points of strength, on a scale of −1 to +1), measured from the last
  number stamped, so a slow drift is stamped once it adds up; the first minute is always
  stamped; numbers compare as shown, to two places; the bar is 14 px high to hold them, and
  a stamp with no room beside the last one shown (a long trade zoomed out) is left out. Building it showed the hint arrows were
  drawn too far left while the underlying's left scale showed (by that scale's width); both
  are now placed after it.
- No ticks for more than a minute (a strike gone from the chain's window, a feed gap)
  breaks the line rather than drawing across the gap; a trade whose ticks were deleted
  (Data, Delete ticks) says so instead of a chart.
- Display only: nothing is stored, and the chart is never the bias.

### 75. A bias bar on the price chart

Asked for (2026-12-16): a bias / trend bar on the main chart like the one on a trade's chart
(item 74).

Status: built. Design in [spec.md](spec.md) §13.2 (PriceChart); noted in [plan.md](plan.md).

Builder's calls:
- It looks and behaves as the trade chart's: one shared component (`BiasBar`), red, grey or
  green by the label, deeper the larger |bias|, the number stamped at each 0.10 move with
  room, the exact value on hover.
- Each bias sits over the candle of the minute it was worked out for, as the 1-minute
  chart's hover already shows it (E63); the trade chart's bar instead holds each from its
  close, as the trade saw it, and stays so.
- It shows at every interval: at 10 s and 30 s a minute's bias spans that minute's bars; a
  5-minute bar takes the newest minute recorded within it, so the bar still forming shows
  the latest. The hover stays on the 1-minute chart only. The cTrader spot chart shows its
  contract's bias.
- A **Bias** box in the chart's side column, on every tab, on by default, one choice for
  every chart, remembered in the browser.
- The bar is kept off the price scale when the chart is scrolled (the trade chart's too).

### 76. Weight the bias by evidence

Asked for (2026-12-16): how to improve the bias and the signals, by industry practice and
success rate. Of three proposals the owner chose the first: weight each factor by how well
it predicts, measured on a month of data pulled from Upstox, then recommend.

Decided with the owner:
- NIFTY now; bullion researched and reported, built later.
- One month: the trading days 16/11 to 16/12/2026.
- Measure and re-weight only; entries, exits and price-action setups wait.
- A re-weighted bias runs in shadow first and is switched on evidence; the yardstick is
  net rupees per signal (win %, profit factor and total beside it).

Status: phase 1 (the research) done; the findings and recommendations are in
[bias_research.md](bias_research.md).

- *The challenger:* the re-weighted bias did no better out of sample, so the report
  recommends against phase 2 (a challenger in shadow in the app) for these weights.
- *A threshold trial:* raising `bias.entry_threshold` to 0.65 did better in both halves.
  The report proposes it as a parameter trial.
- *Waiting:* both are the owner's to decide.

Builder's calls:
- The research is a tool, `tools/research.py` over `tradedisha/research/`, with its data in
  `data/research/` (not in git). The recorded database is only read; the pull uses the
  app's Upstox login and never prints or logs the token.
- Each pulled day is replayed through the app's real pipeline (candles turned into four
  ticks a minute), so every factor is scored as the app computes it.
- The challenger's signals come from the app's own signal engine in the replay, as a
  never-tradable shadow, so both rules have the same levels, lapse, reversal and scoring.
- Train 16/11 to 05/12, test 08/12 to 16/12; 30-minute horizon; a factor needs |t| >= 2.

## Open

These came up in merged items and wait for the owner. They are not requirements.

### 8b. Chain parameters that are not read

Found in the docs review of 2026-11-19: `chain.strike_window` and
`chain.recenter_strikes` are parameters, so they show in the Parameters tab and can be
saved, but no code reads them. The option chain takes its width and re-centring from the
process settings `TRADEDISHA_STRIKE_WINDOW` and `TRADEDISHA_RECENTER_STRIKES` (defaults 10
and 2, restart needed). Editing them in the app does nothing.

To decide: wire the chain to the parameters (re-centring could take a new value at the
next minute close; the window width changes the subscriptions), or remove them from the
parameter model and `config/params.toml` so the editor stops offering them.

### 47.13. What R means

Raised in the frontend code review of 2026-12-10 (item 47). The trades summary
(`lib/tradeStats.ts`) takes the risk as `|entry − stop|`. The trade detail takes it signed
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
- The chart is `frontend/src/components/PriceChart/PriceChart.tsx` (lightweight-charts).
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
