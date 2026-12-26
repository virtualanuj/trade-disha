# Bias research: weighting NIFTY's factors by evidence

Analysis, 16/12/2026, for enhancement 76. It covers:

- how well each part of the bias foretells the price, measured on a month of data;
- a re-weighted bias fitted on the first three weeks and tested on the last;
- what to do next.

Nothing in the app has changed. The tool that produced every number here is
`nse:tools/research.py` (see [How to rerun](#how-to-rerun)).

**Continued in [signal_accuracy.md](signal_accuracy.md)** (26/12/2026), which measures the
signals themselves over 28 days, and scores gold's and silver's for the first time.

**In short:**

- **The bias reads the day's direction, but it times its entries badly.**
  - *Over the month:* its rank IC with the next 30 minutes is +0.10 (t 2.1).
  - *Within a day:* its IC is −0.14, and it was negative on 20 of 22 days. Its most
    bullish minute of a day comes after the rise, not before it.
  - *The signals:* they fire at those extremes. That is why they reach target about a
    quarter of the time.
- **VWAP position is the clearest case.** At 15% it is one of the three largest weights in
  the bias, with EMA cross and supertrend.
  - *Over the month:* +0.09 (t 1.2, not significant).
  - *Within a day:* −0.35, negative on 21 of 22 days.
- **A bias from the three factors with evidence** (EMA cross, supertrend, ATM OI change),
  fitted on three weeks, did no better on the fourth.
  - *The result:* it lost ₹53 a signal against the app's ₹61.
  - *The noise:* about ₹100 a signal, so the two are the same.
  - *So:* re-weighting is not the lever; entry timing is.
- **Raising the entry threshold from 0.50 to 0.65 did better in both halves.**
  - *The result:* test +₹314 a signal against −₹61, from about one signal in five.
  - *The catch:* the error is as large as the gain, so it is worth a trial, not yet a
    conclusion.
- **Bullion's bias does not predict at all for gold** (IC 0.00). For silver it works only
  through its macro group (+0.06, t 2.9).
- **Three faults turned up on the way:**
  - the `iv_change` factor is 100 times too weak;
  - NIFTY's bias is worked out after the close on frozen prices;
  - the chain's "ATM" depends on when the app was started.

## The data

| | |
|---|---|
| Days | 22 NSE trading days, 16/11 to 16/12/2026 (24/11 a holiday) |
| Pulled from Upstox | 1-minute candles: NIFTY spot, India VIX, the near-month future with OI, and both sides of the nearest weekly expiry over the day's range ±12 strikes (about 64 contracts a day, 380 in all, 383 requests). Expired weeklies and the November future came from the expired-instruments API. |
| Rebuilt | Each day replayed through the app's own pipeline (`nse:tools/score.py`'s replay) under today's parameters (version 18), with the day's candles turned into ticks. 374 bias minutes a day, every factor scored as the app scores it. |
| Also measured | The app's own record in `data/live.sqlite`: 23 NIFTY days (session minutes only), and 5 to 23 days for each metal. |

What a rebuild cannot have:

- **The macro votes,** apart from GIFT Nifty: there is no currency or MCX replay.
- **Order flow,** because there are no quotes. The trigger rule never fires.
- **The path inside a minute,** which is a guess. Each candle becomes four ticks: the open,
  the two extremes in the order its direction suggests, then the close.

### How faithful the rebuild is

| | Rebuilt from candles vs live | Real ticks replayed vs live |
|---|---|---|
| The bias, correlation per minute (15/12) | 0.68 | 0.97 |
| Same side (bullish or bearish) | 74% | 91% |
| Trend factors (EMA, VWAP) | 0.94, 0.97 | 1.00, 0.99 |
| Chain factors (PCR, OI change, premium) | 0.16 to 0.64 | 0.93 to 0.99 |

- **The replay itself is exact:** real ticks reproduce the live day.
- **Chain factors are the gap, and the cause is the strike window, not the data.**
  - The chain's "ATM" is the centre of its strike window, which moves two strikes at a
    time. Two runs that start at different moments can stay one strike apart all day.
  - On 15/12 the live app's centres were 25,850 / 25,950 / 26,050 and the rebuild's were
    25,800 / 25,900 / 26,000. They never met.
  - So the premium factors read a different option. The rebuild is a faithful "app
    started at 09:15" day, not a copy of the live one.

## How it is measured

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

## What predicts: NIFTY

Rebuilt month, 22 days, 8,228 minutes; IC with the move 30 minutes on:

| | IC | t | within-day | days within > 0 | weight today |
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
- **Macro:** the dollar index has two days of data and USD/INR eight; neither is
  significant.

**What the two readings mean.**

- *Over the month,* the trend votes are right about the direction: on days that rise they
  read bullish, and the rise goes on.
- *Within a day,* the minutes when they are most bullish come after a run-up, and the next
  30 minutes give some of it back.
- *The signal rule* fires on a high |bias|, which is mostly those stretched minutes. So the
  stop is reached three times as often as the target.
- *VWAP position is the extreme case:* the further the price sits from VWAP, the more the
  vote, and the more likely the price is to come back to it.

## The fit, and how it did out of sample

**Fitted on the 14 training days (16/11 to 05/12), at 30 minutes, |t| ≥ 2:**

| factor | weight |
|---|---|
| ema_cross | +0.41 |
| supertrend | +0.41 |
| oi_change_atm | +0.18 |

- **Threshold:** 0.727 makes it fire as often as the app does at 0.50. The neutral band is
  0.363.
- **Dropped,** for lack of evidence: VWAP position, PCR, max-pain drift, the three premium
  factors and GIFT Nifty.

**The test.** Both rules ran through the app's own signal engine on the same replayed days.
The challenger ran as a never-tradable shadow, so both had the same levels, lapse,
reversal, hours and outcome tracking. Each signal was taken as one lot, closed at target or
stop, or at the option's price when the 30 minutes ran out, less ₹60.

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
- *By the switch rule agreed for this work* (better net ₹ a signal, above zero, on the
  held-out days), the challenger should not be switched on.

**Why re-weighting does not help.** The weights decide which way the bias leans, and that
part already works. What loses money is the moment the signal fires.

- **Signal-level bias barely moves the price.** At the threshold band (0.50 to 0.65), the
  next 30 minutes move only +4.9 NIFTY points in the bias's direction on the training
  days, and +0.7 on the test days.
- **That band is where most signals fire.**
- **An ATM option pays little for small moves.** It needs a move larger than its decay and
  the ₹60 cost.
- **Stronger readings do pay, in both halves:** |bias| ≥ 0.65 is followed by +12.0 points
  (63% right) on the training days and +19.2 (66% right) on the test days.

**One change that did help: a higher threshold.**

- *How it was chosen:* from the training days alone, |bias| ≥ 0.65 carried the
  larger, steadier moves.
- *How it was tested:* the month was replayed with the app's parameters and
  `bias.entry_threshold` raised from 0.50 to 0.65, with nothing else changed (`rebuild
  --set`).

| threshold | days | signals | target / stop / neither | win % | net ₹ a signal (± error) | total ₹ | profit factor |
|---|---|---|---|---|---|---|---|
| 0.50 (today) | train | 289 | 78 / 138 / 73 | 45.0 | +58 (± 92) | +16,720 | 1.10 |
| 0.50 (today) | test | 142 | 41 / 70 / 31 | 38.0 | −61 (± 114) | −8,679 | 0.88 |
| **0.65** | train | 56 | 13 / 26 / 17 | 42.9 | +73 (± 249) | +4,089 | 1.16 |
| **0.65** | **test** | 31 | 14 / 11 / 6 | 54.8 | **+314 (± 301)** | +9,723 | 1.71 |
| **0.65** | all | 87 | 27 / 37 / 23 | 47.1 | +159 (± 187) | +13,812 | 1.35 |

**What the trial shows:**

- *Volume:* it fires about 4 signals a day instead of about 20. Live, the app fires about 5
  a day today, because of its gaps.
- *Quality:* it was better than 0.50 on both halves of the month, and on the test days it
  reached target more often than stop.
- *But it is not proven.* With 87 signals the error is as large as the gain (t about 1).
  One day, 11/12 (+₹8,833), is most of the total. Of the 18 days with a signal, 11 made
  money and 7 lost.

## Bullion (the app's record; no history to pull)

Upstox has no expired MCX contracts, so this rests on the app's own record: GOLD and
SILVER on 23 days; the minis on 13. The options group (E53) has 5 days, and the dollar
index (E65) 2. Each minute is priced on the future it read.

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
  them yet.

## Faults found on the way

1. **`iv_change` is about 100 times too weak.** *Fixed on 24/12/2026, the delta fallback with
   it; the factor is still switched off.*
   - *The cause:* Upstox sends IV as a fraction (0.137), but `iv_full_change = 2.0` is in
     percentage points.
   - *The effect:* the factor's live scores reach at most 0.06, and their median is 0.
   - *Separately,* `signals.py` falls back to an IV of 15.0 (percent) for delta when the
     feed has none, while the feed's own IV is a fraction.
   - *The fix:* one line, either way round.
2. **NIFTY's bias is evaluated after the close.**
   - *What happens:* 4,777 of the 10,133 NIFTY minutes recorded live fall outside
     09:15–15:30. On 09/12 they ran to 21:00, on carried-forward candles at a frozen price.
   - *The cost:* nothing fires (signal hours), but the minutes fill `bias_minutes`, cost CPU
     and skew any study that does not filter them.
3. **The chain's "ATM" is the window's centre.**
   - *How it works:* the centre moves two strikes at a time, so it can sit one strike from
     the true ATM.
   - *Which strike:* it depends on when the app started.
   - *What reads it:* the premium factors, and the strike a signal buys.

## Recommendations

In order of value for effort. Each is its own decision for the owner; nothing is built.

1. **Do not switch to the re-weighted bias, and do not build phase 2 for these weights.**
   - *The evidence:* the challenger does no better out of sample.
   - *The noise:* about ₹100 a signal, so a month cannot tell weightings this close apart.
   - *The bigger point:* the weights are not where the money is lost.
2. **Raise `bias.entry_threshold` from 0.50 to 0.65 as a trial.**
   - *Cost:* none. It is a parameter: a new version in the Config drawer, reverted in one
     click.
   - *The evidence:* the only change tried that did better on both halves of the month.
     It is not yet significant.
   - *How to judge it:* by the live scorecard over at least four weeks (about 60 signals),
     or by rerunning this study a month on.
   - *Trade-off:* about one signal in five of today's, each with a larger expected move.
3. **Fix the three faults.** Each is small and stands alone:
   - put `iv_change` on one scale (done, 24/12/2026);
   - stop NIFTY's bias at the close;
   - have the premium factors and the signal read the true ATM, not the window's centre.

   The third changes which option a signal buys, so it should be replayed with `score`
   before it goes live.
4. **Next study: entry timing.** This is what the owner set aside for later, but it is
   where the evidence points.
   - *What the evidence says:* the bias's direction is right over the month, and its timing
     inside the day is wrong.
   - *What to test:* entries that take the bias's side after a pause rather than at a
     stretch (a pullback toward the short EMA), and levels sized to the move a signal can
     expect rather than a fixed 1:2.
   - *The tool:* the research tool replays and scores either in minutes.
   - *One idea already tried and dropped:* "do not chase a price far from VWAP" helped on
     the training days and hurt on the test days.
5. **Bullion: wait, then measure again.**
   - *Gold:* its bias carries no information, so its signals are coin flips with costs.
   - *Silver:* its macro group carries what it has.
   - *The option votes:* the MCX option votes and the dollar index have days, not weeks.
     With four more weeks of the app's record, `factors --live --index GOLD` (and SILVER)
     can weight them.
   - *Until then:* a smaller weight on gold's trend group, and a larger one on silver's
     macro group, would follow the evidence. Neither is proven, and neither is a parameter
     change: the bullion group weights (`bullion.macro_weight`, `oi_weight`, `flow_weight`,
     `options_weight`) are shared by all four contracts, so a per-metal weight needs code.
6. **Keep the app running through whole sessions.** The live record has gaps (one day has
   47 NIFTY minutes, another 127), and whole days make every later study stronger.

## How to rerun

From `backend/`, with a valid Upstox login in the app:

```bash
uv run python -m tradedisha.nse.tools.research pull --from 2026-11-16 --to 2026-12-16   # resumable
uv run python -m tradedisha.nse.tools.research rebuild                                  # ~8 s a day
uv run python -m tradedisha.nse.tools.research factors                                  # rebuilt month
uv run python -m tradedisha.nse.tools.research factors --live --index SILVER            # app's record
uv run python -m tradedisha.nse.tools.research fit --train-until 2026-12-05             # writes challenger.json
uv run python -m tradedisha.nse.tools.research rebuild --challenger ../data/research/challenger.json
uv run python -m tradedisha.nse.tools.research score --split 2026-12-05
```

Data lives in `data/research/`:

- `research.sqlite`: the pulled candles;
- the day masters;
- `rebuilt/<day>.sqlite`, which holds the last rebuild run;
- `challenger.json`.

Pulling a day before 15:30 fetches it again next time. A trial change goes on the app's
parameters with `rebuild --set bias.entry_threshold=0.65`.
