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

Left for later when US prices were added (2026-12-09, items 17, 40 and 41): MCX options on
GOLD and SILVER (PCR, OI walls, implied volatility); daily candles with OI (multi-day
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
