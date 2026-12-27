# Signal accuracy: what the record shows, and what to change

Analysis, 26/12/2026, for enhancement 112. It is written to be built on: the next analysis
reruns the commands at the end of each part, compares with the baseline tables here, and adds a
row to the [log](#log).

- **Two analyses, kept apart.** Part A is NIFTY, where a signal buys an index option. Part B is
  MCX gold and silver, where a signal buys or sells a future. An option's result turns on the
  index's move, its delta, its time decay and its implied volatility (IV); a future has none of
  the last three, trades both ways and runs to 23:55 on world prices. No table here pools them.
- **Left out:** the minis, GOLDM and SILVERM (the owner's call).
- **Nothing in the app has changed.** Every recommendation is the owner's decision.
- **The base:** [bias_research.md](bias_research.md) (16/12/2026), which studied NIFTY's
  factors. This document measures the signals themselves.

## How to read the tables

| Term | Meaning |
|---|---|
| Target / stop / neither | Which of its own two levels a signal's contract reached first, or neither before it stopped being followed |
| ₹ a signal | One lot bought (or sold) at the signal's entry and closed at that outcome, less a flat cost: ₹60 for NIFTY, ₹3,000 for GOLD, ₹1,100 for SILVER (the average charges of the recorded paper trades) |
| ± | The standard error of that average, leaving each day out in turn. Signals of one day share its market, so the days are the independent facts. A figure smaller than twice its error is not evidence on its own |
| R | The result as a share of the rupees at risk (entry to stop) |
| PF | Profit factor: winnings over losses |
| A look | One way of seeing the same question: the live record, the shadow rule's record, a replay, or one half of a period |
| First and second half | The period cut in two by date. A pattern that shows in both halves is far less likely to be chance |

With about fifteen cuts a market and several bands in each, some differences appear by chance.
A finding is kept here only when it shows in both halves, or in more than one look. The rest are
listed under "Trials" as not confirmed, so that they are not tried again without new data.

---

# Part A. NIFTY: options on an index

## A1. In short

- **The threshold was the right change.** Replayed over the same 28 days, the old threshold of
  0.50 lost ₹135 a signal (± 65) and today's 0.65 made ₹224 (± 202). 0.50 lost in both halves.
- **Afternoon signals lose in every look.** From 13:00 they lost in the live record, in the
  shadow rule's record and in both halves of the replay. Only 11:00 to 13:00 was positive
  throughout. Stopping signals at 13:00 raised the replay from ₹224 to ₹414 a signal, and was
  better in both halves.
- **The day before expiry is the worst day.** Signals then lost ₹400 to ₹900 each in all four
  looks.
- **Why most signals fail: the index does not move far enough in half an hour.** On a
  non-expiry day the target stands for 48 index points and the index's best move in the
  signal's favour is 23. Meanwhile the option loses about 1.5% of its premium every 15 minutes
  that the index's move does not explain.
- **Not the lever:** target and stop sizes, holding longer, the VWAP vote, the decay limit and
  expiry-day-only trading. None gave evidence of a gain.
- **Recommended:** keep 0.65; stop new signals at 13:00; take no signal on the day before
  expiry. Details in [A7](#a7-recommendations).

## A2. Baseline

The numbers the next analysis has to beat. Data to 24/12/2026.

**The app's own record** (`data/live.sqlite`; each signal followed for 30 minutes):

| | Signals | Days | Target / stop / neither % | ₹ a signal | PF |
|---|---|---|---|---|---|
| Live rule, all | 138 | 21 | 19.6 / 44.2 / 36.2 | −144 (± 174) | 0.76 |
| Live rule, to 16/12 (threshold 0.50) | 126 | 17 | 15.1 / 46.8 / 38.1 | −233 (± 156) | 0.63 |
| Live rule, from 17/12 (threshold 0.65) | 12 | 4 | 66.7 / 16.7 / 16.7 | +799 (± 1,320) | 4.28 |
| Shadow (trigger) rule, all | 324 | 25 | 19.4 / 38.3 / 42.3 | −45 (± 123) | 0.91 |
| Shadow rule, to 16/12 | 198 | 19 | 12.1 / 38.9 / 49.0 | −165 (± 128) | 0.71 |
| Shadow rule, from 17/12 | 126 | 6 | 31.0 / 37.3 / 31.7 | +144 (± 223) | 1.32 |

**The replay** (28 days, 16/11 to 24/12, every day under today's parameters, version 5):

| | Signals | Days | Target / stop / neither % | ₹ a signal | PF |
|---|---|---|---|---|---|
| Today's rule (0.65) | 53 | 16 | 35.8 / 45.3 / 18.9 | +224 (± 202) | 1.50 |
| The same, at 0.50 | 389 | 28 | 23.7 / 53.0 / 23.4 | −135 (± 65) | 0.77 |

- **Caution on the live record's turn from 17/12.** The shadow rule improved over the same days
  with no change to its own threshold. So the market was kinder from 17/12, and the live rule's
  +₹799 cannot be credited to the threshold alone. The replay is the cleaner test: the same
  days under each threshold.
- For context, the owner's 44 closed NIFTY paper trades lost ₹31,311 in all.

## A3. Data and its limits

| | |
|---|---|
| Live record | 138 live-rule and 324 shadow-rule signals with an outcome, 16/11 to 24/12. Two could not be scored: one with no outcome recorded, and one on an expired contract (see [Faults](#faults-found-on-the-way)) |
| Replay | NIFTY's 1-minute history pulled from Upstox for 28 trading days and replayed through the app's own pipeline, as in bias_research.md. 17/12 to 24/12 were added for this analysis |
| Option prices after a signal | Each minute's close from `chain_minutes`. A signal that reached neither level is closed at its option's last minute close before the half hour ended |
| Greeks | Recorded only from 24/12 (22 outcomes). Delta is on every signal fired with ATR or points levels; a signal without one is taken at 0.5, the strike at the money. IV is in the chain for every day |

- **The live record and the replay cover the same days.** Their agreement is two views of one
  market, not two confirmations. The two halves of the replay are different days.
- **The replay has no order flow and no macro votes** but GIFT Nifty and the FII and DII
  figures, and guesses the path inside each minute. Its trigger rule never fires.
- **The period was flat.** NIFTY closed at 25,291 on 16/11 and 25,280 on 24/12, between
  25,200 and 26,150. A trending month could read differently.
- **The rules changed during the live record:** percentage levels until 10/12, ATR levels
  after, and the threshold on 17/12. The replay holds them fixed.

## A4. Method

- **Outcome:** the app's own (`signal_outcomes`), tick by tick. With other levels or a longer
  hold, the signal is walked again over its option's minute closes, which see no touch inside a
  minute. As a check, that walk on the fired levels gives −₹111 a signal (± 154) where the
  app's ticks give −₹144.
- **What the result turned on** (the report's last tables):
  - *needs* and *allows*: the index points the target and the stop stand for, at the signal's
    delta;
  - the index's best move in the signal's favour while it was followed;
  - the premium's change 15 minutes on that the index's move does not explain: time decay and
    the change in IV together, to first order.
- **Factors:** rank IC as in bias_research.md ("How it is measured").

## A5. Findings

### A5.1 The threshold

| Threshold (replay, 28 days) | Signals | ₹ a signal | First half | Second half |
|---|---|---|---|---|
| 0.50 | 389 | −135 (± 65) | −156 (± 70) | −112 (± 116) |
| 0.65 (today) | 53 | +224 (± 202) | +74 (21 signals) | +323 (32 signals) |
| 0.75 | 13 | +453 | +195 (5 signals) | +614 (8 signals) |

- The December study had 0.65 at +₹159 (± 187) over 22 days. Six more days leave it positive in
  both halves. It is still not proven on its own (t about 1.1).
- That 0.50 loses is now evidence (t −2.1, both halves).
- 0.75 fires once every two days. Thirteen signals cannot support a change.

### A5.2 The time of day

₹ a signal, with the number of signals:

| Look | 09:15 to 11:00 | 11:00 to 13:00 | 13:00 to 15:30 |
|---|---|---|---|
| Live record | −279 ± 224 (51) | +148 ± 336 (47) | −314 ± 158 (40) |
| Shadow rule's record | −113 ± 198 (102) | +136 ± 179 (123) | −199 ± 128 (99) |
| Replay at 0.50, first half | −187 ± 162 (76) | +158 ± 205 (65) | −448 ± 169 (62) |
| Replay at 0.50, second half | −228 ± 246 (58) | +183 ± 273 (58) | −260 ± 155 (70) |
| Replay at 0.65 | +265 ± 198 (25) | +611 ± 497 (19) | −708 ± 221 (9) |

- **The afternoon loses in all five rows,** and the middle of the day gains in all five.
- **After 15:00 no signal reached its target:** 0 of 28 in the replay at 0.50 (−₹522 ± 144).
  There is no half hour left to follow it in. `last_signal_time` was 15:00 until 20/12.
- The morning loses at 0.50 and gains at 0.65, so it is left alone.
- **Why is not known.** It is an open question (A8).

### A5.3 The day before expiry

₹ a signal by days to the option's expiry. NIFTY's weekly options expire on Tuesday, so "1" is
Monday.

| Look | Day before expiry | Expiry day | Three days and more |
|---|---|---|---|
| Live record | −884 ± 314 (13) | +280 ± 378 (48) | −282 ± 188 (77) |
| Shadow rule's record | −412 ± 305 (31) | +285 ± 229 (81) | −117 ± 149 (212) |
| Replay at 0.50 | −523 ± 136 (53) | −83 ± 85 (132) | −68 ± 93 (204) |
| Replay at 0.65 | −501 ± 349 (7) | −69 ± 104 (31) | +1,167 ± 178 (15) |

- **The day before expiry is the worst in every look,** and in both halves of the replay at
  0.50 (−₹598 and −₹487). It rests on only 3 to 5 such days.
- **Expiry day itself is not confirmed either way:** it gains in the two records and loses in
  the two replays.

### A5.4 What the index has to do

Medians. "Other day" is every day but expiry day.

| | Live, other day | Live, expiry day | Replay 0.50, other day | Replay 0.50, expiry day |
|---|---|---|---|---|
| Signals | 90 | 48 | 257 | 132 |
| Index points the target needs | 85 | 40 | 48 | 40 |
| Index points the stop allows | 46 | 20 | 32 | 20 |
| The index's best move in its favour | 22 | 31 | 23 | 31 |
| Signals whose best move was enough | 7% | 31% | 19% | 40% |
| The index's move in its favour 30 minutes on | −4 | +11 | +1 | +11 |

- **On a non-expiry day the target asks for two to four times what the index does.** Half of
  those signals reach neither level and are closed lower, on decay.
- The live record needs 85 points because most of it ran on percentage levels (target +30% of
  the premium). Today's ATR levels need 48. That is still twice the index's usual best move.
- **Making the target smaller did not help** (A6). At the signal's moment the index has no
  lasting push in its favour to capture: the move 30 minutes on is about zero.

### A5.5 Decay and IV

| | Live, other day | Live, expiry day | Replay 0.50, other day | Replay 0.50, expiry day |
|---|---|---|---|---|
| Premium's change in 15 minutes that the index does not explain (median) | −1.3% | −0.3% | −1.6% | −3.6% |
| IV's change 15 minutes on (median, IV points) | −0.16 | +0.61 | −0.19 | +0.32 |
| Signals whose IV rose | 31% | 56% | 32% | 54% |

- **A non-expiry signal pays about ₹340 a lot in decay over its half hour:** 1.5% of a ₹150
  premium every 15 minutes, on 75 units. That is six times the ₹60 cost.
- To stand still, the index has to move about 9 points the signal's way in the half hour. Its
  median move was between −4 and +1.
- **IV falls after two signals in three on non-expiry days.** A signal fires after a move,
  when IV is raised, and the option is bought at that price.
- The decay limit (`signal.max_decay_pct`) was tried in enhancement 102 and failed its second
  half. It was not run again.

### A5.6 Volume and open interest

- **The future's volume says nothing usable.** A minute one to two times as busy as the half
  hour before did worst in the live record (−₹385 ± 201, 48 signals) and the replay (−₹249 ±
  136, 106), but quieter and busier minutes both did better. No order to it.
- **ATM open-interest change is the steadiest factor,** as in December: IC +0.033 with the
  move 30 minutes on (t 4.9) in the replay. It is small.
- The future's buy and sell volume is recorded for under half the minutes (from early
  December), so it was not studied.

### A5.7 Calls and puts

| Look | Calls | Puts |
|---|---|---|
| Live record | −42 ± 324 (47) | −196 ± 206 (91) |
| Shadow rule's record | +20 ± 148 (127) | −87 ± 178 (197) |
| Replay at 0.50, first half | +56 ± 145 (83) | −303 ± 140 (120) |
| Replay at 0.50, second half | +117 ± 209 (63) | −228 ± 141 (123) |
| Replay at 0.65 | +321 ± 368 (27) | +123 ± 189 (26) |

- Puts did worse in every look. In this flat month a fall was bought back sooner than a rise
  was sold: 30 minutes after a put signal the index had gone 2 points its way, after a call 7.
- **One flat month is not a rule.** It is recorded to be looked at again after a month that
  trends.

### A5.8 The factors

Rank IC with the spot's move 30 minutes on.

| | Replay, 28 days: IC (t) | Within-day | Live record, 27 days: IC (t) | Within-day |
|---|---|---|---|---|
| bias | +0.095 (2.2) | −0.137 | +0.087 (1.7) | −0.238 |
| trend group | +0.093 (2.0) | −0.192 | +0.098 (2.1) | −0.271 |
| ↳ vwap_position | +0.076 (1.1) | −0.366 | +0.074 (1.1) | −0.380 |
| ↳ supertrend | +0.090 (2.4) | −0.045 | +0.105 (2.6) | −0.149 |
| ↳ ema_cross | +0.064 (1.6) | −0.104 | +0.073 (1.7) | −0.172 |
| oi group | +0.048 (2.3) | −0.039 | +0.024 (0.6) | −0.090 |
| ↳ oi_change_atm | +0.033 (4.9) | +0.007 | +0.035 (1.5) | −0.022 |
| ↳ pcr | +0.064 (1.4) | −0.028 | −0.016 (−0.3) | −0.055 |
| premium group | +0.036 (1.8) | −0.017 | +0.015 (0.5) | −0.079 |
| macro group | −0.020 (−0.3) | −0.057 | −0.002 (0.0) | −0.055 |

- **Unchanged from December:** the bias reads the day's direction and times its entries badly.
  VWAP position is negative within the day on 27 of 28 days.
- The macro group (10% of the weight) shows nothing in either.

### A5.9 The shadow rule

The trigger rule lost ₹45 a signal (± 123) over 324 signals, against the live rule's −₹144
(± 174) over 138. The difference is inside the error. Milestone S3 (switch on, on evidence)
has no evidence yet.

## A6. Trials

| Tried | How | Result | Verdict |
|---|---|---|---|
| Threshold 0.50, 0.65, 0.75 | Replay, 28 days | A5.1 | **Keep 0.65** |
| Last signal at 13:00 | Replay at 0.65 | +414 (± 270) over 44 signals, against +224 (± 202) over 53. Halves: +224 and +545, against +74 and +323 | **Better in both halves: recommended as a trial** |
| VWAP vote off | Replay at 0.65 | +80 (± 325) over 26. Halves: −456 and +473 | No evidence. Not recommended |
| Other level sizes: stops of 15% to 30%, targets of 1 to 2 times | Walk on minute closes | Replay at 0.50: every size lost. Replay at 0.65: the best, +287 (± 250), is level with the fired levels' +251 (± 189) | No evidence. Keep the levels |
| Holding 60 or 120 minutes | Walk on minute closes | Live record: +120 (± 187) at 120 minutes against −111 at 30. Replay at 0.50: −101 against −108. Replay at 0.65: +171 against +251 | Not confirmed |
| Expiry day only | Cuts | A5.3 | Not confirmed |
| Not chasing (few points gone in the ten minutes before) | Cuts | Live record: +80 (± 316) after under 15 points, −306 (± 186) after 30 and more. Replay at 0.50: −88 and −92 | Not confirmed, as in December |
| A strike in the money | Cuts | Replay at 0.65: +723 (± 343) against −295 (± 165) at the money. Replay at 0.50: −138 against −125 | Not confirmed |
| All groups agreeing | Cuts | Replay at 0.50: −181 (± 76) agreeing, −72 (± 125) mixed | No evidence |
| Decay limit | Not rerun | Enhancement 102: worse in its second half | Stays off |
| An entry ceiling of 0.80 (`bias.entry_ceiling`, enhancement 113) | Replay at 0.65 | The five signals above it made +577 (± 502), three of them reaching their target; the 53 inside the range made +225 | No case for a ceiling on NIFTY: leave it at 1.0 |

The "late share" of signal.md §11 is not used as a cut. It is worked out from what the index did
after the signal, so it sorts winners from losers by definition.

## A7. Recommendations

In order of value for effort.

1. **Keep `bias.entry_threshold` at 0.65.**
   - *Evidence:* A5.1. 0.50 loses beyond its error in both halves; 0.65 is positive in both.
   - *Confidence:* high that 0.50 loses, moderate that 0.65 gains.
   - *Judge it live* by this report over the next 60 live signals, about six weeks at two a day.
2. **Stop new signals at 13:00:** `signal.last_signal_time` and `signal.last_signal_time_expiry`,
   from 15:30 to 13:00.
   - *Evidence:* A5.2, and the replay trial in A6.
   - *Cost:* about one signal in six at 0.65 (9 of 53), all of them losers in the replay.
   - *Confidence:* moderate. Five looks agree, but the cause is not known.
   - *Smaller step,* if 13:00 is too much: back to 15:00. Nothing after 15:00 reached a target.
   - *Judge it* by rerunning the replay each month with the cut-off lifted (`--set
     signal.last_signal_time=15:30`), since the live record will no longer hold afternoon
     signals.
3. **Take no signal on the day before expiry.**
   - *Evidence:* A5.3.
   - *No parameter does this.* Until one does it is the trader's own rule. In code it could be a
     switch, or buying the following week's contract on that day. Either wants a replay first.
   - *Confidence:* moderate. Every look agrees, on 3 to 5 such days.
4. **Leave the levels, the hold, the weights, the VWAP vote and the decay limit alone,** and
   keep the minute-close rule live. A6 has what was tried.
5. **Fix the signal on an expired contract** ([Faults](#faults-found-on-the-way)).

## A8. Open questions

- **Why the middle of the day works and the afternoon does not.** To test: the index's range
  and the option's decay by part of day, and whether afternoon signals fire on a bias that
  built in the morning.
- **The day before expiry:** is it decay on a one-day option, or the level sizes? A replay
  that buys the following week's contract on that day would tell.
- **Puts against calls** after a month that trends.
- **The greeks.** Theta, gamma and vega are recorded with each outcome from 24/12. After a
  month, decay can be measured, not inferred.
- **The future's buy and sell volume,** once it covers the whole record.
- **The trigger rule** (S3), with more days at 0.65.
- **Entry timing,** recommendation 4 of bias_research.md, is still untested.

## A9. How to rerun

From `backend/`. The pull needs a valid Upstox login in the app.

```bash
research() { uv run python -m tradedisha.nse.tools.research "$@"; }
research pull --from 2026-11-16 --to 2026-12-24      # resumable; widen --to for newer days
research rebuild                                     # every pulled day, today's parameters
research signals --rebuilt --cost 60                 # the replay's report (A2, A5)
research score --split 2026-12-05                    # its halves
research factors                                     # A5.8, the replay
research factors --live --index NIFTY                # A5.8, the live record
research signals --index NIFTY --cost 60             # the live record (A2, A5)
research signals --index NIFTY --cost 60 --shadow    # the shadow rule's
research signals --index NIFTY --cost 60 --from 2026-12-17 --brief   # one period, first line only

# a trial: rebuild under a change, then report (each rebuild replaces the last)
research rebuild --set bias.entry_threshold=0.5
research signals --rebuilt --cost 60 --to 2026-12-05      # a half
research rebuild --set signal.last_signal_time=13:00 --set signal.last_signal_time_expiry=13:00
research rebuild --set factors.vwap_position=off
research rebuild                                     # last: back to today's parameters

# other levels or a longer hold, on minute closes
research signals --rebuilt --cost 60 --brief --horizon 120 --stop-pct 20 --reward-risk 1.5
```

---

# Part B. MCX: gold and silver futures

## B1. In short

- **These signals had never been scored.** The report now walks each one over its future's
  1-minute candles: 420 for GOLD and 617 for SILVER, over 25 days.
- **Gold's signals carry no information.** Its bias has an IC of zero, its signals lost on the
  levels they fired with, and no level size makes them pay. Under today's rules, none of its 65
  signals since 11/12 reached a target.
- **Silver's signals have a small edge that needs room and time.** They gained ₹4,491 a signal
  (± 2,431) on a 0.5% stop and a 1% target, and in both halves. A 0.25% stop loses. The gain
  appears one to two hours on, not in the first half hour.
- **The strongest readings do worst, in both metals and both halves.** A bias of 0.80 and over
  lost; 0.60 to 0.70 gained. This is the opposite of NIFTY.
- **Chasing loses.** A signal after a run of 0.25% in ten minutes lost in gold in both halves,
  and was silver's weakest band.
- **Late signals have no time.** From 20:00, three in four of gold's reach neither level by
  the close.
- **Recommended:** take no gold signal; leave silver's levels as they are; pass over signals of
  strength 80 and over; try a last signal time of 20:00; list the US releases. Details in
  [B7](#b7-recommendations).

## B2. Baseline

Data to 24/12/2026. One lot: GOLD is ₹100 a point, SILVER ₹30.

| | GOLD | SILVER |
|---|---|---|
| Signals, days | 420, 25 | 617, 25 |
| **Levels as fired, to the close:** target / stop / neither % | 22.6 / 43.1 / 34.3 | 33.9 / 46.7 / 19.4 |
| ₹ a signal | −7,157 (± 9,203), PF 0.80 | +2,657 (± 2,429), PF 1.20 |
| **Fixed levels** (stop 0.5%, target 1%), to the close: ₹ a signal | +283 (± 9,150), PF 1.01 | +4,491 (± 2,431), PF 1.36 |
| The same, one position at a time | +4,713 (± 8,991), 55 signals | +3,481 (± 2,207), 101 signals |
| The same, first half (to 04/12) | +7,410 (± 11,629), 306 signals | +4,099 (± 3,322), 418 signals |
| The same, second half (from 05/12) | −18,848 (± 11,102), 114 signals | +5,315 (± 3,011), 199 signals |
| **Today's rules** (from 11/12), levels as fired | −17,978 (± 12,962), 65 signals, no target | −1,096 (± 6,940), 121 signals |
| Today's rules, fixed levels | −18,412 (± 14,311) | +2,932 (± 4,763) |

The contract's move in the signal's favour, per cent of the entry (mean, and the share above
zero). This needs no levels:

| After | GOLD | SILVER |
|---|---|---|
| 15 minutes | +0.01% (50%) | 0.00% (49%) |
| 30 minutes | 0.00% (49%) | +0.01% (50%) |
| 60 minutes | +0.02% (53%) | +0.05% (57%) |
| 120 minutes | +0.01% (51%) | +0.11% (57%) |
| At the close | −0.26% (41%) | −0.23% (43%) |

For context, the owner's closed paper trades made ₹1,23,603 on 9 GOLD trades and ₹2,40,247 on
139 SILVER trades. Those were picked by hand and closed differently.

## B3. Data and its limits

- **Signals:** every `BUY_FUT` and `SELL_FUT` on GOLD and SILVER from 16/11 to 24/12. The 46
  option signals of 02/12 and 03/12 (a feature since removed) are left out.
- **Prices:** the 1-minute candles of the future each signal named. All 1,037 could be walked.
- **The rules changed four times,** so the levels as fired are not one rule:

  | Days | Stop, target | Groups voting |
  |---|---|---|
  | 16/11 to 19/11 | 0.2%, 0.4% | trend alone, the others from 19/11 |
  | 20/11 to 27/11 | 0.5%, 1.0% | trend, open interest, flow, macro |
  | 30/11 to 10/12 | 1.0%, 1.0% | the same |
  | From 11/12 | ATR: 0.4% to 1.2%, target twice it | options as well |

  That is why every signal is also scored on one fixed pair of levels.
- **Signals repeat.** Up to 57 fired on one contract in a day, most of them on one move. "One
  position at a time" takes a signal only when the one before has closed.
- **World prices are not in the minute record.** Spot gold and silver are kept as ticks alone,
  and ticks before 18/12 were pruned. Whether MCX leads or follows the world price could not be
  measured (B8).
- **The US-release pause has never run:** `config/bullion/us-events.txt` lists no release.
- 25 days, in which silver's signals went from about ₹1,69,000 a kilogram to ₹1,48,000, across
  two contracts.

## B4. Method

- **The walk:** from the first whole minute after the signal fired to the first of its stop,
  its target and the session's close at 23:55. A minute that touches both counts as the stop.
- **Fixed levels:** a stop 0.5% of the entry away and a target twice that, the middle of what
  the app has used. Other sizes are in B5.2.
- **The market it fired in,** from the half hour before: how busy its minute was against the
  others, how wide the half hour ranged, and how far the price had gone the signal's way in
  the last ten minutes.
- **Factors:** rank IC against the move of the future each minute read. For days whose
  instrument file was pruned, the future is the one that day's signals named.

## B5. Findings

All figures in B5.3 to B5.7 are ₹ a signal on the fixed levels, every signal, with the number
of signals.

### B5.1 Gold has no edge; silver has a small one

Rank IC with the future's move 30 minutes on, 27 days:

| | GOLD: IC (t) | Within-day | SILVER: IC (t) | Within-day |
|---|---|---|---|---|
| bias | −0.002 (−0.1) | −0.115 | +0.041 (1.2) | −0.050 |
| trend group | −0.010 (−0.4) | −0.134 | +0.025 (0.7) | −0.058 |
| ↳ vwap_position | +0.019 (0.5) | −0.174 | +0.047 (1.3) | −0.121 |
| macro group | +0.018 (0.5) | −0.036 | **+0.069 (2.5)** | −0.009 |
| flow group | 0.000 (0.0) | −0.018 | +0.029 (1.1) | +0.024 |
| open-interest group | −0.030 (−1.2) | −0.056 | +0.011 (0.4) | +0.016 |
| options group (12 days) | −0.009 (−0.2) | −0.031 | **+0.063 (2.0)** | +0.100 |
| ↳ world_metal (8 days) | +0.028 (0.5) | −0.029 | +0.081 (1.6) | +0.016 |

- **Gold:** nothing predicts at 30 minutes. Its options group reads the next 5 minutes
  (+0.067, t 3.4) and fades. Its trend votes lean the wrong way inside the day on 23 days of 27.
- **Silver:** what it has comes from its macro and options groups. The trend group, 45% of
  the weight, adds nothing.
- This agrees with December's finding on 23 days, and with the signals' results in B2.

### B5.2 Level size and holding time

₹ a signal, every signal, held to the close. Stops down, targets across as a multiple of the
stop.

| GOLD: stop | Target 1× | 2× | 3× |
|---|---|---|---|
| 0.25% | −2,949 ± 2,159 | +310 ± 3,507 | −146 ± 4,479 |
| 0.4% | +2,398 ± 4,356 | +2,913 ± 7,117 | −2,437 ± 8,843 |
| 0.5% | +1,618 ± 5,734 | +283 ± 9,150 | −7,952 ± 11,168 |
| 0.75% | −5,244 ± 8,616 | −14,275 ± 12,279 | −21,275 ± 11,065 |
| 1.0% | −9,566 ± 11,487 | −23,733 ± 12,494 | −29,574 ± 13,273 |

| SILVER: stop | Target 1× | 2× | 3× |
|---|---|---|---|
| 0.25% | −907 ± 622 | +345 ± 996 | +1,034 ± 1,258 |
| 0.4% | +690 ± 942 | +2,206 ± 2,026 | +3,820 ± 2,455 |
| 0.5% | +2,595 ± 1,398 | +4,491 ± 2,431 | +5,376 ± 3,592 |
| 0.75% | +3,079 ± 2,195 | +4,932 ± 4,310 | +1,114 ± 5,773 |
| 1.0% | +2,711 ± 3,759 | +616 ± 6,784 | −1,356 ± 7,609 |

- **Gold:** no cell is beyond its error. There is nothing for a level size to bring out.
- **Silver:** positive from a 0.4% stop up. The tightest stop loses beyond its error. Today's
  ATR levels (0.4% to 1.2%, target twice the stop) sit in the region that worked.
- **Holding time, silver** (stop 0.75%, target twice it, one position at a time): +3,151
  (± 1,970) held 60 minutes, +6,103 (± 3,409) held 120, +5,917 (± 4,099) held 240, +5,713
  (± 4,352) to the close. Two hours is enough; longer adds nothing.

### B5.3 The strongest readings do worst

| \|bias\| | GOLD | SILVER |
|---|---|---|
| 0.60 to 0.70 | +8,359 ± 10,185 (259) | +8,438 ± 3,040 (333) |
| 0.70 to 0.80 | −4,594 ± 15,056 (110) | +3,080 ± 2,909 (172) |
| 0.80 and over | −30,214 ± 16,610 (51) | −5,076 ± 3,996 (112) |

- **0.80 and over lost in both metals and in both halves:** gold −27,868 and −47,808, silver
  −3,487 and −14,611.
- A bias that high means every trend vote is at its limit: the price is far from VWAP after a
  long run. It marks the end of a move more often than its start.
- NIFTY is the other way round (A5.1). The two engines should not share a rule on this.

### B5.4 Chasing

How far the future had gone the signal's way in the ten minutes before it fired:

| Move before | GOLD | SILVER |
|---|---|---|
| Against the signal | +22,612 ± 17,233 (40) | +9,406 ± 3,499 (69) |
| 0 to 0.10% | +4,906 ± 13,095 (108) | +5,966 ± 4,990 (94) |
| 0.10% to 0.25% | +49 ± 10,068 (172) | +7,951 ± 3,221 (172) |
| 0.25% and over | −19,000 ± 8,115 (96) | −355 ± 2,641 (276) |

How wide the future had ranged in the half hour before:

| Range | GOLD | SILVER |
|---|---|---|
| 0.15% to 0.30% | +20,391 ± 15,699 (104) | +17,028 ± 7,182 (27) |
| 0.30% to 0.50% | −7,827 ± 9,738 (138) | +9,321 ± 4,598 (118) |
| 0.50% and over | −9,688 ± 10,088 (170) | +1,782 ± 2,177 (464) |

- **A run of 0.25% and over was the worst band in both halves for gold** (−12,043 and
  −45,436) and the weakest for silver (−1,281 and +1,329).
- **Silver's signals on a quiet minute did best:** +8,319 (± 2,001) where the minute's volume
  was under half the usual, in both halves (+8,579 and +7,635). The busiest minutes made
  +1,485 (± 2,435).
- All three say one thing: a signal that fires after the move has happened is late.

### B5.5 The session

| Fired | GOLD | SILVER |
|---|---|---|
| 09:00 to 13:00, India alone | +22,650 ± 20,491 (131) | +2,433 ± 4,772 (195) |
| 13:00 to 18:00, Europe open | +1,494 ± 25,777 (92) | +12,183 ± 7,533 (129) |
| 18:00 to 20:00, the US opens | −19,470 ± 18,971 (64) | +9,866 ± 6,838 (115) |
| 20:00 to 23:55 | −13,081 ± 7,951 (133) | −2,300 ± 4,331 (178) |

- **From 20:00 there is too little time.** 76% of gold's and 43% of silver's late signals
  reached neither level by the close.
- **Gold lost late in both halves** (−14,504 and −10,390). Silver lost late in the first half
  (−6,521 ± 4,431) and gained in the second (+3,771 ± 8,496), so for silver it is not settled.
- The hour from 19:00, when US figures come out, cannot be judged: the pause has never run.

### B5.6 The world price and the other votes

Whether a vote was on the signal's side:

| Vote | GOLD: with | GOLD: against | SILVER: with | SILVER: against |
|---|---|---|---|---|
| World price (from mid-December) | −11,805 ± 17,506 (56) | none | +1,976 ± 6,078 (93) | 1 signal |
| Other metal | −4,560 ± 9,123 (363) | 5 signals | +4,736 ± 2,754 (511) | −4,753 ± 7,472 (21) |
| Flow group | −3,393 ± 9,741 (231) | +12,345 ± 20,852 (34) | +5,541 ± 3,250 (337) | +221 ± 5,320 (55) |
| Options group | −22,652 ± 16,995 (28) | −1,889 ± 28,972 (12) | +6,857 ± 5,967 (49) | +97 ± 15,300 (31) |

- **Nothing here is beyond its error.** A signal is almost never against the world price or
  the other metal, so there is little to compare.
- For silver, flow and options on its side did better than against, as their ICs suggest.
- **Sensitivity to the world price is not answered.** The vote has 8 days, and the spot
  prices are not in the minute record.

### B5.7 Direction

Silver's longs made +8,228 (± 5,141) and its shorts +2,376 (± 3,250). By halves the better
side swapped (shorts in the first, longs in the second), following each half's trend. Not a
rule.

## B6. Trials

| Tried | Result | Verdict |
|---|---|---|
| Level sizes, 0.25% to 1.0%, targets 1 to 3 times | B5.2 | Gold: nothing. Silver: **keep today's levels; never under 0.4%** |
| Holding 60, 120, 240 minutes | B5.2 | Silver: two hours is enough. No change recommended |
| One position at a time | B2 | Same sign as every signal: the repeats do not change the picture |
| A cap on \|bias\| at 0.80 | B5.3 | **Both metals, both halves: recommended** |
| Not chasing (under 0.25% in ten minutes) | B5.4 | Gold in both halves, silver weaker: **recommended as a trial** |
| No signal from 20:00 | B5.5 | Gold in both halves, silver in one: **recommended as a trial** |
| World price on the signal's side | B5.6 | No evidence yet (8 days) |
| Quiet minutes only (silver) | B5.4 | In both halves. Kept as a lead: it overlaps with not chasing |
| Longs or shorts only | B5.7 | Follows the trend of the period. Not a rule |
| All groups agreeing | Silver +5,143 (± 2,765) against +1,847 (± 3,300) mixed. Gold −2,027 against +15,297 | No evidence |

## B7. Recommendations

In order of value for effort.

1. **Take no gold signal.**
   - *Evidence:* B5.1 and B5.2. No information in the bias, a loss on fired levels, and no
     level size that pays.
   - *No parameter does this:* `bullion.signals` switches all four contracts. Until there is a
     switch for each, it is the trader's own rule.
   - *Confidence:* high that there is no edge to trade. This agrees with December.
2. **Leave silver's levels as they are,** and never tighten the stop under 0.4%.
   - *Evidence:* B5.2.
   - *Confidence:* moderate. Silver's gain is 1.8 times its error, in both halves. But on the
     fixed levels two of the four rule periods lost, and on the fired levels three did.
3. **Pass over signals of strength 80 and over,** in both metals.
   - *Evidence:* B5.3, both metals, both halves.
   - *The parameter:* `bullion.entry_ceiling` at 0.80, from 1.0 (built since, enhancement 113;
     spec §7.4). What it holds back is kept as shadow signals, so
     `research signals --index SILVER --above-ceiling` goes on measuring them.
   - *Effect on silver:* +6,613 a signal over the remaining 505, against +4,491 over all 617.
4. **Try `bullion.last_signal_time` at 20:00,** from 23:55.
   - *Evidence:* B5.5. Clear for gold, mixed for silver.
   - *Cost:* none. It is a parameter, reverted in one click.
   - *Judge it* with this report after four weeks: the session table, on the fixed levels.
5. **List the US releases** in `config/bullion/us-events.txt`. The pause is built and has
   never had a release to act on. Only then can the 19:00 hour be measured.
6. **A gate against chasing:** no signal after a run of 0.25% in ten minutes.
   - *Evidence:* B5.4.
   - *It needs code,* and a replay of the bullion days first. Lower priority than 3: the two
     overlap.
7. **Next study: silver's weights.** Its information is in the macro and options groups, not
   in trend (B5.1). The group weights are shared by all four contracts, so a weight for each
   metal needs code. Wait for a month of the options group (12 days so far).

## B8. Open questions

- **Does MCX lead or follow the world price?** Not measurable from the minute record. Either
  keep 1-minute candles of the spot prices, or study the ticks (from 18/12) before they are
  pruned.
- **Why both metals have moved against the signal by the close** (−0.26% and −0.23%) when
  they had not at two hours.
- **Silver by regime.** On fired levels it made +11,501 (± 2,933) from 30/11 to 10/12 and lost
  in the other three rule periods. Is the edge a property of the signal or of that fortnight?
- **A time stop** of two to four hours, on more data.
- **The US-release windows,** once the file is kept.
- **Scoring in the app.** The outcome tracker follows index signals only (signal.md §11). If
  it followed futures signals too, the scorecard would show this without a report.
- **The minis,** left out here.

## B9. How to rerun

From `backend/`. Nothing is pulled: the metals are read from the app's record alone.

```bash
research() { uv run python -m tradedisha.nse.tools.research "$@"; }
gold() { research signals --index GOLD --cost 3000 "$@"; }
silver() { research signals --index SILVER --cost 1100 "$@"; }
gold                                                  # levels as fired, to the close (B2)
silver --stop-pct 0.5 --reward-risk 2                 # the fixed levels: B5.3 to B5.7
silver --stop-pct 0.5 --reward-risk 2 --one-at-a-time
silver --stop-pct 0.5 --reward-risk 2 --to 2026-12-04     # first half
silver --stop-pct 0.5 --reward-risk 2 --from 2026-12-05   # second half
silver --from 2026-12-11                              # today's rules, as fired
silver --brief --stop-pct 0.75 --reward-risk 2 --horizon 120 --one-at-a-time   # one cell of B5.2
research factors --live --index SILVER                # B5.1
```

---

## Faults found on the way

1. **A signal on an expired contract.** On 18/11 at 09:15 a NIFTY signal bought the 25300 put of
   17/11, the day before's series, at ₹0.05. The report leaves such a signal out. *Not fixed.*
2. **The US-release pause has nothing to act on.** `config/bullion/us-events.txt` holds no
   release. *The owner's file to fill.*
3. **The research tool lost the days whose ticks were pruned.** Pruning removes a day's
   instrument file, and the replay and the metals' factor tables read it. *Fixed here:* the
   replay falls back to the copies the research folder kept, and a metal's minutes to the
   contract that day's signals named.
4. **A signal that reaches neither level records no closing price.** `signal_outcomes` keeps
   the price 15 minutes on, not at the horizon's end, so the report reads it from the chain.
   *Not changed.*
5. **Three faults in how a minute was worked out**, found by the review of the code (enhancement
   114) and *fixed on 27/12/2026*: the minutes an outage left could fire a signal; the premium
   votes compared the call at the money now with the call that was at the money five minutes
   ago, another strike after a re-centre; and the VWAP vote read a future close one minute old in
   about 85 % of minutes. **The series breaks here:** every table above is of the votes as they
   were. Under the corrected ones the replay's baseline (A2, today's rule) is 57 signals over 17
   days, 33.3 / 47.4 / 19.3, +₹174 (± 240), PF 1.37, against 53, 35.8 / 45.3 / 18.9, +₹224
   (± 202), PF 1.50: more signals, and no difference beyond the error. The live record from the
   first trading day after 27/12/2026 is of the corrected votes (once the app runs the new build).

## Log

| Date | Data to | What it added |
|---|---|---|
| 16/12/2026 | 16/12/2026 | [bias_research.md](bias_research.md): NIFTY's factors by rank IC over 22 replayed days; the re-weighted bias, rejected; threshold 0.65 proposed |
| 26/12/2026 | 24/12/2026 | Enhancement 113 built the entry ceiling. On NIFTY's replay the signals above 0.80 did well, so its ceiling stays off; the metals' is the owner's to set (B7.3) |
| 26/12/2026 | 24/12/2026 | This document. The `signals` report. NIFTY: 28 replayed days; threshold confirmed; time of day; day before expiry; what the index has to do; decay. MCX: gold's and silver's signals scored for the first time; level sizes; the cap on strength; chasing; the session |
| 27/12/2026 | 24/12/2026 | Enhancement 114 corrected three faults in the votes and the signals (Faults, 5). The replay's baseline under them: 57 signals, 17 days, 33.3 / 47.4 / 19.3, +₹174 (± 240), PF 1.37. A2 to A7 are not redone: the threshold, time-of-day and expiry findings were made on the votes as they were, and are to be measured again |
| 27/12/2026 | 24/12/2026 | Enhancement 116: the chain's width is the parameter `chain.strike_window` (8 saved) where it was the setting (10). From the first day on that build the chain's totals (OI, max pain) are of 17 strikes, not 21, and a replay of an earlier day reads 17 of its 21 recorded. Nothing above is redone |
| 27/12/2026 | 24/12/2026 | Enhancement 117: signals stop when the day's intraday trades do, 15:25 for NIFTY (15:40 while the saved square-off is 15:45) and half an hour before MCX closes, where they ran to 15:30 and to MCX's close. Days from that build have no signals in those minutes; nothing above is redone |
