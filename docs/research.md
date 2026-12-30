# TradeDisha: research

The measurements and analysis behind the design, in four parts:

- **Part 1. NIFTY's factors:** how well each part of NIFTY's bias foretells the price.
- **Part 2. Signal accuracy:** how the recorded signals turned out, NIFTY and MCX gold and
  silver apart. It is the base the next analysis is compared with.
- **Part 3. The strike ladder:** what signals for strikes other than the one at the money
  would take.
- **Part 4. What a change costs to test:** how many tests a change to the code has to run.

How to read it:

- **A finding is of its date.** Each part says when it was measured and on what data. The
  design as it is built is in [spec.md](spec.md), and how a signal is worked out in
  [signal.md](signal.md).
- **Each recommendation says whether it is built.** "Built" names the parameter or the spec
  section that carries it. "Not built" means the app does not do it. What waits for the
  owner's decision is also under "Open" in [enhancements.md](enhancements.md), and what is
  worth building in [future.md](future.md).
- **Parameters are named as in the Config drawer** (`bias.entry_threshold` in NIFTY's
  section, `bullion.entry_ceiling` in the metals'). The values given as defaults are those of
  `config/nse/params.toml` and `config/bullion/params.toml`.
- **The tool** behind Parts 1 and 2 is `nse:tools/research.py`, with its parts in
  `nse:research/` (spec §20.3). The commands that rerun each study are at the end of its
  part (sections 1.9, 2.10 and 2.19). It reads a recorded database and never writes to it.

---

# Part 1. NIFTY's factors

Measured on 16/12/2026, on 22 trading days. It covers how well each part of the bias foretells
the price, a re-weighted bias fitted on the first three weeks and tested on the fourth, and
what follows from both. Part 2 carries it on: it measures the signals themselves over 28 days.

## 1.1 In short

- **The bias reads the day's direction, but it times its entries badly.**
  - *Over the month:* its rank IC with the next 30 minutes is +0.10 (t 2.1).
  - *Within a day:* its IC is −0.14, and it was negative on 20 of 22 days. Its most
    bullish minute of a day comes after the rise, not before it.
  - *The signals:* at an entry threshold of 0.50 they fire at those extremes. That is why
    they reached target about a quarter of the time.
- **VWAP position is the clearest case.** It is one of the three trend votes, with EMA cross
  and supertrend, and so one of the three largest weights in the bias (15%).
  - *Over the month:* +0.09 (t 1.2, not significant).
  - *Within a day:* −0.35, negative on 21 of 22 days.
- **A bias from the three factors with evidence** (EMA cross, supertrend, ATM OI change),
  fitted on three weeks, did no better on the fourth.
  - *The result:* it lost ₹53 a signal against the app's ₹61.
  - *The noise:* about ₹100 a signal, so the two are the same.
  - *So:* re-weighting is not the lever; entry timing is.
- **An entry threshold of 0.65 did better than 0.50 in both halves.**
  - *The result:* test +₹314 a signal against −₹61, from about one signal in five.
  - *The catch:* the error is as large as the gain. Part 2 measures it again on 28 days.
  - *Built:* 0.65 is the default of `bias.entry_threshold` (spec §3.2).
- **Bullion's bias does not predict at all for gold** (IC 0.00). For silver it works only
  through its macro group (+0.06, t 2.9).
- **Three faults turned up on the way** (section 1.7): the scale of the `iv_change` factor,
  bias minutes after the close, and which strike the chain calls "ATM".

## 1.2 The data

| | |
|---|---|
| Days | 22 NSE trading days, 16/11 to 16/12/2026 (24/11 a holiday) |
| Pulled from Upstox | 1-minute candles: NIFTY spot, India VIX, the near-month future with OI, and both sides of the nearest weekly expiry over the day's range ±12 strikes (about 64 contracts a day, 380 in all, 383 requests). Expired weeklies and the November future came from the expired-instruments API. |
| Rebuilt | Each day replayed through the app's own pipeline (the replay of `nse:tools/score.py`) under the parameters in force on 16/12/2026 (entry threshold 0.50), with the day's candles turned into ticks. 374 bias minutes a day, every factor scored as the app scores it. |
| Also measured | The app's own record (the live database): 23 NIFTY days (session minutes only), and 5 to 23 days for each metal. |

What a rebuild cannot have:

- **The macro votes,** apart from GIFT Nifty: there is no currency or MCX replay. (As built,
  a rebuild also copies the FII and DII figures of the days before, for two more macro votes,
  spec §19.5. The tables of this part have none.)
- **Order flow,** because there are no quotes. The trigger rule never fires.
- **The path inside a minute,** which is a guess. Each candle becomes four ticks: the open,
  the two extremes in the order its direction suggests, then the close
  (`nse:research/candle_ticks.py`).

**How faithful the rebuild is:**

| | Rebuilt from candles vs live | Real ticks replayed vs live |
|---|---|---|
| The bias, correlation per minute (15/12) | 0.68 | 0.97 |
| Same side (bullish or bearish) | 74% | 91% |
| Trend factors (EMA, VWAP) | 0.94, 0.97 | 1.00, 0.99 |
| Chain factors (PCR, OI change, premium) | 0.16 to 0.64 | 0.93 to 0.99 |

- **The replay itself is exact:** real ticks reproduce the live day.
- **Chain factors are the gap, and the cause is the strike window, not the data.**
  - The chain's "ATM" is the centre of its strike window, which moves two strikes at a
    time (`chain.recenter_strikes`, spec §17.1). Two runs that start at different moments
    can stay one strike apart all day.
  - On 15/12 the live app's centres were 25,850 / 25,950 / 26,050 and the rebuild's were
    25,800 / 25,900 / 26,000. They never met.
  - So the premium factors read a different option. The rebuild is a faithful "app
    started at 09:15" day, not a copy of the live one.

## 1.3 How it is measured

**Rank IC.** This is the Spearman correlation between a score at a minute's close and the
spot's move over the next 5, 15 or 30 minutes, inside the session. It is the industry's
usual yardstick for a signal: +1 would be a perfect ordering. For an intraday signal,
0.05 to 0.10 is useful.

**t.** Minutes overlap each other, so 8,000 of them are not 8,000 independent facts. The t
comes from a leave-one-day-out jackknife: the IC is worked out again with each day left
out, and the spread of those gives the error. |t| ≥ 2 is taken as evidence.

**Within-day IC** is the average of each day's own IC. It ranks a day's minutes against
each other, so the day's direction drops out and only the timing inside the day is left.
A score can read the direction well and time it badly; the two numbers tell those apart.

## 1.4 What predicts: NIFTY

Rebuilt month, 22 days, 8,228 minutes; IC with the move 30 minutes on. The weight is the
group's share of the bias (`weights`: trend 0.50, OI 0.30 and premium 0.20 of what the macro
group's 0.10 leaves).

| | IC | t | within-day | days within > 0 | weight |
|---|---|---|---|---|---|
| **bias** | **+0.103** | **+2.1** | **−0.135** | 2 of 22 | |
| trend group | +0.099 | +1.8 | −0.178 | 3 of 22 | 45% |
| ↳ vwap_position | +0.091 | +1.2 | −0.349 | 1 of 22 | |
| ↳ supertrend | +0.088 | +2.2 | −0.044 | 11 of 22 | |
| ↳ ema_cross | +0.073 | +1.8 | −0.106 | 7 of 22 | |
| oi group | +0.051 | +2.1 | −0.037 | 9 of 22 | 27% |
| ↳ oi_change_atm | +0.039 | **+5.8** | +0.010 | 13 of 22 | |
| ↳ pcr | +0.059 | +1.0 | −0.017 | 10 of 22 | |
| ↳ max_pain_drift | −0.018 | −0.5 | −0.120 | 6 of 22 | |
| premium group | +0.036 | +2.2 | −0.014 | 7 of 22 | 18% |
| ↳ premium_momentum | +0.027 | +1.5 | −0.017 | 9 of 22 | |
| ↳ iv_change | +0.052 | +1.4 | −0.056 | 9 of 22 | |
| ↳ premium_confirmation | +0.013 | +0.5 | −0.017 | 8 of 22 | |
| macro (GIFT Nifty only here) | −0.033 | −0.5 | −0.056 | 9 of 22 | 10% |

The app's own record (23 days, with the real macro votes) agrees:

- **The bias:** +0.083 (t 1.5) over the period and −0.260 within the day, positive on 10%
  of days.
- **The trend group:** +0.097 over the period, −0.312 within the day.
- **VWAP position:** −0.390 within the day, positive on 5% of days.
- **Macro:** USD/INR has eight days of data, and the dollar index, a vote the record holds and
  the design does not have, two. Neither is significant.

**What the two readings mean.**

- *Over the month,* the trend votes are right about the direction: on days that rise they
  read bullish, and the rise goes on.
- *Within a day,* the minutes when they are most bullish come after a run-up, and the next
  30 minutes give some of it back.
- *The signal rule* fires on a high |bias|, which is mostly those stretched minutes. So the
  stop was reached three times as often as the target.
- *VWAP position is the extreme case:* the further the price sits from VWAP, the more the
  vote, and the more likely the price is to come back to it.

## 1.5 The fit, and how it did out of sample

**Fitted on the 14 training days (16/11 to 05/12), at 30 minutes, |t| ≥ 2:**

| factor | weight |
|---|---|
| ema_cross | +0.41 |
| supertrend | +0.41 |
| oi_change_atm | +0.18 |

- **Threshold:** 0.727 makes it fire as often as the app did at 0.50. The neutral band is
  0.363.
- **Dropped,** for lack of evidence: VWAP position, PCR, max-pain drift, the three premium
  factors and GIFT Nifty.

**The test.** Both rules ran through the app's own signal engine on the same replayed days.
The challenger ran as a never-tradable shadow (`nse:research/challenger.py`), so both had the
same levels, lapse, reversal, hours and outcome tracking. Each signal was taken as one lot,
closed at target or stop, or at the option's price when the 30 minutes ran out, less ₹60
(`nse:research/scoring.py`).

| rule | days | signals | target / stop / neither | win % | net ₹ a signal (± error) | total ₹ | profit factor |
|---|---|---|---|---|---|---|---|
| app | train | 289 | 78 / 138 / 73 | 45.0 | +58 (± 92) | +16,720 | 1.10 |
| app | **test** | 142 | 41 / 70 / 31 | 38.0 | **−61 (± 114)** | −8,679 | 0.88 |
| challenger | train | 340 | 107 / 161 / 72 | 42.6 | +21 (± 41) | +7,238 | 1.03 |
| challenger | **test** | 149 | 46 / 75 / 28 | 39.6 | **−53 (± 145)** | −7,832 | 0.92 |

The error is the standard error of the mean, taken across days.

**The re-weighted bias is no better.**

- *Out of sample* it lost ₹53 a signal against the app's ₹61. The difference is far
  inside the noise of about ₹100 a signal.
- *In sample* it did worse than the app.
- *Over the whole month,* neither rule made money beyond its noise: the app +₹19 ± 72 a
  signal.
- *By the switch rule set for the study* (better net ₹ a signal, above zero, on the
  held-out days), the challenger does not qualify.

**Why re-weighting does not help.** The weights decide which way the bias leans, and that
part already works. What loses money is the moment the signal fires.

- **Signal-level bias barely moves the price.** At the band from 0.50 to 0.65, the
  next 30 minutes move only +4.9 NIFTY points in the bias's direction on the training
  days, and +0.7 on the test days.
- **That band is where most signals fired** at a threshold of 0.50.
- **An ATM option pays little for small moves.** It needs a move larger than its decay and
  the ₹60 cost.
- **Stronger readings do pay, in both halves:** |bias| ≥ 0.65 is followed by +12.0 points
  (63% right) on the training days and +19.2 (66% right) on the test days.

**One change that did help: a higher threshold.**

- *How it was chosen:* from the training days alone, |bias| ≥ 0.65 carried the
  larger, steadier moves.
- *How it was tested:* the month was replayed with the app's parameters and
  `bias.entry_threshold` at 0.65 in place of 0.50, with nothing else changed (`rebuild
  --set`).

| threshold | days | signals | target / stop / neither | win % | net ₹ a signal (± error) | total ₹ | profit factor |
|---|---|---|---|---|---|---|---|
| 0.50 | train | 289 | 78 / 138 / 73 | 45.0 | +58 (± 92) | +16,720 | 1.10 |
| 0.50 | test | 142 | 41 / 70 / 31 | 38.0 | −61 (± 114) | −8,679 | 0.88 |
| **0.65** | train | 56 | 13 / 26 / 17 | 42.9 | +73 (± 249) | +4,089 | 1.16 |
| **0.65** | **test** | 31 | 14 / 11 / 6 | 54.8 | **+314 (± 301)** | +9,723 | 1.71 |
| **0.65** | all | 87 | 27 / 37 / 23 | 47.1 | +159 (± 187) | +13,812 | 1.35 |

**What the trial shows:**

- *Volume:* it fires about 4 signals a day in the replay instead of about 20. (The live app
  fired about 5 a day at 0.50 in this period, because its record has gaps.)
- *Quality:* it was better than 0.50 on both halves of the month, and on the test days it
  reached target more often than stop.
- *But it is not proven.* With 87 signals the error is as large as the gain (t about 1).
  One day, 11/12 (+₹8,833), is most of the total. Of the 18 days with a signal, 11 made
  money and 7 lost.

## 1.6 Bullion

Upstox has no expired MCX contracts, so this rests on the app's own record: GOLD and
SILVER on 23 days; the minis on 13. The options group has 5 days, and the dollar index (not in
the design) 2. Each minute is priced on the future it read.

| 30 minutes on | GOLD | SILVER |
|---|---|---|
| bias | +0.000 (t 0.0), within −0.154 | +0.038 (t 1.0), within −0.078 |
| trend group | −0.003, within −0.170 | +0.024, within −0.076 |
| oi group (futures OI) | −0.030 (t −0.9) | +0.001 |
| macro group | +0.013 | **+0.069 (t 2.1; +0.062, t 2.9 at 15 min)** |
| ↳ peer_metal | +0.022 | +0.055 (t 1.6) |
| ↳ usd_inr (8 days) | −0.101 | +0.069 |
| options group (5 days) | **+0.073 (t 3.6) at 5 min**, +0.029 at 30 | +0.067 (t 1.5) |
| ↳ option_pcr (5 days) | **+0.079 (t 5.4) at 5 min** | +0.121 at 30 |

- **Gold's bias carries no information** at any horizon. Its trend votes lean the wrong
  way at 5 minutes (EMA cross −0.030, t −2.7).
- **Silver's comes from its macro group:** the peer metal and the rupee. GOLDM and SILVERM
  read as their full contracts.
- **The MCX option votes look the most promising,** but five days is far too few to weight
  them. Section 2.15.1 measures them again on 12 days.

## 1.7 Faults found on the way

1. **`iv_change` was about 100 times too weak in the measured record.**
   - *The cause:* Upstox sends IV as a fraction (0.137), and `premium.iv_full_change = 2.0`
     is in percentage points. Read as it came, the factor's scores reached at most 0.06,
     with a median of 0.
   - *Built:* the chain keeps the feed's fraction and every reader takes the percentage
     (`LegState.iv_pct`, `nse:market/chain.py`; spec §18.2), the fallback IV for a delta
     included. The factor is off by default (`factors.iv_change`), shown with no weight.
2. **Bias minutes after the close.**
   - *What the record held:* 4,777 of the 10,133 NIFTY minutes recorded live fell outside
     09:15–15:30. On 09/12 they ran to 21:00, on carried-forward candles at a frozen price.
   - *The cost:* nothing fired (signal hours), but the minutes filled `bias_minutes`, cost
     CPU and skew any study that does not filter them. The research tool reads session
     minutes only (`NSE_SESSION`, `nse:research/stats.py`).
   - *Built:* outside the session no candle opens and none is carried forward (spec §5.2),
     so no bias minute is made there.
3. **The chain's "ATM" is the window's centre.**
   - *How it works:* the centre moves `chain.recenter_strikes` (2) strikes at a time, so it
     can sit one strike from the true ATM (spec §17.1; signal.md §3, "Which strike is 'ATM'
     here").
   - *Which strike:* it depends on when the app started.
   - *What reads it:* the premium factors, and the strike a signal buys
     (`chain.rows.get(chain.atm)` in `nse:engine/signals.py`).
   - *Not built:* both read the window's centre.

## 1.8 Recommendations, and what is built

In the study's order of value for effort.

1. **Do not switch to the re-weighted bias.**
   - *The evidence:* the challenger does no better out of sample.
   - *The noise:* about ₹100 a signal, so a month cannot tell weightings this close apart.
   - *The bigger point:* the weights are not where the money is lost.
   - *As built:* the group weights are the defaults the study measured (`weights`); the
     challenger exists only in the research tool.
2. **An entry threshold of 0.65.**
   - *The evidence:* the only change tried that did better on both halves of the month. It
     was not significant on 22 days; section 2.6.1 has it on 28.
   - *Trade-off:* about one signal in five of those at 0.50, each with a larger expected
     move.
   - *Built:* the default of `bias.entry_threshold` is 0.65 (spec §3.2).
3. **Fix the three faults** (section 1.7).
   - *Built:* `iv_change` on one scale; no bias minute after the close.
   - *Not built:* the premium factors and the signal reading the true ATM, not the window's
     centre. It changes which option a signal buys, so it wants a replay with
     `nse:tools/score.py` before it is used.
4. **Next study: entry timing.** *Not done.*
   - *What the evidence says:* the bias's direction is right over the month, and its timing
     inside the day is wrong.
   - *What to test:* entries that take the bias's side after a pause rather than at a
     stretch (a pullback toward the short EMA), and levels sized to the move a signal can
     expect rather than a target at a fixed multiple of the stop (`signal.reward_risk`).
   - *The tool:* the research tool replays and scores either in minutes.
   - *One idea tried and not confirmed:* "do not chase a price far from VWAP" helped on
     the training days and hurt on the test days.
5. **Bullion: measure again on more days.** Section 2.15 does, on 27 days.
   - *Gold:* its bias carries no information, so its signals are coin flips with costs.
   - *Silver:* its macro group carries what it has.
   - *What would follow the evidence:* a smaller weight on gold's trend group and a larger
     one on silver's macro group. Neither is proven.
   - *Not built:* a weight for each metal. The bullion group weights
     (`bullion.macro_weight`, `oi_weight`, `flow_weight`, `options_weight`; spec §24) are
     shared by all four contracts. What each contract has of its own is its factor switches
     (`factors.gold`, `factors.silver`; spec §7.2), which turn a vote off and do not weight it.
6. **Keep the app running through whole sessions.** The measured record has gaps (one day
   has 47 NIFTY minutes, another 127), and whole days make every later study stronger.

## 1.9 How to rerun

From `backend/`:

```bash
live=~/apps/tradedisha/data/live.sqlite              # the record to read
research() { uv run python -m tradedisha.nse.tools.research "$@"; }
research pull --db "$live" --from 2026-11-16 --to 2026-12-16      # resumable
research rebuild --db "$live"                        # about 8 s a day
research factors                                     # the rebuilt days
research factors --live --db "$live" --index SILVER  # the app's record
research fit --train-until 2026-12-05                # writes challenger.json
research rebuild --db "$live" --challenger ../data/research/challenger.json
research score --split 2026-12-05
```

- **What `--db` gives:** `pull` takes the exchanges' holidays and the app's Upstox login from it,
  so it needs a login that is valid; `rebuild` takes its highest parameter version, the GIFT
  Nifty reading and the FII and DII figures; `factors --live` and `signals` read the recorded
  minutes and signals. Without it each reads the database of the settings in force. `fit`,
  `score` and `factors` read the rebuilt days alone.
- **Where the data is:** the folder `research` in the data folder of the settings in force
  (`data/research/`): `research.sqlite` (the pulled candles), a copy of each day's instrument
  file, `rebuilt/<day>.sqlite` (the last rebuild run, one database a day) and
  `data/research/challenger.json`.
- **The instrument files come from that data folder too,** not from beside `--db`. A day with
  no file of its own takes the nearest earlier one, up to ten days back, of that folder or of
  the copies in the research folder. So before a pull of newer days from a development folder,
  copy the live app's `data/instruments-<day>.json.gz` into it; without one the day is reported
  as "no instrument master".
- **A range that takes in today** is fetched again the next time: today may not have closed.
- **A trial change** goes on the app's parameters with
  `rebuild --set bias.entry_threshold=0.5`. The name is a group and a field of NIFTY's
  section; a name the section does not have is refused.
- **`fit` stops with `KeyError: 'bias'`** (checked on 30/12/2026). It reads the app's entry
  threshold and neutral band from the first rebuilt day's parameters, at the top level of the
  stored set, and a rebuilt day's set is stored by section, with them under `nse`. The fault is
  in `nse:tools/research.py:_app_bias_params` and is listed in [future.md](future.md). The
  challenger of section 1.5 is still in the file its study wrote, and a challenger can be written
  by hand: `weights` (factor name to weight), `entry_threshold` and `neutral_band`.

---

# Part 2. Signal accuracy

Measured on 26/12/2026, on data to 24/12/2026. It is written to be built on: the next
analysis reruns the commands at the end of each half (sections 2.10 and 2.19), compares with
the baseline tables here (sections 2.3 and 2.12), and adds a row to the log (section 2.21).

- **Two analyses, kept apart.** Sections 2.2 to 2.10 are NIFTY, where a signal buys an index
  option. Sections 2.11 to 2.19 are MCX gold and silver, where a signal buys or sells a
  future. An option's result turns on the index's move, its delta, its time decay and its
  implied volatility (IV); a future has none of the last three, trades both ways and trades
  into the night on world prices. No table here pools them.
- **Left out:** the minis, GOLDM and SILVERM.
- **Every recommendation is the owner's decision.** Sections 2.8 and 2.17 say which are
  built.
- **The base:** Part 1, which studied NIFTY's factors. This part measures the signals
  themselves.
- **The votes of the measured record are not all the design's.** Section 2.20 says where
  they differ and gives the baseline on the design's votes.

## 2.1 How to read the tables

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

## NIFTY: options on an index

## 2.2 In short

- **A threshold of 0.65 is right against 0.50.** Replayed over the same 28 days, 0.50 lost
  ₹135 a signal (± 65) and 0.65 made ₹224 (± 202). 0.50 lost in both halves.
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
- **Recommended:** a threshold of 0.65 (built); no new signal from 13:00 (a parameter, not
  the default); no signal on the day before expiry (not built). Details in section 2.8.

## 2.3 Baseline

The numbers the next analysis has to beat. Data to 24/12/2026.

**The app's own record** (the live database; each signal followed for 30 minutes):

| | Signals | Days | Target / stop / neither % | ₹ a signal | PF |
|---|---|---|---|---|---|
| Live rule, all | 138 | 21 | 19.6 / 44.2 / 36.2 | −144 (± 174) | 0.76 |
| Live rule, to 16/12 (threshold 0.50) | 126 | 17 | 15.1 / 46.8 / 38.1 | −233 (± 156) | 0.63 |
| Live rule, from 17/12 (threshold 0.65) | 12 | 4 | 66.7 / 16.7 / 16.7 | +799 (± 1,320) | 4.28 |
| Shadow (trigger) rule, all | 324 | 25 | 19.4 / 38.3 / 42.3 | −45 (± 123) | 0.91 |
| Shadow rule, to 16/12 | 198 | 19 | 12.1 / 38.9 / 49.0 | −165 (± 128) | 0.71 |
| Shadow rule, from 17/12 | 126 | 6 | 31.0 / 37.3 / 31.7 | +144 (± 223) | 1.32 |

**The replay** (28 days, 16/11 to 24/12, every day under the parameters in force on
26/12/2026: threshold 0.65, ATR levels):

| | Signals | Days | Target / stop / neither % | ₹ a signal | PF |
|---|---|---|---|---|---|
| The rule at 0.65 | 53 | 16 | 35.8 / 45.3 / 18.9 | +224 (± 202) | 1.50 |
| The same, at 0.50 | 389 | 28 | 23.7 / 53.0 / 23.4 | −135 (± 65) | 0.77 |
| The rule at 0.65, on the design's votes (section 2.20) | 57 | 17 | 33.3 / 47.4 / 19.3 | +174 (± 240) | 1.37 |

- **Caution on the live record's turn from 17/12.** The shadow rule improved over the same days
  with no change to its own threshold. So the market was kinder from 17/12, and the live rule's
  +₹799 cannot be credited to the threshold alone. The replay is the cleaner test: the same
  days under each threshold.
- For context, the owner's 44 closed NIFTY paper trades lost ₹31,311 in all.

## 2.4 Data and its limits

| | |
|---|---|
| Live record | 138 live-rule and 324 shadow-rule signals with an outcome, 16/11 to 24/12. Two could not be scored: one with no outcome recorded, and one on an expired contract (section 2.20) |
| Replay | NIFTY's 1-minute history pulled from Upstox for 28 trading days and replayed through the app's own pipeline, as in Part 1 (section 1.2), which had the first 22 |
| Option prices after a signal | Each minute's close from `chain_minutes`. A signal that reached neither level is closed at its option's last minute close before the half hour ended |
| Greeks | Recorded with the outcomes only from 24/12 (22 outcomes). Delta is on every signal fired with ATR or points levels; a signal without one is taken at 0.5, the strike at the money. IV is in the chain for every day |

- **The live record and the replay cover the same days.** Their agreement is two views of one
  market, not two confirmations. The two halves of the replay are different days.
- **The replay has no order flow and no macro votes** but GIFT Nifty and the FII and DII
  figures, and guesses the path inside each minute. Its trigger rule never fires.
- **The period was flat.** NIFTY closed at 25,291 on 16/11 and 25,280 on 24/12, between
  25,200 and 26,150. A trending month could read differently.
- **The live record is not of one rule:** percentage levels until 10/12, ATR levels
  after, and a threshold of 0.50 until 16/12 and 0.65 from 17/12. The replay holds them fixed.

## 2.5 Method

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
- **Factors:** rank IC as in section 1.3.

## 2.6 Findings

### 2.6.1 The threshold

| Threshold (replay, 28 days) | Signals | ₹ a signal | First half | Second half |
|---|---|---|---|---|
| 0.50 | 389 | −135 (± 65) | −156 (± 70) | −112 (± 116) |
| 0.65 | 53 | +224 (± 202) | +74 (21 signals) | +323 (32 signals) |
| 0.75 | 13 | +453 | +195 (5 signals) | +614 (8 signals) |

- Part 1 had 0.65 at +₹159 (± 187) over 22 days. Six more days leave it positive in
  both halves. It is still not proven on its own (t about 1.1).
- That 0.50 loses is evidence (t −2.1, both halves).
- 0.75 fires once every two days. Thirteen signals cannot support a change.

### 2.6.2 The time of day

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
  There is no half hour left to follow it in. (The live record has none after 15:00 before
  20/12, as its cut-off was 15:00 up to that day.)
- The morning loses at 0.50 and gains at 0.65, so it is left alone.
- **Why is not known.** It is an open question (section 2.9).

### 2.6.3 The day before expiry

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

### 2.6.4 What the index has to do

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
  the premium). ATR levels (`signal.levels = "atr"`, the default; spec §20.2) need 48. That is
  still twice the index's usual best move.
- **Making the target smaller did not help** (section 2.7). At the signal's moment the index
  has no lasting push in its favour to capture: the move 30 minutes on is about zero.

### 2.6.5 Decay and IV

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
- The decay limit (`signal.max_decay_pct`, spec §20.5) was not run here: an earlier replay
  trial of it was worse in its second half.

### 2.6.6 Volume and open interest

- **The future's volume says nothing usable.** A minute one to two times as busy as the half
  hour before did worst in the live record (−₹385 ± 201, 48 signals) and the replay (−₹249 ±
  136, 106), but quieter and busier minutes both did better. No order to it.
- **ATM open-interest change is the steadiest factor,** as in Part 1: IC +0.033 with the
  move 30 minutes on (t 4.9) in the replay. It is small.
- The future's buy and sell volume is recorded for under half the minutes of the period (from
  early December), so it was not studied.

### 2.6.7 Calls and puts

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

### 2.6.8 The factors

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

- **As in Part 1:** the bias reads the day's direction and times its entries badly.
  VWAP position is negative within the day on 27 of 28 days.
- The macro group (10% of the weight) shows nothing in either.

### 2.6.9 The shadow rule

The trigger rule lost ₹45 a signal (± 123) over 324 signals, against the live rule's −₹144
(± 174) over 138. The difference is inside the error. There is no evidence yet for making
the trigger rule the live one (`signal.entry_mode`, spec §20.4).

## 2.7 Trials

| Tried | How | Result | Verdict |
|---|---|---|---|
| Threshold 0.50, 0.65, 0.75 | Replay, 28 days | Section 2.6.1 | **0.65** |
| Last signal at 13:00 | Replay at 0.65 | +414 (± 270) over 44 signals, against +224 (± 202) over 53. Halves: +224 and +545, against +74 and +323 | **Better in both halves: recommended as a trial** |
| VWAP vote off | Replay at 0.65 | +80 (± 325) over 26. Halves: −456 and +473 | No evidence. Not recommended |
| Other level sizes: stops of 15% to 30%, targets of 1 to 2 times | Walk on minute closes | Replay at 0.50: every size lost. Replay at 0.65: the best, +287 (± 250), is level with the fired levels' +251 (± 189) | No evidence. Keep the levels |
| Holding 60 or 120 minutes | Walk on minute closes | Live record: +120 (± 187) at 120 minutes against −111 at 30. Replay at 0.50: −101 against −108. Replay at 0.65: +171 against +251 | Not confirmed |
| Expiry day only | Cuts | Section 2.6.3 | Not confirmed |
| Not chasing (few points gone in the ten minutes before) | Cuts | Live record: +80 (± 316) after under 15 points, −306 (± 186) after 30 and more. Replay at 0.50: −88 and −92 | Not confirmed, as in Part 1 |
| A strike in the money | Cuts | Replay at 0.65: +723 (± 343) against −295 (± 165) at the money. Replay at 0.50: −138 against −125 | Not confirmed |
| All groups agreeing | Cuts | Replay at 0.50: −181 (± 76) agreeing, −72 (± 125) mixed | No evidence |
| Decay limit | Not rerun | An earlier replay trial: worse in its second half | Stays off (`signal.max_decay_pct = 0`) |
| An entry ceiling of 0.80 (`bias.entry_ceiling`) | Replay at 0.65 | The five signals above it made +577 (± 502), three of them reaching their target; the 53 inside the range made +225 | No case for a ceiling on NIFTY: it stays at 1.0 |

The "late share" of signal.md §11 is not used as a cut. It is worked out from what the index did
after the signal, so it sorts winners from losers by definition.

## 2.8 Recommendations, and what is built

In order of value for effort.

1. **`bias.entry_threshold` at 0.65.**
   - *Evidence:* section 2.6.1. 0.50 loses beyond its error in both halves; 0.65 is positive
     in both.
   - *Confidence:* high that 0.50 loses, moderate that 0.65 gains.
   - *Judge it live* by this report over 60 live signals, about six weeks at two a day.
   - *Built:* 0.65 is the default (spec §3.2).
2. **Stop new signals at 13:00:** `signal.last_signal_time` and
   `signal.last_signal_time_expiry`.
   - *Evidence:* section 2.6.2, and the replay trial in section 2.7.
   - *Cost:* about one signal in six at 0.65 (9 of 53), all of them losers in the replay.
   - *Confidence:* moderate. Five looks agree, but the cause is not known.
   - *Smaller step,* if 13:00 is too much: 15:00. Nothing after 15:00 reached a target.
   - *Judge it* by rerunning the replay each month with the cut-off lifted (`--set
     signal.last_signal_time=15:30`), since the live record would then hold no afternoon
     signals.
   - *Not applied:* both parameters exist (spec §20.1) and default to 15:30. As built, NIFTY's
     signals also stop when its intraday trades do, at `paper.square_off_time` (15:25; spec
     §28.1), so the default cut-off in effect is 15:25.
3. **Take no signal on the day before expiry.**
   - *Evidence:* section 2.6.3.
   - *Not built:* no parameter does this, so it is the trader's own rule. In code it could
     be a switch, or buying the following week's contract on that day. Either wants a replay
     first.
   - *Confidence:* moderate. Every look agrees, on 3 to 5 such days.
4. **Leave the levels, the hold, the weights, the VWAP vote and the decay limit alone,** and
   keep the minute-close rule live. Section 2.7 has what was tried. *As built:* the defaults
   are those the study measured, but for the chain's width and three factor switches (section
   2.20).
5. **Refuse a signal on an expired contract** (section 2.20). *Not built:* the engine has no
   such check.

## 2.9 Open questions

- **Why the middle of the day works and the afternoon does not.** To test: the index's range
  and the option's decay by part of day, and whether afternoon signals fire on a bias that
  built in the morning.
- **The day before expiry:** is it decay on a one-day option, or the level sizes? A replay
  that buys the following week's contract on that day would tell.
- **Puts against calls** after a month that trends.
- **The greeks.** Theta, gamma and vega are recorded with each outcome (spec §18.2), in the
  measured record from 24/12. After a month, decay can be measured, not inferred.
- **The future's buy and sell volume,** once it covers the whole record.
- **The trigger rule,** with more days at 0.65.
- **Entry timing,** recommendation 4 of section 1.8, is still untested.

## 2.10 How to rerun

From `backend/`. What `--db` gives, the Upstox login and the instrument files are as in section
1.9.

```bash
live=~/apps/tradedisha/data/live.sqlite
research() { uv run python -m tradedisha.nse.tools.research "$@"; }
nifty() { research signals --index NIFTY --cost 60 --db "$live" "$@"; }
research pull --db "$live" --from 2026-11-16 --to 2026-12-24   # widen --to for newer days
research rebuild --db "$live"                        # every pulled day, the parameters in force
research signals --rebuilt --cost 60                 # the replay's report (2.3, 2.6)
research score --split 2026-12-05                    # its halves
research factors                                     # 2.6.8, the replay
research factors --live --db "$live" --index NIFTY   # 2.6.8, the live record
nifty                                                # the live record (2.3, 2.6)
nifty --shadow                                       # the shadow rule's
nifty --from 2026-12-17 --to 2026-12-24 --brief      # one period, first line only

# a trial: rebuild under a change, then report (each rebuild replaces the last)
research rebuild --db "$live" --set bias.entry_threshold=0.5
research signals --rebuilt --cost 60 --to 2026-12-05      # a half
research rebuild --db "$live" --set signal.last_signal_time=13:00 \
    --set signal.last_signal_time_expiry=13:00
research rebuild --db "$live" --set factors.vwap_position=off
research rebuild --db "$live"                        # last: back to the parameters in force

# other levels or a longer hold, on minute closes
research signals --rebuilt --cost 60 --brief --horizon 120 --stop-pct 20 --reward-risk 1.5
```

- **The record goes on growing.** `--to 2026-12-24` gives the tables of this part again: on
  30/12/2026 the reports and the live factor table did, figure for figure.
- **The count that "could not be scored"** in a report's first line is of the whole record,
  whatever `--from` and `--to` say.

## MCX: gold and silver futures

## 2.11 In short

- **The report walks each signal over its future's 1-minute candles:** 420 for GOLD and 617
  for SILVER, over 25 days. The app's outcome tracker follows index signals only
  (signal.md §11), so this report is the only score these signals have.
- **Gold's signals carry no information.** Its bias has an IC of zero, its signals lost on the
  levels they fired with, and no level size makes them pay. Under the rules of the last
  fortnight (ATR levels, the options group voting), none of its 65 signals reached a target.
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
  strength 80 and over; try a last signal time of 20:00; list the US releases. Section 2.17
  says which of these the app can do.

## 2.12 Baseline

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
| **The rules from 11/12** (ATR levels, the options group voting), levels as fired | −17,978 (± 12,962), 65 signals, no target | −1,096 (± 6,940), 121 signals |
| The rules from 11/12, fixed levels | −18,412 (± 14,311) | +2,932 (± 4,763) |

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

## 2.13 Data and its limits

- **Signals:** every `BUY_FUT` and `SELL_FUT` on GOLD and SILVER from 16/11 to 24/12. The
  record's 46 signals of 02/12 and 03/12 that named an option, not a future, are left out.
- **Prices:** the 1-minute candles of the future each signal named. All 1,037 could be walked.
- **The record is of four sets of rules,** so the levels as fired are not one rule:

  | Days | Stop, target | Groups voting |
  |---|---|---|
  | 16/11 to 19/11 | 0.2%, 0.4% | trend alone, the others from 19/11 |
  | 20/11 to 27/11 | 0.5%, 1.0% | trend, open interest, flow, macro |
  | 30/11 to 10/12 | 1.0%, 1.0% | the same |
  | From 11/12 | ATR: 0.4% to 1.2%, target twice it | options as well |

  That is why every signal is also scored on one fixed pair of levels. The last row is the
  design's (`bullion.levels = "atr"`, `atr_min_stop_pct`, `atr_max_stop_pct`, `reward_risk`;
  spec §25).
- **Signals repeat.** Up to 57 fired on one contract in a day, most of them on one move. "One
  position at a time" takes a signal only when the one before has closed.
- **World prices are not in the minute record.** Spot gold and silver are kept as ticks alone
  (spec §23.2), and the ticks before 18/12 had been pruned (spec §8.2). Whether MCX leads or
  follows the world price could not be measured (section 2.18).
- **The US-release pause never ran in the period:** `config/bullion/us-events.txt` lists no
  release.
- 25 days, in which silver's signals went from about ₹1,69,000 a kilogram to ₹1,48,000, across
  two contracts.

## 2.14 Method

- **The walk:** from the first whole minute after the signal fired to the first of its stop,
  its target and the session's close at 23:55 (`MCX_SESSION` in `nse:research/stats.py`). A
  minute that touches both counts as the stop.
- **Fixed levels:** a stop 0.5% of the entry away and a target twice that, the middle of what
  the record's rules used. Other sizes are in section 2.15.2.
- **The market it fired in,** from the half hour before: how busy its minute was against the
  others, how wide the half hour ranged, and how far the price had gone the signal's way in
  the last ten minutes.
- **Factors:** rank IC against the move of the future each minute read. For days whose
  instrument file went with its pruned ticks, the future is the one that day's signals named.

## 2.15 Findings

All figures in sections 2.15.3 to 2.15.7 are ₹ a signal on the fixed levels, every signal,
with the number of signals.

### 2.15.1 Gold has no edge; silver has a small one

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
- This agrees with section 1.6's finding on 23 days, and with the signals' results in
  section 2.12.

### 2.15.2 Level size and holding time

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
- **Silver:** positive from a 0.4% stop up. The tightest stop loses beyond its error. The
  design's ATR levels (0.4% to 1.2%, target twice the stop) sit in the region that worked.
- **Holding time, silver** (stop 0.75%, target twice it, one position at a time): +3,151
  (± 1,970) held 60 minutes, +6,103 (± 3,409) held 120, +5,917 (± 4,099) held 240, +5,713
  (± 4,352) to the close. Two hours is enough; longer adds nothing.

### 2.15.3 The strongest readings do worst

| \|bias\| | GOLD | SILVER |
|---|---|---|
| 0.60 to 0.70 | +8,359 ± 10,185 (259) | +8,438 ± 3,040 (333) |
| 0.70 to 0.80 | −4,594 ± 15,056 (110) | +3,080 ± 2,909 (172) |
| 0.80 and over | −30,214 ± 16,610 (51) | −5,076 ± 3,996 (112) |

- **0.80 and over lost in both metals and in both halves:** gold −27,868 and −47,808, silver
  −3,487 and −14,611.
- A bias that high means every trend vote is at its limit: the price is far from VWAP after a
  long run. It marks the end of a move more often than its start.
- NIFTY is the other way round (section 2.6.1). That is why each market has an entry ceiling
  of its own (spec §7.4).

### 2.15.4 Chasing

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

### 2.15.5 The session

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
- The hour from 19:00, when US figures come out, cannot be judged: the pause never ran.

### 2.15.6 The world price and the other votes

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

### 2.15.7 Direction

Silver's longs made +8,228 (± 5,141) and its shorts +2,376 (± 3,250). By halves the better
side swapped (shorts in the first, longs in the second), following each half's trend. Not a
rule.

## 2.16 Trials

| Tried | Result | Verdict |
|---|---|---|
| Level sizes, 0.25% to 1.0%, targets 1 to 3 times | Section 2.15.2 | Gold: nothing. Silver: **keep the ATR levels; never under 0.4%** |
| Holding 60, 120, 240 minutes | Section 2.15.2 | Silver: two hours is enough. No change recommended |
| One position at a time | Section 2.12 | Same sign as every signal: the repeats do not change the picture |
| A cap on \|bias\| at 0.80 | Section 2.15.3 | **Both metals, both halves: recommended** |
| Not chasing (under 0.25% in ten minutes) | Section 2.15.4 | Gold in both halves, silver weaker: **recommended as a trial** |
| No signal from 20:00 | Section 2.15.5 | Gold in both halves, silver in one: **recommended as a trial** |
| World price on the signal's side | Section 2.15.6 | No evidence yet (8 days) |
| Quiet minutes only (silver) | Section 2.15.4 | In both halves. Kept as a lead: it overlaps with not chasing |
| Longs or shorts only | Section 2.15.7 | Follows the trend of the period. Not a rule |
| All groups agreeing | Silver +5,143 (± 2,765) against +1,847 (± 3,300) mixed. Gold −2,027 against +15,297 | No evidence |

## 2.17 Recommendations, and what is built

In order of value for effort.

1. **Take no gold signal.**
   - *Evidence:* sections 2.15.1 and 2.15.2. No information in the bias, a loss on fired
     levels, and no level size that pays.
   - *Not built:* `bullion.signals` switches all four contracts, so there is no switch for
     gold's signals alone, and it is the trader's own rule. The nearest the app has is to turn
     off every one of GOLD's factors (`factors.gold`, spec §7.2): its bias is then 0 and fires
     nothing, but it shows no bias either.
   - *Confidence:* high that there is no edge to trade. This agrees with Part 1.
2. **Leave silver's levels as they are,** and never tighten the stop under 0.4%.
   - *Evidence:* section 2.15.2.
   - *Confidence:* moderate. Silver's gain is 1.8 times its error, in both halves. But on the
     fixed levels two of the record's four sets of rules lost, and on the fired levels three
     did.
   - *As built:* the defaults are the ATR levels measured, with `bullion.atr_min_stop_pct` at 0.4
     (spec §25).
3. **Pass over signals of strength 80 and over,** in both metals.
   - *Evidence:* section 2.15.3, both metals, both halves.
   - *Built, not applied:* the parameter is `bullion.entry_ceiling` (spec §7.4), one for all
     four contracts. Its default is 1.0, no limit; 0.80 is the owner's to set. What a ceiling
     holds back is kept as shadow signals, so
     `research signals --index SILVER --above-ceiling` goes on measuring them.
   - *Effect on silver:* +6,613 a signal over the remaining 505, against +4,491 over all 617.
4. **Try `bullion.last_signal_time` at 20:00.**
   - *Evidence:* section 2.15.5. Clear for gold, mixed for silver.
   - *Cost:* none. It is a parameter, reverted in one click.
   - *Judge it* with this report after four weeks: the session table, on the fixed levels.
   - *Not applied:* the default is 23:55. As built, bullion signals also stop when its
     intraday trades do, `bullion.square_off_before_close` (30) minutes before MCX closes
     (spec §28.1).
5. **List the US releases** in `config/bullion/us-events.txt`. The pause is built (spec §25)
   and the file holds no release, so it has nothing to act on. Only with releases listed can
   the 19:00 hour be measured. *The owner's file to fill.*
6. **A gate against chasing:** no signal after a run of 0.25% in ten minutes.
   - *Evidence:* section 2.15.4.
   - *Not built.* It needs code, and a replay of the bullion days first. Lower priority than
     3: the two overlap.
7. **Next study: silver's weights.** Its information is in the macro and options groups, not
   in trend (section 2.15.1). *Not built:* the group weights are shared by all four
   contracts, so a weight for each metal needs code; a contract's own switches (`factors.silver`)
   can only turn a vote off. Wait for a month of the options group
   (12 days in this study).

## 2.18 Open questions

- **Does MCX lead or follow the world price?** Not measurable from the minute record. Either
  keep 1-minute candles of the spot prices (not built: they are in memory only), or study the
  ticks, which the record has from 18/12, before they are pruned.
- **Why both metals have moved against the signal by the close** (−0.26% and −0.23%) when
  they had not at two hours.
- **Silver by regime.** On fired levels it made +11,501 (± 2,933) from 30/11 to 10/12 and lost
  under the record's other three sets of rules. Is the edge a property of the signal or of
  that fortnight?
- **A time stop** of two to four hours, on more data (not built).
- **The US-release windows,** once the file is kept.
- **Scoring in the app.** The outcome tracker follows index signals only (signal.md §11). If
  it followed futures signals too, the scorecard would show this without a report (not
  built).
- **The minis,** left out here.

## 2.19 How to rerun

From `backend/`. Nothing is pulled: the metals are read from the app's record alone.

```bash
live=~/apps/tradedisha/data/live.sqlite
research() { uv run python -m tradedisha.nse.tools.research "$@"; }
gold() { research signals --index GOLD --cost 3000 --db "$live" "$@"; }
silver() { research signals --index SILVER --cost 1100 --db "$live" "$@"; }
gold                                                  # levels as fired, to the close (2.12)
silver --stop-pct 0.5 --reward-risk 2                 # the fixed levels: 2.15.3 to 2.15.7
silver --stop-pct 0.5 --reward-risk 2 --one-at-a-time
silver --stop-pct 0.5 --reward-risk 2 --to 2026-12-04     # first half
silver --stop-pct 0.5 --reward-risk 2 --from 2026-12-05   # second half
silver --from 2026-12-11                              # the ATR levels, as fired
silver --brief --stop-pct 0.75 --reward-risk 2 --horizon 120 --one-at-a-time   # a hold of 2.15.2
silver --above-ceiling                                # what an entry ceiling held back, if set
research factors --live --db "$live" --index SILVER   # 2.15.1
```

As in section 2.10, `--to 2026-12-24` gives the tables of this part again.

## 2.20 The measured record and the design

Where the record these tables were made on differs from the app as it is built. The next
analysis compares like with like only when it allows for these.

1. **Three things are worked out differently in the design.** In the measured record: the
   minutes an outage left could fire a signal; the premium votes compared the call at the
   money at the minute with the call that was at the money five minutes before, another
   strike after a re-centre; and the VWAP vote read a future close one minute old in about
   85% of minutes. The design does none of these (spec §20.1, §19.3 and §19.1, in that order).
   **The series breaks here:** every table above is of the votes as they were. On the
   design's votes the replay's baseline (section 2.3, the rule at 0.65) is 57 signals over 17
   days, 33.3 / 47.4 / 19.3, +₹174 (± 240), PF 1.37, against 53, 35.8 / 45.3 / 18.9, +₹224
   (± 202), PF 1.50: more signals, and no difference beyond the error. Sections 2.3 to 2.8
   are not redone on them: the threshold, time-of-day and expiry findings are to be measured
   again. The live record is of the design's votes from 28/12/2026.
2. **The chain's width.** The measured chain was ATM ±10 strikes, 21 in all; the default of
   `chain.strike_window` is 8, 17 in all (spec §17.1). The chain's totals (OI, max pain) are of
   the strikes in the window, and a replay reads only the window's strikes of a recorded day:
   at the default, 17 of the 21. The width a day ran on is its parameter version's, but for the
   measured record's versions, which say 8 while the chain had 10.
3. **Signal hours.** In the measured record NIFTY's signals ran to 15:30 and bullion's to
   MCX's close. As built they stop when the day's intraday trades do (spec §28.1): 15:25 for
   NIFTY and half an hour before MCX closes. Days of the design have no signals in those
   minutes.
4. **A signal on an expired contract.** On 18/11 at 09:15 a NIFTY signal bought the 25300 put
   of 17/11, the day before's series, at ₹0.05. The report leaves such a signal out. *Not
   built:* nothing in `nse:engine/signals.py` refuses a signal on an option that has expired;
   the roll-over rests on the session being replaced each morning (spec §17.2).
5. **A signal that reaches neither level records no closing price.** `signal_outcomes` keeps
   the price 15 minutes on (`px_15m`), not at the horizon's end, so the report reads it from
   the chain's minutes. *Not built:* a price at the end of the horizon.
6. **Votes and switches.** The record holds votes the design does not have (`dollar_index`,
   `us_dollar`, `us_metal`, `us_miners` and `us_real_yield`, two or three days each): the
   factor tables print them, and nothing in the app reads them. The replay ran with every NIFTY
   factor on, `iv_change`, `fii_activity` and `dii_activity` included; by default those three
   are off (spec §7.2).
7. **Days whose ticks were pruned.** Pruning removes a day's instrument file (spec §8.2). The
   replay then reads the copy the pull kept in the research folder, and a metal's minutes are
   priced on the contract that day's signals named (spec §20.3). *Built.*

## 2.21 Log

One row for each analysis, newest last. The next analysis adds its row.

| Date | Data to | What it measured |
|---|---|---|
| 16/12/2026 | 16/12/2026 | Part 1. NIFTY's factors by rank IC over 22 replayed days; the re-weighted bias, not taken; a threshold of 0.65 proposed |
| 26/12/2026 | 24/12/2026 | Part 2. The `signals` report. NIFTY: 28 replayed days; the threshold confirmed; time of day; day before expiry; what the index has to do; decay; the entry ceiling (signals above 0.80 did well on NIFTY's replay). MCX: gold's and silver's signals scored; level sizes; the cap on strength; chasing; the session |
| 27/12/2026 | 24/12/2026 | The replay's baseline on the design's votes (section 2.20, 1): 57 signals, 17 days, 33.3 / 47.4 / 19.3, +₹174 (± 240), PF 1.37. Nothing else redone |

---

# Part 3. The strike ladder

Analysis of 17/11/2026, on data of 16/11 and 17/11/2026, set against the code as it is built.
What it would take for the signal engine to recommend, and score, options from three strikes in
the money to three out of the money, instead of the strike at the money (ATM) alone: the work,
the performance and the data. **Nothing in this part is built.**

## 3.1 In short

- **The data is already there and performance is not a concern.** Every strike it needs is
  subscribed and recorded.
- **The work is plumbing,** because everything after the signal's decision takes one option for
  each signal.
- **What the app has instead:** a paper trade can be opened by hand at any strike in the window,
  from the option chain, with the signal rule's target and stop at that strike's price (spec
  §28.1). Signals recommend the ATM strike alone.
- **Suggested first step:** score the seven strikes offline, on the recorded days (section 3.7).

## 3.2 Where the strike comes in

```
ticks → candles + option chain (±8 strikes) → bias of the index each minute (one number)
      → SignalEngine: gates (threshold, one active signal per index, hours, feed live,
        re-arm, decay limit; the trigger rule adds the flow's hold and the spread)
      → _fire(): chain.rows.get(chain.atm) → call or put → entry, target, stop
      → stored (signals) → OutcomeTracker scores that one option
      → signal card / signal_live (once a second) → a paper trade buys that option
```

- **The strike plays no part in the decision.** Bias, direction, threshold, hours, lapse and
  reversal are all of the index.
- **It comes in at three points of `nse:engine/signals.py`,** each of which takes
  `chain.rows.get(chain.atm)`: `_fire()`, the trigger rule's `_quote_gate()` and the decay limit's
  `_decays_fast()` (off by default).
- **Everything after that takes one option for each signal:**
  - The `signals` row has a single `instrument_key`, `strike`, entry, target and stop.
  - `nse:engine/outcomes.py:OutcomeTracker` follows that one key.
  - `SignalEngine.live()` and `levels_at()` read that one leg.
  - `trade:trades.py:PaperTradeManager.open(signal_id)` buys the signal's contract
    (`trade_contract`: for an index, the signal's own option).
  - The signal card shows one option.

So signals for ATM ±3 cannot mean seven signals decided apart: all seven would fire at the same
moment for the same reason. It can only mean **one decision, offered across seven strikes**.

## 3.3 Three ways to build it

| | What it is | Size |
|---|---|---|
| **A. Strike ladder (recommended)** | One signal, as now, carrying 7 legs (ATM −3 to +3). Each leg has its own entry, target, stop, delta and spread, live levels and outcome score. The trader chooses the strike when paper trading. | Medium to large: a milestone of its own |
| B. Strike offset setting | A parameter `signal.strike_offset` (−3 to +3) makes the engine pick that strike instead of the ATM one. Still one option for each signal. | Small |
| C. Independent signals for each strike | 7 signals with their own lifecycles | Not recommended: the same decision 7 times, breaks "one active signal per index", clutters the journal and the scorecard |

A's real payoff is the scorecard. Every signal is scored on all 7 strikes at once, so within days
it shows which strike would have worked best. With B that is learned only by switching the
setting and waiting.

## 3.4 Data needs

**Available, with no new subscription:**

- **Coverage:** the chain subscribes ±8 strikes by default (`chain.strike_window`; ±10 on the days
  measured) in full mode: LTP, bid and ask, OI, IV, and delta from the feed's option greeks.
- **After a re-centre:** the chain re-centres when the ATM moves 2 strikes from its centre
  (`chain.recenter_strikes`, spec §17.1), so as a signal fires a leg at offset ±3 is at most 4
  strikes from the centre, inside the window.
- **History:** every strike in the window is recorded in `ticks` (114 option keys on
  17/11/2026). The replay scorer (`nse:tools/score.py`) can therefore score the ladder on recorded
  days.

**Measured on 16/11/2026** (NIFTY and BANK NIFTY, sampled every 15 s through the session). Offset
is in moneyness: negative is in the money, positive is out of the money, the same for calls and
puts.

| NIFTY offset | −3 | −2 | −1 | 0 | +1 | +2 | +3 |
|---|---|---|---|---|---|---|---|
| median premium | 191 | 156 | 124 | 96 | 73 | 55 | 41 |
| \|delta\| | 0.73 | 0.66 | 0.58 | 0.50 | 0.42 | 0.34 | 0.27 |
| spread % (p50 / p90) | 0.24/0.27 | 0.23/0.27 | 0.24/0.28 | 0.24/0.29 | 0.25/0.31 | 0.26/0.35 | 0.30/0.39 |

- **BANK NIFTY** (measured beside it; the app has NIFTY's options alone): similar, with deltas
  from 0.58 to 0.42 and spreads under 0.41% at p90.
- **Liquidity:** no strike was ever over the 1% spread gate (`signal.max_spread_pct`), so every
  offset can be traded on a normal day.
- **Caveat:** this is one non-expiry day. Out-of-the-money spreads usually widen on expiry day,
  and that has not been measured.

## 3.5 Questions that need a decision, not more data

1. **What "ATM" means for the ladder.** The engine's ATM is the chain's centre, which can be one
   strike from the true nearest strike (section 1.7; signal.md §3, "Which strike is 'ATM' here").
   The ladder should be centred on the true ATM from the spot as the signal fires, or "+3 out of
   the money" can really be +4.
2. **The target and stop for each strike.** A fixed % of the premium means very different index
   moves across the ladder: +3's delta of 0.27 needs a much bigger index move to make the same %
   than −3's 0.73. For the scores to be comparable, the levels should be index points through each
   leg's own delta.
   - *Built:* that is the rule in force, on expiry day (`signal.expiry_points`) and on the
     others (`signal.levels = "atr"`, the default; spec §20.2). `SignalEngine.levels_for` works
     it out for any strike in the window, as a trade by hand needs.
   - *Still to decide:* the ATR stop is held between 8% and 25% of the premium
     (`signal.atr_min_stop_pct`, `signal.atr_max_stop_pct`), limits that a cheap strike and a dear
     one meet at different index moves.
3. **The trigger rule's spread check.** Check only the primary leg, or mark each leg tradable or
   not by its own spread.
4. **Shadow signals.** Ladder them too, which doubles the tracking, or keep them on the ATM
   strike only.
5. **A known risk, worse with more strikes:** if the spot runs far enough within the 30-minute
   scoring horizon, an outer leg leaves the subscribed window and stops updating. With the default
   ±8 that is about 6 strikes (300 NIFTY points), with ±10 about 8 (400 points).
   - *Built for open trades:* their contracts stay on the feed whatever the window does (spec
     §28).
   - *Not built for signals:* the fix is to keep an active signal's legs subscribed the same way.

## 3.6 What changes for option A

| Area | Change | Size |
|---|---|---|
| `nse:engine/signals.py` | Take leg pricing (entry, delta, target and stop) out of `_fire()` and run it for 7 strikes; `live()` and `levels_at()` work by leg; the spread check by leg | M |
| A migration in `nse:store/migrations/` (its next number) | A table `signal_legs` (signal_id, offset, strike, key, entry, target, stop, delta, spread). The `signals` row keeps the ATM leg, so the journal, the recorded days and the scorecard keep working | S |
| `nse:engine/outcomes.py` | Track (signal, offset) pairs; outcomes keyed by leg (a table of their own or a `leg` column); look trackers up by instrument key instead of looping over all of them | M |
| `trade:trades.py`, `trade:api/trades.py` | `open(signal_id, offset=0)`: buy the chosen leg at its live levels | S |
| `nse:tools/score.py` and the scorecard | Results for each offset (hit rate, best and worst, late share), which is the point of the exercise | M |
| API and WS | `SignalOut.legs`; `signal_live` carries 7 legs | S |
| Frontend | The signal card gets a strike-ladder table (strike, moneyness, live LTP, target, stop, delta, spread, a Paper trade button in each row); the scorecard by offset | M to L |
| NIFTY's parameters | `signal.ladder_offsets` (default 0, or −3 to +3) and the target rule for each strike | S |
| Docs | spec §20, signal.md, plan, enhancements | S |

**Option B** is small: one parameter, with `_fire()`, the spread check and the decay limit
picking `atm + offset × step` (from the true ATM), plus docs and tests. Nothing downstream
changes, because it is still one option for each signal.

**Performance of option A:**

- **As it fires:** 7 legs × (a dictionary lookup and at most one Black-Scholes delta) is
  microseconds, against 100 ms from the minute's close to the signal painted (spec §12.2).
- **Outcome tracking:**
  - *Load:* the feed averaged 92 ticks a second on 16/11/2026, with a peak of 219. About 80
    signals a day (live and shadow) with a 30-minute horizon means around 7 open trackers, and
    about 50 with the ladder.
  - *Cost:* `OutcomeTracker.on_tick` loops over all trackers on every tick, which would be about
    10,000 checks a second at the peak, roughly 1% of a CPU core. With a lookup by instrument key
    it is one check a tick.
- **Database:** about 560 leg rows and outcomes a day instead of 80; outcome writes are batched.
  Negligible.
- **WebSocket:** `signal_live` goes from 1 leg to 7 for each active signal each second, about 1
  to 2 kB. Negligible.
- **Feed:** no change. The strikes are subscribed and recorded.

## 3.7 Suggested order

1. **Score offline first.** Extend `nse:tools/score.py` to score ATM −3 to +3 for every
   recorded signal on the recorded days, with levels through each strike's delta. It needs no
   page and no change of the schema, and it shows whether any other strike beats the ATM one
   before the app is changed. (Section 2.7 has a first hint and no more: signals whose strike
   was in the money, the chain's centre being over 25 points to that side of the spot, did
   better in one replay and not in the other.)
2. If one offset clearly wins, **option B** may be all that is needed.
3. If the choice is wanted at each trade, build **option A**.

To decide before planning: which option (A, B, or the offline score first).

---

# Part 4. What a change costs to test

Measured on the owner's Mac (12 cores) from 25/12/2026, on a suite of about 2,500 backend tests
and 1,180 page tests. How many tests a change to the code has to run, what decides that number,
and what each of three measures does to it: picking the tests, keeping each test in the
smallest app that can run it, and splitting the files that hold several things. How the tests
are picked and where a test lives, as built, are in spec §32.1 and §32.2. The suite has grown
since, so the shares and the ratios are what to read, not the counts.

## 4.1 The suite, and what a change needs

| | |
|---|---|
| Backend tests | 2,528 |
| ...run one after another | 55 s |
| Of these, tests that need the whole app (`apps/full/tests`) | 749 tests, 30 s |
| Page tests | 1,180 in 140 files, 11 s |
| Tests that `make check` ran twice, once more in the app gates | 93 backend tests and 60 page tests |
| `make check`, with those repeats | 108 s |

**1. The tests a change really needs are few.** By the functions each test runs:

| Change | Tests it needs |
|---|---|
| The code of one function | half need 23 or fewer; a quarter more than 109; one in ten more than 306; at most 1,164 |
| A function added to or taken out of a file, or its arguments changed | half need 91 or fewer |

**2. Choosing by folder or by import finds far too many.** For one changed file, weighted by how
often each file had changed so far, half of the changes need more than:

| Chosen by | Tests |
|---|---|
| The packages that depend on the changed one | 1,171 |
| The test files that import the changed file, directly or through others | 660 |
| The functions each test ran the last time | 161 |

**3. The whole-app tests are the expensive ones.** With 749 tests in the full app's folder,
they are three in ten of the tests and more than half of the time, and starting the full app
runs code of every market: 329 of the 749 run shares code and 403 bullion code, though few are
about either. So a change to a shares function needs 78 tests on average, most of them about
something else.

**4. A few files are used by nearly everything**, whatever chooses the tests. Tests that run the
code of each, with the connections and the trades in one file each (section 4.4):

| File | Tests that run its code |
|---|---|
| The connections (`core:connections/`) | 464 |
| `trade:trades.py` | 674 |
| `trade:bank.py` | 689 |
| `core:modules.py` | 530 |
| `core:store/ticks.py` | 436 |

**5. Choosing by the functions a test runs misses definitions.** A setting's default, a
parameter's bounds or a table of constants is used without running any code of its file.
Changed alone, it chooses no test, or too few: a changed default in `nse:config.py` or a field
in `core:api/schemas.py` chose none, and one in `trade:parameters.py` 7. The same goes for a
file read as text (a document, SQL, TOML).

**6. The tests run in parallel as they are.** On eight processes every test passes, in 12 s: each
makes its own database and app.

**7. A test that reads the whole source tree is worth making quick,** as every change runs it.
Reading spec.md once, not for every citation, took the citation check from 2.0 s to 0.2 s; loading
the connectors once, not for every import looked at, took the check that no order path exists from
1.4 s to 0.2 s.

**8. A write from the test's own thread fails at random.** 42 lines in 16 test files wrote to a
running app's database that way, while the feed saved ticks on the app's loop with the same
connection. Now and then the two meet and one fails
(`cannot commit - no transaction is active`): in the parallel runs about once in seven, always
in `test_expiry_when.py`. The app itself writes on its loop alone, and so do the tests, through
`testsupport:app.py:on_loop`.

## 4.2 Picking the tests

`make test` runs what a change needs. It takes testmon's choice, by the functions each test
ran, and adds four things (`testsupport:affected.py`): the tests that import a changed
definition; the property tests that import a changed file, as their random examples run
different code each time and a record of one run is not enough; the tests that read a changed
file as text; and every test when it cannot tell. A test that failed runs again until it
passes. `make check` never picks: it runs every test, on up to eight processes, and its app
gates run only what they alone can show (mypy, collection, the smoke test and the page's
bundle).

| | Every test, one after another | Picked, in parallel |
|---|---|---|
| `make check` | 108 s | 54 s |
| Every backend test | 55 s | 12 s |
| `make test`, nothing changed | none | 2 s |
| ...one function of `nse:indicators/oi.py` | all, 55 s | 44 tests, 5 s |
| ...one function of `trade:trades.py` | all, 55 s | 137 tests, 9 s |
| ...a document | all, 55 s | 42 tests, 2 s |
| ...a default in `nse:config.py` | all, 55 s | 1,096 tests, 14 s |
| `make test`, the first run | none | 19 s |

- These are with all of the 749 tests in the full app's folder; section 4.3 has what moving
  them saves.
- About 25 of the tests in every run read the source tree as text (boundaries, citations, order
  paths). They take about a second together.
- The page's tests are `vitest run --changed`, told in `frontend/vite.config.ts` to run them
  all when the test configuration changes: vitest's own pattern for that never matches a
  `vite.config.ts`.

**Is the choice safe?** It was tried on random breakages, one at a time, in a throwaway copy of
the code: a number, a word or a comparison changed in a function, a field's default or a
constant. Each time the full suite ran, then `make test`, and every test that failed in the
first had to be among those the second picked. Three trials, one after each measure of this
part, each with new breakages:

| Trial, after | Changes tried | Broke at least one test | Every failing test picked | Half the picks, a function changed | Half the picks, a default or constant changed |
|---|---|---|---|---|---|
| Picking the tests (this section) | 101 | 55 | 55 | 58 tests or fewer (at most 559) | 1,148 or fewer |
| Each test in the smallest app (section 4.3) | 115 | 55 | 54 | 58 or fewer (at most 404) | 690 or fewer |
| The files split (section 4.4) | 88 | 45 | 44 | not reported | not reported |

- **The first 48 breakages that some test caught** showed two gaps, both closed before the
  first row was measured: a property test that had drawn other examples while it was recorded,
  and six tests of tools that load every installed package. They also showed finding 8 above.
  One broke the picker itself, which then stops with an error rather than passing.
- **The one miss of each later trial is the same limit, and harmless.** The change left a
  market's module that could not be imported. In the second trial it was one of NSE's, and 132
  tests of the bullion and shares apps failed without being picked: on a machine where every
  market is installed, an app imports each one before it keeps its own. The run was red all the
  same, with 145 picked tests failing. Another market's app can only suffer from a market that
  does not load or that clashes with another, and both fail that market's own tests or the full
  app's.
- **What it can still miss:** a test that reads a file in a way nothing declares, and a
  function that a test reaches only on some runs and that is not a property test. `make check`,
  before a commit, runs everything.

## 4.3 Each test in the smallest app that can run it

Of the 751 tests in the full app's folder (749 when section 4.1 was measured), 513 need one
market only (338 NSE, 158 bullion, 17 shares) and 238 need two markets at once or look at the
whole suite: one market's ticks never reaching another's candles, one bank for all, the app
lists, the gates, the settings, the parameter sections. 29 of the files held tests of several
markets. So a test starts the app whose folder it is in, and a lean app starts only its own
markets.

The picker follows the apps: a changed definition in `shares` does not pick the NSE app's tests,
which pass without that package installed (the app's gate shows it).

| Tests that a changed definition picks, half of the files need no more than | All in the full app | Each in the smallest app |
|---|---|---|
| `shares` | 1,047 | 416 |
| `coinbase` | 1,065 | 495 |
| `ctrader` | 1,062 | 492 |
| `bullion` | 1,064 | 606 |
| `nse` | 1,066 | 641 |
| `upstox` | 1,165 | 904 |
| `macro` | 1,115 | 914 |
| `trade` | 1,300 | 1,113 |
| `core` | 1,163 | 990 |
| Any file | 1,076 | 786 |

`core`, `macro` and `trade` gain least: every app loads them.

| `make test`, a default changed in | All in the full app | Each in the smallest app |
|---|---|---|
| `nse:config.py` | 1,096 tests, 14 s | 672 tests, 10 s |
| `shares:config.py` | not measured | 434 tests, 8 s |

**What running them in the lean apps showed:**

- With every chart test in the full app, a bullion-only app whose 10 s and 30 s charts did not
  follow the price passed them all, as NSE's part gave every market's charts their ticks. As
  built the session feeds them, whichever markets the app has (spec §5.2).
- A check that lists the packages it looks at by hand misses the next one. The test that every
  route runs on the app's loop had missed `trade` and `shares`, and finds the packages itself.
- A running app closes real minutes. Two tests failed at random on a minute that ended in the
  middle: one compared stored biases for the minute that had just ended, the other had its
  signal reversed before it was traded. Running the second sixteen times across a minute's end
  showed it. A test does not share a minute, or a signal, with the running engine.

## 4.4 Splitting a file that holds several things

A file whose parts change for different reasons makes a change to one run the tests of them all.
Four were measured whole and split:

| Whole | Lines | Split |
|---|---|---|
| The connections | 617 | `core:connections/`: `sources.py` (what a market may ask for), `connector.py` (what a connector declares), `stand_in.py`, `hub.py` |
| The paper trades | 1,411, of which the manager 1,010 | `trade:trades.py`, the manager; the trade in `trade:paper_trade.py`, its tables in `trade:trade_store.py`, the summary in `trade:trade_stats.py` |
| The bank | 612, of which the bank alone 362 | `trade:bank.py`; the statement in `trade:statement.py` |
| The share orders | 1,704, of which the orders 1,517 | `trade:shares/book.py`; why one is refused in `trade:shares/refusals.py`, what is held in `trade:shares/positions.py` |

Tests that `make test` runs, whole → split:

| The part changed | A function added to it | A constant or a default of it changed |
|---|---|---|
| What a market may ask for | 494 → 184 | 1,652 → 1,652 |
| What a connector declares | 494 → 401 | 1,652 → 1,062 |
| The connection hub | 496 → 355 | 1,652 → 964 |
| The trades' summary | 661 → 40 | 1,196 → 800 |
| The trades' manager | 661 → 500 | 1,196 → 944 |
| The trades' tables | 661 → 607 | 1,196 → 1,188 |
| The bank statement | 716 → 156 | 1,182 → 1,188 |
| The bank | 716 → 716 | 1,182 → 1,188 |
| Shares: what is held | 302 → 112 | 1,032 → 1,032 |
| Shares: the checks | 302 → 262 | 1,032 → 1,032 |
| Shares: the orders | 302 → 302 | 1,032 → 1,032 |

- **The gain is in adding functions.** A constant or a default is followed by imports, and the
  running app still imports all of these files.
- **A split does nothing for a change inside a function:** those are picked by the function
  already.
- **A check that names a module goes quiet when the module moves.**
  `core:tests/test_no_orders.py`, which forbids the paper trades to import the connections,
  covers the whole package and not one module's name. Look for such checks when moving one.

**What was measured and left whole** (lines as measured):

- **`core:market/session.py` (862) and the markets' parts, such as `nse:market/part.py` (747 to
  878).** Each is one class that every test of a running app goes through from start to end, so
  its parts would be run by the same tests.
- **`nse:parameters.py` (790) and `bullion:parameters.py` (788).** One section each, read as a
  whole: a changed default can reach any signal.
- **What is left of `trade:shares/book.py` and `trade:trades.py`** is one class each, whose
  methods share the open orders and trades.
- **Candidates, with less to gain** (*not built*): `trade:api/trades.py` (656),
  `ctrader:feed/stream.py` (628), `nse:engine/signals.py` (615), `core:modules.py` and
  `core:store/ticks.py` (both run by most tests).

## 4.5 Rules for a test that stays cheap

1. **Test at the lowest place that can run it:** a pure function in its package; a market's
   behaviour in its lean app; the full app only for what needs two markets at once or checks
   the whole suite (spec §32.2).
2. **Start an app only to test the app.** Most of a market's logic can be called directly.
3. **A test that reads the repository's files** goes in `READS` (`testsupport:affected.py`), or no
   change to them will run it.
4. **Write to a running app through `on_loop`** (`testsupport:app.py`), never from the test's own
   thread.
5. **Wait for a condition**, never sleep for a guess: the tests share the machine with seven
   others.
6. **A running app closes real minutes.** Do not write rows for the minute that is ending; use
   earlier ones.
