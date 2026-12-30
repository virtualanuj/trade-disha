# TradeDisha — Data Dictionary

Definitions of every domain and technical term used in [intent.md](intent.md),
[plan.md](plan.md), [spec.md](spec.md), [signal.md](signal.md) and
[enhancements.md](enhancements.md). Terms are grouped, then alphabetical within each group
(ignoring case and punctuation). Where TradeDisha gives a term a specific meaning or
value, that is stated. Index (NIFTY) values are given first; where bullion
differs, its value follows or is in §1a.

---

## 1. Market and exchange terms

| Term | Meaning |
|---|---|
| **BSE** | Bombay Stock Exchange. TradeDisha reads one BSE value, SENSEX, for the rates strip; nothing on BSE is recommended or traded. |
| **Circuit limits (shares)** | The highest and lowest prices a share may trade at that day, set by NSE as a percentage of its previous close. At the upper one there may be no seller left, at the lower one no buyer. An F&O stock's can be widened during the day. Read by quote every minute (spec §32.2), as the socket does not carry them. |
| **DII** | Domestic Institutional Investors: Indian mutual funds, insurers, banks. What they bought and sold each day is published by NSE after the close. TradeDisha reads their dealing in shares, against its 20-day average, as a macro vote for NIFTY that starts switched off (see FII and DII activity). |
| **FII / FPI** | Foreign Institutional (Portfolio) Investors. Their net daily buying/selling is a widely watched sentiment input. TradeDisha reads their dealing in index futures as a macro vote for NIFTY that starts switched off, and shows their dealing in shares (see FII and DII activity). |
| **F&O** | Futures and Options segment of NSE. |
| **F&O stock** | A share that has futures and options on NSE (218 on 24/12/2026). TradeDisha takes them from the day's instrument file, and all of them are on the list of shares. |
| **Futures (current-month)** | A contract to buy or sell the index at a fixed price on expiry. TradeDisha subscribes to the nearest monthly future for each index and uses it (not spot) for VWAP, because spot has no traded volume. |
| **GIFT Nifty** | NIFTY futures traded on NSE International Exchange (NSE IX) in GIFT City, Gujarat, from about 06:30 to 02:45 IST, so it moves while NSE is shut (formerly SGX Nifty). Upstox refreshes it every 120 s. TradeDisha uses only its overnight move, as an opening-gap vote in NIFTY's bias. |
| **Holiday calendar** | NSE's trading holidays and special sessions, fetched from Upstox into `market_days`, with `config/nse/nse-holidays.txt` winning for the days it lists; drives the `holiday` market status. MCX keeps its own (see MCX holiday calendar). |
| **Index / spot** | The live value of NIFTY 50 itself, computed by NSE from constituent stocks. "Spot" is this value, as opposed to futures or option prices. |
| **ISIN** | The 12-character code of one security. A company's shares begin `INE` (`IN9` with other voting rights), a fund's `INF`. Upstox's key for a share is `NSE_EQ|<ISIN>`, so a split, which gives a new ISIN, changes the key. |
| **IST** | Indian Standard Time (UTC+5:30). All user-facing times and all trading-hour rules are in IST. Stored timestamps are UTC epoch milliseconds. |
| **Lot / lot size** | The minimum tradable quantity of an F&O contract, set by NSE (for example 75 for NIFTY; it changes). Read from the instrument master. Paper trades are one lot by default. |
| **Market depth** | The five best prices on each side of the book with the quantity waiting at each. Kept for shares only (`Tick.depth`), as what an order would meet. |
| **Market hours** | NSE: 09:15 to 15:30 IST on trading days. MCX bullion trades longer hours (§1a). |
| **Market status** | One of `pre_open`, `live`, `closed`, `holiday`, derived from IST time and the holiday calendar. Means the NSE session unless stated; an MCX tab shows the MCX status instead. |
| **NIFTY (NIFTY 50)** | NSE's benchmark index of 50 large-cap stocks. Strike step ₹50. Weekly expiries. |
| **NSE** | National Stock Exchange of India, where NIFTY derivatives trade. |
| **Pre-open** | 09:00 to 09:15 IST, when NSE runs its opening auction. The index's value is then an estimate of its open. TradeDisha shows it, with the gap on the previous close, but does not evaluate signals. |
| **SENSEX** | BSE's benchmark index of 30 large stocks (`BSE_INDEX|SENSEX`). Shown as a rate on the rates strip only: no tab, view, recommendation or trade. |
| **Series** | The group NSE lists a share in: EQ (the usual one), BE, BZ and SZ (every trade is settled by delivery, so no intraday), SM and ST (small companies, bought in lots). |
| **Square-off** | Closing an intraday position before the session ends. TradeDisha squares off open intraday index paper trades at 15:25 IST and bullion ones half an hour before MCX closes (defaults, as a broker does), unless the trader chose to carry them (see **Carry**). No intraday trade opens after it and the market's signals stop. |
| **Tick** | One price/volume/OI update for one instrument from the exchange feed. The smallest unit of market data in the system. (The exchange's price step is also called its tick: see **Tick size**.) |
| **Tick size** | The smallest price step an exchange takes: ₹0.05 for an NSE index option, ₹1 for an MCX gold or silver future. Every target and stop, as fired, live, at a fill or typed, is rounded to the nearest one (half up); a level rounded onto the entry moves a tick further out, and an option's stop never goes below ₹0.05. |
| **Trading day / session** | One NSE trading day from 09:15 to 15:30. "Session open" values (opening OI, VWAP start) reset each day. |

---

## 1a. Bullion and MCX terms

Bullion has its own trend bias, signals and paper trades (spec §26), apart from the index
ones: nothing of bullion feeds the index market view or recommendations.

| Term | Meaning |
|---|---|
| **ATP (average traded price)** | The exchange's own volume-weighted average price for the day, sent with each full-mode tick. Shown as "ATP (VWAP)" on the metal card. |
| **Bullion** | Gold and silver. In TradeDisha, the MCX `GOLD` and `SILVER` near-month futures and their minis `GOLDM` and `SILVERM`, each a market of its own on its MCX tab. Upstox has no spot price for either metal, so the near-month future stands in for it. |
| **Bullion bias** | The bias of one metal contract (GOLD, GOLDM, SILVER or SILVERM), from five groups: four read off its own near-month future, trend (EMA cross, VWAP position, supertrend on the 1-minute candles), OI (`futures_oi`), flow (`net_volume`, `book_imbalance`) and macro (`usd_inr`, `peer_metal`, and `world_metal` with cTrader), and options (`option_pcr`, `option_walls`, `option_skew`) read off its metal's **MCX options**. Default weights: OI 0.15, flow 0.15, macro 0.10, options 0.15, trend the rest (0.45); a group with no `ok` reading hands its share to the others. Worked out `eval_offset_seconds` after each minute close. |
| **Bullion gap** | An MCX outage while MCX is open: no bullion tick for `bullion_live_max_tick_age_ms` (15 s). Logged to `feed_events` as `bullion_gap_start` / `bullion_gap_end`, or as one `bullion_gap` row when only the next tick showed it. While it lasts the bullion status is `stale`, so bullion signals and paper-trade entry pause; the index side is unaffected. |
| **Bullion signal** | A recommendation to buy or sell a metal's near-month future, fired when its bullion bias reaches `bullion.entry_threshold` within the bullion signal hours (09:00–23:55). Target and stop are sized from the contract's ATR by default (`bullion.levels = atr`), or a % of the price. Paper only. |
| **Bullion status** | `live`, `stale`, `closed` or `holiday`: MCX status combined with how fresh the last bullion tick is. `stale` means MCX is open but no bullion tick has arrived recently. Sent in the health response, with the lines of the US releases file that could not be read (`release_errors`); drives the MCX tabs' banner and top-bar pills, and only `live` lets bullion signals fire and paper trades open or close. |
| **Buy / sell quantity** | Total buy quantity (TBQ) and total sell quantity (TSQ): all buy and sell orders pending on the exchange for the contract. The **buy/sell ratio** is TBQ ÷ TSQ; above 1 means more waiting to buy than to sell. |
| **BUY_FUT / SELL_FUT** | A bullion signal's direction: buy (long) or sell (short) the near-month future. A short gains when the price falls; its target is below the entry and its stop above. |
| **Calendar spread** | Next-month price minus near-month price, also shown as a % of the near price. Normally positive (contango), reflecting the cost of carry. |
| **Circuit limits** | The upper and lower prices the exchange allows the contract to trade at today. From the full quote at start. |
| **Contract one-year range** | The contract's highest high and lowest low over a year of daily candles up to yesterday, widened by today's range. Days with no volume are skipped (see Placeholder price). |
| **CTT (Commodity Transaction Tax)** | The tax on commodity futures sales on MCX (0.01 % of the sell value). Charged on a bullion paper trade's sale (`future_sale_tax_pct`). |
| **Day range position** | Where the price sits in today's range: 0 at the day's low, 1 at the high. Drawn as a marker on the range bar. |
| **Delivery period** | An MCX contract's last trading days (`bullion.delivery_days`, 3), when an open position may be settled in metal. A carried trade is closed on the trading day before it. The tabs show the contract until its expiry day (see **Roll**). |
| **Evening session / late open** | A day when MCX shuts its morning session but trades in the evening, often on an NSE holiday. Written as `YYYY-MM-DD HH:MM` in the MCX calendar; MCX status is `closed` until that time. |
| **Gold (MCX `GOLD`)** | The 1 kg gold futures contract, quoted in ₹ per 10 g. |
| **Gold/silver ratio** | How many kilograms of silver one kilogram of gold buys: gold × 100 ÷ silver (gold is quoted per 10 g, silver per kg). A widely watched gauge of whether gold or silver is relatively expensive. |
| **Lots per contract** | The default number of lots of a bullion paper trade, set for each contract on its own: `bullion.gold_lots`, `goldm_lots`, `silver_lots`, `silverm_lots` (one each by default). The signal card or a ticket for a trade by hand can change it for that trade, from 1 to 100. |
| **MCX** | Multi Commodity Exchange of India, where gold and silver futures trade. A different exchange from NSE, with its own hours and holidays. |
| **MCX holiday calendar** | MCX's own list, fetched from Upstox into `market_days`; a line in `config/macro/mcx-holidays.txt` wins for its day: `YYYY-MM-DD` closed throughout, `YYYY-MM-DD HH:MM` evening only, `YYYY-MM-DD HH:MM-HH:MM` other hours. |
| **MCX hours** | 09:00 to 23:30 IST, extended to 23:55 while the US is on standard time (roughly November to March). Settings `mcx_open` and `mcx_close`; the close is changed by hand with the season. |
| **MCX tab** | The dashboard tab of one bullion contract, GOLD, GOLDM, SILVER or SILVERM, under the MCX group: its future, signal, market view, chart and trades, on MCX hours. |
| **Mini / petal contracts** | Smaller gold and silver contracts (`GOLDM`, `GOLDPETAL`, `SILVERM` and others). `GOLDM` (100 g, ₹10 a point) and `SILVERM` (5 kg, ₹5 a point) are loaded as each metal's **mini**, a market of its own: its own MCX tab, candles, market view and signals, which trade it. It is quoted like its metal and blocks its metal's margin rate. The other small contracts are not loaded. |
| **Near / next month** | The near contract is the one with the nearest expiry strictly after today; the next is the one after it. Prices and charts are for the near contract; the next contract's price is shown for the calendar spread. |
| **Placeholder price** | A made-up price on the daily candles of a future's early days, before it trades (one gold contract showed ₹2,47,917). Recognised by zero volume and skipped. |
| **Point value / qty multiplier** | Rupees gained or lost per one-point price move, per lot: the MCX file's `qty_multiplier` (GOLD 100: priced per 10 g on a 1 kg lot; SILVER 30). Stored as a bullion signal's `lot_size`; paper P&L = side × move × point value × lots. |
| **Previous close (bullion)** | Yesterday's settlement price. From the feed's `cp` field; before the first tick it is worked out from the full quote as last price − net change. |
| **Roll** | Switching from the expiring contract to the next one. Bullion rolls on expiry day. |
| **Silver (MCX `SILVER`)** | The 30 kg silver futures contract, quoted in ₹ per kg. |
| **Trading contract** | What a bullion signal's trade opens: its own contract (a GOLDM signal trades GOLDM), with that contract's default lots. Earlier, a setting chose the full future or the mini for a metal's signal; those older mini trades stay under their metal. |

---

## 2. Options terms

| Term | Meaning |
|---|---|
| **ATM (at the money)** | The strike closest to the current spot. TradeDisha's "ATM" is the option chain's centre strike, which only moves (re-centres) once spot is `recenter_strikes` (2) strikes away, so it can be up to about two strikes from the true nearest. Indicators and signals both use it. |
| **Black-Scholes** | The standard formula for pricing an option from spot, strike, time to expiry, rate, and volatility. TradeDisha uses it only to compute **delta** when the feed sends none (expiry-day targets, live levels), with the option's IV from the feed or 15 % if unknown. IV is worked out from a price only for the MCX options the feed sends none for, with Black-76, the same formula for an option on a future. |
| **Build-up (OI classification)** | Reading the combination of price change and OI change for one option over one minute: long build-up (price ↑, OI ↑), short build-up (price ↓, OI ↑), short covering (price ↑, OI ↓), long unwinding (price ↓, OI ↓). |
| **Call option (CE)** | The right to buy the index at the strike on expiry. Gains when the index rises. "CE" is NSE's suffix for calls. A bullish signal recommends buying a CE. |
| **Delta** | How much an option's premium moves for a ₹1 move in the index, between 0 and 1 (calls) or 0 and −1 (puts). Used on expiry day to convert index-point targets into premium targets. |
| **Expiry** | The date an option contract ceases to exist. NIFTY: weekly (NSE's weekly expiry weekday has changed before and may again; the app reads actual expiry dates from the instrument master and never assumes a weekday). TradeDisha trades the nearest expiry, including the expiring contract on expiry day itself. |
| **Expiry day** | A trading day on which the subscribed options expire. Premiums decay fast and OI readings distort. TradeDisha switches to expiry-day mode (points-based targets, a signal cut-off of its own, halved OI weight). |
| **Expiry week chart** | The chart button on NIFTY's option chain: the ten strikes nearest the index over the week to an expiry, as lines, a colour each, or one strike's candles; the whole week or one day of it, with each day's open, high, low and close, and the index's line above them when switched on. Fetched from the broker once and stored; Refresh brings it up to date (spec §18.4). |
| **Past expiry** | An expiry before the current one, chosen in NIFTY's option chain to see how it closed: the app's own recording of its last day, or, where that stopped before the close, the broker's history, which has no IV or greeks. To view only (spec §18.5). |
| **Greeks** | Collective name for option sensitivities (delta, gamma, theta, vega, rho). TradeDisha uses delta and IV, records and shows the others, and can use gamma and theta in the signals (off by default, spec §21.5): theta in ₹ a calendar day, vega in ₹ per point of IV, rho in ₹ per point of the interest rate. |
| **ITM / OTM (in / out of the money)** | A call is ITM if strike < spot, OTM if strike > spot; reversed for puts. Used only for display context. |
| **IV (implied volatility)** | The volatility figure that makes the Black-Scholes price equal the traded premium, expressed as an annualised percentage. Upstox sends it as a fraction (0.22 for 22 %), and ticks and recorded minutes keep it so; the page and the votes read percent. Rising IV means the market expects bigger moves. A premium-behaviour input. |
| **Max pain** | The strike at which option buyers, in aggregate, lose the most (equivalently, option writers gain the most) if the index expires there. Computed over the subscribed strike window. Its drift over time is an OI-structure input. |
| **OI change** | Difference in OI vs a reference: "since open" (vs the first OI of the session) and "since previous minute". |
| **OI (open interest)** | The number of outstanding contracts for one option. Rising OI means new positions being opened; falling means positions being closed. |
| **Opening OI** | OI at session start for each option. Baseline for "OI change since open". Backfilled from the broker's option-chain snapshot when the app starts late; flagged `partial` if the baseline could not be recovered. |
| **Option chain** | The table of all strikes for one expiry, with call data on the left and put data on the right of the strike column. TradeDisha shows ATM ± 10 strikes. |
| **PCR (put-call ratio)** | Total put OI divided by total call OI over ATM ± 5 strikes. Above 1 is read as bullish (put writers are confident), below 1 as bearish. |
| **Premium** | The traded price of an option. "Entry price", "target", and "stop" in a signal are premium values. |
| **Put option (PE)** | The right to sell the index at the strike on expiry. Gains when the index falls. "PE" is NSE's suffix for puts. A bearish signal recommends buying a PE. |
| **Strike** | The index level at which an option can be exercised. Strikes exist at fixed steps (₹50 for NIFTY). |
| **Strike step** | The spacing between adjacent strikes for an index. Inferred from the instrument master. |
| **Strike window** | The set of strikes TradeDisha subscribes to and computes over: ATM ± `chain.strike_window` (a parameter, default 8). |
| **Theta / time decay** | The loss of option premium purely from the passage of time. Steepest on expiry day; the reason for expiry-day mode. |
| **World future** | The most traded dated gold or silver future on Coinbase Derivatives (`GOL-27JAN27`, `SLR-24FEB27`; dollars per troy ounce), the middle of its best bid and ask, from public data with no login (spec §24.4). The page calls it `XAUUSD-F` or `XAGUSD-F`. Recorded in `bullion_ticks` as `CB|<contract>`. `world_metal` reads it only with `bullion.world_price = "future"`. |
| **World price in rupees** | A metal's world price ($ per troy ounce) in MCX's unit, with USD/INR and the import duty (`bullion.import_duty_pct`), on an MCX tab's card with how far the contract is above or below it (`WorldOut`, spec §24.3); once against spot and once against the world future. Shown only. |
| **Writer (option seller)** | A participant who sells options and collects premium. OI rising on puts is read as writers confident the index will not fall, hence bullish. |

---

## 3. Technical-analysis and signal terms

| Term | Meaning |
|---|---|
| **Aggregator** | The function that combines group scores with their weights into one bias value. |
| **Aggressor side** | Which side initiated a trade by accepting the other's price: the buyer (paying the ask) or the seller (hitting the bid). |
| **ATR levels** | Target and stop sized from the 1-minute ATR (`levels = atr`): the stop `atr_stop_mult` ATRs away (an index's through the option's delta), held between `atr_min_stop_pct` and `atr_max_stop_pct`, the target `reward_risk` times that. Stored as `target_basis = atr` with the distances in `target_points` / `stop_points` (index points, or a future's rupees). Defaults: options 3 ATRs, 1.5 : 1, 8–25 % of the premium; bullion 10 ATRs, 2 : 1, 0.4–1.2 % of the price. Without an ATR yet, the percentage rule. |
| **Bias** | TradeDisha's overall view of one market (NIFTY, or a gold or silver contract): a number in [−1, +1], negative bearish, positive bullish. Recomputed every minute. |
| **Bias label** | `Bullish` if bias ≥ `neutral_band`, `Bearish` if bias ≤ −`neutral_band`, else `Neutral`. Default band 0.20. |
| **`bullion_chain` frame** | The WebSocket frame with every metal's MCX options for the panel: series, expiry, the future and its price, ATM, PCR and its change, skew, the walls, and per strike the call and put LTP, OI, OI change over the window and IV. Also in `hello` as `bullion_chains`. |
| **Candle (1-minute)** | Open, high, low, close, and volume of an instrument over one minute. Built from ticks; the unit on which indicators run. |
| **Contribution** | An indicator's score × its effective weight: its share of the bias. Shown in the evidence table. |
| **cTrader credentials** | The client id and secret of the owner's cTrader Open API application and the access and refresh tokens from its Playground, entered in Admin → cTrader and stored in `ctrader_credentials` (the client id and secret default to `.env`). The access token lasts about 30 days and is refreshed by the app; the refresh token does not expire. Used for prices only. |
| **Divergence** | Spot moves one way but premiums do not confirm (for example spot up, calls flat). Scored negatively by `premium_confirmation`. |
| **EMA crossover** | EMA 9 above EMA 21 is read as bullish, below as bearish; the gap size sets strength. |
| **EMA (exponential moving average)** | A moving average that weights recent prices more. TradeDisha uses EMA 9 and EMA 21 of 1-minute spot closes. |
| **Entry mode** | `signal.entry_mode`: the live rule that fires index signals. `minute_close` (default) fires at a minute close when the bias passes the entry threshold; `trigger` waits for a setup, then for order flow to confirm it. The other rule runs in shadow. |
| **Entry ceiling** | The absolute bias value above which no signal fires: with the entry threshold, the range a signal fires in (`bias.entry_ceiling`, `bullion.entry_ceiling`). 1.0, the default, is no upper limit. What it holds back is recorded as shadow signals marked `above_ceiling` (spec §7.4). |
| **Entry threshold** | The absolute bias value at which a signal fires. Default 0.65 for the indices, 0.60 for bullion (`bullion.entry_threshold`). |
| **Evidence / breakdown** | The structured list of every indicator's score, weight, contribution, raw values, and one-line note that accompanies each bias and signal. The explainability payload. |
| **FII and DII activity** | The `fii_activity` and `dii_activity` factors (NIFTY only): what FIIs did in index futures (net, % of held) and DIIs in shares (net % of dealt, less its 20-day average) on the trading day before. Part of the macro group; both start switched off, shown without weight (spec §20.5). |
| **Fired / live levels** | A signal's entry, target and stop as it fired (stored, never changed) and the same rule applied to the price now (shown while it waits). A paper trade takes the live levels at its fill. Targets and stops are always on the exchange's tick (spec §21.2). |
| **Futures OI build-up (`futures_oi`)** | A bullion OI factor: the future's price change against its OI change over `oi_window_minutes`. Build-up counts fully in the price's direction, covering and unwinding by `oi_unwind_factor`. |
| **Gate / no-fire reason** | Why no signal fired at an evaluation, kept per index and metal and shown under the signal card: `below_threshold`, `active_exists`, `rearm`, `outside_hours`, `feed_down`, `no_price`, `disabled` (bullion signals off), `event_pause` (bullion, a US data release near), and for the trigger rule `no_setup`, `flow_not_confirmed`, `spread_wide`; with a decay limit `decay_fast` (`core:engine/signal_common.py:NoFireReason`). |
| **GIFT Nifty gap** | The `gift_nifty` factor (NIFTY only): GIFT Nifty's overnight move, voted at the open with (`follow`) or against (`fade`) the gap and fading to nothing over the first 30 minutes. Part of the macro group. |
| **Group** | One of the families of indicators: `trend`, `oi`, `premium`, `macro` (both biases), and `flow` and `options` (bullion only). Each has a weight; indicators within a group split that weight equally. |
| **Hysteresis (re-arm)** | Optional gate, off by default (`rearm_hysteresis = 0`). If set, a new signal in the same direction as the one that just ended needs bias to fall below `entry_threshold − rearm_hysteresis` and re-cross. With it off, a fresh signal fires at the next minute close whenever bias is beyond threshold and no signal is active. |
| **Indicator** | A pure function from candles and/or chain state to an `IndicatorResult` (score, raw values, note, quality). NIFTY's bias has nine, besides its macro group. |
| **Lapse** | A signal that was not paper-traded within its time-to-live (default 5 minutes for the indices, 2 for bullion). |
| **Lateness (`late_share`)** | How much of the move had already happened when a signal fired: spot move in the 10 minutes before ÷ (that move + best move after). 0 = fired at the start, 1 = at the end. Part of each outcome. |
| **MCX options** | The options on GOLD's and SILVER's futures, read as evidence for the bullion bias and shown in the MCX options panel; never traded. The series read is the nearest expiring more than `bullion.option_roll_days` days ahead, ATM ± `option_strike_window` strikes on the future it is written on (`underlying_key`, which may be a later future than the near month). GOLDM and SILVERM read their metal's. Ticks recorded in `bullion_ticks`. |
| **Momentum / ROC (rate of change)** | Percentage change of a value over N minutes. Used for ATM call vs put premium momentum (5 minutes). |
| **Net volume** | Buyer-initiated minus seller-initiated traded volume in one minute, worked out from the ticks (Upstox does not supply it): see Quote rule and Tick rule. Shown as a histogram under the price chart, from the near-month future (an index has no volume). Display only for the indices; a vote (`net_volume`) in the bullion bias's flow group. |
| **Neutral band** | Absolute bias below which the label is `Neutral`. Default 0.20. |
| **Options votes (`option_pcr`, `option_walls`, `option_skew`)** | The bullion bias's `options` group, each comparing the chain now with `option_window_minutes` ago: the put/call ratio near the money (rising is bullish), the **walls** (the strike below the price with the most put OI is support, the one above with the most call OI resistance; walls moving up, or a close through the call wall, is bullish) and the ATM call-minus-put IV skew (calls bid up is bullish). |
| **Order-book lean (`book_imbalance`)** | A bullion flow factor: bid against offer quantity (total and five levels) compared with its own average over `flow_book_minutes`, because MCX books lean one way for hours. |
| **Order-flow score** | A −1…+1 reading, about once a second per index, of who is leaning on the book and who is paying up: the future's book lean, its aggressor-signed trades and the ATM call against put flow (`nse:market/flow.py`, `FlowReading`). Used only by the `trigger` entry mode; otherwise recorded and shown. For bullion, `net_volume` and `book_imbalance` are separate votes in the bias. |
| **Other metal's trend (`peer_metal`)** | A bullion macro factor: the mean of the other metal's `ok` trend votes, read off its full future (GOLD and GOLDM read SILVER, SILVER and SILVERM read GOLD), as support. |
| **Outcome** | What a signal's option did after firing, whether traded or not: `target` or `stop` (whichever came first), `neither` within `outcome_horizon_minutes`, or `open` until then, with best and worst prices and lateness (`signal_outcomes`). |
| **Points** | Index points, the unit of index movement (NIFTY 24,500 → 24,540 is 40 points). Expiry-day targets and stops are set in points. |
| **Premium confirmation** | Whether call/put premium changes agree with the spot move over the last 5 minutes. |
| **Quality (indicator)** | `ok`, `warming` (not enough history yet), `partial` (baseline uncertain, for example opening OI) or `info` (shown for context, never scored: silver in the index macro group, GIFT Nifty outside its window). Non-`ok` indicators show greyed and contribute 0. |
| **Quote rule** | Signing a trade by where it printed against the quote standing before it: at or above the ask, a buy; at or below the bid, a sell. |
| **Reversal** | Bias changes sign, or falls inside the neutral band, while a signal is active. Ends the signal. Also flags opposing open paper trades with "bias reversed". |
| **Score** | An indicator's output in [−1, +1]. |
| **Scorecard** | Outcomes summed over a date range, per entry rule and live or shadow: share reaching target first, stop first or neither, average best and worst move, average lateness (`/signals/scorecard`, `nse:tools/score.py`). |
| **Setup** | In the `trigger` entry mode, a minute close with \|bias\| ≥ `setup_threshold` (0.35) sets up that direction; a signal then waits for the trigger. |
| **Shadow signal** | A signal from the entry rule that is not live, run by a second `SignalEngine` on the same bias and flow. Stored with `shadow = 1` and scored, listed greyed in "Signals today", never the active signal, never paper-traded. A signal fired above the entry ceiling is one too, by a third engine, and has `above_ceiling = 1` as well: tagged "over limit", and scored on a line of its own. |
| **Signal / recommendation** | A concrete trade suggestion: index, option (strike, expiry, CE/PE), entry premium, target, stop, time, evidence. Fires at a minute close when \|bias\| ≥ entry threshold, no signal is active on that index, it is within signal hours, and the feed is live. Open paper trades never block it. For gold and silver see **Bullion signal** (§1a). |
| **Signal status** | `active` (shown, can be paper-traded), `traded` (a paper trade was opened from it), `lapsed`, `reversed`. |
| **Signal TTL** | Time-to-live: how long a signal stays active untraded. Default 300 seconds, 120 for bullion. |
| **Spot price (`world_metal`)** | Bullion macro factor from cTrader's Open API: the metal's world spot price, XAUUSD for gold and XAGUSD for silver (mid of bid and ask), rising is bullish, over `bullion.world_window_minutes`, full at `bullion.world_metal_full_pct`. Trades about 23 hours a day. Recorded in `bullion_ticks` as `CT|<symbol>`. Needs cTrader's credentials (Admin → cTrader). |
| **Stop (stop-loss)** | Price at which a trade is closed at a loss, below the entry (above it for a short future). By default sized from the ATR (see **ATR levels**). NIFTY on expiry day: entry − \|delta\| × stop points. With `levels = pct`, or before there is an ATR: 15 % of the premium, or 1 % of a future's price. |
| **Strength** | `round(|bias| × 100)`, shown 0–100 on the meter. |
| **Supertrend** | A trend-following indicator built from average true range (period 20, multiplier 3). Price above the line is bullish, below is bearish. |
| **Target** | Price at which a trade is closed at a profit, above the entry (below it for a short future). By default a multiple of the stop's distance (see **ATR levels**). NIFTY on expiry day: entry + \|delta\| × target points. With `levels = pct`, or before there is an ATR: 20 % of the premium, or 1 % of a future's price. |
| **Tick rule** | Signing a trade that printed between bid and ask by the price move: up from the last trade, a buy; down, a sell; unchanged, the last trade's side. |
| **Trend (price trend)** | The indicator group reading direction and momentum of the index: EMA crossover, VWAP position, supertrend. |
| **Trigger** | In the `trigger` entry mode, the moment a standing setup is confirmed: the order-flow score agrees with it at `trigger_score` or beyond for `hold_seconds`, and the option's quote is no wider than `max_spread_pct`. Entry is then the option's ask. |
| **VWAP (volume-weighted average price)** | Σ(price × volume) / Σ volume from session open, on the futures contract. Price above VWAP is bullish. |
| **Weight** | The share of the bias assigned to a group. Index defaults: macro 0.10 taken first, then trend 0.50, OI 0.30, premium 0.20 of the rest, so 0.45 / 0.27 / 0.18 / 0.10 in effect. On expiry day the OI weight is halved and redistributed. Bullion weights: see Bullion bias. |

---

## 4. Paper trading terms

| Term | Meaning |
|---|---|
| **Arriving** | What paper trades bring into the bank on a later day: an option's sale money less charges, or a future's profit (at its close, or of a day it was carried), the next working day of its market. An option's can buy other options before then (**free for options**). |
| **Bank statement** | Every move of the paper bank's money, oldest first: the ledger's OPEN, DEPOSIT and WITHDRAW rows, and for each funded trade a PREMIUM and a SALE (option) or a MARGIN and a RELEASE (future), then an ARRIVE the day its money comes in (spec §8.9); a DAILY for each evening a future was carried (spec §8.10); and for shares a BUY and a SELL (delivery) or a MARGIN and a RELEASE (intraday) for each fill (spec §8.12), a SHORTAGE and an AUCTION for a short sale nobody sold back (spec §8.14), a FUNDED, a REPAID or a PAYOFF, an INTEREST a day and a TOPUP for those bought with borrowed money (spec §8.15), and a DIVIDEND, a FRACTION or a CORRECTION for a company event (spec §8.13). A trade from before the payments has a BLOCK and a SETTLE. Worked out each time from `bank_ledger`, `paper_trades`, `paper_trade_marks` and `bank_moves`, never stored. |
| **Bank statement (view)** | The Trade page's last view (`#bank`): the paper bank's statement, newest or oldest first, each move with the cash, margin held, money arriving and balance after it. The trades are in its Trades view, the shares in Shares and the statistics in Analytics. |
| **Best price** | The most favourable price an open paper trade's instrument has traded at since entry (highest when long, lowest when short); the give-back hint is measured from it. |
| **Charges** | What a paper trade's two orders would cost at a broker: brokerage, the transaction tax on the sale, the exchange's and SEBI's fees, stamp duty on the purchase, GST, and a fee when the app closes it for the trader; an option held to its expiry pays an exercise tax on what it is worth (spec §8.8). The rates are parameters (`trade.charges`), and a trade keeps the ones it opened with. Trades from before have one flat figure. |
| **Evening settlement** | What a carried future's price change that day moves in the bank once MCX closes: a loss paid at once, a gain the next working day, and its margin worked out again. One `paper_trade_marks` row per trade and day. |
| **Exit reason** | Why a paper trade closed: `TARGET`, `STOP`, `SQUARE_OFF`, `MANUAL`; for a carried one also `EXPIRY` (an option settled at what it was worth), `DELIVERY` (a future closed before its delivery period) and `MARGIN_CALL`. |
| **Fill** | The price at which a paper trade is recorded as opened or closed. A buy fills at the ask and a sale at the bid, at the moment of the click (a live feed is required) or of the tick that triggered the exit; with no usable quote, at the LTP. |
| **Fill quality** | How trustworthy an exit price is: `live` (feed healthy), `after_gap` (first tick after a feed outage triggered the exit, so the price may have jumped past target or stop), `stale` (a close that fell due while the feed was down or the app off; the last price seen or recorded was used, with its age recorded). Anything other than `live` is badged on the Trade page. |
| **First exit hint** | An open paper trade's first Book profit or Cut loss hint, with its time and price, kept on the trade; the net had it closed then shows what following the hint would have made. |
| **Gross P&L** | side × (exit − entry) × quantity, before costs; side is −1 for a short bullion future, else +1. |
| **Hit / hit rate** | A trade is a hit if net P&L > 0. Hit rate is hits ÷ trades. |
| **Intraday / Carry** | The trader's choice for each paper trade. Intraday (the default) is squared off the same day; Carry holds it overnight, until it is closed or its contract ends: an option's expiry, a future's last day before its delivery period. An open trade can be switched (spec §8.10). |
| **Levels edited** | The target and stop of an open paper trade changed by the trader after it opened. Checked against the current price; every set of levels is kept in `paper_trade_levels`. |
| **Margin call** | After an evening settlement, the bank's cash does not cover the margins of the futures held. From an hour after the next open (`trade.settlement.margin_call_minutes`), the app closes them, largest margin first, until it does. Adding money or closing a trade clears it. |
| **Margin held (blocked)** | The money the paper bank holds for open futures: `gold_margin_pct` / `silver_margin_pct` of price × quantity each, worked out again every evening for a carried one. Free again when the trade closes. An option has none: its premium is paid. A trade from before the payments (spec §8.9) held its premium or margin plus its charges. |
| **Max drawdown** | The deepest fall of the running net of closed trades, in exit order, from a peak (the start counts as 0). |
| **Net P&L** | Gross P&L minus charges. The figure hit rate and summaries are based on. |
| **Open trade** | A paper trade not yet closed. Tracked tick by tick for target/stop. |
| **Opened by hand (manual trade)** | A paper trade with no signal behind it: any option in the chain window, or a bullion contract's future (GOLD, GOLDM, SILVER, SILVERM) bought or sold, from the TradeTicket. Its `signal_id` is `manual`. Same gates as a signal trade plus the signal cut-off; target and stop are the signal rule's at the fill unless typed. Counted in its own "Opened by hand" row of the Analytics summary, never in the signal stats. |
| **Paper bank** | The fake bank account that funds paper trades, one for every market. Its cash is the opening balance plus what every trade has paid in or out so far; free = cash − margin held. A trade opens only if the money it needs is free. The opening balance (`trade.bank.opening_balance`, default ₹25 lakh) is the cash put in: raising it is a deposit of the difference, lowering it a withdrawal, each a row in `bank_ledger`. Nothing is deleted. |
| **Paper trade** | A simulated trade opened by the trader: by clicking "Paper trade" on an active signal, or by hand from the option chain or a bullion card (see **Opened by hand**). Never placed with the broker. |
| **Profit factor** | Money won over money lost on closed trades; above 1 makes money. |
| **Quantity** | Lot size × lots (default 1 lot, `paper.lots`; the signal card and a ticket can change it). For bullion, the traded contract's point value × its lots (GOLD 100, GOLDM 10, SILVER 30, SILVERM 5 per lot; default lots per contract in `bullion.<contract>_lots`). |
| **R (result in R)** | A trade's net P&L over the money it risked at the entry: from its fill to the stop it opened with (`first_stop`), times its quantity. Moving the stop later does not change it. A trade that filled at or past that stop has none (spec §8.3). |
| **Slippage** | Entry fill minus the signal's entry price: how far the price moved between the signal firing and the click. Recorded per trade. |
| **Square-off time** | When open intraday paper trades are force-closed. Default 15:25 IST for index options, 23:58 (on the MCX clock) for bullion, and at the latest the market's `square_off_before_close` minutes before the contract stops trading (NIFTY 5, bullion 30, so 23:25 or 23:00). It ends the intraday day: no intraday trade opens after it and signals stop (spec §8.1). |
| **Ticket (TradeTicket)** | The dialog that opens a paper trade by hand: the contract, the price now, quantity, cost, the money it needs, and target and stop (the signal rule's, changeable), the lots, and Intraday or Carry. Nothing is opened until the trader confirms. |
| **Trade chart (TradeChart)** | The drawer a trade's chart icon opens: the traded option's or future's recorded price from two minutes before the entry to two after the exit (to now while open), with the entry, exit, target and stop labelled on the price scale, a pinned pill where each hint changed, the underlying (index spot, or XAUUSD / XAGUSD) on its own scale, green or red by its last minute's move for the trade, and a bar of the market's bias along the top (red, grey, green, deeper the stronger, its number stamped where it moves 0.10; hover for the value). Display only. |
| **Trade hint** | Book profit, Cut loss or Hold on an open paper trade, with a one-line reason, from how far it has gone to its target or stop, how much of its best move it has given back, whether the bias still backs it, and how near the square-off (or a carried option's expiry) is (spec §8.6). Advice only; nothing is closed for it. Every change is kept in `paper_trade_hints`; a closed trade keeps the hint it closed under. |
| **Trade page** | The page (`#trades`) listing every paper trade: open ones first at the live price with Close, closed ones by day; each opens to its levels, fills, signal, outcome and evidence. Its Analytics view (`#analytics`) starts with today (or a day picked): its trades, their net, and the bank's cash over the day; then the summary for the same filters as the trades: net, hit rate, profit factor, per trade and average R, average win and loss, best and worst, max drawdown and losing run, open P&L, and the same by market; then the top gainers and losers, and the closed trades by weekday, expiry, entry time and time held. |
| **Warning (bias reversed)** | A flag on an open paper trade whose direction opposes the current bias label (a CE or long-future trade while Bearish, a PE or short-future trade while Bullish). Set and cleared every minute as the label changes. Informational; does not close the trade. Not shown as a flag of its own: it is one of the **Trade hint** reasons. |

### Shares

Shares are traded by orders and kept as lots, not as the trades above (spec §8.12).

| Term | Meaning |
|---|---|
| **Auction** | How the exchange buys in shares that were sold and not delivered, on the settlement day and at the seller's cost. A short sale that nobody sold back by the close ends there, at the higher of the highest price since the sale, or 20 % above that day's close, with a penalty (spec §8.14). |
| **Auction (opening, closing)** | A few minutes in which the exchange gathers orders and then trades all it can at one price: before the open for every share, and after the close for those with futures and options, whose closing price it gives (spec §8.16). Not the auction above. |
| **Average (of a holding)** | What the shares still held cost, over how many there are. Buying more moves it; selling takes whole lots out of it. |
| **Bonus shares** | New shares a company gives for so many held, at no cost. The holding costs what it did, over more shares. |
| **Closing price (shares)** | What the closing auction traded at, or without one the average of the last half hour. For ten minutes after it shares trade at that price only. |
| **Company event** | A dividend, a bonus, a split, or another thing a company does to whoever holds its share on the evening before the ex-date (spec §8.13). Coming, done, or waiting for the trader. |
| **Correction** | A holding set by hand: how many shares, what each cost and the cash that came with it, after an event the app cannot work out. |
| **Delivery** | Shares paid for in full and kept as long as wanted. Shares and money change hands on the next settlement day. |
| **Depository charge** | A flat fee for taking a share out of the account, once a day for each share sold (`trade.share_charges.dp_charge`). None on shares bought and sold the same day. |
| **Dividend** | Rupees a share a company pays its shareholders. Tax is held back once it has paid one more than ₹10,000 in a financial year. |
| **Ex-date** | The first day a share trades without its event: whoever held it the evening before is entitled. |
| **Holding** | What is held of a share for delivery: its open delivery lots added up. Never stored. |
| **In doubt** | A share held overnight whose price does not fit its last close, or whose ISIN changed, with no event known. Its target, stop and sales wait. |
| **Indicative price** | What an auction would trade at as its orders stand now (`iep`), and how many shares (`ieq`). Nothing has traded at it yet. |
| **Intraday (shares)** | Shares bought on a margin, the broker's percentage for that share, and sold the same day, or sold short and bought back; the app closes what is left at the square-off. Not every share has it. |
| **Limit order** | An order with the worst price it accepts. It waits until the other side reaches that price, for the day it is for. A **market order** takes the prices on offer. |
| **Lot (of shares)** | Shares bought at one price by one order, one row of `share_lots`. A part sale splits it. Not the lot size of an F&O contract. |
| **Margin call (shares)** | An evening's closing price asks for more margin behind a loan than the bank had free. The shares are sold if it is not there within five trading days (spec §8.15). |
| **Margin funding (MTF)** | Buying shares to keep with a part of the price borrowed from the broker, at interest. The trader's own part is held in the bank as a margin (spec §8.15). |
| **On orders** | The bank's money kept free for orders that wait. It has not left the bank, and is free again as an order fills or ends. |
| **Overnight order** | An order for shares placed after 16:00 or on a day off. It is for the next trading day, and goes into its opening auction (spec §8.16). |
| **Part fill** | An order that found only some of its quantity on offer. The rest waits. |
| **Pay off** | Repaying the loan on a share from the bank. The shares are then a holding, paid for in full. |
| **Pledge fee** | What the broker charges for taking shares bought with borrowed money as security, and again for freeing them (`trade.share_charges.pledge_fee`). |
| **Position (shares)** | What is held of a share intraday: its open intraday lots added up. |
| **Settlement day** | The next weekday on which NSE keeps its usual morning and the banks are open; the day shares and money of a delivery change hands. |
| **Short sale (shares)** | Shares sold intraday before they are bought, to be bought back the same day. It earns when the price falls (spec §8.14). |
| **Split** | Each share made into several of a lower face value, with a new ISIN. The holding costs what it did. |
| **Trade-to-trade share** | A share in series BE, BZ, SZ or ST: delivery only, and none is sold before it has settled. |

---

## 5. Data-provider and feed terms

| Term | Meaning |
|---|---|
| **Access token** | The credential Upstox issues after login, valid until about 03:30 IST the next day. Stored in `sessions`. |
| **Analytics Token** | Upstox's read-only token, good for a year, made on its Developer Apps page (one per account). Fetches prices and candles and cannot place an order. The login a new install starts on; Admin → Upstox switches to the daily login instead. Stored in `upstox_login`. |
| **Angel One SmartAPI** | A free broker API; the fallback market-data provider if Upstox proves unsuitable. |
| **API key / secret / redirect URI** | Credentials obtained by registering an application in the Upstox developer console. Held in `.env`. |
| **Auth state** | `missing`, `valid`, or `expired`. Drives whether the feed connects and what the top bar shows. |
| **Backfill** | Fetching the part of today's data that was missed because the app started after market open: 1-minute candles and the option-chain snapshot. |
| **Backoff (exponential)** | Waiting progressively longer between reconnect attempts: 1 s, 2 s, 4 s … up to 30 s. |
| **Feed** | The continuous stream of ticks from the broker's websocket. |
| **Feed health** | `connecting`, `connected`, or `disconnected`, plus last-tick timestamp, reconnect count, and subscribed instrument count. One socket carries NSE's, MCX's and the shares' keys; whether each market is delivering is judged separately (index liveness, bullion status, and the shares' own). |
| **Full mode** | The Upstox websocket subscription level that includes depth, OI, and Greeks, as opposed to LTP-only. |
| **Full quote** | Upstox's market-quote snapshot (`GET /v2/market-quote/quotes`): day OHLC, circuit limits, net change. Used once at start for bullion, and every minute for the shares' circuit limits. Its `ohlc.close` is the live price, not yesterday's close. |
| **Headline (news)** | One story from Upstox's news API (`GET /v2/news`), shown in the Headlines panel. Upstox lists news per stock and attaches one story to several stocks; TradeDisha shows each story once with every listed stock as a chip. Index, F&O and MCX keys get no news. Display only. |
| **Historical candle API** | Upstox's candle endpoints: intraday (`/v3/historical-candle/intraday/...`, today's 1-minute candles, used for backfill) and by date range (`/v3/historical-candle/{key}/days/1/...`, daily candles, used for 52-week and contract ranges). History is per contract; there is no continuous futures series. |
| **Instrument key** | Upstox's unique identifier for one tradable instrument (for example `NSE_INDEX|Nifty 50`, `NSE_FO|12345`). Primary key for ticks and candles. |
| **Instrument master** | The daily file from Upstox listing every tradable instrument with symbol, expiry, strike, type, lot size, tick size. One file per exchange: `NSE.json.gz` for the indices, the shares and the USD/INR future, `MCX.json.gz` for bullion and crude (cached as `data/mcx-instruments-YYYY-MM-DD.json.gz`). |
| **LTP (last traded price)** | The most recent trade price of an instrument. |
| **Macro evidence** | The fourth group of the bias: the moves of USD/INR, MCX crude and gold over 30 minutes, with 10 % of the index bias; for NIFTY also the GIFT Nifty opening gap and FII and DII activity. For bullion the 10 % covers USD/INR, the other metal's trend (`peer_metal`) and the world spot price (`world_metal`). Silver is shown but not scored in the index group. Read by `MacroTracker` (`macro:market/tracker.py`) and `GiftNifty` (`nse:market/gift.py`). |
| **Market data provider** | The interface every feed stream satisfies: connect, subscribe, unsubscribe, stream ticks, report health. Implementations: Upstox, cTrader (spot metals), Coinbase (world futures), replay, synthetic (tests). A connection opens it (see Connection). |
| **Market OHLC (`1d` row)** | In a full-mode tick, the open, high, low and close for the day. Sent for MCX futures; it is the bullion day range when present. |
| **OAuth** | The login flow in which the trader authorises TradeDisha in Upstox's web page and Upstox redirects back with a code that is exchanged for an access token. |
| **Protobuf** | Protocol Buffers, the binary encoding Upstox uses for websocket market data. |
| **Re-centre** | Moving the strike window when ATM has shifted by `recenter_strikes` (default 2): subscribe new strikes, unsubscribe old ones, fetch baselines for the new ones. |
| **Replay** | Feeding recorded ticks back through the system at real or accelerated speed. Used for tests, after-hours demos, load testing, and fault injection. |
| **Sector index** | An NSE index of one sector's stocks (Nifty Auto, Nifty IT, Nifty PSU Bank, …). Shown with its level and change on the Index panel beside the index it helps explain; configured per index in `sector_indices`. Display only. |
| **Session** | (Auth sense) one day's login record. See also "trading day / session" in §1. |
| **Subscription** | Telling the websocket which instrument keys to stream. Subject to a provider-set cap on count. |
| **Synthetic candle** | A carry-forward candle created for a minute with no ticks (O=H=L=C=previous close, volume 0) so indicator windows stay aligned. |
| **Upstox** | The Indian broker whose free API is TradeDisha's market-data provider: OAuth login, REST (v2/v3) for instruments, quotes and candles, and the V3 websocket market feed. |
| **Websocket** | A persistent two-way connection. Used broker → backend (market data) and backend → browser (live updates). |

---

## 6. Architecture and software terms

| Term | Meaning |
|---|---|
| **Adapter** | A class that translates an external system's interface (Upstox) into TradeDisha's internal one (`MarketDataProvider`). |
| **Adoption (database)** | Opening a database the legacy chain made (`PRAGMA user_version` 18, no `schema_versions`): the baselines create nothing and each package's version is recorded. An unversioned file at any other version is refused, untouched. |
| **App** | Which markets one process runs, chosen by `TRADEDISHA_APP`: `full` (NSE, shares, bullion, macro), `nse` (NSE, macro), `shares` (shares alone) or `bullion` (bullion, macro), each declared in `backend/apps/`; or a list of the last three run as one (`nse,shares`), its files named with a dash (`.env.nse-shares`). The first market gives the app its clock, liveness and status banner. |
| **App gate** | A lean app's check in `make check` (`scripts/app-gate.sh`; `make gate APP=nse`, `shares`, `bullion` or a list of them): in `backend/.venv-<app>`, which holds that app's packages only, mypy over them, collection of their tests and the app's, and the app's smoke test, so an import of a package the app leaves out fails (spec §29). Every other test has already run with all the packages. |
| **App log** | The process's log, one file per app, `data/logs/tradedisha-<app>.log`: JSON lines, each with the `app` and `pkg` (package) that wrote it, credentials masked; the first line at a start says what ran (`starting app=...`). Read in Admin → Logs → App log. The older `tradedisha.log` is the full app's history. |
| **App package** | An app's declaration, `backend/apps/<app>/` (`tradedisha-app-<app>`): one `AppDeclaration` (`core:apps.py`) in the `tradedisha.apps` entry points, naming its markets in the order the session drives them, its features, its connectors and which connector serves each role. It depends on exactly those packages, so installing it installs the app. |
| **asyncio** | Python's built-in framework for cooperative, single-threaded concurrency. The backend is an asyncio application. |
| **Baseline** | A package's `001_baseline.sql`: its tables as the legacy chain (one list of files, 001–018, retired in E77.7a) left them, created only where missing. |
| **Batched insert** | Writing many rows in one database transaction (every 500 ms or 500 rows) instead of one at a time. |
| **Bias bar** | The strip along the top of the price chart (and of a trade's chart): the bias at each minute close, red for Bearish, grey for Neutral, green for Bullish, deeper the larger the bias, its number stamped where it has moved 0.10 from the last number stamped. On the price chart each bar shows the latest minute recorded within it. Display only. |
| **Bullion desk** | `bullion:engine/desk.py:BullionDesk`: bullion bias, signals and paper trades together, on the MCX clock and bullion liveness. |
| **Bullion tracker** | `bullion:market/tracker.py:BullionTracker`: keeps the latest bullion ticks, the day range, the last bullion tick time and its own candle builder (900 minutes, since MCX runs to 23:30). Kept apart from the shared candle builder, which drives the bias engine, and from the tick store, so evening MCX ticks never stretch a replay. |
| **Bundle** | An app built to run outside the repository: `dist/<app>/`, from `scripts/build.sh <app>` (`make build APP=…`). Code only: the app's wheels and its packages', its page, the default config files it reads, a `pyproject.toml` pinned to `backend/uv.lock`, and `dist/<app>/run.sh`, which runs it with the home folder as its state. A newer bundle replaces the folder; the home keeps the data and edited config. |
| **Candle builder** | The component that turns ticks into 1-minute candles and calls its close listeners on each minute boundary. The index builder drives the bias engine; bullion has its own (in the bullion tracker). |
| **Capability** | A protocol in `core:connections/sources.py` that a connection serves in core's own types: the day's instruments, candles, quotes, an option chain's snapshot, headlines, the login state. Markets call these, never a broker's URL or token. |
| **Chain state** | The in-memory option chain for one index, with derived values (ATM, PCR, OI changes, max pain) kept up to date per tick. |
| **Chart interval** | The bar size the price chart is drawn at: 10 s, 30 s, 1 m or 5 m, chosen in the narrow column beside the chart. Display only: the market view, signals and paper trades always use 1-minute closes. The lines and net volume are worked out on the chosen bars (periods count bars). |
| **Coalescing** | When several updates arrive within one throttle window, sending only the latest state rather than every intermediate one. |
| **Config drawer** | The panel Admin → Config opens on the right of the screen, with three tabs: Parameters (every typed value with its explanation and limits), Factors (the factor switches with a one-line explanation each) and Versions (the versions that changed this app's sections, or every one with Show all; the one in force marked, Revert). Closes from its header, the Close button, the backdrop or Escape. |
| **Config version** | One saved parameter set: a number (1, 2, 3, …), a tag typed by the trader and the values, by section. The highest is in force; versions are never changed or removed. Each signal records the version it fired under. |
| **Connection** | One broker connection (`core:connections/connector.py:Connection`): its login, one stream at a time and its capabilities. One per installed connector (`upstox:connection.py`, `ctrader:connection.py`, `coinbase:connection.py`), found through the `tradedisha.connectors` entry points. |
| **Connection hub** | `core:connections/hub.py:ConnectionHub`, the session's view of the connections: binds each role to one, counts the keys each market wants on each (a key two markets want is subscribed once), pumps every stream onto the tick bus and reports health per connection, including `limited`. |
| **Connection limit** | Upstox allows two market-data sockets per account; a third is refused (HTTP 403). The feed's health then reads `limited` and the Feed pill's tooltip says so. |
| **Connector** | A package that talks to a broker (`upstox`, `ctrader`, `coinbase`). It declares a `ConnectorDeclaration` in the `tradedisha.connectors` entry points and opens one connection; markets never import it. `core:tests/test_no_orders.py` scans every installed connector for a trading call. |
| **Core** | The `core` package: what every app runs, whatever its markets (the session and tick bus, candles, the bias and signal foundations, the seam to the paper trades, the database, the API and WebSocket hub, logs and latency). It imports no market, connector or feature. |
| **Degraded mode** | NSE market is live but auth is missing/expired or the index feed is silent (see Index liveness). Last-known data is shown greyed; bias still computed but greyed; no new signals; paper-trade entry and manual close refused; target/stop checked again from the first tick after the feed returns (`after_gap`); the square-off timer still fires at the last known price (`stale`). |
| **Display only** | Shown to the trader but never an input to the index bias, signals or paper trades: the headlines (not stored either), the index details and sector indices, the net-volume histogram on the index tabs, and SENSEX on the rates strip. Bullion is not display only: it has its own pipeline (see Bullion desk). |
| **DTO (data transfer object)** | A typed structure that defines the shape of data crossing a boundary (API request/response, websocket frame). Pydantic models in `core:api/schemas.py` and the routers; mirrored by hand in `frontend/src/core/api/types.ts` and each module's and connector's `types.ts` (both sides change together). |
| **Evaluation offset** | `bullion.eval_offset_seconds`: how long after a minute close the bullion bias and signals run, so they never run at the same instant as the index engines. |
| **Event bus** | `core:events.py:EventBus`, the in-process publish/subscribe used for low-rate state changes only: feed health, auth, strike-window change, parameters changed, headlines changed. The per-tick and per-minute data (candles, bias, signals, trades) goes through callback lists on the `Session` and its market parts instead. |
| **Event kind** | One kind of `feed_events` row as the package that writes it declares it (`core:store/feed_events.py:EventKind`): its label in the Logs drawer, whether it is a problem, and, for a gap's start and end, the market whose feed went silent. |
| **Event-loop lag** | How late asyncio runs a task compared to when it was due. Sampled every 100 ms; a sign the hot path is blocked. |
| **Evidence info** | Where one evidence row's data comes from: the instrument and feed, the market's hours, the first and last minute of data the reading had and its last tick. Stored in each breakdown as `info` (absent before 10/12/2026) and shown by the info icon in the Evidence panel. |
| **Factor switch** | A parameter (`nse.factors.pcr`, `bullion.factors.gold.peer_metal` and so on) turning one factor of one index's or metal's bias on or off. Off: the factor is shown in the Evidence panel but carries no weight, from the next minute close. Flipped in the Factors tab of the Config drawer, each flip its own version tagged `Factor NIFTY.pcr: off`; the Evidence panel shows it read only; every stored breakdown marks each factor `enabled`. |
| **Fan-out** | Delivering each tick to several consumers (candle builder, chain state, paper manager, tick store) one after another from the tick bus. |
| **Fast move** | A top-bar ticker whose price has moved at least a set share in the last five minutes: 0.20 % for NIFTY spot and future, 0.25 % for gold, 0.40 % for silver, against the close of the 1-minute candle that ended five minutes ago (`price_ago`; none after a gap). Shown as a chip, `▲ +0.42% · 5m`, solid with a double arrow from twice the threshold. Display only; the thresholds are frontend constants, not parameters. |
| **FastAPI** | The Python web framework used for REST and websocket endpoints. |
| **Fault injection** | Deliberately dropping or delaying replayed ticks to test reconnect and degraded-mode behaviour. |
| **Feature package** | A module an app lists that is no market: no clock, part or hours (`AppDeclaration.features`). `trade`, the paper trades, the bank and the hints, is the one there is; core and the markets never import it (spec §2.2, §8). |
| **Frame (websocket)** | One JSON message from backend to browser: `{type, ts, t_src, t_in, t_out, t_mkt, payload}`; `t_mkt` is the market clock (in replay, the recorded day's), `ts` the wall clock. |
| **Frontend module / connector** | The page's half of a market package or a connector: `frontend/src/modules/<market>/module.ts` (a `FrontendModule`: what the market adds to the page, its store and the frames it handles; the feature `modules/trade` has one too) and `frontend/src/connectors/<name>/index.ts` (a `FrontendConnector`). An app's file in `frontend/src/apps/` (an `AppDefinition`) lists the ones its page loads. |
| **`HeadlineOut` / `NewsOut`** | The headlines as sent to the browser in `hello` and the `news` frame. `NewsOut`: `status` (`needs_login`, `loading`, `ok`, `error`), `error` (why the last fetch failed, or null), `fetched_at` (epoch ms of the last successful fetch), `items` (newest first), `stock_indices` (each listed symbol's indices, which colour its chip). `HeadlineOut`: `heading`, `summary` (or null), `link` (the article, or null), `published_ts` (epoch ms), `symbols` (the listed stocks it was attached to). |
| **`hello` frame** | The first websocket frame after connect, containing a full snapshot of current state so the client needs no event replay. |
| **Home folder** | Where a machine keeps the app's state: `.env` and `.env.<app>`, `config/`, `data/`. `TRADEDISHA_HOME`, set in the real environment; the repository in development. Relative paths in the settings are its. |
| **Hop** | One leg of the data path used for latency measurement: exchange → ingest, ingest → sent, sent → received, received → painted. Each market and connector declares its own (`latency_hops`): NSE's plain, MCX's, cTrader's spot prices' and the open share's suffixed `_mcx`, `_spot` and `_shares`; an app keeps only its own. |
| **Hot path** | The code executed for every tick. Must never block; anything slow is moved off it. |
| **Hover card** | A read-only preview under a top-bar button (Trade: every open trade with its live P&L), opening after about a quarter of a second of hovering or on keyboard focus; the click still does the button's own thing. |
| **Hypothesis** | A Python property-based testing library; used to assert indicator scores stay within bounds for any input. |
| **Import-linter** | A tool that enforces which Python packages may import which. Named in the original plan; **not used**. Between packages the layering is checked by `core:tests/test_boundaries.py`; within one it is kept by convention. |
| **Incremental computation** | Updating a running value (EMA, rolling sum, chain totals) from the latest input rather than recomputing over the whole window. |
| **Index liveness** | Whether the index feed is delivering: connected, and an index-side tick (the indices and their chains, the market-wide keys including SENSEX) within `feed_live_max_tick_age_ms`. The other markets' ticks on the same socket (bullion's, the shares') do not count, so gold ticking never hides an index outage. `NseMarket.live()`, read through `Session.feed_live()` in the full and NSE apps. |
| **Ingest timestamp (`t_in`)** | When the backend received a tick. Start of the latency budget TradeDisha controls. |
| **Last-owner rule** | A side-market tick in `bullion_ticks` is deleted only when every market that owns its key that day has pruned past it (each owner's tick store has a prune mark at or past the day), so pruning one market's ticks never takes another's. |
| **Latency budget** | Agreed maximum time per hop at the 95th percentile, measured from arrival at the app (not from the exchange timestamp; the broker→app hop is shown separately). Total ingest → painted under 250 ms; minute close detected → signal painted under 100 ms. |
| **lightweight-charts** | TradingView's open-source canvas charting library, used for the candlestick chart. |
| **Market clock** | The single source of "what time is it and what is the market status?" for the whole backend. Reads the wall clock in live mode and the replayed tick timestamps in replay mode, so replays behave exactly as the live session did. No other code reads the system clock directly. Each exchange's hours and holidays have a clock of their own on the one time source: NSE's, the shares' and `mcx_clock` for MCX. The app's first market gives the app clock, so in the bullion app it is MCX's. |
| **Market module** | A market package's `AppModule` (`core:modules.py`; `nse:module.py`, `shares:module.py`, `bullion:module.py`, `macro:module.py`), found through the `tradedisha.modules` entry points: its routers, websocket frames, signal part, quotes and market part. |
| **Market package** | A package that is one market (`macro`, `nse`, `shares`, `bullion`): its instruments, trackers, indicators, engines, tables, routes and page module (`shares` has no indicators or engines, as it has no signals). It declares a market module, may read macro's view, and never imports a connector or another market. |
| **Market part** | A market's share of the running session (`core:modules.py:MarketPart`; `NseMarket`, `BullionMarket`, `MacroMarket`): it loads the market's instruments and engines, puts its consumers on the tick bus, says which keys it wants, and answers for its own liveness, gaps, paper trades and health. Reached with `NseMarket.of(session)` and the like. |
| **Migration** | A numbered SQL file that changes the database schema (`store/migrations/NNN_*.sql` in the package that owns the tables); each package's are applied in order at startup, core's first, and recorded in `schema_versions`. |
| **Minute close detected** | The moment the candle builder closes a 1-minute candle: the first tick of the next minute, or a 2-second wall-clock fallback when ticks are sparse. The 100 ms signal latency budget starts here; the detection delay itself is reported separately. |
| **mypy (strict)** | Python static type checker run with all strictness flags. |
| **News service** | `core:market/news.py:NewsService`: polls the exchange connection (Upstox) for headlines every `core.news.poll_seconds` (a config parameter, default 900, edited in the app) while the login is valid and publishes `NewsChanged` when the list or its status changes. Runs apart from the `Session`, so it never holds up the feed. The stocks come from `config/core/news-stocks.txt` (at most 30, one call). |
| **orjson** | A fast JSON library. Named in the original plan; **not used** (frames are serialised with the standard library via pydantic). |
| **p50 / p95 / p99** | Percentiles: the value below which 50 %, 95 %, 99 % of samples fall. Latency targets are stated at p95. |
| **Parameter section** | One module's part of the parameters (`ParamSection`): `core` (news), `nse` (NIFTY's groups), `shares` (the orders' times), `bullion` (the metals') and `trade` (hints, settlement, charges, bank). Each has its own model, guide, seed file (`config/<section>/params.toml`) and factor scopes; an app reads core's and its modules', and keeps the others as stored. |
| **Parameter set** | The validated, typed form of the tunable values that shape a signal, as held in the config version in force. |
| **Pre-commit** | Git hook runner that executes ruff, ruff format, mypy, ESLint, Prettier and tsc over the whole project before each commit. Tests are not run by it (`make check` runs them). |
| **Prune mark** | How far a tick store's prune has let go: ticks up to and including its day (`prune_marks`, one per store, never moved back). |
| **Prune (ticks)** | Deleting raw tick rows up to and including a date the trader chooses, from the Storage pane (Admin → Storage), after a preview and confirmation. Candles, chain minutes, bias, signals, and paper trades are never pruned. Nothing is pruned automatically. |
| **Pure function** | A function whose output depends only on its inputs and which has no side effects. All indicator and signal maths is written this way so it is trivially testable. |
| **Pydantic** | Python library for typed, validated data models; used for settings, the parameter set, DTOs, and boundary objects. |
| **Quotes (strip quotes)** | The market-wide rates the rates strip needs that no other view carries, SENSEX and the world prices of gold and silver, spot and futures: `GET /api/quotes`, `quotes` in `hello` and a throttled `quotes` frame. |
| **Rates strip** | The strip under the top bar on every page: NIFTY and SENSEX, then gold's prices and then silver's, each metal in the order MCX, future, spot (GOLD, Coinbase's XAUUSD-F, cTrader's XAUUSD), each with its price and day change %; the futures and spot prices show once priced. The metals and spot have a dot: green live, amber slow, red not updating, a grey ring while the market is shut. Clicking an Indian rate opens its tab; SENSEX and the spot prices have none. Gold's and silver's prices stand on a gold and a silver ground, and the ▾ at the head of each group (indices, gold, silver) hides it down to its name. Hiding an exchange's tabs takes its rates off the strip. |
| **Repository (data access)** | A thin module that owns the SQL for one table or aggregate. |
| **REST** | The HTTP request/response API (`/api/...`) used for snapshots, history, and all mutations. |
| **Revert (config)** | Putting an old config version's values back in force by saving them as a new version: the app's own markets' sections, and the shared ones (news, hints, settlement, the charges, the shares' too, and the bank) only when asked. |
| **Role** | What a market asks a connection for: `exchange_feed` (NSE, MCX and NCD keys), `spot_metals` (XAUUSD, XAGUSD) or `metal_futures` (the world's gold and silver futures). The setting of the same name says which connector each is bound to. |
| **ruff** | Python linter and formatter. |
| **Schema versions** | `schema_versions`: each package's applied migration number, so each package's SQL files are applied on their own and an app opens the database with only its packages' tables. |
| **Session (runtime)** | `core:market/session.py:Session`: one trading day's runtime. It owns the connection hub, the tick bus, prices, recording, chart bars and gap repair, and drives the app's market parts in order. A login on a later day replaces it. |
| **Settings (process)** | Values that need a restart, as `TRADEDISHA_<NAME>`: each package's own model on `CoreSettings` (`core:config.py`), composed into one object per app (`core:appsettings.py`). Not the tunable parameters. |
| **SQLAlchemy Core** | An SQL-expression library. Named in the original plan; **not used**: the backend talks to SQLite with the standard `sqlite3` module. |
| **SQLite (WAL mode)** | The embedded database file holding all persisted data. Write-Ahead Logging mode lets reads proceed while the writer task commits. |
| **Standby mode** | NSE closed or holiday: no index ticks expected, last-known state shown under an amber "NSE market closed" (or holiday) banner, and a quiet index feed is not an outage. On the live feed the socket stays connected for MCX bullion until it closes. |
| **Stand-in** | `core:connections/stand_in.py:StandIn`: the replay or synthetic stream standing in for the exchange feed; it plays once and needs no login. |
| **Static settings** | Values that need a restart and are not about the algorithm (credentials, paths, indices, market hours). From `.env`. Distinct from the parameter set. |
| **Store (frontend)** | A client-side state container (Zustand) holding live data per index; updated from websocket frames and rendered once per animation frame. |
| **Tab tickers** | The open tab's prices in the top bar, beside the status: NIFTY spot and future on the NSE tab; on an MCX tab the contract, its metal's world future (XAUUSD-F or XAGUSD-F) and its spot price (XAGUSD for SILVER and SILVERM, XAUUSD for GOLD and GOLDM); on the Shares tab the open share (no fast-move chip). Each shows its price, day change, a ring and `DAY HIGH` / `DAY LOW` badge while it touches the day's high or low (held 15 s after), and a fast-move chip. A world price's day is the spot market's: 18:00 to 17:00 New York (04:30 to 03:30 IST on US standard time, 03:30 to 02:30 IST on daylight time). Display only. |
| **Tabs (NSE, Shares, MCX)** | The dashboard's tabs in groups: NSE has NIFTY, Shares one tab for them all ("NSE shares"), MCX has GOLD, GOLDM, SILVER and SILVERM (`core/lib/tabs.ts`). A group shows while it has data. Each group's label is a switch that hides or shows its tabs and its rates on the rates strip (display only; the world prices always stay); the last group showing cannot be hidden. |
| **TanStack Query / Virtual** | React libraries for server-state caching and for rendering only visible table rows. Named in the original plan; **not used** (plain `fetch` in `core/api/client.ts`; the 21-row chain needs no virtualisation). |
| **testmon** | pytest-testmon, a development tool: it records which functions each backend test runs (`backend/.testmondata`, on this machine only), so `make test` runs only the tests of the code that changed. `testsupport:affected.py` adds the tests a changed definition or document reaches (spec §29.1). |
| **Throttle (leading-edge)** | The minimum gap between pushes on one websocket channel per index (50 ms for ticks, 500 ms for chain). The first update after a quiet gap goes out immediately; later ones wait for the gap, and only the latest state is sent. |
| **Tick bus** | `core:feed/bus.py:TickBus`: a synchronous fan-out that hands each tick to every subscriber in turn (session, chain, flow, outcomes, paper trades, the shares' and bullion's trackers, bullion's desk). Subscribers must not block. |
| **Tick owner** | A market that needs a key's ticks on a day, recorded in `tick_owners` as a side-market tick is written (from the hub's owners of the key). A row goes only when every owner's store has let go of its day ("the last owner lets go"). Ticks recorded before owners were have owners by segment: every MCX key counts as both macro's and bullion's. |
| **Tick store** | One market's share of a tick table, listed and pruned in the Storage pane (`AppModule.tick_stores`, `core:store/owners.py:TickStoreKind`): "NSE ticks" (nse, all of `ticks`), "MCX bullion ticks" and "Spot ticks" (bullion), "Macro ticks" (macro), "Share ticks" (shares, all of `share_ticks`). An app lists only its own markets' stores. |
| **`TickStore`** | The writer that batches ticks into SQLite (`core:store/ticks.py`): index ticks into `ticks`, bullion ticks into `bullion_ticks`, the shares' into `share_ticks`. Flushed twice a second; not used in replay. |
| **uv** | The Python package and environment manager used for the backend. No pip, poetry, or conda. |
| **uvicorn / uvloop** | The ASGI server that runs FastAPI, and the faster event-loop implementation it is configured to use. |
| **Vite** | The frontend build tool and dev server. |
| **Zustand** | A small React state-management library used for the live per-index stores. |

---

## 7. Database tables (quick reference)

Each table belongs to the package that creates it, in its `<package>:store/migrations/`;
an app's database has the tables of its own packages (a database the bullion app made
has no NSE tables until the full or NSE app opens it).

The database is two files (spec §9.1). **The books** (the file `TRADEDISHA_DB_PATH` names) hold
every table below but the recorded ones; they are backed up daily (spec §9.3). **The recorded
file** beside it (`<name>.recorded.sqlite`) holds what came off the feed and what was worked
out or fetched from it: `ticks`, `bullion_ticks`, `share_ticks`, `candles_1m`, `chain_minutes`,
`bias_minutes`, `option_contracts`, `option_candles`, `option_charts`, `expiry_closes`, `gift_nifty`,
`institution_days`, `market_days`, `tick_owners`, `prune_marks`, `feed_events` and
`latency_samples`.

**The day files** (spec §9.4). `ticks`, `bullion_ticks`, `share_ticks` and `bias_minutes` hold in
SQLite only the day being recorded and any day not yet moved. Each finished day is **moved**
into a **day file**, `<name>.days/<table>/<YYYY-MM-DD>.parquet` beside the database: the table's
columns under the same names, the rows ordered by key and time, and for ticks `seq`, the row's
rowid in SQLite (of ticks at one moment, the order they came in). A **moved day** is read from
its file through DuckDB by the same readers. They are not backed up.

| Table | Owner | One row is |
|---|---|---|
| `schema_versions` | core | one package's applied migration number (`core`, `nse`, `shares`, `upstox`, `ctrader`, `trade`); `PRAGMA user_version` stays at 18, the legacy chain's last |
| `sessions` | upstox | one Upstox login (token, obtained, expires); a logout deletes every row |
| `upstox_login` | upstox | the only row: the login chosen in Admin → Upstox (`daily` or `analytics`) and the Analytics Token saved there (when, to when, and whether Upstox refused it); no row means the Analytics Token, with none saved yet |
| `ctrader_credentials` | ctrader | one save, refresh or forget of cTrader's credentials (client id and secret, blank when `.env`'s; access and refresh tokens; expiry; when; which); the latest is in force, and the rows before it are blanked of their secret and tokens |
| `ticks` | nse | one tick for one instrument |
| `candles_1m` | core | one 1-minute candle for one instrument, with its buyer- and seller-initiated volume where known |
| `chain_minutes` | nse | one strike of one index at one minute close (CE and PE values; IV a fraction, as in `ticks`) |
| `bias_minutes` | core | one index's or metal's bias and evidence at one minute close |
| `signals` | core | one signal (index or bullion) with its evidence, final status and the config version it fired under; `shadow` and `above_ceiling` mark those recorded for comparison only |
| `market_days` | core | one day one exchange (NSE or MCX) is shut or keeps other hours, as the broker lists it; and, as `BANKS`, one day the banks are shut, which moves the shares' settlement |
| `signal_outcomes` | nse | what one index signal's option did next: result, best/worst price, spot moves; and the option's IV and greeks as the signal fired |
| `disclaimer_acceptances` | core | one day the disclaimer was accepted: when, in which app, on the page (`web`) or by the command (`cli`), the wording, and by which user where people sign in. Rows are only added |
| `users` | core | one person who may sign in: the name, the authenticator key, when added, when last signed in. Once removed, the row stays without its key |
| `users_seeded` | core | one authenticator key already taken from the settings, by its hash |
| `user_sessions` | core | one browser signed in, by the hash of its cookie: whose, since when and until when |
| `config_versions` | core | one saved set of tunable parameters, numbered and tagged |
| `paper_trades` | core | one paper trade from open to close, including exit fill quality, the margin it holds, what it moved in the bank and when, whether the paper bank funded it, whether its levels were changed, its hint, best price and first exit hint, the charge rates it opened with (none on a trade from before them), and whether it is intraday or carried. A trade opened by hand has `signal_id = 'manual'`, and its `signal_entry` is the price the ticket showed |
| `paper_trade_hints` | core | one change of a paper trade's hint: the time, Book profit / Cut loss / Hold, the reason and the price then |
| `paper_trade_levels` | core | one set of target and stop a paper trade has had: the ones it opened with (`entry`), then each change (`edit`), with the time and the price then |
| `paper_trade_marks` | trade | one evening's settlement of a carried future: the closing price, the P&L there, what was paid, what arrives and when, and the change in its margin |
| `paper_orders` | trade | one paper order for shares: what it asks for, its state, what has filled, its charges so far, the money kept free for it and the rates it was placed with; `short` when it opens or closes a short sale, `pledge` when it carries the day's pledge fee, `entered` 0 while it waits for its day's opening auction, and why it lapsed (`note`) |
| `paper_fills` | trade | one part of such an order that filled: when, at what price, how many |
| `share_lots` | trade | shares bought at one price by one order, and, once sold, when, for how much and why; a part sale splits the row; `event_id` is the bonus that gave them; of a `short` one the sale comes first; one with a loan has what is `borrowed`, the `interest` so far, the evening its margin was last worked out (`marked`) and the day a margin call must be met by (`call_due`) |
| `share_levels` | trade | the target and the stop on what is held of one share in one product, and the market day each was last set (`target_day`, `stop_day`), so that a split listed late divides only those from before its ex-date |
| `share_events` | trade | one company event on a share held, or a correction by hand: its ex-date, what it does, whether it is coming, done or waits for the trader, the shares and money it brought and the tax held back |
| `share_portfolio_days` | trade | one evening of the shares kept from day to day: what those held at the close were worth and cost, what was borrowed, the day's purchases, sales, dividends and realised profit, and the index's close (spec §8.18) |
| `bank_moves` | trade | what one fill for shares, one company event, or a day, an evening or the end of a loan moved in the paper bank: cash at once, margin, and what arrives, when, and how much of it can be spent before |
| `bank_ledger` | core | one paper bank cash move: the opening deposit, a deposit or a withdrawal |
| `bullion_ticks` | core | one bullion (MCX) tick: the `ticks` columns plus the feed's day open, high and low; also the side markets' ticks (currency futures, MCX crude, and `CT|<symbol>`: each cTrader spot event, the mid of bid and ask; `CB|<contract>`: each Coinbase futures quote, the same; some recorded days also hold `US|<symbol>` ticks, which nothing reads) |
| `share_ticks` | shares | one tick of one share on the list: price, volume, average price, pending quantities, and the five levels of its book packed in `depth`; the previous close and the day's open, high and low only when they change; during an auction what it would trade (`iep`, `ieq`) and its reference price (`ref_price`) |
| `share_picks` | shares | one share added before there were watchlists: its key, symbol and when; read no more |
| `share_watchlists` | shares | one of the trader's watchlists: its name and its place among them |
| `share_watchlist_shares` | shares | one share on one watchlist: its symbol, the key it had when added, and its place |
| `share_days` | shares | one day of one listed share as the broker gave it: open, high, low, close and volume; a year is kept |
| `gift_nifty` | nse | one NSE trading day's GIFT Nifty reading: its close before the previous 15:30 and before 09:15 |
| `institution_days` | nse | what FIIs or DIIs bought and sold in one segment on one day: index futures in contracts, shares in ₹ crore |
| `option_contracts` | nse | one option contract of an expiry week's chart, or the index on it (side `IDX`), and the day its candles are stored whole to |
| `option_candles` | nse | one minute of one such contract: open, high, low, close, volume |
| `option_charts` | nse | one expiry's chart: its first day, its ten strikes and when it was last fetched |
| `expiry_closes` | nse | one option as a past expiry closed: last price and OI, the day's first price, the day before's OI, build-up. Only for a day the app did not record to the end, fetched from the broker once |
| `tick_owners` | core | one market that needs a side-market key's ticks on an IST day (day, key, market); `bullion_ticks` only, since `ticks` is nse's alone and `share_ticks` shares' |
| `prune_marks` | core | how far one tick store's prune has let go (store id, until_day) |
| `feed_events` | core | one operational event (session start, disconnect, gap, bullion gap, re-centre, backfill, ticks pruned), with the package that wrote it (`source`) and the app (NULL before the split) |
| `latency_samples` | core | one hop's latency percentiles for one minute, with the app that measured it (NULL before the split); `hop` is `src_to_in`, `in_to_out`, `out_to_recv`, `recv_to_paint` (NSE), the same with `_mcx`, `_spot` or `_shares` for MCX, cTrader's spot prices and the open share (`_us` in rows from before the US ETFs were dropped), `bullion_eval_lag` (an MCX minute close to its bullion evaluation: the offset, about 10,000 ms, plus any delay; not budgeted), `loop_lag` |

---

## 8. Abbreviations

| Abbrev. | Expansion |
|---|---|
| ATM | at the money |
| ATP | average traded price |
| ATR | average true range: the average 1-minute range, gaps included (supertrend, and ATR levels) |
| CE / PE | call European / put European (NSE option suffixes) |
| CTT | Commodity Transaction Tax |
| DII | Domestic Institutional Investors |
| EMA | exponential moving average |
| FII | Foreign Institutional Investors |
| F&O | futures and options |
| GST | Goods and Services Tax (on brokerage and the fees) |
| ISIN | International Securities Identification Number |
| IST | Indian Standard Time |
| ITM / OTM | in / out of the money |
| IV | implied volatility |
| LTP | last traded price |
| MCX | Multi Commodity Exchange of India |
| MTF | margin trading facility: shares bought to keep with the broker's loan |
| NSE / BSE | National / Bombay Stock Exchange |
| OHLCV | open, high, low, close, volume |
| OI | open interest |
| PCR | put-call ratio |
| P&L | profit and loss |
| ROC | rate of change |
| SEBI | Securities and Exchange Board of India, the regulator |
| STT | Securities Transaction Tax |
| TBQ / TSQ | total buy / sell quantity |
| TTL | time to live |
| VWAP | volume-weighted average price |
| WS | websocket |
