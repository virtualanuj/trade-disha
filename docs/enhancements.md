# TradeDisha — Enhancements

The companion to [intent.md](intent.md): every improvement asked for after release
1.0.0, as it was asked, with what was decided, by whom and when, and where it was built.
The design is in [spec.md](spec.md) and the milestones in [plan.md](plan.md).

From time to time the owner compacts by hand: the enhancements are merged into intent.md
as if they had always been requirements. Until an item is merged, intent.md and this file
together are the requirements. Wording below such as "since", "now" or "superseded" is as
of the request.

**Merged into intent.md:** items 1 to 32 (items 1 to 22 compacted 25/11/2026, 23 to 32 on
27/11/2026). Items added after 32 are not merged yet.

## UI

### 1. Resizable panels

Make the panels resizable.

Status: built in Milestone E1 and checked in a browser. Requirement in
[intent.md](intent.md) ("The screen"); design in [spec.md](spec.md) §13.2 "Resizable
layout"; planned in [plan.md](plan.md) Milestone E1.

Decided in the spec: two draggable dividers (main column / option chain, and under the
price chart), with size limits, double-click to reset, and sizes remembered in the browser.

### 2. Collapsible right-hand panel

Make the right-hand panel collapsible (show/hide).

Status: built in Milestone E1 and checked in a browser. Design in spec §13.2 "SidePanel".

Decided in the spec: shown by default, the choice remembered in the browser. Hidden, a
narrow strip on the right edge brings it back at its previous width. The option chain
keeps updating behind the scenes, so the market view and signals are unaffected.

Since Milestone E2 the hide control is the option-chain panel's minimise button (item 5);
the strip and the remembered choice are unchanged.

### 3. DD/MM/YYYY date format

Use DD/MM/YYYY for dates on the UI.

Status: built in Milestone E1 and checked in a browser. Design in spec §13.3 "Dates";
planned in Milestone E1.

Decided in the spec: display only. The API, the config file and file names keep ISO
dates. Native date pickers follow the browser's locale and are left alone.

### 4. Collapsible details in the index top panel

Enhance the NIFTY top panel with a collapsible details view showing:

- the day's open, high and low, and where the price sits in the day's range
- the 52-week high and low
- previous close, and change and change % on the day
- futures premium over spot
- India VIX

The same view applies to BANK NIFTY through the index tabs.

Status: built in Milestone E1 and checked on the live feed. Design in spec §7.4 (the
statistics and their sources), §6.2 and §6.5 (new data), §13.2 "IndexTiles"; planned in
Milestone E1.

Data sources, confirmed against the Upstox documentation on 2026-11-13:
- Upstox has no 52-week high/low field, on the feed or in the quote API. It is computed
  from one year of daily candles
  (`GET /v3/historical-candle/{key}/days/1/{to_date}/{from_date}`), one request per index
  at start, then widened by today's high and low.
- India VIX is available as `NSE_INDEX|India VIX`.
- Checked on the live feed (spec §17): the computed 52-week figures match NSE's, and VIX
  ticks on the websocket like the other indices.

### 5. Minimisable panels

Asked for: view one panel full screen, restore it to the original layout, or minimise it
to make room for the others. Full screen was built and then dropped at the owner's
request (2026-11-13); minimise-in-place is what remains.

Status: built in Milestone E2 and checked in a browser.
Requirement in [intent.md](intent.md); design in [spec.md](spec.md) §13.2 "PanelFrame";
planned in [plan.md](plan.md) Milestone E2.

Decided with the owner on 2026-11-13:
- All eight panels get the same control: index, market view, signal, open paper trades,
  price chart, evidence, signals today, option chain.
- Minimise collapses a panel to its title bar where it sits, with a one-line summary; the
  panels below move up. Remembered in the browser.
- A minimised signal card or open-trades panel opens itself for a new signal or a newly
  opened trade, then stays down if minimised again until the next new one.
- The open paper trades panel is always on the page, even with none open, and sits
  second last in the main column, just above signals today.
- Built as one shared panel frame with no new library.

Not included: full screen for a panel; dragging panels to re-order them (re-ordering
with buttons is item 5a).

### 5a. Re-ordering the main column

Asked for (2026-11-16): move the panels in the left view up and down.

Status: built in Milestone E3 and checked in a browser on the live feed. Design in
[spec.md](spec.md) §13.2 "Panel order"; planned in [plan.md](plan.md) Milestone E3.

Decided with the owner on 2026-11-16:
- Up and down buttons on each panel's title bar, beside minimise. No drag-and-drop and no
  new library.
- Market view and signal are a pair: moving either moves both, so they stay side by side.
  *(Superseded by item 13: each now moves on its own.)*
- The order is remembered in the browser, and "Restore panels" puts it back.
- The index tabs stay at the top and the option chain stays in its own column.

## Signals

### 6. Earlier signals with fewer false ones

Asked for (2026-11-13): on live and replayed days the signals are too often false (the
bias flips or the option goes nowhere) and too often late (most of the move is over).

Decided with the owner on 2026-11-13:
- Use the part of the Upstox feed the app was discarding: bid and ask quantities over the
  five book levels, total buy and sell quantity, the exchange average price and the last
  traded quantity.
- **Setup, then trigger.** The bias only sets the direction, at a lower bar. The signal
  fires inside the minute when order flow on the futures and the ATM options agrees and
  the option's bid-ask spread is tight.
- Measure before changing anything: every signal is scored by what its option did next,
  and the trigger first runs in shadow beside today's rule. It goes live only if the
  scores say it is better.

Considered and not chosen: order flow as a fourth evidence group in the bias (still fires
only at minute close, and averaging dilutes it); tuning persistence and thresholds on the
existing inputs (fewer false signals only by making them later).

Status: Milestones S1 (recording and scoring) and S2 (order-flow trigger in shadow) built;
the order-flow fields are recorded live and the shadow rule has run on the live sessions of
16–18/11/2026. S3 (switch on, on evidence) waits for at least five live sessions of shadow
data. Requirement in [intent.md](intent.md); design in [spec.md](spec.md) §6.2,
§8.5, §9.5, §9.6, §11, §12; milestones S1 to S3 in [plan.md](plan.md).

Not included: targets and stops sized from theta, gamma and vega; choosing a strike other
than ATM (analysed, not built: see the strike ladder under Deferred); the 30-level order
book.

### 7. OI build-up vote reads the premium's direction

The ATM OI build-up vote counted any OI rise on a call as bearish and on a put as bullish,
as if all new OI were writing, so call buying in a rally voted bearish.

Decided with the owner on 2026-11-14: the textbook reading. The premium's direction
decides the side and the OI moved is the weight: a call whose premium rose is bullish, one
whose premium fell is bearish; a put is the mirror image. This matches the build-up badges
in the option chain.

Known and accepted: its sign now follows the premium's direction, so it overlaps with the
CE-vs-PE momentum vote. On the one recorded day (2026-11-13) neither the old nor the new
vote predicted the index's next 5 or 15 minutes, so this was decided on logic, not on
evidence; the scoring tool will say more as days accumulate.

Status: built. Design in [spec.md](spec.md) §8.2.

## Configuration

### 8. Editable, versioned config

Asked for (2026-11-16): edit the config in the app; version it with a number and a tag
the trader types; revert to an old version; keep it in a database table; link each signal
to its version and show the values on hover.

Status: built in Milestone C1 and checked in a browser on the synthetic feed. Design in
[spec.md](spec.md) §3.2 and §13.2; planned in [plan.md](plan.md) Milestone C1.

Decided with the owner on 2026-11-16:
- The database is the source of truth; `config/params.toml` only starts a new database
  off, and the "Reload config" button is gone.
- A revert saves the old values as a new version, so history is never rewritten.
- Each database (live, synthetic) has its own history, because a signal and its config
  version must be in the same database.
- Signals from before this change have no version.

Not included: a scorecard split by config version; comparing two versions side by side;
scoring a stored version with the offline tool.

### 8a. Config drawer

Asked for (2026-11-19): make the config dropdown a right-side panel; each parameter's and
factor's explanation shown clearly in the line below its name; tabs for the parameters,
the factors and the version history; clear ways to close it.

Status: built and checked by the owner in the app (commit a891615). Design in
[spec.md](spec.md) §13.2 (Config control); noted in [plan.md](plan.md) under "Config
drawer".

Decided with the owner on 2026-11-19:
- A drawer on the right over a dimmed backdrop, with tabs **Parameters**, **Factors** and
  **Versions**, opening on Parameters.
- The explanation sits on the line below each name, not behind an (i) button (tried first
  and dropped the same day); the limits go on a line of their own ("Allowed: …").
- Each factor gets a one-line plain explanation, beside its toggle.
- It closes from a clear ✕ Close button, its header line, the backdrop or Escape.

Builder's calls:
- Unsaved parameter edits are kept when a new version arrives (a factor flip, for
  instance); values not touched follow the new version.
- The factor explanations are written in `frontend/src/lib/factors.ts` (`FACTOR_HELP`),
  from [signal.md](signal.md) §3, since the backend's switch descriptions are only names.

### 8c. Config drawer: wider, with fuller help

Asked for (2026-12-09): make the config a full page instead of a drop-down. Asked what
that meant, the owner chose a wider drawer rather than a page, with the extra room used
for fuller help on each parameter and a valid-range hint at each input box.

Status: built, with unit tests. Design in [spec.md](spec.md) §3.2 and §13.2 (Config
control); noted in [plan.md](plan.md) under "Config drawer, wider".

Decided with the owner on 2026-12-09:
- The drawer stays a drawer over the dimmed dashboard, about two thirds of the window wide
  (66vw, at least 600px, never wider than the window).
- Each parameter shows, below its one-line help, what raising it does and what lowering it
  does (later / earlier for a time), its default, and the section of signal.md (or
  spec.md) that explains it.
- The allowed range sits directly under the input box, in place of the "Allowed: …" line.
- The drawer must not hide the top bar or the rates strip under it (the live NIFTY, BANK
  NIFTY, gold and silver prices): it and its backdrop open below them, over the main area
  only.

Builder's calls:
- The higher/lower text and the doc reference live in
  `backend/tradedisha/parameters/guide.py`, beside the model, and reach the editor through
  `/parameters/schema`. A test checks every editable field has an entry, every entry a
  field, and every reference a section that exists; so a new tunable needs a line there.
- A choice (`signal.entry_mode`, the bullion on/off switches, `macro.gift_direction`) has no
  higher/lower lines: its one-line help already names each option.
- The default is the value `config/params.toml` gives (the seed of version 1), read from
  the file when the schema is fetched; without the file there is none. When the saved
  value differs from it the row says "in force differs".
- The doc reference is plain text: the app does not serve the docs folder.
- The range hint is short ("0 – 1", "> 0, ≤ 1", "≥ 1, whole number", "HH:MM IST") and is
  the input's accessible description.

### 8b. Chain parameters that are not read (open)

Found in the docs review of 2026-11-19: `chain.strike_window` and
`chain.recenter_strikes` are parameters, so they show in the Parameters tab and can be
saved, but no code reads them. The option chain takes its width and re-centring from the
process settings `TRADEDISHA_STRIKE_WINDOW` and `TRADEDISHA_RECENTER_STRIKES` (defaults 10
and 2, restart needed). Editing them in the app does nothing.

To decide: wire the chain to the parameters (re-centring could take a new value at the
next minute close; the window width changes the subscriptions), or remove them from the
parameter model and `config/params.toml` so the editor stops offering them.

## Market data

### 9. Bullion tab

Asked for (2026-11-16): pull gold and silver real-time prices from Upstox; then, make
bullion a tab like NIFTY and BANK NIFTY with the useful details Upstox already provides.

Status: built in Milestone E4 and checked by the owner on the live feed (2026-11-16).
Design in [spec.md](spec.md) §6.6 and §13.2; planned in [plan.md](plan.md) Milestone E4.

Decided with the owner on 2026-11-16:
- The MCX futures of GOLD (₹ per 10 g) and SILVER (₹ per kg), not the minis. Upstox has
  no spot price; these are what Indian markets quote, not the international dollar price.
- One BULLION tab with both metals side by side, the gold/silver ratio, and a chart with a
  metal switch; the option chain is hidden there.
- All of the details on offer:
  - day stats and liquidity
  - a 1-minute chart
  - the contract's range and circuit limits
  - the next month and calendar spread
- Display only: no signals or paper trades. *(Superseded by item 10, Milestone E6.)*

Builder's calls:
- The contract rolls on expiry day.
- Ticks and candles are not recorded (MCX trades until 23:30), so synthetic and replay
  have no tab. *(Superseded by item 10: bullion ticks now go to their own table, and a
  replay can include them.)*
- The day's OI high and low are left out: Upstox sends 0 for MCX.
- The previous close comes from the feed's `cp`, falling back to the quote's
  `last_price − net_change`.

### 9a. NSE and MCX hours apart

Found while checking item 9 on the live feed (2026-11-16): after 15:30 the feed pill went
red although bullion was ticking, the BULLION tab showed "Market closed", and gold ticks
kept the index feed counted as live, which would hide an index outage.

Status: built in Milestone E5 and checked on the live feed, including a network drop on
BULLION while MCX was open. Design in [spec.md](spec.md) §6.6 "Hours and liveness", §13.2
and §14; planned in [plan.md](plan.md) Milestone E5.

Decided with the owner on 2026-11-16:
- MCX keeps its own hours and holidays; index liveness counts NSE ticks only.
- The top bar follows the tab: on BULLION the market pill shows MCX status and the feed
  pill's age is the newest bullion tick; a closed market's quiet feed is muted, not red.
- Closed, holiday and pre-open banners are a prominent amber band with a bold title;
  errors stay red.

Builder's calls:
- The MCX close is a setting changed by hand with the US season (23:30 or 23:55), not
  worked out from daylight-saving rules.
- An MCX outage is logged (`bullion_gap_start` / `bullion_gap_end`); at the time it changed
  nothing else, and since E6 it also pauses bullion signals and trades.

### 10. Bullion signals and paper trades

Asked for (2026-11-16): create signals and paper trades for bullion (gold, silver), with
the bullion engines offset from the minute close so all engines do not run at once.

Status: built in Milestone E6; the bias, evidence and panels were checked on the live
feed, and signal trades have run live since 17/11/2026. Design in [spec.md](spec.md) §6.6 and §9a, and [signal.md](signal.md) §13; planned in
[plan.md](plan.md) Milestone E6.

Decided with the owner on 2026-11-16:
- The near-month GOLD and SILVER futures (the full contracts already on the tab), long or
  short.
- Trend-only evidence (EMA cross, VWAP position, supertrend) on the bullion candles.
  *(Since items 16 and 17: also the dollar, the future's OI, order flow and the other
  metal.)*
- The full MCX session: signals 09:15–22:45, square-off 23:00, all editable.
- Bullion ticks recorded to their own table, with a bullion replay.
- Journal: GOLD, SILVER and a bullion total; "overall" stays index options only.
- Bullion bias and signals run `eval_offset_seconds` (20) after each minute close.

Builder's calls:
- Minute-close entry only; no trigger, order-flow or shadow rule for bullion.
- Cost = fixed per lot + a % of round-trip turnover (CTT and charges scale with value).
- Bullion signals are not scored by the outcome yardstick (it measures NSE spot).

### 11. Live signal levels

Asked for (2026-11-16): the signal panel should update entry, target and stop while the
signal waits for the trader.

Status: built in Milestone E7, with unit tests. Design in [spec.md](spec.md) §9.3 and
§10.1, and [signal.md](signal.md) §7; planned in [plan.md](plan.md) Milestone E7.

Decided with the owner on 2026-11-16:
- Show both the fired levels and the live ones on the signal panel.
- A paper trade takes the live levels from its fill.
- On expiry day the points convert with the option's live delta.

Builder's calls:
- Percentage signals keep the ratios they fired with, so a config edit after firing does
  not move an open offer.
- Live levels go out once a second, with open-trade P&L.

### 12. Net volume per candle

Asked for (2026-11-16): does Upstox give data to show net volume for each one-minute
candle?

It does not: the feed and the candle API give total volume only. It can be derived from
the recorded ticks (volume change, last price, best bid and ask). On the last recorded day
the quote rule alone classified 85 % of NIFTY and 90 % of BANK NIFTY futures volume.

Status: built in Milestone E8. Design in [spec.md](spec.md) §7.1 and §13.2; planned in
[plan.md](plan.md) Milestone E8.

Decided with the owner on 2026-11-16:
- Prints between bid and ask are signed by the tick rule.
- A histogram under the price chart, from the near-month future (the metal's future on
  BULLION), with buy / sell / net in the legend.

Builder's calls:
- Display only; the order-flow score keeps its own seconds-scale signing.
- Minutes backfilled at start have no side data and show no bar; a replay rebuilds the
  split from the recorded ticks.

### 13. One Market view panel

Asked for (2026-11-16): combine the market view and evidence panels into one "Market
view" panel, and move the signal out of the market-view row so the view gets the full
width.

Status: built in Milestone E9 and checked in a browser. Design in [spec.md](spec.md) §13.1
and §13.2 "Panel order"; planned in [plan.md](plan.md) Milestone E9.

Decided with the owner on 2026-11-16:
- The signal panel sits above Market view by default.
- Inside Market view the meter is on top, full width, with the evidence below.

Builder's calls:
- A layout saved in the browser before this change is carried over: the old market
  view + signal pair becomes Signal then Market view in its place, and the old Evidence
  position is dropped.
- The merged panel keeps the old market-view panel's minimise state.

Also asked (2026-11-16): make the bullion panel's details collapsible like the index
panel's. Each metal card keeps its price and change on show; the rest sits behind a
Details toggle, closed by default, one remembered choice for both cards.

### 14. Headlines

Asked for (2026-11-16): does Upstox provide a news API for NIFTY, BANK NIFTY, gold and
silver; then, a headlines panel on the right (show, hide, collapse) with relevant news
from Upstox, latest first.

Upstox's News API (live since 17/04/2026) gives news per stock only: index, F&O and MCX
keys return nothing, so there is no gold or silver news. Over 11 heavyweight stocks it gave
about 25 items in 7 days, much of it market wraps.

Status: built in Milestone E10; the owner checks it in the browser. Design in
[spec.md](spec.md) §6.7, §13.1 and §13.2; planned in [plan.md](plan.md) Milestone E10.

Decided with the owner on 2026-11-16:
- The purpose is a quick check on what is moving the market, not an input to the signal.
- Headlines share the option chain's column, below the chain, rather than a column of
  their own.

Also asked (2026-11-17): how to tell today's news from the latest, and some colour.
Decided: headlines grouped by day under Today / Yesterday / date headers, earlier days
muted; the time in accent for the last hour; an accent bar for headlines not yet seen; and
stock chips coloured by index (BANK NIFTY violet, NIFTY only neutral). No green or red,
since they mean bullish and bearish in this app and Upstox gives no sentiment. Left out:
relative times ("12m ago"), a pre-open label, and a MARKET tag for market wraps.

Builder's calls:
- One market-wide list for every tab, from a hand-edited list of the 30 heaviest NIFTY and
  BANK NIFTY stocks (one Upstox call).
- Each story shown once, with chips for every stock it was attached to; summary on click;
  link opens the article in a new tab.
- The backend polls every 180 s while logged in and pushes changes; nothing is stored.
  Asked for (2026-11-17): the interval is a config parameter, `news.poll_seconds`
  (30–3600 s), edited and versioned in the app like the others; a save applies at once.
- Collapse is the panel's minimise; hide is a × on the panel and a Headlines toggle in the
  top bar.

### 15. Sector indices on the Index panel

Asked for (2026-11-17): add sector indices such as auto, FMCG and IT to the NIFTY 50
Index panel, and move ATM into the details section.

Status: built in Milestone E11; the owner checks it in the browser. Design in
[spec.md](spec.md) §7.4 and §13.2 (IndexTiles); planned in [plan.md](plan.md) Milestone E11.

Decided with the owner on 2026-11-17:
- NIFTY shows the main ten sectoral indices: Auto, FMCG, IT, Pharma, Metal, Energy,
  Realty, Media, Fin Service, PSU Bank.
- BANK NIFTY shows its bank sub-indices in the same place: PSU Bank, Pvt Bank, Fin Service.
- Each sector shows its name, level and change %.
- Then (2026-11-17): each sector in a small box like the NIFTY 50 figures, three lines:
  name, value, and change with change % in brackets.
- Then (2026-11-17): the sectors collapse like the details section, and the sector name
  is easy to read (it was small and muted).

Builder's calls:
- The lists are a setting (`sector_indices`), not a config parameter: they change the
  feed subscription, which is made at start.
- The Sectors block starts open and is remembered once closed; closed, it shows how many
  sectors are up and down. The change is green up and red
  down like the index's own change, and the value flashes on a tick like spot; boxes run
  five across on medium screens and up; hover shows the full name and previous close.
- ATM moves on both tabs, with the strike count, into a first Details group, Options.
- Sector ticks are recorded like VIX, so replays show them.

### 16. Dollar, crude and bullion in the signal

Asked for (2026-11-18): include the dollar index, crude prices and the gold and silver
trends in the signal calculation.

Status: built in Milestone E12; the owner checks it on the live feed. Design in
[spec.md](spec.md) §6.8 and §8.6, and [signal.md](signal.md) §3.4; planned in
[plan.md](plan.md) Milestone E12.

Decided with the owner on 2026-11-18:
- Live with a small weight from the start (10 % of the index bias).
- The dollar from the Upstox feed: Upstox has no dollar index, so it is rebuilt from the
  NSE currency futures, alongside USD/INR itself.
- Gold counts as risk-off (bearish for the indices); silver is shown but not scored.
- Bullion too: the gold and silver bias also weighs the dollar (10 %).

Builder's calls:
- The macro weight is carved out of the others in proportion, so no saved config needed
  changing; when no macro price is live (synthetic, the currency market after 17:00) the
  share goes back and the bias is what it was.
- Each reading is the move over 30 minutes; full strength at 0.15 % (dollar), 0.10 %
  (USD/INR), 0.80 % (crude), 0.40 % (gold). Starting values, not yet tuned.
- For bullion USD/INR counts as bullish: MCX prices are world prices times USD/INR.
- Macro ticks are recorded with MCX ticks (`bullion_ticks`), so they never stretch an NSE
  replay, and replay with `replay_bullion`.

### 17. More Upstox evidence in the bullion bias

Asked for (2026-11-18): what Upstox data, beyond what is used, would help the gold and
silver futures bias; then build the first part.

Status: built in Milestone E13; to be tuned once some weeks of MCX ticks are recorded.
Design in [spec.md](spec.md) §8.4 and §9a, and [signal.md](signal.md) §13.3, §13.4;
planned in [plan.md](plan.md) Milestone E13.

What Upstox has that the bias did not read (checked on the recorded `bullion_ticks`):
- Already on the socket and recorded: the futures' OI, total buy and sell quantity,
  five-level book quantity, the exchange's average price and the day candle.
- On Upstox but needing new subscriptions or calls: MCX options on GOLD and SILVER (an
  option chain: PCR, OI walls, implied volatility), daily candles with OI (multi-day
  levels, a volatility-sized target and stop), the mini contracts, the MCX bullion index,
  NSE gold and silver ETFs.
- Not on Upstox: the international gold price, US yields, the US data calendar, global
  ETF flows, commodity news (Upstox news is NSE stocks only).

Decided with the owner on 2026-11-18:
- First part: the futures' OI build-up, order flow and the other metal's trend.
- On with modest weights straight away: trend 0.60, OI 0.15, flow 0.15, other markets
  0.10, although 2.5 recorded sessions showed no clear edge for any of them.

Builder's calls:
- Order flow is two votes in a new `flow` group: net traded volume, and the book's lean
  against its own 30-minute average (silver's book leans to the sell side for hours, so
  the raw lean would hold it bearish).
- The other metal's trend goes in the macro group; its trend votes, not its bias, so
  neither metal reads itself.
- A group with no live reading gives its share to the others, so at start the bias is
  what it was until the new votes warm up.
- Recording gaps exposed two faults, both fixed: a volume jump after a feed gap was
  signed as one trade (now counted but unsigned, for the index net-volume bars too), and
  the OI change compared across a gap (now warming).
- Replay of 16–18/11/2026 (no costs; overlapping signals): 168 bullion signals before,
  80 after; SILVER +0.04 % → +0.10 % per signal, GOLD +0.04 % → −0.02 %. Too little data
  to judge either way.

### 18. GIFT Nifty in the signal

Asked for (2026-11-19): include GIFT Nifty as a factor in the signal calculation; does
the Upstox feed carry it in real time?

Status: built in Milestone E14. Design in [spec.md](spec.md) §6.8 and §8.6, and
[signal.md](signal.md) §3.4; planned in [plan.md](plan.md) Milestone E14.

What Upstox has (checked 2026-11-19):
- Not in the NSE or MCX instrument files. Its global instrument file lists
  `GLOBAL_INDEX|SGX NIFTY` (GIFT NIFTY, 06:30 Monday to 02:45 Saturday) with a 120 s
  refresh: not real time. Quote, LTP and 1-minute candles (today and past days) work;
  the WebSocket is not documented for it.
- No GIFT Bank Nifty.

Decided with the owner on 2026-11-19:
- Used for the opening gap only: during NSE hours it is a delayed copy of the NIFTY future
  the bias already reads. The overnight move is a NIFTY vote that fades over the first
  minutes, with a parameter to follow or fade the gap.

Builder's calls:
- The move is GIFT against itself (previous 15:29 to 09:14), so its premium over spot
  cancels; full strength at 0.50 %, fading over 30 minutes, follow by default. Starting
  values, not tuned.
- A member of the macro group, sharing its 10 % with the live readings, rather than a
  group of its own, so no saved config needed changing.
- REST only, fetched once a minute after the open (nothing reads it before 09:16), and
  stored per day so replays and `tools/score.py` see it. The global file is not
  downloaded: the key is fixed and a rename would show as a logged fetch failure.

### 19. Switch factors off in the Evidence panel

Asked for (2026-11-19): an on/off toggle in the Evidence panel to enable or disable a
factor in the bias; all factors on by default.

Status: built in Milestone E15. Design in [spec.md](spec.md) §8.4 and
[signal.md](signal.md) §4; planned in [plan.md](plan.md) Milestone E15.

Decided with the owner on 2026-11-19:
- Per index or metal: crude off on NIFTY leaves BANK NIFTY, GOLD and SILVER alone.
- A quick switch, not a config version: a click makes no new version.

Builder's calls:
- What was off is still on record: every stored bias minute and signal marks each factor
  `enabled`.
- A factor switched off stays visible with its reading; its group's other live factors
  share its weight, and a group with every factor off hands its share to the others.
- A switch applies from the next minute close, never mid-minute, so a click cannot fire a
  signal between closes.
- Switches are kept in the database (`app_state`), so they survive a restart; replays use
  that database's switches, `tools/score.py` none.
- `info` rows (silver, a faded GIFT vote) get a switch too; it changes nothing.

Changed the same day (Milestone E16), decided with the owner:
- The switches move into the versioned config. They are flipped only in the Config control
  (since 8a, the Factors tab of the Config drawer),
  and each flip creates a version automatically with a fixed tag naming the change
  (`Factor NIFTY.pcr: off`).
- The Evidence panel shows each factor's switch state clearly, read only.
- Every factor starts on: switches set under E15 are not carried over.

Builder's calls (E16):
- A Factors tab in the Config control rather than a section of the Edit form: each flip is
  a new version, and the form started again on a new version, which would drop half-typed
  edits. *(Since 8a the form keeps unsaved edits across a new version; the tab stays.)*
- The typed editor does not list the switches, and a typed save keeps them as they are.
- A test keeps the switch names equal to the factors the engines produce, so a new factor
  cannot ship without a switch.

### 20. A paper bank account that funds paper trades

Asked for (2026-11-20): a fake bank account that funds trades. On each paper trade, check
the bank has the money and block it; on close, deduct the loss or deposit the profit. The
initial money is configurable in the Config menu.

Status: built in Milestone E17. Design in [spec.md](spec.md) §10.5; planned in
[plan.md](plan.md) Milestone E17.

Decided with the owner on 2026-11-20:
- A future blocks a margin % per metal (GOLD 10 %, SILVER 12 %, both parameters). An option
  blocks its premium. Both add the round-trip cost.
- One account for index options and bullion, and no data is ever deleted.
- Changing the opening balance is cash moving: a bigger amount deposits the difference,
  a smaller one withdraws it. P&L made so far keeps counting. (First built as a fresh
  account on each change; changed the same day.)
- The default opening balance is ₹25 lakh.

Builder's calls:
- The balance is worked out from the trades each time, not stored, so it cannot drift.
- A refused trade leaves the signal active, so it can be taken once money frees up.
- A futures loss can exceed its margin, so the balance can go negative; no new trade opens
  until money is deposited.
- A withdrawal is not capped by the free money (a Config save is not refused over the
  bank); available can go below zero, and new trades are refused until trades close.
- Saving the same opening balance again moves no cash. The journal lists every cash move.

### 21. Pause bullion signals around US data releases

Asked for (2026-11-23): what could be added to the bullion signal beyond the Upstox data
it already reads; then the owner chose a pause around US data releases as the first part.

Status: built in Milestone E18. Design in [spec.md](spec.md) §9a and [signal.md](signal.md)
§13.6; planned in [plan.md](plan.md) Milestone E18.

Decided with the owner on 2026-11-23:
- US data releases come from a hand-kept file, `config/us-events.txt`, no API.
- What the pause stops is configurable: new signals always; ending a waiting signal and
  refusing a manual paper trade are each a switch in Config.

Builder's calls:
- 15 minutes before and after each release by default; both 0 turns the pause off.
  Both extra switches are off by default.
- Times in the file are IST, converted by hand (08:30 New York is 19:00 IST in US
  standard time, 18:00 in daylight time), as MCX's close is changed by hand. FOMC
  decisions fall after the 22:45 end of bullion signal hours, so they need no line.
- The file is read at start, like the holiday files; a bad file is logged and bullion runs
  without a pause rather than not starting.
- A waiting signal ended by the pause is `lapsed`, not a new status.
- The bias is still worked out and stored during the pause; only firing stops. Open
  trades are never touched.

What else could be added to the bullion signal (listed on 2026-11-23, not built):
- Already on hand: MCX crude (subscribed for the index bias, unused by bullion), the
  gold/silver ratio trend, the calendar spread, day levels (opening range, previous close).
- On Upstox, needing new calls: MCX options on GOLD and SILVER (PCR, OI walls, implied
  volatility); daily candles with OI (previous-day high and low, pivots, an ATR-sized
  target and stop); the mini contracts; the MCX bullion index; NSE gold and silver ETFs.
- From data already recorded: a volatility regime; a 5- and 15-minute trend.
- Not on Upstox: international gold and silver (spot, COMEX), likely the strongest single
  input; US real yields, the actual dollar index, S&P futures, VIX; slow data (ETF
  holdings, CFTC positioning).

### 22. A page of executed paper trades

Asked for (2026-11-25): a view for executed paper trades.

Status: built in Milestone E19. Design in [spec.md](spec.md) §13.2 ("Trades page");
planned in [plan.md](plan.md) Milestone E19.

Decided with the owner on 2026-11-25:
- A separate page, not a dashboard panel or a change to the Journal: the TopBar has
  Dashboard · Journal · Trades, and the page is `#trades`.
- Each trade opens to its detail: levels, fills, P&L, the signal it was taken on and the
  evidence at that minute.

Builder's calls:
- Closed trades only; open trades stay on the dashboard, where they have live P&L and the
  Close button. Index options and bullion together, filtered by market and dates.
- Grouped by IST entry day, newest first, each day with its trade count, won/lost
  (net-positive) and net.
- The detail is fetched when a trade is first opened (`GET /api/paper-trades/{id}`) and
  kept while the page is open. It shows risk : reward from the fill and the result in R
  (net over the money between fill and stop), and what the signal's instrument did next
  (the outcome the scorecard uses).
- The evidence is the breakdown stored with the signal, shown in the same table as the
  dashboard's Market view panel; a factor switched off then reads "off".
- This is the "click-through to the originating signal's breakdown" the Journal page
  promised in the first spec and never had.

Follow-up from the owner (2026-11-25): remove from the Journal what the Trades page already
shows. The Journal's trade table is gone; it keeps the bank, the ledger and the summary
cards, and links to the Trades page. The table's Exit and Fill filters moved to the Trades
page.

Follow-up from the owner (2026-11-25): include open trades in the Trades page. They head
the page under "Open now" with their unrealised total, at the live price from the socket;
the Exit and Fill filters, which only a closed trade can match, hide them.

Follow-up from the owner (2026-11-25): an open trade can be closed from the Trades page.
Each open row has the dashboard's Close button: one click closes at the current price
(no confirm step, as on the dashboard), disabled while that trade's market has no live
price, and a refusal is shown with the server's reason.

### 23. Paper trades opened by hand

Asked for (2026-11-26): open a paper trade at will, without a signal.

Status: built in Milestone E20. Design in [spec.md](spec.md) §10.1 ("Opened by hand",
"Changing the levels"), §10.3, §12.1 and §13.2 (TradeTicket, LevelsEditor); planned in
[plan.md](plan.md) Milestone E20.

Decided with the owner on 2026-11-26:
- From the option chain (each call and put price opens a ticket for that strike, any
  strike in the window) and, on the BULLION tab, Buy and Sell on each metal's card.
- Target and stop are the signal rule's at the price, and the trader can change them on
  the ticket before opening.
- The target and stop of any open trade, from a signal or by hand, can be changed later,
  from Open paper trades and from the Trades page. Every change is recorded.
- In the Journal these trades have their own "Opened by hand" card and are kept out of
  overall, per index, bullion and per metal, so those still measure the signals. The bank
  counts them like any other trade.
- The same gates as a signal trade (market open, feed live, before the square-off, the bank
  can fund it, the US-release pause for bullion when it refuses trades), plus the signal
  cut-off: no index trade from 15:00 (13:00 on expiry day), no bullion trade from 22:45.
- One constant, `manual`, is the `signal_id` of every trade opened by hand (the owner's
  call, over a nullable column).

Builder's calls:
- Levels left as they are on the ticket are worked out again at the fill, as a signal
  trade's are; typed ones are kept. Either way they must stand at the fill (target above
  and stop below, mirrored for a short), or the open is refused with the reason. The same
  check runs on a change of levels, against the price then, so a change needs a live feed.
- `signal_entry` keeps the price the ticket showed and `slippage` is the fill minus it, so
  a hand trade records its ticket-to-click slippage as a signal trade does.
- Signal trades stay one click from the signal card; their levels can be changed once open.
- Signal trades are still not held to the cut-off: a signal fired at 14:59 can be traded
  until it lapses, as before.
- Each bullion card has its own Buy and Sell, rather than buttons for the focused metal
  only.

### 24. Target and stop in whole rupees

Asked for (2026-11-26): target and stop numbers should be rounded off to the nearest value.

Status: built in Milestone E20 (a follow-up to item 23). Design in [spec.md](spec.md) §9.3
("Whole rupees").

Decided with the owner on 2026-11-26:
- The nearest whole rupee, for every instrument (not the exchange tick).
- Everywhere: signal levels as fired and live, a paper trade's levels at its fill (from a
  signal or by hand), the ticket's levels, and levels the trader types or changes.

Builder's calls:
- Half a rupee rounds up.
- A level the rounding would put on or past the entry (a cheap option: entry 2.00, stop
  1.70 rounds to 2) moves out to the next whole rupee beyond it, so a trade never opens on
  its own target or stop. An option's stop keeps its 0.05 floor, so below a rupee the stop
  is 0.05.
- A typed level is only rounded, never moved: one that rounds onto or past the price is
  refused with the reason.
- A percentage signal's live levels keep the ratios of its rounded fired levels, so they
  can differ from the configured percentages by up to half a rupee over the entry (under
  1 % for premiums above ₹50).
- The ticket's and the editor's boxes step by a rupee; a decimal can still be typed and is
  rounded by the server.

### 25. Gold BeES and Silver BeES on the BULLION tab

Asked for (2026-11-26): add Silver BeES and Gold BeES to the BULLION tab.

Status: built in Milestone E21. Design in [spec.md](spec.md) §6.6 ("Gold and silver
ETFs") and §13.2 (BullionCards); planned in [plan.md](plan.md) Milestone E21.

Decided with the owner on 2026-11-26:
- To watch them alongside the MCX futures: display only, no signals or paper trades.
- Each ETF's own quote only: price, change, the day's range, previous close, ATP, volume,
  bid and ask, and the 52-week range. No comparison with the MCX price (Upstox sends no
  iNAV, so any premium would be an estimate).

Builder's calls:
- Nippon's GOLDBEES and SILVERBEES, by their `NSE_EQ` keys in the Upstox NSE file, listed
  in a setting (`bullion_etfs`), not a config parameter: they change the subscription,
  which is made at start.
- Each ETF's card sits under its metal's card and opens with the same Details toggle.
  *(Superseded by item 31: each card opens on its own; and by item 32: the ETFs have
  their own tab, NSE's BULLION.)*
- They are NSE instruments: NSE hours, counted as NSE ticks and recorded in `ticks` like
  the sector indices, so a replay of a later day shows them. While NSE is not trading the
  card keeps the last price with a muted "NSE closed" (or holiday, pre-open) note, since MCX
  trades on.
- They show only where the tab does (while the MCX futures are loaded); synthetic has none.
- The start quote and 52-week range are fetched on the live feed only; a replay shows
  them from the recorded ticks.

### 26. A rates strip under the top bar

Asked for (2026-11-26): a strip below the top menu bar with the current rates of NIFTY,
SENSEX, gold, silver, Gold BeES and Silver BeES.

Status: built in Milestone E22. Design in [spec.md](spec.md) §7.4 ("SENSEX"), §12 and §13.2
(RatesStrip); planned in [plan.md](plan.md) Milestone E22.

Decided with the owner on 2026-11-26:
- Each entry shows the price and the day change %.
- On every page. A click opens the entry's tab on the dashboard: NIFTY its tab, a metal or
  an ETF BULLION with that metal in focus; SENSEX is not clickable (it has no tab).

Builder's calls:
- SENSEX is new to the app: `BSE_INDEX|SENSEX` subscribed with India VIX and the sector
  indices, recorded in `ticks` and counted toward liveness like them, and sent in a new
  small `quotes` list (`GET /api/quotes`, `hello`, a `quotes` frame).
- NIFTY is the live spot, so the strip moves with the Index tile; its change % is against
  the stats' previous close.
- "Gold" and "silver" are the MCX near-month futures already on BULLION.
- All six always show, in a fixed order; a rate not known yet is "—" (synthetic has only
  NIFTY). Prices are formatted as on the cards; the change is coloured by its sign, so a
  small move still shows its side.
- A narrow window scrolls the strip sideways rather than wrapping it.

### 27. Hover previews on Trades, Data and Latency

Asked for (2026-11-26): hovering on Trades shows the open trades, on Data the data, and
on Latency the latency numbers.

Status: built in Milestone E23. Design in [spec.md](spec.md) §13.2 (TopBar, "Hover
cards"); planned in [plan.md](plan.md) Milestone E23.

Decided with the owner on 2026-11-26 (on the builder's proposal):
- Clicks are unchanged; hovering adds a read-only card under the button.
- Trades: every open paper trade, all markets, one line each with entry, now and live net
  P&L, and the total. Data: the stored-data figures (database size, ticks, days, oldest and
  newest day); deleting stays behind the click. Latency: p95 per hop against its budget,
  over budget in red, and the live receive and paint times.
- The card opens after about a quarter of a second (so passing over the bar opens
  nothing), also on keyboard focus, and closes on leaving or Esc; none while the full view
  is already showing.

Builder's calls:
- A click closes the card (the click does the button's own thing).
- The buttons' native tooltips are dropped, since they would cover the card; each card
  ends with a line on what the click does.
- The Latency card refreshes every 2 s while open, like the overlay; the Data card fetches
  once as it opens.

### 28. GOLDM and SILVERM, and lots per contract

Asked for (2026-11-27): enable GOLD, GOLDM, SILVER and SILVERM for bullion, and make the
default trading size configurable for each commodity.

Status: built in Milestone E24. Design in [spec.md](spec.md) §6.6 ("Minis"), §9a ("The
contract traded"), §10.1 and §13.2 (BullionCards, TradeTicket, SignalCard); planned in
[plan.md](plan.md) Milestone E24.

Decided with the owner on 2026-11-27:
- The minis are a trading choice per metal, not instruments of their own: the bias and
  signals stay on GOLD and SILVER; Config picks what each metal's signal trade opens
  (GOLD or GOLDM, SILVER or SILVERM), with default lots for each of the four contracts.
- Each mini has a card under its metal with Buy and Sell for a trade by hand.
- The ticket has a Lots box filled with the contract's default, which can be changed for
  that trade; one-click signal trades always use the default.

Builder's calls:
- `bullion.lots` becomes `gold_lots`, `goldm_lots`, `silver_lots` and `silverm_lots`; a
  version saved before has its `lots` read as all four, so it still loads.
- A mini trade is its metal's: GOLD's margin %, GOLD's journal row, the US-release pause.
  Its levels are worked out at the mini's fill; slippage is the mini's fill against the
  signal's GOLD entry.
- A configured mini that is not loaded refuses the signal trade with the reason, rather
  than trading the full contract (ten times the size).
- The signal card says what its trade opens ("trades GOLDM ×3"); trades name a mini
  ("GOLDM FUT long").
- Index option tickets have no Lots box (the request was for commodities); the API takes
  `lots` for any trade.
- The minis are not on the rates strip.

### 29. The BULLION tiles follow the metal switch

Asked for (2026-11-27): on BULLION, GOLD shows only the gold cards and SILVER only the
silver ones.

Status: built as a follow-up in Milestone E24. Design in [spec.md](spec.md) §13.2
(BullionCards).

Decided with the owner on 2026-11-27:
- The GOLD / SILVER switch, which already picks the metal for every other panel, also
  picks the cards: GOLD shows GOLD, GOLDM and GOLDBEES; SILVER shows SILVER, SILVERM and
  SILVERBEES. *(Superseded by item 32: GOLD and SILVER are MCX tabs, and the ETFs are on
  NSE's BULLION tab.)*

Builder's calls:
- The metal's card runs across the panel, with the mini's and the ETF's cards side by side
  under it (each stacks on a narrow window).
- The gold/silver ratio stays under the cards, since it needs both metals.
- The panel's minimised summary still lists both metals' prices and the ratio.

### 30. Details on the GOLDM and SILVERM cards

Asked for (2026-11-27): GOLDM and SILVERM get details like GOLD and SILVER.

Status: built as a follow-up in Milestone E24. Design in [spec.md](spec.md) §6.6
("Minis") and §13.2 (BullionCards).

Decided with the owner on 2026-11-27:
- The mini cards get the same Details as the metal cards: the day's range, ATP,
  liquidity (volume, OI, bid and ask, spread, buy and sell quantity), the contract's year
  and circuit limits, and the next month with the calendar spread.

Builder's calls:
- Each mini is loaded as a contract of its own, with its next month, start quote and
  one-year range (two more requests at start), so its card is the metal's card.
- One Details toggle still opens every card. *(Superseded by item 31.)*
- Every card's heading gives the rupees per point a lot (the mini card had it; the metal
  cards now do too).

### 31. Details open only the card clicked

Asked for (2026-11-27): Details should open and close only the card clicked, not all of
them on the page.

Status: built as a follow-up in Milestone E24. Design in [spec.md](spec.md) §13.2
(BullionCards).

Decided with the owner on 2026-11-27:
- Each bullion card's Details (GOLD, GOLDM, GOLDBEES, SILVER, SILVERM, SILVERBEES) opens
  and closes on its own.

Builder's calls:
- Each card's choice is remembered on its own (`tradedisha.bullionDetailsOpen.<card>`), so
  a reload keeps it; every card starts closed, and the old shared key is no longer read.

### 32. Tabs by exchange: NSE and MCX

Asked for (2026-11-27): NIFTY and BANK NIFTY are tabs in NSE, with a third NSE tab,
BULLION, showing SILVERBEES and GOLDBEES.

Status: built in Milestone E25. Design in [spec.md](spec.md) §13.1 and §13.2 (IndexTabs,
MCX tabs, NSE BULLION tab, RatesStrip); planned in [plan.md](plan.md) Milestone E25.

Decided with the owner on 2026-11-27:
- The tabs are grouped by exchange: NSE — NIFTY, BANKNIFTY, BULLION (the two ETFs); MCX —
  GOLD and SILVER.
- NSE's BULLION shows only GOLDBEES and SILVERBEES. Each MCX tab is what the BULLION tab
  was for that metal: the future, its mini, signal, market view, chart, open trades and
  signals today. The GOLD / SILVER switch goes; the tab picks the metal.

Builder's calls:
- Each group shows while it has data; a group with no tabs is left out.
- NSE's BULLION has no signal, market view, chart or trades to show, so its main column is
  the ETF panel alone and there is no option chain; the top bar and banner follow NSE.
- On an MCX tab the metal's card and its mini's sit side by side, with the gold/silver
  ratio under them.
- The rates strip opens GOLD and SILVER on their MCX tab and the ETFs on NSE's BULLION.
- The panel layout is shared by every tab, as before; the remembered metal choice
  (`tradedisha.bullionChart`) is no longer used.

### 33. The Journal as the bank statement; the summary on Trades

Asked for (2026-11-27): move the paper-trade journal cards to the Trades page, below the
executed trades. Fill the Journal page with a detailed view of the bank transactions.

Status: built in Milestone E26. Design in [spec.md](spec.md) §10.5 (Statement) and §13
(Journal page, Trades page); planned in [plan.md](plan.md) Milestone E26.

Decided with the owner on 2026-11-27:
- The Journal is a full statement: every cash move, oldest first (since item 39 the Bank
page, newest first by default). That is the opening
  deposit, deposits and withdrawals, and for each funded trade a "Blocked" row when it
  opened and a "Settled" row when it closed (block released, net P&L settled), each with
  the running balance, blocked and available. Filters: date range, kind, market.
- The summary cards follow the Trades page's Market, From and To filters; Exit and Fill
  narrow only the table.

Builder's calls:
- Nothing new is stored: the statement is worked out from `bank_ledger` and the funded
  `paper_trades`, as the bank's figures already are.
- The running figures are over the whole history, so a filtered row shows the bank as it
  stood. Cash moves belong to no market, so a market filter shows trade rows only.
- The opening deposit is always the first row: ledger rows carry the wall clock and
  trades the market clock (another day in a replay).
- The bank strip stays at the top of the Journal; the ledger table under it goes, since the
  statement holds its rows. A trade on the statement links to the Trades page.

### 34. Trades: a table that folds away, and side tags in place of colour

Asked for (2026-11-27): on the Trades page, make the paper-trade table collapsible
(show/hide). Do not colour the trade name (first column) green or red; tag it short, long,
call or put instead.

Status: built in Milestone E26. Design in [spec.md](spec.md) §13 (Trades page); planned
in [plan.md](plan.md) Milestone E26.

Builder's calls:
- The toggle sits at the top of the table's box and shows the count ("Hide the trades
  (3)"). Folding hides only the table; the filters and summary cards stay. The choice is
  remembered in this browser, and the table starts open.
- One neutral tag style for all four words, so the word carries the side. An option reads
  "NIFTY 25000 CE call"; a future "GOLD FUT short" (a mini, "GOLD GOLDM FUT long").
- Only the Trades page's first column changes; the dashboard's open-trades panel and the
  signal detail keep their colours.

### 35. A better summary on the Trades page

Asked for (2026-11-27): improve the summary on the Trades page, make it go with the
trades table, and include more useful information.

Status: built in Milestone E26 (it supersedes the summary cards of item 33). Design in
[spec.md](spec.md) §13 (Trades page); planned in [plan.md](plan.md) Milestone E26.

Builder's calls:
- "Goes with the table": the summary heads the table's own box and is worked out on the
  page from the rows the table shows, so every filter moves it, exit reason and fill
  included (item 33 had it follow only market and dates). It stays when the table is
  folded.
- Added: profit factor, per trade (expectancy) and average R, best and worst trade, max
  drawdown, the longest run of losses, costs, and open trades' live net, counted apart.
  Kept: net and gross, hit rate, average win and loss, exits by reason, average time held,
  and exits not on a live price.
- A compact "by market" table replaces the cards, with the same groups as before (Index
  options, Bullion, Opened by hand). A group is split into markets only when it has two or
  more, and the table shows only when the rows span more than one group or market.
- `/journal/stats` stays on the server, but the page no longer calls it.

### 36. Chart intervals: 10 s, 30 s, 1 m, 5 m

Asked for (2026-11-27): an option to see the charts at 10 seconds, 30 seconds, 1 minute
and 5 minutes, instead of the fixed 1-minute interval.

Status: built in Milestone E27. Design in [spec.md](spec.md) §7.1 (Chart intervals) and
§13 (PriceChart); planned in [plan.md](plan.md) Milestone E27.

Decided with the owner on 2026-11-27:
- The lines (EMA fast and slow, VWAP, supertrend) and the net-volume pane are recomputed
  on the chosen interval's bars, with the same functions and parameters.
- Index (NIFTY, BANK NIFTY) and MCX (GOLD, SILVER) charts both get the switch.

Builder's calls:
- Display only: the market view, signals and paper trades stay on 1-minute closes. Signal
  markers sit on the bar that holds their minute.
- Periods count bars, so a 9-bar EMA is 90 seconds at 10 s and 45 minutes at 5 m.
- 10 s and 30 s bars are built from ticks and survive a restart (today's stored ticks are
  replayed at start, except in replay). 5 m bars group the 1-minute candles, so they
  include backfilled minutes. Only closed bars are drawn, as before.
- One choice for every tab, remembered in the browser; 1 m is the default.

### 37. Open trades stand out on the Trades page

Asked for (2026-11-27): on the Trades page, highlight the active trades in the trade table
so they are easy to notice.

Status: built in Milestone E28. Design in [spec.md](spec.md) §13 (Trades page); planned
in [plan.md](plan.md) Milestone E28.

Builder's calls:
- An open trade's rows, including its levels editor and detail when opened, are tinted
  in the accent colour with an accent bar down the left edge. It is not green or red, which
  mean profit and loss there.
- A pulsing dot before the trade's name and on the "Open now" row says it is live. Under
  reduced motion the dot stays still.
- Open trades still come first under "Open now", as before.

### 38. GOLDM and SILVERM with their own signals

Asked for (2026-11-27): trade signals come only on SILVER and GOLD; they should consider
SILVER, SILVERM, GOLD and GOLDM.

Status: built in Milestone E29. Design in [spec.md](spec.md) §6.6 (Minis), §8.4, §9a and
§13 (MCX tabs, BullionCards); planned in [plan.md](plan.md) Milestone E29. It supersedes
item 28's "the minis are a trading choice" and item 32's metal-plus-mini MCX tab.

Decided with the owner on 2026-11-27:
- Each of the four contracts has its own market view and signals, from its own candles,
  OI and order book, and its signals trade that contract. A metal and its mini can
  disagree.
- Each mini has its own MCX tab: `[GOLD] [GOLDM] [SILVER] [SILVERM]`, each with its card,
  signal, market view, chart, trades and signal history.

Builder's calls:
- The peer a contract reads is the other metal's full future (GOLD and GOLDM read SILVER),
  since the full contract trades the most. The dollar and every bullion parameter are
  shared; the factor switches are per contract (`factors.goldm`, `factors.silverm`).
- A mini blocks its metal's margin rate and is quoted in its metal's unit.
- `bullion.gold_contract` and `silver_contract` are retired: a stored version that has them
  still loads, without them.
- History is kept as it is: a GOLDM trade a GOLD signal opened before this stays under
  GOLD. New GOLDM signals and trades are GOLDM's own, with their own summary row.
- The minis stay off the rates strip; the gold/silver ratio stays the two full futures'.

### 39. The Journal is the Bank page, newest first or oldest first

Asked for (2026-12-09): rename Journal to Bank, and let the date order of the Journal (Bank)
page be changed between ascending and descending.

Status: built, with unit tests. Design in [spec.md](spec.md) §13.1 (TopBar) and §13.2
(Bank page); noted in [plan.md](plan.md) under "Bank page".

Decided with the owner on 2026-12-09:
- The page is called Bank everywhere it is shown (the top-bar tab, with a bank icon) and
  its address is `#bank`; an old `#journal` link or bookmark still opens it.
- The statement opens newest first; the choice of order is remembered in the browser.

Builder's calls:
- The order flips from a "Newest first" / "Oldest first" button beside the filters or from
  the Date column header (↓ / ↑). Only the display flips: the server still sends the rows
  oldest first, each with the balance, blocked and available after it, so nothing is
  refetched and the running figures do not change.
- The API keeps its names (`/journal/stats`, `JournalQuery`), and the summary statistics,
  already on the Trades page, are untouched. The component is now `BankPage`.

### 40. US prices for bullion: GLD, SLV and UUP

Asked for (2026-12-09): a real-time bullion price feed from the US market.

Status: built in Milestone E30, with unit tests; run live against Alpaca's IEX feed since
09/12/2026 (enhancements 43 and 44 measured it). Design in [spec.md](spec.md) §6.8 (US
prices), §9a, §13.2 and §16; [signal.md](signal.md) §13.3 and §13.10; planned in
[plan.md](plan.md) Milestone E30.

What is available (checked 2026-12-09): Upstox has no US data apart from 20-second
index snapshots in its global instrument file (Dow, S&P 500, US Tech 100, Dow futures) and
no COMEX. Real-time COMEX gold and silver futures are paid (CME). The free real-time
option is a US exchange feed: IEX, through Alpaca's market-data API, which has the US
ETFs that track the metals.

Decided with the owner on 2026-12-09:
- Source: Alpaca's free IEX feed (a free account's key and secret in `.env`).
- Symbols: GLD (gold), SLV (silver) and UUP (the US dollar). UUP fills the evening gap
  of the bullion dollar vote, which goes dark when NSE currency futures shut at 17:00.
- Use: a vote in the bullion bias, each with its own factor switch; shown on the rates
  strip and the metal's card; recorded so replays and scoring see it.

Builder's calls:
- Market data only: Alpaca is also a broker, and only its market-data hosts are
  called (a test checks every address; there is no order path).
- Two votes in the bullion **macro** group, not a new group: `us_metal` (the metal's ETF;
  GOLD and GOLDM read GLD, SILVER and SILVERM read SLV; rising is bullish) and `us_dollar`
  (UUP; rising is bearish), each `clamp(move% / full%)` over `macro.us_window_minutes`
  (15). `bullion.macro_weight` stays 0.10, to be raised by hand if they earn it.
- No US hours table: a price older than `macro.max_age_seconds` is not live and its vote
  carries no weight, so outside US trading the votes rest and their share goes back.
- IEX carries a few % of US volume, so only prices are used, never its volume.
- US ticks go on the same tick bus as `US|<symbol>` keys, a side market like MCX: never the
  index candles, NSE or MCX liveness, or `ticks`; recorded in `bullion_ticks`, so a replay
  with `TRADEDISHA_REPLAY_BULLION=true` has them.
- The frontend names GLD/SLV/UUP (and since item 41 TIP, GDX, SIL) itself (the backend's
  `us_symbols` default); changing that setting would also need `lib/rates.ts`.

### 41. More US evidence for bullion: real yields and miners

Asked for (2026-12-09): which Alpaca data could make bullion signals better; the owner said go
ahead with the builder's recommendation.

Status: built in Milestone E31, with unit tests; TIP, GDX and SIL recorded live since
09/12/2026. Design in [spec.md](spec.md) §6.8 and §9a, [signal.md](signal.md) §13.3 and
§13.10; noted in [plan.md](plan.md) Milestone E31. Builds on item 40.

What Alpaca has (checked 2026-12-09 in its docs, and its public crypto endpoint):
- Free stock feed: real-time IEX for any US stock or ETF, up to 30 symbols on the one
  socket; history back to 2016 with only the last 15 minutes withheld.
- Options: snapshots with implied volatility and greeks. The free feed is "indicative"
  (trades delayed, quotes modified); the accurate OPRA feed is a paid plan. No open interest
  in the docs.
- News articles (stocks and crypto); fixed-income latest prices (no yield fields
  documented); crypto 24/7, including PAXG (gold-backed), but only a handful of trades an
  hour.
- Not available: COMEX futures, the dollar index, an economic calendar, stock depth past
  the best bid and offer.

Decided (the builder's recommendation, which the owner accepted on 2026-12-09):
- **Real yields:** TIP, the inflation-protected Treasury ETF, a new vote `us_real_yield`
  for every metal: TIP rising (real yields falling) is bullish. The strongest known macro
  driver of gold.
- **Miners:** GDX for GOLD and GOLDM, SIL for SILVER and SILVERM, a new vote `us_miners`:
  miners rising is bullish. They often lead the metal during the day.
- Both in the bullion macro group with factor switches, over `macro.us_window_minutes`,
  each with its own full-strength parameter; warming outside US hours like items 40's votes.
- Shown on the metal's card (TIP and its miners beside the ETF); the rates strip keeps GLD,
  SLV and UUP so it does not grow too long.
- Later, not in E31: a volatility gauge from GLD/SLV options' implied volatility, to size
  targets and stops, once bullion signals are scored (the free options feed is rough);
  FXE/FXY to widen the US-hours dollar; Alpaca news on the page; CPER for silver.

### 42. Show or hide all the NSE tabs

Asked for (2026-12-09): show/hide all NSE tabs.

Status: built, with unit tests. Design in [spec.md](spec.md) §13.2 (IndexTabs); noted in
[plan.md](plan.md) under "Hiding an exchange's tabs".

Builder's calls (the request was one line):
- The exchange label in the tab bar is the switch: "NSE ▾" hides NIFTY, BANKNIFTY and
  BULLION, leaving "NSE ▸ 3"; a click shows them again. MCX has the same switch.
- Display only: the feed, the bias, the signals and the paper trades of a hidden exchange
  carry on.
- The choice is remembered in the browser (`tradedisha.hiddenExchanges`).
- The last open exchange cannot be hidden, so there is always a tab to show; its label is
  then plain text.
- Hiding the exchange of the selected tab moves to the first open tab (NIFTY → GOLD), and
  so does a page that opens with that exchange hidden.
- Asked for the same day: GOLDBEES and SILVERBEES move two places left on the rates
  strip, to NIFTY, SENSEX, GOLDBEES, SILVERBEES, GOLD, SILVER, so the NSE prices sit
  together before MCX's.
- Asked for next: hiding the NSE tabs hides NIFTY, SENSEX, GOLDBEES and SILVERBEES on the
  rates strip as well. Builder's call: hiding MCX likewise takes GOLD and SILVER off the
  strip; the US prices (GLD, SLV, UUP) belong to neither exchange and always stay.

### 43. MCX and US price latency, measured like NSE's

Asked for (2026-12-09): how to improve the speed of getting and showing the tickers for NSE,
MCX and the US bullion prices. The owner sees prices freeze or lag. Decided: measure MCX
and US latency as NSE's is measured, before changing anything.

Status: built, with unit tests. Design in [spec.md](spec.md) §14a (Measurement) and §13.1
(the Latency hover card); noted in [plan.md](plan.md) under "MCX and US latency".

Found while looking (live.sqlite, 2026-12-08 and 09):
- NSE in market hours is well inside the budget. Ingest → WS sent is about 7 ms at p50
  and 15 ms at p95; WS → browser is ≤ 5 ms; browser → painted is ≤ 7 ms.
- MCX and US had no measurement at all: only NSE `tick` frames were timed.
- The freezes on 09/12 between 13:02 and 15:00 were the Mac asleep on battery. macOS's
  power log shows "Maintenance Sleep … 902 secs", with a few seconds awake in between.
  `feed_events` has matching feed gaps of about 900 s, and the loop-lag sampler woke once
  every 15 minutes. The app was not running then; nothing in it was slow.

Builder's calls:
- **Same hops, suffixed by market.** The NSE names stay as they were, so the stored
  history carries on; MCX and US get `_mcx` and `_us`. No migration: `hop` is text.
- **What counts.**
  - Only a frame an MCX or US tick set off is timed for that market, and it says so
    (`lat`).
  - An ETF-only `bullion` frame and a SENSEX-only `quotes` frame count for neither.
  - Currency and crude ticks are not tickers and are not timed.
- **US source time.** The US source hop starts at the exchange trade time, unlike Upstox's
  send stamp, so it is the true exchange-to-app delay. The overlay labels it that way.
- **Display.** The hover card shows NSE, MCX and US side by side. The `?debug=1` overlay
  has a section per market. Both use the same budgets.

Fixed after a code review (2026-12-10, item 7 of the review):
- **The bullion evaluation lag is reported.** `bullion_eval_lag` (spec §6.6) has been
  recorded every bullion minute but was never in `HOPS`. Neither `/api/metrics` nor
  `latency_samples` had it, so a slow bullion evaluation could not be seen. It is now a
  hop, shown in the full latency overlay with no budget, since it is the 20 s offset by
  design.

### 44. Performance: drop US quotes no signal uses

Asked for (2026-12-09): how to improve performance; give suggestions.

Status: built, with unit tests. Design in [spec.md](spec.md) §6.8 (US prices); noted in
[plan.md](plan.md) under "US quote filter".

Measured (enhancement 43's first evening, 09/12 20:19–21:23 IST):
- **Fast enough.** The browser hops and the NSE and MCX paths are well inside the budget.
- **The US quote flood.**
  - Alpaca sent about 133 US ticks a second, and 99.6% of them were bid/ask quote updates.
    In 30 minutes GDX sent 134,315 quotes against 560 trades.
  - That was 471,520 US rows in an hour, about 3 million a night, three times all of NSE's
    day.
  - Event-loop lag p95 rose from 1–2 ms before the first US tick to 11–21 ms.
  - US app → WS sent sat at 45 ms against a 50 ms budget, because the ticks never stopped.
- **The freezes seen in the day.** These were the Mac asleep on battery, 13:02–15:00, not
  the app.

Decided with the owner on 2026-12-09:
- **Cut only data that no signal uses, and not drastically.** A 5-second heartbeat for all
  quotes, which would have cut about 98% of US ticks, was turned down.
  - Among the remaining options (exact repeats only, about 8%; keep every quote), the
    owner chose to drop quotes that move only the sizes, about 73% of US rows. Every trade
    and every bid/ask price change is still recorded.
- **Leave out keeping the Mac awake** (`caffeinate`, an "app suspended" event).

Builder's calls:
- **A heartbeat for freshness.** Without one, UUP would have gone more than 3 minutes
  without a tick 5 times in the last hour instead of 2, and each time its vote turns off.
  A size-only quote is therefore still sent once 10 s have passed since the symbol's last
  tick.
  - That is well under the 30 s floor of `macro.max_age_seconds`, so the votes' freshness
    and the page's dimming are as before.
- **Re-check MCX after this.** MCX's source → app delay (about 100 ms at p50 against NSE's
  5–8 ms) is to be measured again once the event loop is quieter. If it stays, it is on
  Upstox's side.

### 45. NSE work stops at the close, and a new day starts clean

Asked for (2026-12-09): does the app pull NSE data after NSE has closed? What was found is
below; the owner asked for an enhancement to stop NSE work after the close.

Status: built, with unit tests. Design in [spec.md](spec.md) §7.1 (the NSE session), §4
(the login callback) and §14; noted in [plan.md](plan.md) under "NSE hours and a new day".

Found (live.sqlite):
- **The socket.** All 116 keys (103 NSE) stay subscribed all evening; nothing unsubscribes
  at 15:30. Upstox sends nothing new for NSE after the close, only one snapshot of every
  subscribed key each time the app subscribes again.
  - On 09/12 there were 24 bursts of 103 rows between 16:00 and 21:40, from app restarts
    and socket reconnects: about 2,500 rows in `ticks`, all at unchanged prices.
- **REST.** Each start re-fetches NIFTY's and BANKNIFTY's day candles, baselines and
  52-week range (the `backfill` event). Headlines are polled every `news.poll_seconds`
  while logged in, at any hour. GIFT Nifty is fetched only in NSE hours
  (`GiftNifty.due`).
- **The NSE pipeline does not stop.**
  - `CandleBuilder.flush_stale` and the carry-forward close a NIFTY and BANKNIFTY spot and
    future candle every minute after the close, until midnight. On 09/12 that was 273 per
    key; 220 of NIFTY 50's were synthetic and there were only 2 distinct closes.
  - Each spot close runs the bias engine, which stores and pushes NIFTY and BANKNIFTY bias
    every minute (274 rows each on 09/12, to 21:39).
  - No NSE signal fires, because the time gates hold, and MCX is not affected.
  - It happens most days: 290–486 after-close NIFTY candles a day since 26/11.
- **A process left running overnight opens the next day on a flat window.** A login on a
  running process does not rebuild the session (`FeedSession.start` is idempotent), and the
  carry-forward also ran from midnight.
  - The session ran from 02/12 11:30 to 03/12 20:29. At the 09:15 open on 03/12, 399 of
    the 400 NIFTY 50 candles the indicators read were flat fillers at one price.
  - No NSE signal fired before noon that day, against 3–23 on the other weekdays since
    30/11. That fits the flat window, but does not prove it.
  - The same run also kept 02/12's instruments: the expiries, strikes and option chain
    resolved at the start.

Decided with the owner on 2026-12-09: items 1 to 3 below, as proposed; 4 not built.
1. **No NSE candles outside the session.**
   - The NSE `CandleBuilder` opens a candle only for a minute inside the trading session,
     `[open, close)` on a trading day by `MarketClock`, and never carries one forward past
     the close or before the open. The 15:29 candle still closes, through the tick or the
     flush.
   - NSE ticks outside the session still update prices (the tiles keep the last price)
     and are still recorded.
   - This applies only where hours are enforced (`hours_enforced`). The synthetic feed
     keeps ticking around the clock for tests.
   - MCX candles keep their own hours (`mcx_clock`), unchanged.
2. **No NSE bias after the close.** This follows from 1, since the bias runs on spot
   candle closes. The meter keeps the 15:29 reading under the banner's "NSE MARKET
   CLOSED".
3. **A new trading day starts a fresh NSE session.**
   - The first login of a new IST day restarts the session when it was started on an
     earlier day. The Upstox token ends at 03:30, so each trading morning already needs a
     login.
   - The restart does what a process restart does: today's instrument file and expiries,
     the strikes resolved again, the day's candles backfilled.
   - `FeedSession.start` stays idempotent within a day.
4. **Not proposed: unsubscribing the NSE keys at the close.** Upstox sends nothing for
   them after the close except the snapshot on subscribing, and 3 subscribes afresh every
   morning, so it would add moving parts for no gain. The owner may still ask for it.

Builder's calls:
- **The session test lives in the candle builder** (`CandleBuilder(session=...)`,
  per key), given NSE hours by `MarketClock.in_session`.
  - The **pre-open** (09:00–09:15) is outside it as well, so the day's first candle is
    09:15's.
  - A tick outside the session still ends the candle in progress.
  - `seed` skips stored candles outside it, so a restart after the close cannot load
    the evening fillers already in `candles_1m`.
  - The chart's 10 s and 30 s bars use the same test for index keys; the metals keep MCX's
    rules.
- **The new day's restart is a fresh session object, not a rewiring of the old one.**
  - The old one is stopped and replaced by `FeedSession.fresh()`, built from the same
    arguments, so nothing of yesterday's wiring can linger.
  - `AppState.start_session` does it, called from the login callback.
  - The WS hub re-attaches on `SessionReplaced` and sends each open page a fresh `hello`.
- **NSE ticks are still recorded after the close.** About 2,500 rows an evening, the
  snapshots; dropping them would save little.

Fixed after a code review (2026-12-10). The owner asked for the review's items 1–7; 1–6 are
here, and 7 is under enhancement 43:
1. **A failed new-day start no longer leaves the pages without a feed.** The hub followed
   the fresh session only when its start succeeded. After a failure (a network blip at
   the morning login), a retried login started the new session without the hub, and no
   frame reached a page until a restart. The hub now follows in a `finally`.
2. **Two logins at once replace the session once.** Both used to stop the old session and
   start their own fresh one, leaving two feeds that recorded every tick twice and two hub
   attachments that sent every frame twice. `AppState.start_session` now takes a lock and
   checks the day again inside it.
3. **Quiet minutes before the close are carried forward again.** The session rule
   returned before the gap fill, so a feed silent from 15:25 whose next tick came after
   15:30 left 15:26–15:29 out. That was a hole in the candles and the chart, and the 15:25
   five-minute block never completed. A tick outside the session now carries the last
   candle up to the close and stops there.
4. **The pusher survives a stale entry.** A price or chain queued by the old session could
   reach the pusher after the swap, when the new session had no such index yet. The
   `KeyError` ended the task, and no page got another frame. Unknown indices are now
   skipped, and a failed pass is logged and the next carries on.
5. **No stale flow after a reconnect.** Flow readings queued while no page was connected
   (during the Upstox login redirect) were sent after the fresh `hello`, so yesterday's
   flow score showed as current. They are now dropped with the rest.
6. **A start that runs past midnight keeps its day.** `started_day` was read after
   `_start()`, which can take many seconds, so a start that began at 23:59:50 counted as
   the next day's, and that morning's login kept it. The day is now read before.

### 46. UI performance: a smaller `hello`

Asked for (2026-12-09): UI performance improvements. What was measured is below; the owner
approved building suggestion 1a.

Status: built, with unit tests. Design in [spec.md](spec.md) §12.2 (the `hello` frame);
noted in [plan.md](plan.md) under "A smaller hello".

Measured (the running app, 09/12 evening; NSE closed, MCX and US live):
- **The page is fast.**
  - Main-thread script was 11–16 ms a second while prices streamed (about 1.5%), and layout
    about 1 ms a second.
  - There were no long tasks, except one 51 ms task when the Config drawer opens.
  - A tab switch was handled in 7–22 ms. Trades, Bank and Data each opened in under 100 ms.
  - Tabs painted about 90 ms after a cold load.
  - The heap was 11–13 MB, with every live list in the store capped.
  - Receive → paint was under 8 ms p95 for every market.
- **The `hello` was 1.5 MB, and it grows through the day.**
  - Bullion candles were 706 KB (824 for each of 4 contracts). Today's 134 signals were
    433 KB, 341 KB of it their evidence (`breakdown`). Index candles were 273 KB.
  - It is sent at every page load and reconnect, and to every page after a new-day login.
    The backend took 48–69 ms to build it, on the event loop that handles the ticks.
- **Most of that evidence is never read.** The page reads a signal's evidence only for the
  signal card, from `signals_active`. The "Signals today" list and the chart markers do
  not read it, and the Trades page fetches a trade's signal over REST.

Decided with the owner on 2026-12-09:
1. **Built: today's list in `hello` comes without its evidence.** The signals on offer
   (`signals_active`) keep theirs, so the page looks exactly as before.
2. **Not built: loading a metal tab's candles on first open.** It would cut the `hello` by
   about half again, but it would show a brief "loading" on a tab's first open and break
   the rule that `hello` replaces all live state.
3. **Not built: drawing only the Config drawer's open tab** (about 30 ms saved on a click
   that already feels instant).

Builder's calls:
- **A type of its own.** The list is `SignalBriefOut` (`SignalOut` without `breakdown`),
  on both sides: TypeScript refuses code that reads evidence from the history, and
  `today_signals` skips decoding the stored evidence JSON as well as sending it.
- **Only the `hello` changes.** A `signal` frame still carries the whole signal, for the
  signal card; the store keeps only its brief in the history (since the review fixes in
  enhancement 47), so the history does not grow its evidence back through the day. REST
  (`/api/signals`, `/api/signals/{id}`) is unchanged.

### 47. Fixes from a frontend code review

Asked for (2026-12-10): a full frontend code review. The owner then said "fix": the
review's items 1–7, its nits 8–12, 14 and 15, and four corrections to the backend review's
item 7 (enhancement 43). Item 13 waits for the owner (below).

Status: built, with unit tests. Design in [spec.md](spec.md) §12.2 (the socket), §13
(StatusBanner, the price chart) and §13.4 (the store); noted in [plan.md](plan.md) under
"Frontend review fixes".

Fixed:
1. **The theme is applied before the chart reads its colours.** `useTheme` set the page's
   `data-theme` in a passive effect, which runs after its children's, so the chart drew
   its first colours, and the colours after each toggle, from the theme before. It now
   uses a layout effect.
2. **A lost connection shows at once.** The lost-backend band waited for a failed retry;
   it now shows as soon as a page that was connected starts reconnecting. The first
   connect of a page load still shows none.
3. **A half-open socket is dropped.** Nothing noticed a socket the network left open but
   silent: prices froze with no banner. The page now pings every 5 s and drops the socket
   after 15 s without a frame, then reconnects (spec §12.2). A dropped or stopped
   socket's late close event no longer changes the next one's state.
4. **The chart redraws when a series is replaced.** It drew a new bar with `update` when
   the series had grown by one, even when a load had replaced it with a different series
   of that length. It now checks that the new series extends the drawn one (by the last
   bar's time).
5. **A trade's outcome stays current.** The trade log cached a trade's detail on first
   open, so an outcome still being scored was shown as it was then. Opening it again now
   refetches quietly while the outcome is not final.
6. **The config version chip says "same as in force" only when it is.** For a version
   with no changed fields that was not the one in force, it said so wrongly.
7. **Interval charts keep the bars that arrive while they load, and retry.** A
   `chart_bar` frame that came during `GET /chart` was lost when the load landed, a slow
   answer for an earlier interval could overwrite the chosen one, and a failed load never
   tried again. Bars are now held (up to 100) and merged, a superseded answer is dropped,
   and a failed load retries after the next `hello`.

Nits fixed: an MCX tab's candles no longer re-render an NSE tab (8); the `useView` setter
is stable (15); the per-index `lastFrameAt`, which nothing read, is gone (10 and 14); a
`signal` frame's evidence is not kept in the history (12, enhancement 46); a failed
re-quote for typed lots keeps the ticket and shows the reason beside it (9); and the
option-chain ticket reads its price from its own index's chain and, when the strike has
left the chain's window, marks the price "not live" and sends no quote (11).

Corrections to enhancement 43's `bullion_eval_lag` row: it sits in the MCX section of the
latency overlay, is read from its MCX column, shows no budget, and is never coloured as
over budget.

Waiting for the owner:
- **Item 13, what R means.** The trades summary (`lib/tradeStats.ts`) takes the risk as
  `|entry − stop|`. The trade detail takes it signed by side and shows no R when it is not
  positive. They agree for every normal trade and differ only for one whose stop is on
  the wrong side of its entry (a typed stop, or a fill past the stop). Which one is meant
  is the owner's call.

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
