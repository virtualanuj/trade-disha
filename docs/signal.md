# How the signal engine works

This document explains, end to end, how TradeDisha decides to raise a "buy call" or "buy
put" signal: what data goes in, how it becomes a single bias number each minute, the two
entry rules, how targets and stops are set, how a signal ends, and how every signal is
scored afterwards. Section 1 sets out what every market shares; Part A (sections 2 to 13)
is NIFTY's engine, which buys a call or a put, and Part B (sections 14 to 24) the engine
for gold and silver, which buys or sells a future. NSE's shares have no bias and no signals:
they are traded by hand (spec §27), so they are not in this document.

It describes the code as it stands. The design reference is spec.md: spec §7 (what the
markets share), spec §19 and §20 (NIFTY), and spec §24 and §25 (gold and silver). Most
tunable numbers mentioned here are config parameters (sections 12 and 23) and the values
quoted are the shipped defaults. A few are process settings in `.env` that need a restart
(`TRADEDISHA_FEED_LIVE_MAX_TICK_AGE_MS` 5 s, `TRADEDISHA_RISK_FREE_RATE` 6.5 % and
`TRADEDISHA_BULLION_LIVE_MAX_TICK_AGE_MS` 15 s), and a few are fixed in the code (the 15 % fallback IV, the
10-minute pre-move of lateness, the 5-minute gap the bullion OI vote tolerates).

Each section starts with a **Note** that explains the terms it is about to use.

## Contents

1. [What the markets share](#1-what-the-markets-share)

**Part A. NIFTY**

2. [The big picture](#2-the-big-picture)
3. [Inputs](#3-inputs)
4. [Step 1: nine indicators vote](#4-step-1-nine-indicators-vote)
5. [Step 2: the votes become one bias](#5-step-2-the-votes-become-one-bias)
6. [Step 3: order flow](#6-step-3-order-flow)
7. [Step 4: the entry rules](#7-step-4-the-entry-rules)
8. [Step 5: building the signal](#8-step-5-building-the-signal)
9. [Step 6: how a signal ends](#9-step-6-how-a-signal-ends)
10. [The shadow engine](#10-the-shadow-engine)
11. [Scoring every signal](#11-scoring-every-signal)
12. [Parameters](#12-parameters)
13. [Where the NIFTY code is](#13-where-the-nifty-code-is)

**Part B. Gold and silver**

14. [The big picture: gold and silver](#14-the-big-picture-gold-and-silver)
15. [Inputs](#15-inputs)
16. [Step 1: the indicators vote](#16-step-1-the-indicators-vote)
17. [Step 2: the votes become one bias](#17-step-2-the-votes-become-one-bias)
18. [When it is worked out: the offset](#18-when-it-is-worked-out-the-offset)
19. [Step 3: the gates](#19-step-3-the-gates)
20. [Step 4: building the signal](#20-step-4-building-the-signal)
21. [Step 5: how a bullion signal ends](#21-step-5-how-a-bullion-signal-ends)
22. [Paper trades on bullion](#22-paper-trades-on-bullion)
23. [Bullion parameters](#23-bullion-parameters)
24. [Where the bullion code is](#24-where-the-bullion-code-is)

---

## 1. What the markets share

> **Note: terms used in this section**
>
> - **Market**: NIFTY, or one of the four MCX gold and silver contracts. Each has its own
>   bias, signals and paper trades.
> - **Vote** (or **factor**): one indicator's reading, from −1 (bearish) to +1 (bullish).
> - **Group**: the votes about one kind of evidence (the price's trend, open interest, …).

NIFTY's engine (Part A) and the engine for gold and silver (Part B) read different
evidence and trade different things (a call or a put; a future). They are built from the
same parts, which are core's:

- **Votes become one bias.** Each vote has a quality: `ok`, `warming` (not enough data
  yet, so not counted) or `info` (shown, never counted). A group's score is the average of its
  `ok` votes; the groups are weighted and summed into the bias, clamped to −1..+1, and
  labelled Bullish, Bearish or Neutral by the market's neutral band. Some groups give
  their weight back to the others in proportion while none of their votes is ready, so
  a vote still warming up never drags the bias toward zero: NIFTY's macro group, and the
  metals' OI, flow, macro and options groups. Any other group then scores 0. One function,
  `aggregate()`, does this for every market, with that market's groups, weights and
  neutral band (sections 5 and 17).
- **The evidence is kept.** Each minute's bias is stored with every vote's score, note,
  raw values, weight and contribution, and where its data came from: the instrument and
  feed, the hours that market trades, and the first and last minute of data the vote
  had. A signal keeps a copy of the breakdown it fired on, and the Evidence panel shows
  it.
- **One active signal per market.** It is worked out at a minute close and fires when
  the bias reaches the entry threshold and the gates pass (signal hours, a live feed,
  re-arm). It ends `lapsed` (its time ran out), `reversed` (the bias turned or fell into
  the neutral band) or `traded` (a paper trade was opened from it). Open paper trades never
  block a signal.
- **Target and stop.** By default the stop is sized from the ATR (the average 1-minute
  range) of the market's own candles, held between a smallest and a largest distance, and
  the target is a multiple of that distance. Every level is a price the exchange
  takes: on its tick, ₹0.05 for a NIFTY option and ₹1 for a gold or silver future. The
  levels as fired are stored and never change; while a signal waits, its live levels are the same
  rule applied to the price now, and a paper trade opened from it takes those.
- **Paper trades** are followed tick by tick to an exit: the target, the stop, the market's
  square-off time or a close by hand. One the trader chose to carry is held overnight instead,
  at the latest until its contract ends (spec §28.7). While one is open it shows a hint (Book
  profit, Cut loss or Hold) with its reason. Every trade draws on one paper bank. Nothing is
  ever sent to a broker.
- **Parameters** come in sections: the shared values (the headlines; the trades' hints,
  settlement, charges and bank) and each market's own, NIFTY's and the metals'. Each save is
  a new version, which the bias and the signals take from the next minute close (sections 12
  and 23).

**Switching a factor off.** Every factor is on by default but three of NIFTY's: `iv_change`,
`fii_activity` and `dii_activity`. In
**Config → Factors** each index and metal lists its factors with a switch; a flip is saved at
once as a new config version tagged, for example, `Factor NIFTY.pcr: off`, and applies from the
next minute close. A factor switched off is still worked out and shown in the Evidence panel
(its switch there shows the state, read only; the row is dimmed and marked "(off)") but carries
no weight: it is left out of its group's average, so the group's other ready factors share the
group's weight. If every factor of a group is off, the group's share is handed to the other
groups in proportion, as an idle group's is. Switches are per index or metal (crude off on NIFTY
leaves GOLD alone). Until the next minute close the Evidence row says "off from the next minute
close" (or "on from the next minute close" when a factor is switched back on).

| Shared part | File |
|---|---|
| Votes into one bias | `core:engine/aggregator.py` (`aggregate`) |
| Where each vote's data came from | `core:engine/evidence.py` |
| The trend votes both engines use (EMA cross, VWAP, supertrend) | `core:indicators/trend.py` |
| The stored bias and the chart's lines | `core:engine/bias_common.py` |
| The signal, its table, rounding to the tick and live levels | `core:engine/signal_common.py` |
| ATR-sized target and stop | `core:indicators/levels.py` |
| Paper trades and their exits, hints, the paper bank | `trade:trades.py`, `trade:paper_trade.py`, `trade:hints.py`, `trade:bank.py` |
| Parameter versions and factor switches | `core:parameters/service.py` (`set_factor`), `core:parameters/model.py` |

---

# Part A. NIFTY

## 2. The big picture

> **Note: terms used in this section**
>
> - **Index**: a basket of stocks quoted as one number. On NSE TradeDisha follows one,
>   NIFTY. An index cannot be bought directly.
> - **Spot**: the current value of the index itself.
> - **Option**: a contract whose price depends on the index. A **call** (written **CE**)
>   gains when the index rises; a **put** (written **PE**) gains when it falls.
> - **Premium**: the price of an option, in rupees.
> - **Signal**: a suggestion to buy one specific option now, with an entry price, a target
>   price and a stop price. `BUY_CE` means buy the call, `BUY_PE` means buy the put.
> - **Bias**: one number from −1 to +1 that sums up the evidence. +1 is fully bullish
>   (expecting a rise), −1 fully bearish (expecting a fall), 0 no view.
> - **Tick**: one update from the broker's feed for one instrument (latest price, and
>   sometimes quantity, open interest and quote data).
> - **Minute close**: the moment a 1-minute interval ends and its price bar is final.
> - **Paper trade**: a simulated trade tracked by the app. No real order is ever sent.

The engine is a pipeline. Ticks come in continuously; most of the thinking happens once
per minute, per index.

```
ticks ─┬─> 1-minute candles ─┐
       ├─> option chain ─────┼─> 9 indicators ─> bias (−1..+1) ─┐
       ├─> macro markets ────┤   (plus the macro votes)         │
       │                     │      (every minute close)        │
       └─> order flow (about once a second) ────────────────────┼─> entry rule ─> signal
                                                                │
                                           live feed, signal hours, no active signal
```

In one sentence: **nine indicators (plus the macro votes of other markets) each vote
between −1 and +1, the votes are averaged into a bias, and when the bias is strong enough
(and a few safety checks pass) the engine raises a signal to buy the call or the put
nearest the current index level.** Part A describes this index engine; gold and silver
run a smaller engine of their own that buys or sells a future (Part B).

Three properties hold throughout:

- **Each market is independent.** NIFTY and each MCX contract have their own bias, their
  own active signal and their own state.
- **At most one active signal per index.** A new one cannot fire until the current one
  has ended.
- **The engine only suggests.** A signal never opens a trade by itself. You choose
  whether to paper-trade it.

---

## 3. Inputs

> **Note: terms used in this section**
>
> - **Candle** (or **bar**): the open, high, low and close price of one minute.
> - **Future**: a contract to buy the index at a later date. It trades like a share, so
>   unlike the index it has real traded volume and a real order book.
> - **Strike**: the index level an option is written against. NIFTY strikes are 50 points
>   apart; that gap is the **strike step**.
> - **Option chain**: the table of all calls and puts across strikes for one expiry date.
> - **Leg**: one side of a strike in the chain, either its call or its put.
> - **ATM (at the money)**: the strike nearest to the current spot.
> - **Expiry**: the date an option contract ends. **Expiry day** is that date; option
>   prices behave very differently on it, so several rules change.
> - **LTP**: last traded price.
> - **Open interest (OI)**: the number of option contracts currently open (held and not
>   yet closed). Rising OI means new positions are being created.
> - **IV (implied volatility)**: how large a move the option's price is assuming, as an
>   annual percentage. Higher IV means more expensive options.
> - **Bid / ask**: the best price buyers are offering (bid) and the best price sellers are
>   asking (ask). A buyer who wants to trade immediately pays the ask.

Per index, the engine reads:

| Input | Built from | Used for |
|---|---|---|
| Spot candles | spot ticks, 1-minute bars | EMA cross, supertrend |
| Futures candles and VWAP | futures ticks | position against VWAP |
| Option chain | option ticks for 8 strikes either side of ATM (`chain.strike_window`) | OI and premium indicators, the option a signal names |
| Chain history | one snapshot per minute, last 61 kept (a window of up to 60 minutes) | anything that compares "now" with "N minutes ago" |
| Order flow | quote and volume fields on futures and ATM option ticks | the trigger entry rule |

The net-volume histogram under the chart (buy minus sell volume per minute, signed from
the same futures ticks) is shown for the trader only; no indicator or rule reads it.

**Which strike is "ATM" here.** The chain is centred on a strike, and that centre only
moves when the strike nearest to spot is 2 strikes from it (the parameter
`chain.recenter_strikes`). So the strike the engine calls ATM is the nearest one or the one
beside it: spot can be up to one and a half strikes (75 points) from it. Indicators and signals
both use this centre strike.

**Time.** A minute is identified by the timestamp of its start (`minute_ts`). The engine
evaluates it at the close, `minute_ts + 60 s`. All time comes from the market clock, which
in replay is driven by the recorded tick timestamps, so a replayed day behaves as it did
live.

---

## 4. Step 1: nine indicators vote

> **Note: how to read a vote**
>
> Every indicator returns a **score** from −1 (bearish) to +1 (bullish), a short text
> note, and a **quality**:
>
> - `ok`: the score counts.
> - `warming`: there is not enough history yet (for example a 21-minute average needs 21
>   minutes). The score is 0 and the indicator is **left out** of the average, not
>   counted as neutral.
>
> **Clamp** means "limit to a range": a value above +1 becomes +1 and below −1 becomes −1.
> "Full strength" is the reading at which an indicator's score reaches ±1.

The indicators are in three groups of three, and a fourth, smaller macro group
(section 4.4) reads the dollar, crude and gold. They are pure functions in
each package's `indicators/` folder (`core:indicators/`, `macro:indicators/`,
`nse:indicators/`, `bullion:indicators/`).

### 4.1 Trend group: what is the price doing

> **Note: terms used here**
>
> - **EMA (exponential moving average)**: an average of recent closing prices that gives
>   more weight to the newest ones. A "fast" EMA (9 minutes) reacts quickly, a "slow" one
>   (21 minutes) lags. Fast above slow suggests an uptrend.
> - **VWAP (volume-weighted average price)**: the average price paid today, weighted by
>   how much traded at each price. Price above VWAP means buyers today are, on average,
>   in profit; it is widely used as the day's fair-value line.
> - **ATR (average true range)**: the typical size of a one-minute price swing recently.
> - **Supertrend**: a line that trails the price at a distance of a few ATRs. When price
>   closes through the line, the line jumps to the other side: a **flip**. Price above the
>   line is read as an uptrend.
> - **tanh**: a smooth S-shaped curve that turns any number into one between −1 and +1.

| Indicator | What it measures | Score |
|---|---|---|
| `ema_cross` | Gap between EMA 9 and EMA 21 of spot closes, as % of the slow EMA | `tanh(8 × gap%)`. A gap of +0.10 % scores about +0.66. Needs 21 bars. |
| `vwap_position` | Futures close against futures VWAP, in % | `clamp(distance% / 0.3)`. 0.3 % above VWAP is full strength. |
| `supertrend` | Side of the supertrend line (period 20, multiplier 3) the spot is on | +1 above, −1 below, scaled by `bars since flip / 3` so a fresh flip counts 1/3, then 2/3, then fully. Needs 21 bars. |

The minute is evaluated when the spot's first tick of the next minute arrives, and the
future's own next tick is often a moment later. `vwap_position` reads the future **by
time**: its close of the minute being evaluated (its candle still open, when the future has
not ticked since) and the VWAP up to the end of that minute, so the vote is the same
whichever of the two ticked first (spec §19.1).

### 4.2 OI group: what positions are being built

> **Note: terms used here**
>
> - **PCR (put-call ratio)**: total put OI divided by total call OI. Above 1 means more
>   puts are open than calls. The engine reads a high PCR as **bullish**, on the usual
>   view that puts are mostly sold by large players who expect the market to hold up.
> - **Build-up**: a reading of what happened in an option over the last minute, from the
>   direction of its price and its OI together:
>
>   | Price | OI | Name | Meaning |
>   |---|---|---|---|
>   | up | up | long build-up | new buyers are coming in |
>   | up | down | short covering | sellers are buying back to exit |
>   | down | up | short build-up | new sellers (writers) are coming in |
>   | down | down | long unwinding | buyers are exiting |
>
> - **Writer**: someone who sells an option they do not hold, collecting the premium.
> - **Max pain**: the strike at which, if the index expired there, option buyers in total
>   would be paid the least. The index is often said to drift towards it near expiry.

| Indicator | What it measures | Score |
|---|---|---|
| `pcr` | PCR over ATM ± 5 strikes | `clamp((PCR − 1.0) / 0.5)`. PCR 1.5 is fully bullish, 0.5 fully bearish. |
| `oi_change_atm` | Build-up in each call and put within ATM ± 2 strikes over the last minute | See below. |
| `max_pain_drift` | How far max pain has moved in 15 minutes, in strike steps | `clamp(steps / 2)`. Up 2 strikes is fully bullish. Needs 16 minutes of chain history. |

**The build-up vote in detail.** For every leg in range that has a build-up reading, the
direction of its **premium** decides the side and the size of its **OI change** is the
weight:

| Leg | Premium rose (long build-up, short covering) | Premium fell (short build-up, long unwinding) |
|---|---|---|
| Call | bullish | bearish |
| Put | bearish | bullish |

The score is `(bullish OI − bearish OI) / (bullish OI + bearish OI)`. A leg whose price or
OI did not change in the minute is ignored. If no leg in range has a build-up reading, the
vote is `warming` (no weight), not 0.

### 4.3 Premium group: are option prices agreeing

> **Note: terms used here**
>
> - **Rate of change (ROC)**: the percentage change of a price over a period.
> - **Divergence**: two things that normally move together moving apart, for example the
>   index rising while call premiums fail to rise. It is treated as a warning.

All three compare now with N minutes ago, using the chain history. The two that measure a
premium's change follow **one strike**: the strike at the money now, against that same
strike N minutes ago. At the money moves with the spot, and the next strike's call is
cheaper by about half the step (some ₹25 on NIFTY), so "the ATM call now" against "the ATM
call then" across such a move would read as a fall in premium while the market rose. If
the strike had no price then, the vote waits (`warming`, no weight). `iv_change` compares
each minute's own at-the-money IV: neighbouring strikes' IVs are close.

| Indicator | What it measures | Score |
|---|---|---|
| `premium_momentum` | 5-minute ROC of the call at the strike now at the money, minus that of its put | `clamp(spread / 20)`. Calls outpacing puts by 20 percentage points is fully bullish. |
| `iv_change` | Change in ATM IV over 15 minutes, with the direction of the spot move | Only **rising** IV counts: `sign(spot move) × clamp(IV change / 2, 0, 1)`. IV up 2 points while spot rises is +1; while spot falls, −1. Falling IV scores 0. Switched **off** by default (`factors.iv_change`): shown, with no weight. |
| `premium_confirmation` | Whether premiums back the 5-minute spot move | Spot up and calls up (by at least as much as puts fell): `+clamp(call ROC / 10)`. Spot down and puts up: `−clamp(put ROC / 10)`. The 10 is `premium.confirmation_full_rise`: a 10 % rise is a full vote. If they disagree: −0.5 on an up-move, +0.5 on a down-move, so a divergence pulls **against** the move. Spot flat: 0. |

### 4.4 Macro group: the rupee, crude and gold

> **Note: terms used here**
>
> - **Risk-off**: money leaving shares for safety, such as gold.
> - **`info`**: a reading shown with the evidence but never given weight.

Each reading is one instrument's move over the last 30 minutes of its 1-minute closes
(`macro.window_minutes`), scored `sign × clamp(move% / full%)`. A weaker rupee, rising
crude and rising gold are all **bearish** for NIFTY. There is no dollar-index vote: Upstox
has no dollar index.

| Indicator | Instrument | Score (index) |
|---|---|---|
| `usd_inr` | USD/INR near-month future | `−clamp(move / 0.10)`: a weaker rupee |
| `crude` | MCX CRUDEOIL near-month future | `−clamp(move / 0.80)`: a bigger import bill and inflation |
| `gold` | MCX GOLD near-month future | `−clamp(move / 0.40)`: money seeking safety |
| `silver` | MCX SILVER near-month future | shown as `info`, never scored: half industrial, its sign is unclear |
| `gift_nifty` | GIFT Nifty's overnight move, NIFTY only | `+clamp(move / 0.50)` (follow) or `−` (fade), fading to nothing over the first 30 minutes |
| `fii_activity` | FIIs' index futures on the trading day before, NIFTY only | `+clamp(net% of held / 7)`; starts switched off |
| `dii_activity` | DIIs' shares on the trading day before, NIFTY only | `+clamp((net% of dealt − its usual) / 18)`; starts switched off |

A reading is `warming` (no weight) when there is no price yet, fewer than 31 closes, or its last
tick is more than 3 minutes old (`macro.max_age_seconds`), for example the currency market after
17:00. The synthetic feed has made-up macro prices (with `synthetic_mcx`, the default). A replay
of NIFTY plays the recorded ones only with `replay_bullion`. In any replay the GIFT Nifty gap and
the FII and DII figures come from their stored rows (`gift_nifty`, `institution_days`).

**Worked example:** crude up 0.40 % in 30 minutes scores −0.40 / 0.80 = **−0.50**.

**GIFT Nifty gap (NIFTY only).** GIFT Nifty trades on NSE IX while NSE is shut. Upstox
refreshes it every 2 minutes, so during market hours it adds nothing to the NIFTY future
the bias already reads. What it does add is the overnight move: GIFT's last price before
09:15 against its own price at the previous NSE close (15:29), so its usual premium over
spot cancels out. The vote is that move against `macro.gift_full_pct` (0.50 %), signed by
`macro.gift_direction` (`follow`: a gap up is bullish; `fade`: a gap up is bearish), and
shrinks in a straight line to nothing over `macro.gift_fade_minutes` (30) after the open;
after that it is shown as `info`. With no reading (Upstox had no price) it is `warming`;
on the synthetic feed the vote does not appear at all. Example: on 19/11/2026 GIFT went
from 25 237.5 to 25 154.0, −0.33 %; at the 09:19 close (5 minutes in) it scores −0.33 /
0.50 × (1 − 5/30) = **−0.55**. From 09:45 on it is `info`.

**FII and DII activity (NIFTY only).** FIIs are foreign institutions, DIIs domestic ones (mutual
funds, insurers). The exchange publishes what they did each evening, so a day reads the trading
day before, and the reading holds all day. It can lean a day one way; it cannot time an entry.

- **FIIs:** index futures bought less sold, as a share of the contracts they hold, against
  `macro.fii_full_pct` (7%). What they did in shares is shown beside it, not scored.
- **DIIs:** shares bought less sold, as a share of all they dealt, less the average of the 20
  trading days before, against `macro.dii_full_pct` (18%). They buy on four days in five, so
  only buying more than usual says anything.
- **Sign:** `macro.fii_direction` and `macro.dii_direction`: `follow` (net buying is bullish)
  or `fade`.
- **Both start switched off,** as they have not been found to foretell the next day (spec §19.5).
  They are shown, and scored in the stored evidence, without weight. With both on, and the rupee,
  crude and gold live, each of the five macro votes carries 2% of the bias.

**Worked example:** on 22/12/2026 FIIs bought 13,283 index futures and sold 17,864, holding
196,944: −4,581 / 196,944 = −2.3%, which scores −2.3 / 7 = **−0.33** on 23/12/2026.

---

## 5. Step 2: the votes become one bias

> **Note: terms used in this section**
>
> - **Weight**: the share of the final answer a group carries.
> - **Neutral band**: the range around zero in which the bias is treated as "no view".
> - **Strength**: the bias without its sign, as a whole number from 0 to 100.

At every minute close of the spot candle, `BiasEngine` runs all nine indicators, adds the
macro readings (section 4.4) and `aggregate()` combines them.

**1. Average within each group.** A group's score is the plain average of its `ok`
indicators. Warming indicators are left out, so with two of three ready the group is the
average of those two. If none are ready the group scores 0.

**2. Weight the groups.**

| Group | Normal weight | Expiry-day weight | No live macro price |
|---|---|---|---|
| Trend | 0.45 | 0.533 | 0.50 |
| OI | 0.27 | 0.135 | 0.30 |
| Premium | 0.18 | 0.213 | 0.20 |
| Macro | 0.10 | 0.118 | 0 |

Macro takes its share first (`weights.macro`, 0.10) and trend, OI and premium keep their
proportions 0.50 / 0.30 / 0.20 in the rest. On expiry day OI is distorted by positions
being closed, so its weight is halved (`expiry_oi_weight_factor = 0.5`) and the share it
gives up is handed to the other groups in proportion to their own weights. When **no
macro reading is `ok`**, the macro share is handed back the same way, so on a normal day the
bias is exactly the three-group bias (last column). On expiry day the two hand-backs
happen one after the other, so with no live macro price the weights (0.605 / 0.153 / 0.242)
differ from the three-group expiry weights (0.607 / 0.150 / 0.243) by under 0.01.

**Switching a factor off** works as for every market (section 1): a NIFTY factor
switched off is left out of its group's average, and a group whose every factor is off
hands its share to the others in proportion, as with no live macro price. `iv_change` starts
switched off, so the premium group is the average of its other two.

**3. Sum and clamp.** `bias = Σ (group weight × group score)`, clamped to −1..+1.

**4. Label.** With a neutral band of 0.20: bias ≥ +0.20 is **Bullish**, ≤ −0.20 is
**Bearish**, otherwise **Neutral**. Strength is `round(|bias| × 100)`.

**Worked example** (a normal day, all indicators ready, no live macro price, so the
weights are the last column above):

| Group | Indicator scores | Group score | × weight | Contribution |
|---|---|---|---|---|
| Trend | 0.66, 0.80, 1.00 | 0.82 | 0.50 | 0.410 |
| OI | 0.40, 0.20, 0.00 | 0.20 | 0.30 | 0.060 |
| Premium | 0.60, off, 0.50 | 0.55 | 0.20 | 0.110 |
| | | | **Bias** | **0.58** |

That is Bullish with strength 58: short of the 0.65 needed to fire under the default
rule.

Every minute's bias is stored in `bias_minutes` together with its **full breakdown**:
each indicator's score, note, weight and contribution. The same breakdown is copied onto
any signal fired from it, so you can always see why.

---

## 6. Step 3: order flow

> **Note: terms used in this section**
>
> - **Order book**: the list of buy orders (bids) and sell orders (asks) waiting at each
>   price. The feed gives the quantity over the best five price levels on each side.
> - **Book imbalance**: how lopsided the book is, `(buy qty − sell qty) / (buy qty + sell qty)`.
>   +1 means only buyers are waiting, −1 only sellers.
> - **Total buy / sell quantity**: all buy and all sell orders pending at the exchange for
>   that instrument, not only the best five levels.
> - **Signed trade**: a trade labelled by who was impatient. A trade at the ask means a
>   buyer paid up (counted +); at the bid means a seller hit the bid (counted −).
> - **Order-flow score**: the engine's summary of all this, from −1 (selling pressure) to
>   +1 (buying pressure).

The bias looks at minutes. Order flow looks at **seconds**: who is leaning on the market
right now. It is computed by `FlowTracker` (`nse:market/flow.py`) from every tick of the
index's future and its chain options, and re-read about once a second per index.

It has three parts, each from −1 to +1, each smoothed over the last 15 seconds
(`flow.window_seconds`):

| Part | Weight | How it is measured |
|---|---|---|
| Futures book | 0.4 | Average book imbalance of the future. Each reading is the mean of the five-level imbalance and the total buy/sell quantity imbalance, whichever are available. |
| Futures trades | 0.3 | Net signed volume ÷ total volume traded in the window. A trade between bid and ask counts in the total but on neither side. Each trade is judged against the quote as it stood **before** that tick. |
| Options | 0.3 | (ATM call flow − ATM put flow) ÷ 2, where a leg's flow is the mean of its own book and trade readings. Needs both legs. |

The score is the weighted average of the parts **that have data**. A part with nothing in
the window is unknown and dropped, with the remaining weights scaled up; it is never
counted as zero. If no part has data the score is "unknown".

The score is shown under the evidence table. It does **not** feed the bias. It is used
only by the trigger entry rule below.

---

## 7. Step 4: the entry rules

> **Note: terms used in this section**
>
> - **Entry rule**: the condition under which a signal fires.
> - **Gate**: a check that must pass before firing. When a signal does not fire, the
>   engine records which gate stopped it, and the signal card shows that reason.
> - **Setup**: in the trigger rule, a direction the bias favours that is waiting for order
>   flow to confirm it. A setup is not yet a signal.
> - **Spread**: the gap between bid and ask. Here it is expressed as a percentage of the
>   **mid price** (halfway between them). A wide spread makes a trade expensive to enter.
> - **Feed live**: the broker connection is up and the last tick is no more than 5 seconds
>   old.
> - **Signal hours**: the part of the day in which signals may fire.

There are two entry rules. `signal.entry_mode` chooses which one is **live**; the other
runs in shadow (section 10). The default live rule is `minute_close`.

### 7.1 What happens at every minute close (both rules)

`SignalEngine.on_bias()` runs for the index, in this order:

1. **Lapse** any active signal whose time has run out (section 9).
1a. **A minute the feed was silent through stops here.** When the feed comes back after an
   outage, its first tick closes every minute missed, one after another, and each still
   gets its bias. Such a minute (evaluated more than 5 s after it closed, the liveness age;
   or one whose index candle is only the last price carried forward) fires nothing,
   reverses nothing and sets no side up: its bias is the price before the outage, and the
   option's price is from after it. The card's reason is `feed_down`. The first minute that
   closes on time is evaluated as usual (spec §20.1).
2. **Reversal check**: if there is an active signal and the new bias no longer supports
   it, end it as `reversed` (section 9).
3. **Re-arm bookkeeping** (only if `bias.rearm_hysteresis` > 0; off by default).
4. Hand over to the entry rule.

### 7.2 Rule A, `minute_close` (the default)

The signal fires **at the minute close**, at the option's last traded price, if every
gate passes. Gates are checked in this order and the first failure is the reason shown:

| # | Gate | Reason code if it fails |
|---|---|---|
| 1 | \|bias\| ≥ `entry_threshold` (0.65) | `below_threshold` |
| 2 | \|bias\| ≤ `entry_ceiling` (1.0: no upper limit; section 7.8) | `above_ceiling` |
| 3 | No signal is active on this index | `active_exists` |
| 4 | Not blocked by re-arm (off by default) | `rearm` |
| 5 | Within signal hours | `outside_hours` |
| 6 | The options on the chain have not expired | `expired` |
| 7 | Feed is live | `feed_down` |
| 8 | The option does not decay too fast (off by default; section 7.7) | `decay_fast` |
| 9 | The ATM option has a price | `no_price` |

Direction is the sign of the bias: positive fires `BUY_CE`, negative fires `BUY_PE`.

### 7.3 Rule B, `trigger`

This rule splits the decision in two, to enter earlier in a move and only when buyers or
sellers are visibly acting.

**At the minute close: set up or drop.**

- If \|bias\| ≥ `setup_threshold` (0.35, deliberately lower than 0.65), the engine
  remembers that bias as the **setup** for the index. The gate reads `flow_not_confirmed`
  (or `active_exists` if a signal is already active).
- If \|bias\| is below it, any setup is dropped and the gate reads `no_setup`.
- If the setup's direction flipped from the previous minute, the "how long has flow
  agreed" timer restarts.

**About once a second: wait for the flow.** `on_flow()` receives the order-flow score and
fires only when all of this is true:

| # | Condition | Reason code if not |
|---|---|---|
| 1 | There is a setup, and no active signal | (the minute-close reason stays) |
| 2 | The flow score, in the setup's direction, is ≥ `flow.trigger_score` (0.25). For a bearish setup that means a score ≤ −0.25. An unknown score fails. | `flow_not_confirmed` |
| 3 | It has stayed there continuously for `flow.hold_seconds` (5 s). Any dip resets the timer. | `flow_not_confirmed` |
| 4 | Re-arm, signal hours, the expiry, live feed and the decay limit, as in rule A | `rearm`, `outside_hours`, `expired`, `feed_down`, `decay_fast` |
| 5 | The option has both a bid and an ask, and the spread is ≤ `signal.max_spread_pct` (1 % of mid) | `spread_wide` (or `no_price` if the strike is missing) |

The signal then fires **inside the minute**, priced at the **ask** (what a buyer would
actually pay), and records the flow score that triggered it.

### 7.4 Signal hours

Signals may fire from market open (09:15 IST) until `signal.last_signal_time` (15:30), or
until `signal.last_signal_time_expiry` (15:30) on expiry day, and only on trading days. The
expiry-day cut-off can be set earlier, as option prices decay and swing fastest in the final
hours. Signals also stop when the day's intraday trades do (spec §28.1): at
`paper.square_off_time` (15:25), and at the latest `paper.square_off_before_close` (5) minutes
before the index's options stop trading, which is 15:25 on an expiry day too. So on the shipped
times the last signal can fire at 15:24, and none fires that cannot be taken intraday. One still
waiting at 15:25 can only be carried.

Hours are enforced for the live and replay feeds. The synthetic feed runs around the
clock and ignores them unless `TRADEDISHA_ENFORCE_SIGNAL_HOURS=true`.

### 7.5 Re-arm (optional, off by default)

> **Note:** **hysteresis** means requiring a signal to back off by a margin before it may
> trigger again, to stop it flickering on and off around a threshold.

With `bias.rearm_hysteresis` = h > 0, after a signal ends the same direction cannot fire
again until \|bias\| has dipped below `threshold − h` at some minute close (the entry
threshold, or under the trigger rule the setup threshold). h must be below the setup threshold, or no
bias could ever dip that far. Every ending counts: lapsed,
reversed or traded. With the
default of 0 there is no such block: if a signal lapses and the bias is still strong, a
new one fires at the next minute close.

### 7.6 What does not gate a signal

Open paper trades never block a new signal. The only link is a warning: if the bias turns
against an open paper trade's direction, the trade is flagged `bias_reversed` until the
bias stops opposing it. Nothing is closed automatically for that reason. On the page that
flag is one of the trade's hint reasons: each open trade is hinted Book profit, Cut loss or
Hold (spec §28.5), advice only.

### 7.7 The decay limit (optional, off by default)

> **Note:** **time decay** (theta) is what an option loses each day just because expiry is
> nearer. It is fastest on expiry day.

With `signal.max_decay_pct` above 0, no signal fires while the option it would buy stands to lose
more than that % of its price in `signal.decay_minutes` (30). The gate reads `decay_fast`. It
is checked last of the shared gates, for both rules. Example: a ₹150 call with a theta of −₹96 a
day loses 96 × 30 ÷ 1,440 = ₹2 in 30 minutes, 1.3 %.

### 7.8 The entry ceiling (optional, off by default)

The entry threshold is the bottom of a range, and `bias.entry_ceiling` is its top: a signal
fires only with |bias| from the one up to the other. At 1.0, the default, there is no top,
since a bias is never above 1.

With a ceiling of 0.80, say:

| \|bias\| | What happens |
|---|---|
| 0.60 | nothing: `below_threshold` |
| 0.65 to 0.80 | a signal fires |
| 0.85 | nothing is offered: `above_ceiling`. Under the trigger rule no side is set up |

- A signal already active is not ended when the bias climbs past the ceiling.
- **What the ceiling holds back is still recorded.** A third `SignalEngine` runs the live rule on
  the readings above the ceiling alone. Its signals are shadow signals marked `above_ceiling`:
  real levels, scored like any other, greyed and tagged "over limit" in "Signals today", on a
  scorecard line of their own, and never tradable. So after a month the scorecard says whether
  the ceiling was right.
- Why one might be wanted, and why NIFTY's is off: [research.md](research.md), Part 2.
  Gold and silver have their own, `bullion.entry_ceiling` (section 19).

---

## 8. Step 5: building the signal

> **Note: terms used in this section**
>
> - **Entry price**: the option price the signal assumes you buy at.
> - **Target**: the price at which to take profit. **Stop**: the price at which to accept
>   the loss and exit.
> - **Lot size**: options trade in fixed bundles; one lot is that many units.
> - **Delta**: how much an option's price moves for a 1-point move in the index. An ATM
>   option has a delta near 0.5, so a 40-point index move changes it by about 20 rupees.
>   A put's delta is negative; the engine uses its size.
> - **Black-Scholes**: the standard formula for an option's theoretical price and delta.
> - **Risk-free rate**: the interest rate assumed in that formula (6.5 % a year here).
> - **TTL (time to live)**: how long a signal stays valid before it expires unused.

**Which option.** Always the chain's ATM strike for the nearest expiry: its call for
`BUY_CE`, its put for `BUY_PE`.

**Entry price.** The option's LTP under `minute_close`; its ask under `trigger`.

> **Note:** the **ATR** (average true range) is how far the index typically moves in one
> minute: the average of each 1-minute candle's range, counting a gap from the previous
> close (Wilder's smoothing over `atr_period` candles).

**Target and stop on a normal day** are sized from the index's ATR (`signal.levels =
atr`), so a stop sits outside the index's ordinary 1-minute noise when the market is fast
and closer when it is quiet:

- stop distance = `atr_stop_mult` (3) × the index's ATR, in index points, turned into a
  premium move through the option's |delta| (as on expiry day, below), then held between
  `atr_min_stop_pct` (8 %) and `atr_max_stop_pct` (25 %) of the entry
- stop = entry − that distance, never below ₹0.05
- target = entry + `reward_risk` (1.5) × that distance

Example: NIFTY's ATR is 10 points and the call at ₹150 has delta 0.5. The stop is
3 × 10 = 30 points, 0.5 × 30 = ₹15 of premium (10 %, inside 8 % to 25 %): stop ₹135,
target 150 + 1.5 × 15 = ₹172.50. With an ATR of 4 the ₹6 distance
is under 8 % and becomes ₹12.

Until the index has `atr_period` (25) closed 1-minute candles today, without a delta, or
with `levels = pct`, the levels are percentages of the entry price instead:

- target = entry × 1.20 (`target_pct = 20`)
- stop = entry × 0.85 (`stop_pct = −15`), never below ₹0.05

So an entry at ₹100 gives target ₹120 and stop ₹85: risking 15 to make 20.

**Target and stop on expiry day** are set in **index points** instead, because on expiry
day premiums are small and a fixed percentage would be hit by noise:

| Index | Target move | Stop move |
|---|---|---|
| NIFTY | 40 points | 20 points |

The index move is converted to an option price move with delta:

- target = entry + \|delta\| × target points
- stop = entry − \|delta\| × stop points, never below ₹0.05

Delta comes from the feed. If the feed has none, it is computed with Black-Scholes from
spot, strike, time to the 15:30 close on expiry day, the option's IV (15 % if unknown) and
the risk-free rate. If `signal.expiry_points` has no entry for the index, the normal-day
levels (ATR, else percentages) are used on expiry day too. An option whose delta is 0 or
unknown gets the percentages (the points through it would be no distance at all). Example: NIFTY call at ₹60 with delta 0.5 gives
target 60 + 0.5 × 40 = ₹80 and stop 60 − 0.5 × 20 = ₹50.

**Gamma and time decay (optional, off by default).** With `signal.level_greeks = all` the index
moves above stay the same, but what they are worth in premium also counts:

- **gamma**, how fast delta itself changes: a move your way gains a little more than delta says,
  and one against you loses a little less;
- **decay**: `signal.decay_minutes` (30) of it comes off both levels.

Example: a call at ₹150, delta 0.5, gamma 0.004, theta −96, expiry day's 40 and 20 points. The
target is 150 + 20 + ½ × 0.004 × 40² − 2 = ₹171.20 (₹170 on delta alone), the stop 150 − 10 + ½ ×
0.004 × 20² − 2 = ₹138.80 (₹140). An ATR stop is still held between 8 % and 25 %. If decay would
bring the target nearer than the stop, as it can late on expiry day, delta alone is used. When the
feed sends no gamma or theta, they are worked out from the option's IV (spec §20.5).

**The exchange's tick.** Target and stop are then rounded to the nearest price the exchange
takes, half a step up (`round_levels` in `core:engine/signal_common.py`): ₹0.05 for a NIFTY
option, ₹1 for a gold or silver future. This holds everywhere: as fired, live, at a paper
trade's fill and on the ticket of a trade opened by hand. A level the rounding would put on or
past the entry moves out to the next tick beyond it, so a trade never opens on its own target
or stop; an option's stop never goes below ₹0.05. Examples: entry ₹101.50 with a −15 % stop at
₹86.275 gives ₹86.30; entry ₹0.10 with its stop at ₹0.085 rounds onto the entry (₹0.10), so
the stop moves out to ₹0.05.

**What a signal records** (table `signals`):

| Field | Meaning |
|---|---|
| `direction`, `trading_symbol`, `strike`, `expiry`, `lot_size` | what to buy |
| `entry_price`, `target_price`, `stop_price` | the three prices |
| `target_basis` | `pct`, `atr` or `points` (expiry day); with atr or points, `target_points`, `stop_points` (index points) and `delta_used`; `gamma_used` and `decay_used` when they were counted |
| `bias`, `strength`, `breakdown_json` | the bias that produced it, with every indicator's vote |
| `minute_ts`, `ts_fired` | the minute evaluated and the moment it fired |
| `expires_at` | `ts_fired` + TTL (300 s) |
| `entry_ask`, `spread_pct` | the ask and spread at firing, whichever rule fired |
| `entry_mode`, `shadow`, `flow_score` | which rule fired it, whether it was the shadow rule, and the flow score for a trigger signal |
| `config_version` | the config version in force when it fired (section 12) |
| `status`, `status_ts` | where it is in its life (next section) |

**Live levels while the signal waits.** The three prices above are the **fired** levels
and are never changed. While the signal is active, the card also shows **live** levels:
the same rule applied to the option's price now, again on the tick. A percentage
signal keeps the target/entry and stop/entry ratios of its rounded fired levels (so
editing the config later does not move it). An expiry-day signal re-applies its index
points through the option's **current** delta. An ATR signal re-applies its index points
through the delta it fired with, so it keeps its rupee distances from the price. A signal
whose levels counted gamma and decay keeps both as it fired. They are sent once a second. When you
paper-trade the signal, the trade buys at the option's ask then (its last price without a usable
quote) and takes the target and stop this rule gives there (`rescale_levels` in
`core:engine/signal_common.py`).

---

## 9. Step 6: how a signal ends

A signal starts `active` and ends in exactly one of three ways:

```
                 ┌─> traded     you opened a paper trade on it
   active ───────┼─> lapsed     5 minutes passed and nobody traded it
                 └─> reversed   the bias stopped supporting it
```

| Ending | When | Checked |
|---|---|---|
| `traded` | You open a paper trade from the signal. | On your action. |
| `lapsed` | `signal_ttl_seconds` (300 s) pass since it fired. | Twice a second. |
| `reversed` | At a minute close the bias has the opposite sign, **or** has fallen inside the neutral band (\|bias\| < 0.20). | Every minute close. |

Notes on `reversed`: the bias only needs to drop below 0.20, not all the way through zero.
A bias that weakens from 0.70 to 0.30 does **not** reverse the signal; it stays active
until it lapses.

A signal still waiting when the app stops is not taken up again at the next start: it ends as
`lapsed`, when its time ran out or at that start if it had not (spec §20.1).

Once a signal ends, the index is free and the next qualifying evaluation can fire a new one.
Ending a signal has no effect on a paper trade already opened from it: the trade runs on its own
target, stop and the square-off (15:25 on the shipped times, `paper.square_off_time`, and at
the latest five minutes before its option stops trading), or overnight if it is carried.

**Degraded feed.** If **index (NSE)** ticks stop for more than 5 seconds during NSE market
hours, the feed is not live (gold and silver ticks on the same connection do not count,
and silence after the close is not an outage): no signal fires (`feed_down`), paper-trade
entry and manual close are refused, and the first fill after the gap is marked as such.
Signals resume by themselves when ticks return.

---

## 10. The shadow engine

> **Note:** a **shadow** run executes a rule for real on live data but keeps its results
> separate, so it can be measured without anyone acting on it.

Two `SignalEngine` objects run side by side on the same bias and the same order flow:

- the **live** engine runs the rule named in `signal.entry_mode`;
- the **shadow** engine runs the other one.

A third runs the live rule on the readings above the entry ceiling alone (section 7.8), and
never fires while that ceiling is 1.0.

Each has its own active signal, setup and gates, so they do not interfere. Shadow signals
are stored with `shadow = true`, appear greyed and tagged in "Signals today", are scored
on their own scorecard line, and **cannot be paper-traded** (the attempt is refused).

The purpose is a fair comparison: both rules see the same days, so the scorecard shows
which would have done better before you switch `entry_mode`. Switching is a parameter
change and takes effect at the next minute close.

---

## 11. Scoring every signal

> **Note: terms used in this section**
>
> - **Outcome**: the record of what a signal's option did after it fired.
> - **Horizon**: how long the option is followed (30 minutes by default).
> - **Square-off**: the time all intraday positions are closed (`paper.square_off_time`, 15:25).
> - **Late share**: how much of the favourable index move had already happened before the
>   signal fired. 0 means it fired at the very start of the move, 1 at the very end.

Every index signal, live or shadow, traded or not, and however it ended, is followed by
`OutcomeTracker` (`nse:engine/outcomes.py`) from the moment it fires until the earlier of the
horizon (`outcome_horizon_minutes = 30`) and the square-off time.

**Result.** Whichever of the signal's own target or stop the option's LTP touches first:

| Result | Meaning |
|---|---|
| `target` | reached the target first |
| `stop` | reached the stop first |
| `neither` | the horizon ended with neither touched |
| `open` | still being followed |

Also recorded: the best and worst option price over the whole horizon (followed even
after the result is decided, so "stopped out just before a run to target" is visible),
the option price 1, 5 and 15 minutes after firing, the index move, and the option's IV
and greeks as the feed sent them when the signal fired.

Bullion signals are not scored this way: the yardstick measures NSE spot moves (section
14.1).

**Late share** = `pre-move / (pre-move + best move after)`, where pre-move is how far spot
had already gone in the signal's direction over the 10 minutes before firing, and best
move is the furthest it went in that direction afterwards. Moves against the signal count
as 0.

**The scorecard** groups signals by entry rule and by live or shadow, with one line for
all indices and one per index. Signals fired above the entry ceiling (section 7.8) have a
group of their own, `above_ceiling`, whichever rule fired them. Per line: number of signals, how many are scored, the
percentage that hit target, stop or neither, the average best and worst move as % of
entry, and the average late share.

Where to see it:

- in the app, the Outcome column and count line in "Signals today";
- `GET /api/signals/scorecard`;
- offline, over recorded days: `cd backend && uv run python -m tradedisha.nse.tools.score --db
  ../data/live.sqlite [--params trial.toml]`. This replays the days in a scratch copy, so trying
  different parameters never touches the recording;
- by slice, without a replay: `uv run python -m tradedisha.nse.tools.research signals --index
  NIFTY --cost 60` cuts the recorded outcomes by the strength of the bias, the time of day, the
  days to expiry and more. With `--index GOLD` or `SILVER` it scores a metal's signals too, by
  walking the future's 1-minute candles. What it found is in
  [research.md](research.md), Part 2.

---

## 12. Parameters

> **Note:** a **config version** is one saved set of all the parameters, with a number
> and a tag you type. The highest version is the one in force.

Everything below is edited in the app: **Admin → Config** in the top bar opens a drawer on the
right, whose **Parameters** tab lists every value with its explanation, what raising and
lowering it does, its default and the section that explains it below its name, and its allowed
range under its input box. The values come in sections: the shared one (the headlines;
`core:parameters/model.py`), NIFTY's (`nse:parameters.py`), the metals'
(`bullion:parameters.py`) and the trades' (the hints, settlement, the charges and the bank;
`trade:parameters.py`), each validated by its own model, and an app shows only its own sections.
The shares have one too, which no signal reads (spec §3.2).
The paths below are within a section; the editor shows them with the section first
(`nse.weights.trend`). Each save is a new numbered version. The bias and the signals take it from
the next minute close; the order flow, the chain's strikes, the paper trades, the bank and
`news.poll_seconds` take it at once. An invalid save is rejected and the previous values
stay in force. Any earlier version can be reverted to from the **Versions** tab. Versions are
stored in the `config_versions` table; each section's file (`config/core/params.toml`,
`config/nse/params.toml`, `config/bullion/params.toml`, `config/trade/params.toml`) only
supplies it for a new database.

The factor switches (section 1) are parameters too, but are not in the Parameters tab:
each flip in the **Factors** tab (toggle, factor name and a one-line explanation) is its
own version with a fixed tag such as `Factor NIFTY.pcr: off`.

Each signal records the version in force when it fired (`config_version`). It appears as
a small `v7` on the signal card and in "Signals today"; hovering it shows that version's
values and highlights the ones that differ from the current config.

| Parameter | Default | Effect |
|---|---|---|
| `weights.trend` / `oi` / `premium` | 0.50 / 0.30 / 0.20 | group shares of the bias; must sum to 1 |
| `weights.expiry_oi_weight_factor` | 0.5 | OI weight multiplier on expiry day |
| `weights.macro` | 0.10 | the macro group's share; the three above keep their proportions in the rest; handed back while no macro price is live |
| `macro.window_minutes` | 30 | minutes over which each macro move is measured |
| `macro.max_age_seconds` | 180 | a macro price older than this is not live |
| `macro.usdinr_full_pct` / `crude_full_pct` / `gold_full_pct` | 0.10 / 0.80 / 0.40 | % move that counts as full strength |
| `factors.<factor>` (NIFTY), `factors.<gold, goldm, silver, silverm>.<factor>` (the metals' section) | `on` (NIFTY's `iv_change`, `fii_activity` and `dii_activity`: `off`) | `off` leaves that factor out of that index's or metal's bias; flipped in Config → Factors, one version per flip |
| `macro.gift_full_pct` / `gift_fade_minutes` / `gift_direction` | 0.50 / 30 / `follow` | NIFTY's GIFT Nifty gap: overnight % at full strength, minutes it fades over, follow or fade the gap |
| `macro.fii_full_pct` / `fii_direction` | 7.0 / `follow` | FIIs' net buying of index futures the day before, % of held at full strength; follow or fade them |
| `macro.dii_full_pct` / `dii_direction` | 18.0 / `follow` | DIIs' net buying of shares the day before, % of dealt away from its 20-day average at full strength; follow or fade them |
| `bias.entry_threshold` | 0.65 | \|bias\| to fire under `minute_close` |
| `bias.entry_ceiling` | 1.0 | \|bias\| above which nothing fires; 1.0 = no upper limit (section 7.8) |
| `bias.setup_threshold` | 0.35 | \|bias\| to set up under `trigger`; must be above the neutral band and no higher than the entry threshold |
| `bias.neutral_band` | 0.20 | below this the bias is Neutral, and an active signal is reversed |
| `bias.rearm_hysteresis` | 0.0 | 0 = off; must be below the setup threshold |
| `flow.window_seconds` | 15 | smoothing window for order flow |
| `flow.trigger_score` | 0.25 | flow score needed to fire a trigger signal |
| `flow.hold_seconds` | 5 | how long it must hold |
| `flow.w_fut_book` / `w_fut_trades` / `w_options` | 0.4 / 0.3 / 0.3 | mix of the flow score; must sum to 1 |
| `signal.entry_mode` | `minute_close` | the live rule; the other runs in shadow |
| `signal.max_spread_pct` | 1.0 | widest spread a trigger signal accepts |
| `signal.level_greeks` | delta | `all` counts gamma and time decay in target and stop too |
| `signal.max_decay_pct` | 0 (off) | most of its price, in %, an option may stand to lose to time |
| `signal.decay_minutes` | 30 | minutes of time decay the two above count |
| `signal.signal_ttl_seconds` | 300 | time before an untraded signal lapses |
| `signal.levels` | `atr` | `atr`: stop from the index's 1-minute ATR through delta, target a multiple of it; `pct`: the two below |
| `signal.atr_period` / `atr_stop_mult` / `reward_risk` | 25 / 3 / 1.5 | the ATR's candles, the stop in index ATRs, the target in stops |
| `signal.atr_min_stop_pct` / `atr_max_stop_pct` | 8 / 25 | the ATR stop's floor and cap, % of the premium |
| `signal.target_pct` / `stop_pct` | 20 / −15 | normal-day target and stop with `levels = pct` or while the ATR warms up |
| `signal.expiry_points.<INDEX>` | NIFTY 40/20 | expiry-day target and stop in index points |
| `signal.outcome_horizon_minutes` | 30 | how long each signal is scored for |
| `signal.last_signal_time` / `_expiry` | 15:30 / 15:30 | last time a signal may fire |
| `chain.strike_window` / `recenter_strikes` | 8 / 2 | the chain's strikes either side of its centre, and how far spot moves before it re-centres, which decides the "ATM" strike (section 3). A save applies at the index's next tick (spec §17.1) |
| `paper.square_off_time` | 15:25 | the intraday day ends: open intraday index paper trades close, none opens and signals stop (spec §28.1) |
| `paper.square_off_before_close` | 5 | that end is at the latest this many minutes before the option stops trading: 15:25 on an expiry day, when options stop at 15:30 |
| `paper.lots` | 1 | default lots per paper trade (the signal card and a ticket can change them) |
| `bank.opening_balance` | ₹25,00,000 | cash in the paper bank; raising it deposits the difference, lowering it withdraws (spec §29.1) |
| `hints.target_share` / `stop_share` | 0.8 / 0.6 | how far to the target the hint says Book profit, and to the stop Cut loss (spec §28.5) |
| `hints.giveback_share` / `giveback_min_share` | 0.5 / 0.4 | Book profit after giving back this share of a best move that reached the second share of the way to the target |
| `hints.square_off_minutes` | 10 | the last minutes before the square-off, when the hint books a profit or cuts a loss the bias no longer backs |
| `settlement.margin_call_minutes` | 60 | how long after the next open a margin call waits before carried futures are closed (spec §28.7) |
| `charges.…` | a discount broker's published rates | what each order pays: brokerage, taxes, fees, stamp duty, GST and the square-off fee (spec §3.2 lists them, spec §29.2 explains them) |
| `trend.ema_fast` / `ema_slow` / `ema_k` | 9 / 21 / 8 | EMA periods and the `tanh` scale of the crossover vote |
| `trend.vwap_full_pct` | 0.3 | % above or below VWAP that counts as full strength |
| `trend.supertrend_period` / `supertrend_mult` / `supertrend_ramp_bars` | 20 / 3.0 / 3 | supertrend ATR period and multiplier, and bars a fresh flip takes to count fully |
| `oi.pcr_strike_range` / `pcr_centre` / `pcr_full_dev` | 5 / 1.0 / 0.5 | strikes either side of ATM in the PCR, its neutral value, and the distance from it at full strength |
| `oi.oi_change_strike_range` | 2 | strikes either side of ATM in the build-up vote |
| `oi.maxpain_drift_minutes` / `maxpain_full_steps` | 15 / 2 | window and strike steps at full strength for max-pain drift |
| `premium.premium_roc_minutes` / `premium_roc_full_spread` | 5 / 20 | CE vs PE momentum window and the spread (percentage points) at full strength |
| `premium.iv_change_minutes` / `iv_full_change` | 15 / 2.0 | IV-change window and the IV points at full strength |
| `premium.confirmation_minutes` / `confirmation_full_rise` / `divergence_score` | 5 / 10 / −0.5 | premium-confirmation window, the rise (%) of the move's own premium that is a full vote, and the vote when premiums disagree with spot |
| `news.poll_seconds` | 900 | seconds between headline fetches (30–3600); display only, applies at once |

The bullion parameters are in section 23.

---

## 13. Where the NIFTY code is

| Part | File |
|---|---|
| Indicators (pure maths) | `core:indicators/trend.py`, `nse:indicators/oi.py`, `nse:indicators/premium.py`, `macro:indicators/votes.py`, `nse:indicators/gift.py`, `nse:indicators/institutions.py`, `core:indicators/series.py`, `core:indicators/greeks.py` |
| Macro data: currency, crude, gold and silver contracts, candles, the evidence view | `macro:market/tracker.py` (`MacroTracker`, `build_view`) |
| GIFT Nifty's overnight reading: fetch and store | `nse:market/gift.py` (`GiftNifty`), `nse:store/gift.py` |
| FII and DII figures: fetch and store | `nse:market/institutions.py` (`Institutions`), `nse:store/institutions.py`, `upstox:market/institutions.py` |
| Combining votes into the bias | `core:engine/aggregator.py` (`INDEX_IDLE`; shared, section 1) |
| Running indicators each minute, storing the bias | `nse:engine/bias.py`; the stored bias and chart lines in `core:engine/bias_common.py` |
| Order-flow score | `nse:market/flow.py` |
| Entry rules, gates, target and stop, signal life cycle | `nse:engine/signals.py`; the signal, its levels and table in `core:engine/signal_common.py`; the ATR maths in `core:indicators/levels.py` |
| Live levels while a signal waits | `core:engine/signal_common.py` (`rescale_levels`), `SignalEngine.live`, `core:api/signals.py` (`live_out`, through each market's `SignalPart`), the `signal_live` frame in `core:api/ws.py` |
| Outcomes and the scorecard | `nse:engine/outcomes.py` |
| Wiring (live and shadow engines, flow, outcomes) | `nse:market/part.py` (`NseMarket`), driven by the session, `core:market/session.py` |
| Option chain, build-up, PCR, max pain | `nse:market/chain.py` |
| Parameters | `nse:parameters.py` (NIFTY's fields and their guide), `core:parameters/model.py` (the shared ones), `core:parameters/service.py` (versions), `config/nse/params.toml` (starting values) |
| Factor switches | `nse:parameters.py` (`NiftyFactors`), `switched_off`, `ParameterService.set_factor`, `PUT /api/parameters/factors/{scope}/{name}` in `core:api/analysis.py`; on screen `frontend/src/core/components/ConfigDrawer/ConfigDrawer.tsx` (Factors tab, explanations in `core/lib/factors.ts`) and `EvidenceTable.tsx` (read only) |
| Tests | `backend/packages/nse/tests/test_signals.py`, `test_outcomes.py`, `test_factors.py`, `backend/packages/nse/tests/market/test_flow.py`, `backend/packages/nse/tests/indicators/` |

---

# Part B. Gold and silver

## 14. The big picture: gold and silver

Four MCX contracts are worked out, each on its own: GOLD, its mini GOLDM, SILVER and its
mini SILVERM. Each has its own market view, from its own candles, OI and order book, and
its own signals, which trade that contract. Everything below holds for each of the four;
the minis differ only in size (GOLDM ₹10 a point, SILVERM ₹5) and read the other metal's
*full* future as their peer.

> **Note: terms used in this section**
>
> - **MCX**: Multi Commodity Exchange of India, where gold and silver futures trade. It is a
>   different exchange from NSE, open 09:00 to 23:30 IST (23:55 while the US is on
>   standard time), with its own holidays.
> - **Future (here)**: a contract to buy or sell 1 kg of gold or 30 kg of silver on a later
>   date at today's agreed price. Unlike an option it gains and loses one-for-one with the
>   metal's price, in either direction.
> - **Near month**: the future with the nearest expiry strictly after today. It is the most
>   traded, and TradeDisha switches (**rolls**) to the next one on expiry day.
> - **Long / short**: buying (gains when the price rises) or selling (gains when it falls).
>   `BUY_FUT` is a long signal, `SELL_FUT` a short one.
> - **Point value** (`qty_multiplier`): rupees gained or lost per one-rupee move in the
>   quoted price, per lot. GOLD is quoted per 10 g but a lot is 1 kg, so **₹100**; SILVER is
>   quoted per kg on a 30 kg lot, so **₹30**.
> - **Bullion live**: the feed is connected, MCX is open and a gold or silver tick has
>   arrived in the last 15 seconds. It is judged apart from the index feed.

The bullion engine is a smaller, separate copy of the pipeline above, run by
`BullionDesk` (`bullion:engine/desk.py`). It is built from the shared parts of section 1,
on its own data: no index bias, signal or trade ever reads this engine (NIFTY's `gold` vote reads
MCX gold through the macro data, section 4.4), and bullion never reads
the NSE option chain, the index order-flow score or NSE hours.

```
MCX GOLD, GOLDM, SILVER, SILVERM ticks ─> BullionTracker (its own 1-minute candles)
        │                          │ candle closes
        │                          v
        │          queued; worked out 10 s after the minute closes
        │                          │
        │                          v
        │   trend, futures OI, order flow, other markets, MCX options ─> bias (−1..+1) ─> gates ─> BUY_FUT / SELL_FUT
        │                                                         │
        └──────────── live price ─────────────────────> live levels, paper trade
```

### 14.1 How it differs from the index engine

| | Index (NIFTY) | Bullion (GOLD, GOLDM, SILVER, SILVERM) |
|---|---|---|
| What a signal trades | buy the ATM call or put | buy or sell the near-month future |
| Evidence | 9 indicators: trend, OI, premium; plus macro (USD/INR, crude, gold; silver shown as info; NIFTY also the GIFT Nifty gap, FIIs and DIIs) | 3 trend votes; the future's OI build-up; order flow (net volume, the book's lean); USD/INR, the other metal's trend and the metal's world price; the metal's MCX options (PCR change, OI walls, IV skew) |
| Candles the trend reads | spot (EMAs, supertrend), future (VWAP) | the near-month future for all three |
| Order flow | read at the trigger (section 6), not in the bias | two votes in the bias, the `flow` group |
| When it is worked out | at the minute close | 10 s after the minute close |
| Entry threshold | \|bias\| ≥ 0.65 | \|bias\| ≥ 0.60 |
| Entry rules | `minute_close` and `trigger`, with a shadow engine | `minute_close` only, so no other rule in shadow |
| Signal hours | 09:15 to 15:25, NSE days | 09:00 to half an hour before MCX closes |
| Target / stop | 3 index ATRs through delta, target 1.5 × the stop (8–25 % of the premium); index points on expiry day | 10 ATRs of the future, target 2 × the stop (0.4–1.2 % of its price) |
| Square-off of intraday trades, and the last signal | 15:25, at the latest 5 minutes before the option stops trading | 23:58, at the latest 30 minutes before MCX closes: 23:25, or 23:00 |
| Scored by the outcome yardstick | yes | no (it measures NSE spot moves) |

---

## 15. Inputs

> **Note:** a **contract roll** is the switch from the expiring future to the next one.

For each contract, from the MCX instrument file of the day:

| Input | Built from | Used for |
|---|---|---|
| Near-month candles | the near contract's ticks, 1-minute bars, kept for 900 minutes (a full MCX day) | the three trend votes, the ATR behind target and stop |
| VWAP | running close × volume over those candles, from the day's first candle | `vwap_position` |
| Latest tick | the near contract | entry price, live levels, paper-trade fills |
| Signed volume | each candle's buy and sell volume. None for backfilled minutes; a volume jump after more than 30 s of silence is counted but not signed | `net_volume` |
| Per-minute OI and book | the near contract as it stood at the end of each minute (its last tick): OI, total buy and sell quantity, five-level bid and ask quantity; kept 900 minutes | `futures_oi`, `book_imbalance` |
| The other metal's candles | its full near-month future (GOLD or SILVER), up to the same minute | `peer_metal` |
| Next-month price | the next contract | display only (calendar spread) |
| USD/INR | NSE currency future, as for the indices (section 4.4) | the macro group |
| World price | cTrader's XAUUSD or XAGUSD, or the metal's future on Coinbase with `bullion.world_price = "future"`; 1-minute candles of the mid price | `world_metal` |
| MCX options | the metal's option chain at each minute's end: OI, IV and premiums per strike, and the future it is written on (a mini reads its metal's) | the options group |

At start the live feed backfills today's 1-minute candles from 09:00, so the indicators
are not cold. A bullion candle closes on the first tick of the next minute, or 2 seconds
after the minute ends if no tick comes. These candles live in the tracker's own builder
and are stored under the MCX key; they never reach the index candle builder.

---

## 16. Step 1: the indicators vote

> **Note: terms used here**
>
> - **Open interest (OI)**: futures contracts still open. It rises when a new buyer meets
>   a new seller and falls when both sides close.
> - **Build-up**: OI rising with a move, so new positions are behind it. **Long build-up**:
>   price up, OI up. **Short build-up**: price down, OI up. **Short covering**: price up,
>   OI down (sellers buying back). **Long unwinding**: price down, OI down.
> - **Book lean**: (buy − sell) / (buy + sell) of the quantity waiting in the order book,
>   −1..+1.

There are five groups. The trend indicators are the same functions as the index trend
group's (section 4.1), with settings of their own that start at the same values. The candles
differ: here every trend input is the contract's own near-month future.

**Trend** (`trend`):

| Indicator | What it measures | Score |
|---|---|---|
| `ema_cross` | Gap between EMA 9 and EMA 21 of the future's closes, as % of the slow EMA | `tanh(8 × gap%)`. A gap of +0.10 % scores about +0.66. Needs 21 bars. |
| `vwap_position` | The future's last close against its VWAP, in % | `clamp(distance% / 0.3)`. 0.3 % above VWAP is full strength. |
| `supertrend` | Side of the supertrend line (period 20, multiplier 3) the price is on | +1 above, −1 below, ramped over 3 bars after a flip. Needs 21 bars. |

**Positioning** (`oi`):

| Indicator | What it measures | Score |
|---|---|---|
| `futures_oi` | The future's price change against its OI change over 15 minutes (`oi_window_minutes`) | Strength `clamp(\|OI change %\| / 0.50)` (`oi_full_pct`), in the price's direction. Build-up counts fully, covering and unwinding half (`oi_unwind_factor`). A price move under 0.02 % (`oi_price_flat_pct`) or unchanged OI scores 0. Warms until 16 minutes of readings, and across a feed gap (no reading within 5 minutes of 15 minutes back). |

**Order flow** (`flow`):

| Indicator | What it measures | Score |
|---|---|---|
| `net_volume` | Buyer- less seller-initiated volume over the last 15 candles (`flow_window_minutes`), as a share of the signed volume | `clamp(share / 0.50)` (`flow_trades_full`). Warms until 15 live minutes (backfilled ones have no sides); nothing traded scores 0. |
| `book_imbalance` | The book lean now (mean of the total-quantity and five-level leans) against its average over the last 30 readings (`flow_book_minutes`) | `clamp((lean − average) / 0.20)` (`flow_book_full`). MCX books lean one way for hours (silver's pending sell quantity often runs well above its buy quantity), so only a change in the lean counts. Warms until 30 readings. |

**Other markets** (`macro`): `usd_inr` as in section 4.4, and:

| Indicator | What it measures | Score |
|---|---|---|
| `peer_metal` | The other metal's trend, from its full future: SILVER's for GOLD and GOLDM, GOLD's for SILVER and SILVERM | the mean of its `ok` trend votes, up to the same minute. Its trend, not its bias, so neither metal reads itself. |
| `world_metal` | The metal's world price, spot by default, over the last 15 minutes (`bullion.world_window_minutes`): XAUUSD for GOLD and GOLDM, XAGUSD for SILVER and SILVERM, from cTrader (or the world future, below) | `+clamp(move% / 0.25)` (`bullion.world_metal_full_pct`): a rising world price is bullish. MCX bullion is the world price in rupees, so this is the most direct world read. |

`world_metal` comes only with cTrader's credentials, entered in Admin → cTrader (spec §14.1,
§23.2). Spot trades about 23 hours a day on weekdays, and its short daily break falls at night,
when MCX is shut too. `bullion.world_price = "future"` makes
the vote read the metal's most traded future on Coinbase instead (spec §23.4), scored the same way;
with no live price there it has no say, and never reads spot in its place. The contract is chosen
once a day, so it never changes within a window. There is no dollar vote in the
evening: once the NSE currency market shuts, the world price carries the move from abroad.

**The metal's MCX options** (`options`; spec §23.1). GOLD and SILVER each have an option
chain: the nearest series expiring more than 2 days ahead (`option_roll_days`), ATM ± 10
strikes (`option_strike_window`) on the future the series is written on, re-centred after a
3-strike move. GOLDM and SILVERM read their metal's chain. At each minute's end the chain
keeps every strike's OI and IV (the feed's, or Black-76 from the premium); each vote compares
the latest minute with the one 30 minutes before (`option_window_minutes`) and warms until it
has both:

| Indicator | What it measures | Score |
|---|---|---|
| `option_pcr` | Put OI over call OI on the strikes within 5 of ATM (`option_pcr_strikes`), a strike with no OI left out: its change over the window | `clamp(change / 0.15)` (`option_pcr_full_change`). Rising (puts written under the price) is bullish. Read on its change, not its level: MCX's resting ratio is not NSE's. |
| `option_walls` | The put wall (the strike below the price with the most put OI, support) and the call wall (the strike above with the most call OI, resistance), and how far they moved over the window, in strikes | `clamp((put move + call move) / (2 × 2))` (`option_wall_full_strikes`): walls moving up are bullish. A close above the earlier call wall is +1, below the earlier put wall −1 (a breakout). |
| `option_skew` | ATM call IV minus put IV (ATM and one strike either side, where both are known): its change over the window | `clamp(change / 1.5)` (`option_skew_full_pts`): calls bid up against puts is bullish. |

A vote with no readings (no call OI, a wall missing on either side, no pair of IVs) warms, so a chain
that never ticks leaves the bias as it would be without it.

Only candles and readings up to and including the minute being worked out are used, even
though the evaluation runs 10 seconds into the next minute.

---

## 17. Step 2: the votes become one bias

> **Note:** the group weights come from `bullion_weights()`: OI 0.15
> (`bullion.oi_weight`), flow 0.15 (`bullion.flow_weight`), other markets 0.10
> (`bullion.macro_weight`), the MCX options 0.15 (`bullion.options_weight`), and trend the
> rest, 0.45. `usd_inr` counts for bullion with a
> **plus** sign: MCX prices are world prices × USD/INR, so a weaker rupee lifts them. The
> world price itself is `world_metal`.

`aggregate()` is the same function as for the indices, given those weights, the bullion
neutral band and the bullion idle groups:

1. **Group score** = the average of the group's indicators whose quality is `ok`. Warming
   ones are left out, not counted as zero.
2. **Idle groups.** An OI, flow, macro or options group with no `ok` reading gives its share to
   the live groups in proportion to theirs. At the day's first start (backfilled candles have no
   OI, book or sides) the bias is the trend and the macro group, whose `peer_metal` reads as soon
   as the other metal's trend does, until the OI, flow and options votes warm up; a restart later
   in the day rebuilds the OI, book, sides and option minutes from the ticks already recorded,
   when they run up to the restart (`restore_max_gap_minutes`), so those votes read at once;
   after 17:00, when the currency market shuts, the other metal and the world price
   carry the macro share.
3. **Bias** = the weighted sum of the group scores, clamped to −1..+1.
4. **Label**: ≥ +0.20 Bullish, ≤ −0.20 Bearish, otherwise Neutral (`bullion.neutral_band`).
   Strength is `round(|bias| × 100)`.

Trend still carries the largest share, and the MCX options are thinner than NSE's index
chain, so a bullion bias swings further than an index bias. Its entry threshold is its own,
0.60 (NIFTY's is 0.65).

**Worked example** (GOLD at 21:46, with the default weights. The currency market is shut,
so `usd_inr` is warming and the other metal and the world price share the macro group):

| Group (weight) | Indicator | Reading | Score |
|---|---|---|---|
| trend (0.45) | `ema_cross` | EMA 9 below EMA 21 by 0.15 % | −0.83 |
| | `vwap_position` | future below VWAP by 0.49 % | −1.00 |
| | `supertrend` | price below supertrend for 18 bars | −1.00 |
| oi (0.15) | `futures_oi` | short build-up: price −0.03 %, OI +0.23 % in 15 min | −0.46 |
| flow (0.15) | `net_volume` | net selling 2 % of 143 traded in 15 min | −0.04 |
| | `book_imbalance` | book lean +0.10 against +0.06 over 30 min | +0.20 |
| macro (0.10) | `usd_inr` | price not live | warming |
| | `peer_metal` | SILVER trend −0.95 | −0.95 |
| | `world_metal` | spot XAUUSD −0.10 % in 15 min | −0.40 |
| options (0.15) | `option_pcr` | PCR 0.82, down 0.06 in 30 min | −0.40 |
| | `option_walls` | both walls down 1 strike | −0.50 |
| | `option_skew` | put IV 0.8 pts over call, −0.6 in 30 min | −0.40 |

Group scores: trend (−0.83 − 1.00 − 1.00) / 3 = −0.94, OI −0.46, flow (−0.04 + 0.20) / 2 =
+0.08, macro (−0.95 − 0.40) / 2 = −0.68, options (−0.40 − 0.50 − 0.40) / 3 = −0.43. Bias =
0.45 × −0.94 + 0.15 × −0.46 + 0.15 × 0.08 + 0.10 × −0.68 + 0.15 × −0.43 = **−0.61**:
Bearish, strength 61, above 0.60, so a short (`SELL_FUT`) fires.

If the options chain had no readings yet, its 0.15 would go to the other four groups in
proportion to theirs: trend 0.53, OI and flow 0.18 each, macro 0.12.

Each minute's bias is stored in `bias_minutes` under its contract (`GOLD`, `GOLDM`, `SILVER`,
`SILVERM`), with its full
breakdown, and shown in the Market view and Evidence panels of the metal's MCX tab.

---

## 18. When it is worked out: the offset

> **Note:** the **offset** (`bullion.eval_offset_seconds`, default 10, range 0–50) is how
> long after a minute closes the bullion bias and signal are worked out.

The index engines run at the minute close, where their latency budget is measured. So that
bullion never competes with them for the same instant, a bullion candle close only
**queues** the minute with a due time of `minute start + 60 s + offset`. The queue is
checked on every tick of any market and twice a second, on the
market clock. A minute is
evaluated once, when its due time has passed. In replay the market clock follows the
recorded ticks, so a replayed signal fires at the same moment it did live. A changed offset
applies from the next minute queued. The actual delay is recorded as the latency hop
`bullion_eval_lag`.

The signal then carries two times: `minute_ts`, the minute evaluated, and `ts_fired`, the
evaluation instant (about 10 s after that minute closed). The entry price and the TTL
come from `ts_fired`.

---

## 19. Step 3: the gates

At each evaluation `BullionSignalEngine.on_bias()` first lapses an expired signal, checks
for a reversal (section 21) and does the re-arm bookkeeping, as in section 7.1. It then checks,
in order, and the first failure is the reason shown on the card:

| # | Gate | Reason code if it fails |
|---|---|---|
| 1 | Bullion signals are on (`bullion.signals`) | `disabled` |
| 2 | \|bias\| ≥ `bullion.entry_threshold` (0.60) | `below_threshold` |
| 3 | \|bias\| ≤ `bullion.entry_ceiling` (1.0: no upper limit) | `above_ceiling` |
| 4 | No signal is active on this metal | `active_exists` |
| 5 | Not blocked by re-arm (`bullion.rearm_hysteresis`, off by default) | `rearm` |
| 6 | MCX is open, the time is from `first_signal_time` (09:00) to before `last_signal_time` (23:55), and the day's intraday trades are not over (`square_off_before_close`, 30 minutes before MCX closes; spec §28.1) | `outside_hours` |
| 7 | No US data release is near: not from `event_pause_before_minutes` (15) before a release in `config/bullion/us-events.txt` to `event_pause_after_minutes` (15) after it | `event_pause` |
| 8 | Bullion is live (connected, MCX open, a bullion tick in the last 15 s) | `feed_down` |
| 9 | The near future has a price | `no_price` |

**A minute evaluated late** stops before the gates, as NIFTY's does (section 7.1): one worked
out more than 15 s (bullion's liveness age) after it was due, which is its close plus the
offset of section 18. Those are the minutes MCX was silent through, closed together by the
first tick after. It fires nothing and reverses nothing, with the reason `feed_down`.

**The entry ceiling** (gate 3) works as NIFTY's does (section 7.8): above
`bullion.entry_ceiling` nothing is offered, and a second engine records what it held back as
shadow signals marked `above_ceiling`. It is one value for all four contracts, and 1.0 (no upper
limit) by default.

**The US data-release pause** (gate 7). US releases such as CPI and
payrolls (08:30 New York: 19:00 IST in US standard time, 18:00 in daylight time) move gold
and silver sharply, and a 1-minute trend vote just before one, or in the whipsaw after
it, is mostly noise. The releases are kept by hand in `config/bullion/us-events.txt`, one per line
in IST (`2026-12-10 19:00  CPI`), and read at start. With the defaults a 19:00 release
pauses signals from 18:45 to before 19:15. The bias is still worked out and shown; only
firing stops. Two switches, off by default, stop more (sections 21 and 22).

Direction is the sign of the bias: positive fires `BUY_FUT`, negative fires `SELL_FUT`.
The four contracts are independent: each has its own bias, active signal and gates. Hours
are enforced on the live and replay feeds. The synthetic feed has bullion too (made-up
prices, `synthetic_mcx`), ticking at any hour unless hours are enforced.

The index feed plays no part: an NSE outage does not stop bullion signals, and a bullion
outage does not put the index engines into degraded mode.

---

## 20. Step 4: building the signal

> **Note:** the **mid price** is halfway between the best bid and the best ask.

**Entry** is the near future's last traded price at the evaluation instant.

**Target and stop** are sized from the contract's own ATR (the average 1-minute range,
section 8; `bullion.levels = atr`), on the signal's side:

- distance = `atr_stop_mult` (10) × the future's ATR, held between `atr_min_stop_pct`
  (0.4 %) and `atr_max_stop_pct` (1.2 %) of the entry
- stop = the distance against the trade; target = `reward_risk` (2) × the distance for it

| | Long (`BUY_FUT`) | Short (`SELL_FUT`) |
|---|---|---|
| Target | entry + 2 × distance | entry − 2 × distance |
| Stop | entry − distance | entry + distance |

Both are rounded to MCX's tick, the whole rupee, half a rupee up, as in section 8. A quiet market's
stop sits near 0.4 %, a fast one's at most 1.2 %. Until the contract has
`atr_period` (25) closed 1-minute candles today, or with `levels = pct`, they are
percentages of the entry instead: target `bullion.target_pct`, stop `bullion.stop_pct`.

Why so wide: replayed over the 107 bullion paper trades recorded from 17/11 to
10/12/2026, a 3-ATR stop was hit by ordinary noise and made ₹3.6 lakh where a fixed
1 % stop and target made ₹14.8 lakh; 10 ATRs at 2 : 1 made ₹16.0 lakh with the worst
single loss halved (−₹67k against −₹1.30 lakh).

**Examples, one lot:**

| | GOLD long | SILVER short |
|---|---|---|
| Entry | ₹1,35,000 per 10 g | ₹1,70,000 per kg |
| ATR | ₹100 | ₹150 |
| Distance (10 ATRs) | ₹1,000 (0.74 %) | ₹1,500 (0.88 %) |
| Target | ₹1,37,000 (+2,000) | ₹1,67,000 (−3,000) |
| Stop | ₹1,34,000 (−1,000) | ₹1,71,500 (+1,500) |
| Point value | ₹100 | ₹30 |
| Gross at target | +₹2,00,000 | +₹90,000 |
| Gross at stop | −₹1,00,000 | −₹45,000 |
| Charges, both orders at the entry price (section 22) | ₹2,368 | ₹924 |

**What the signal records** (the same `signals` table as the indices):

| Field | Bullion value |
|---|---|
| `index` | the contract: `GOLD`, `GOLDM`, `SILVER` or `SILVERM` |
| `direction` | `BUY_FUT` or `SELL_FUT` |
| `trading_symbol`, `expiry` | the near-month future, e.g. `GOLD FUT 04 DEC 26` |
| `strike` | 0 (a future has none) |
| `lot_size` | the point value: 100 for GOLD, 10 for GOLDM, 30 for SILVER, 5 for SILVERM |
| `entry_price`, `target_price`, `stop_price` | as above |
| `target_basis` | `atr` (with `target_points` and `stop_points`, in rupees) or `pct` |
| `entry_ask`, `spread_pct` | the ask for a long or the bid for a short, and the spread as % of mid, when the feed sends a quote |
| `entry_mode`, `shadow` | always `minute_close`; `true` only for one the entry ceiling held back (section 19) |
| `bias`, `strength`, `breakdown_json`, `config_version` | as for the indices |
| `expires_at` | `ts_fired` + `bullion.signal_ttl_seconds` (120 s) |

**Live levels.** While the signal waits, the card shows the fired levels and the live
ones: an ATR signal keeps its rupee distances from the future's price now (for the short
above, at ₹1,69,000 the live target is ₹1,66,000 and stop ₹1,70,500); a percentage signal
keeps its ratios.

---

## 21. Step 5: how a bullion signal ends

The same three endings as section 9:

| Ending | When |
|---|---|
| `traded` | you open a paper trade from it |
| `lapsed` | 120 s pass since it fired (checked at each evaluation and twice a second) |
| `reversed` | at an evaluation the bias has the opposite sign, or \|bias\| < 0.20 |

With `bullion.event_end_waiting = on`, a signal still waiting when a US-release pause
starts also ends as `lapsed` (at the next evaluation or housekeeping pass, so within half
a second), so it is not traded into the release. One still waiting when the app stops has lapsed
at the next start, as NIFTY's.

---

## 22. Paper trades on bullion

> **Note:** **CTT** (Commodity Transaction Tax) is charged on the sale value of commodity
> futures; with exchange charges, stamp duty and GST it scales with the value traded.

- **Opening** is refused unless MCX is open, bullion is live and, for an intraday trade, the
  time is before the square-off. With `bullion.event_block_trades = on` it is also refused during a
  US-release pause ("paused around US data: CPI 19:00"). Open trades are never touched by
  the pause: target, stop and square-off carry on. A long fills at the ask at your
  click and a short at the bid (either at the last price without a usable quote), with the
  target and stop the signal's rule gives there.
- **Contract.** A signal trades its own contract, and a trade by hand is in the contract of the
  card it comes from. A mini's margin is at its metal's rate.
- **Quantity** = the traded contract's point value × its lots (`bullion.gold_lots`,
  `goldm_lots`, `silver_lots`, `silverm_lots`, default 1 each; the signal card and a ticket can
  change them).
- **P&L** = side × (exit − entry) × quantity, where side is +1 for a long and −1 for a
  short.
- **Exits**: target, stop (mirrored for a short: its target is below the entry), the
  square-off on the MCX clock (`bullion.square_off_time`, 23:58, but at the latest
  `bullion.square_off_before_close`, 30, minutes before MCX closes: 23:00, or 23:25 while it
  closes at 23:55), or by hand. Signals stop at the same moment, so none fires that cannot
  be taken intraday; a trade to carry still opens until MCX closes.
- **Carry** (spec §28.7): a trade can be held overnight instead of squared off. Each evening its
  change in P&L is settled (a loss at once, a gain the next MCX working day) and its margin worked
  out again, both at the day's last price. It is closed at the square-off on the trading day before
  the contract's last `bullion.delivery_days` (3) trading days, when it could be settled in metal.
- **Charges**: what each order would pay at a broker (spec §29.2). A GOLD lot at ₹1,35,000 is
  worth ₹1.35 crore: ₹644 to buy it and ₹1,724 to sell it at the same price, of which the CTT
  is ₹1,350. Together **₹2,368**.
- **Paper bank** (spec §29.1, §29.3): the one account behind every market's trades holds the trade's
  margin, `gold_margin_pct` (10) or `silver_margin_pct` (12) of entry × quantity, and pays its
  charges going in. That GOLD lot needs ₹13.5 lakh + ₹644 free, or the trade is refused. A loss
  is paid when it closes; a profit arrives the next MCX working day.
- A separate paper-trade manager owns bullion trades, so they square off on MCX time and
  survive a restart without touching the index trades. In the Trade page's Analytics those
  taken from signals are the "Bullion" line, with a line for each contract when there are several;
  "Index options" leaves them out, and "Opened by hand" has every market's trades by hand.

---

## 23. Bullion parameters

All in the `bullion` section of the Config drawer's Parameters tab:

| Parameter | Default | Effect |
|---|---|---|
| `bullion.signals` | `on` | `off` stops bullion signals (gate `disabled`) |
| `bullion.entry_threshold` | 0.60 | \|bias\| to fire |
| `bullion.entry_ceiling` | 1.0 | \|bias\| above which nothing fires; 1.0 = no upper limit. What it holds back is kept as shadow signals (section 7.8) |
| `bullion.neutral_band` | 0.20 | below this the bias is Neutral, and an active signal is reversed |
| `bullion.rearm_hysteresis` | 0.0 | 0 = off; must be below the entry threshold |
| `bullion.signal_ttl_seconds` | 120 | time before an untraded signal lapses |
| `bullion.eval_offset_seconds` | 10 | seconds after the minute close the bias and signal run |
| `bullion.first_signal_time` / `last_signal_time` | 09:00 / 23:55 | signal hours |
| `bullion.square_off_time` | 23:58 | the intraday day ends: open intraday bullion paper trades close, none opens and signals stop |
| `bullion.square_off_before_close` | 30 | that end is at the latest this many minutes before MCX closes, so it follows the close: 23:25, or 23:00 |
| `bullion.delivery_days` | 3 | a contract's last trading days; a carried trade is closed on the trading day before them |
| `bullion.levels` | `atr` | `atr`: stop from the future's 1-minute ATR, target a multiple of it; `pct`: the two below |
| `bullion.atr_period` / `atr_stop_mult` / `reward_risk` | 25 / 10 / 2 | the ATR's candles, the stop in ATRs, the target in stops |
| `bullion.atr_min_stop_pct` / `atr_max_stop_pct` | 0.4 / 1.2 | the ATR stop's floor and cap, % of the future's price |
| `bullion.target_pct` / `stop_pct` | 1.00 / 1.00 | % of the future's price, with `levels = pct` or while the ATR warms up |
| `bullion.gold_lots` / `goldm_lots` / `silver_lots` / `silverm_lots` | 1 each | default lots per contract |
| `bullion.event_pause_before_minutes` / `event_pause_after_minutes` | 15 / 15 | the pause around each US data release in `config/bullion/us-events.txt`; both 0 = no pause |
| `bullion.event_end_waiting` | `off` | `on` ends a signal still waiting when a pause starts |
| `bullion.event_block_trades` | `off` | `on` refuses opening a bullion paper trade during a pause |
| `bullion.gold_margin_pct` / `silver_margin_pct` | 10 / 12 | % of the future's value the paper bank holds as margin (spec §29.3) |
| `bullion.macro_weight` | 0.10 | other markets' share: USD/INR, the other metal and the world price |
| `bullion.world_window_minutes` / `world_metal_full_pct` | 15 / 0.25 | the `world_metal` vote: window, and the world price's move (%) at full strength |
| `bullion.world_price` | `spot` | what `world_metal` reads: spot (cTrader) or the world future (Coinbase) |
| `bullion.import_duty_pct` | 15 | the import duty in the card's world price in rupees (spec §23.3); no signal reads it |
| `bullion.oi_weight` / `flow_weight` | 0.15 / 0.15 | the futures OI and order-flow shares; trend has what the four (with macro and options) leave, and they must leave it some |
| `bullion.options_weight` | 0.15 | the MCX options' share (`option_pcr`, `option_walls`, `option_skew`) |
| `bullion.option_roll_days` / `option_strike_window` / `option_recenter_strikes` | 2 / 10 / 3 | the series read (the nearest expiring more than this many days ahead), the strikes either side of ATM, and the move in strikes that re-centres them |
| `bullion.option_pcr_strikes` / `option_window_minutes` | 5 / 30 | the strikes in the PCR (with the re-centre strikes, at most the window), and the minutes the options votes compare across |
| `bullion.option_pcr_full_change` / `option_wall_full_strikes` / `option_skew_full_pts` | 0.15 / 2 / 1.5 | the PCR change, the average wall move in strikes and the IV skew change (points) at full strength |
| `bullion.oi_window_minutes` | 15 | minutes over which price and OI changes are read |
| `bullion.oi_full_pct` | 0.50 | OI change (%) that is full strength |
| `bullion.oi_price_flat_pct` | 0.02 | a smaller price move (%) reads no build-up |
| `bullion.oi_unwind_factor` | 0.5 | how much covering and unwinding count against new positions |
| `bullion.flow_window_minutes` | 15 | minutes of signed volume behind `net_volume` |
| `bullion.flow_trades_full` | 0.50 | net volume share that is full strength |
| `bullion.flow_book_minutes` | 30 | the readings the book's usual lean is averaged over |
| `bullion.flow_book_full` | 0.20 | lean above that average that is full strength |
| `bullion.restore_max_gap_minutes` | 5 | after a restart, the day's recorded ticks rebuild the OI, flow and options readings only if they run up to the restart within this gap, and only since the last longer silence |

The OI, flow, macro and options weights and full-strength values are starting values, not
tuned ones. How the recorded bullion signals turned out is in [research.md](research.md),
Part 2.

The indicator periods, and USD/INR's window, greatest age and full move, are in the metals' own
`trend` and `macro` groups, which start at the same values as NIFTY's (section 12). MCX hours and
holidays are process settings (`mcx_open`, `mcx_close`, `config/macro/mcx-holidays.txt`), not
parameters.

---

## 24. Where the bullion code is

| Part | File |
|---|---|
| Contracts, ticks, candles, day range | `bullion:market/tracker.py` (`BullionTracker`) |
| Bias and the offset queue | `bullion:engine/bias.py`; the dollar from `macro:indicators/votes.py` (`bullion_macro_indicators`), the other metal and the spot price from `bullion:indicators/metals.py` (`peer_metal`, `world_bullion_indicators`) |
| Futures OI build-up, net volume, book lean | `bullion:indicators/futures.py`; the per-minute readings from `BullionTracker.minute_book()` |
| The MCX options: series, window, minutes, roll | `bullion:market/chain.py` (`MetalChain`, `BullionChains`); IV from `core:indicators/greeks.py` (`black76_iv`) |
| The options votes | `bullion:indicators/options.py`; given to the bias by `BullionMarket.option_votes` |
| Group weights and idle groups | `bullion:parameters.py` (`bullion_weights`), `core:engine/aggregator.py` (`BULLION_IDLE`) |
| Gates, building the signal, its life cycle, live levels | `bullion:engine/signals.py` (`future_level_set`); the ATR maths in `core:indicators/levels.py` |
| US data releases and the pause window | `bullion:market/us_events.py`; the file is `config/bullion/us-events.txt` |
| Bias, signals and paper trades wired together | `bullion:engine/desk.py` |
| Side-aware P&L and bullion's square-off rules | `trade:trades.py`, with bullion's rules in `bullion:engine/trade_rules.py` (`bullion_rules`) |
| MCX liveness, the restore after a restart, the spot tracker | `bullion:market/part.py` (`BullionMarket`: `status`, `restore`, `load_options`) |
| Recording side-market ticks, replay | `core:market/session.py` (`is_side_market`), `core:feed/replay.py` |
| Tests | `backend/packages/bullion/tests/test_bias.py`, `test_signals.py`, `backend/apps/bullion/tests/test_bullion_trades.py`, `test_live_levels.py`, `backend/apps/full/tests/market/test_bullion_replay.py`, `backend/packages/bullion/tests/market/test_us_events.py`, `backend/packages/bullion/tests/indicators/test_futures.py` |

