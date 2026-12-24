# TradeDisha — Enhancements

The companion to [intent.md](intent.md): every improvement asked for after release
1.0.0, as it was asked, with what was decided, by whom and when, and where it was built.
The design is in [spec.md](spec.md) and the milestones in [plan.md](plan.md).

From time to time the owner compacts by hand: the enhancements are merged into intent.md
as if they had always been requirements, and the merged items are taken out of this file.
Until an item is merged, intent.md and this file together are the requirements. Wording
below such as "since", "now" or "superseded" is as of the request.

**Merged into intent.md and removed from here:** items 1 to 85 and 87 to 92. Their full
text, with the owner's decisions and the builder's calls, is in git:

| Items | Merged on | Read them with |
|---|---|---|
| 1 to 22 | 25/11/2026 | `git show f06ba34:docs/enhancements.md` |
| 23 to 32 | 27/11/2026 | the same |
| 8c, 33 to 47 | 10/12/2026 | the same |
| 48 to 76 | 16/12/2026 | `git show feef431:docs/enhancements.md` |
| 77 (the three apps) | 18/12/2026 | [tdv2.md](tdv2.md), its plan |
| 78 to 85, 87 to 92 | 22/12/2026 | `git show e915199:docs/enhancements.md` |

What each merge changed in the requirements is in plan.md ("Docs baseline", "Milestone
E77.11a" and "Docs compaction"). The numbers carry on, so a reference to an earlier item
(in plan.md or a commit) still names one request. The next is **104**.

## Requests

### 86. Run an app on a cloud server (20/12/2026)

**Asked:** the live app, opened from anywhere, running on a server of the owner's own.

**Decided (by the owner, 20/12/2026):**
- Oracle's cloud (OCI), in Mumbai, on a free account; the owner has a domain.
- The server runs the full app by default, or the NSE or bullion app instead, one at a
  time. It has an Upstox account of its own; the Mac uses another.
- The page is behind one username and password, asked by Caddy in front of the app. No
  social login for now.
- Everything is automated: Terraform for the cloud, scripts for the server, and
  `make deploy` to ship a new version from the Mac.

**Not built.** The plan is [deploy.md](deploy.md), Part 3; its first two parts were items
84 and 85. intent.md names it as planned ("The apps").

### 93. FII and DII activity in NIFTY's macro group (23/12/2026)

**Asked:** how the app could use FII trade data for better signals; then DII as well, with the
activity of both shown in the macro group.

**Decided (by the owner, 23/12/2026):** a vote in the macro group, rather than measuring it first,
a filter on the day's signals, or a panel to read; FIIs and DIIs both.

**The builder's calls:**
- Upstox gives the figures on the login the app has, from 01/04/2026: for FIIs index futures and
  shares, for DIIs shares alone. They come out in the evening, so a day reads the day before.
- FIIs are scored on the day's net buying of index futures, not on their position, which was net
  short on every day there is. DIIs are scored on shares against their own 20-day average, since
  they buy on four days in five. FIIs' shares are shown, not scored: they mirror the DIIs'.
- Both votes start **switched off**: shown with their figures, and scored in the stored evidence,
  without weight. Saved parameter versions have no switch for them, so starting on would have
  changed the signals under a version already in use. Config → Factors turns each on.
- Net buying is read as bullish; each can be turned round (`fade`).

**Found (23/12/2026):** neither foretells the next day. Over 179 days the FII vote's rank
correlation with NIFTY's next session is +0.03 (t 0.5); over 160 days the DIIs' is −0.06
(t −0.7). FIIs' futures buying goes with the same day's move (+0.71), which is over by the time
the figures are out. So both are better left off until a longer record says otherwise.

**Built:** spec §19.6 (the figures) and §20.5 (the votes); signal.md §4.4. The days recorded before
can be replayed with them. Left out: FII stock futures and options, a panel, and bullion.

### 94. "Balance" on the bank statement (23/12/2026)

**Asked:** the bank statement's heading "Free" to read "Balance".

**Built:** the last column of the statement (`BankStatement.tsx`). The figure is the same: cash
less the margin used. The strip above it keeps "Free" and "Free for options".

### 95. The view's name in the browser's tab (23/12/2026)

**Asked:** the browser's tab always says TradeDisha; show the current view with it (NIFTY, silver,
gold, trade, admin and so on).

**The builder's calls:** the app's name first, as asked, then the view: "TradeDisha · SILVER",
"TradeDisha · Trade · Bank statement". An Admin drawer open over the page is named instead of it
("TradeDisha · Admin · Logs"), and closing it brings the page's name back.

**Built:** `core/lib/pageTitle.ts`, spec §11.2.

### 96. Today, first on the Analytics tab (23/12/2026)

**Asked:** where to see today's trades with each one's profit or loss, the day's total and its cash
flow. No one place had them.

**Decided (by the owner, 23/12/2026):** the first section of the Analytics tab, not a tab of its
own.

**The builder's calls:**
- It is above the filters and takes no notice of them: their dates are of entry.
- A trade counts on the day it closed, with its whole result, so one held overnight is on the right
  day. The day's net is the closed trades' and the open ones' so far, each also shown alone.
- The cash has "Arriving later" beside it: option sales and futures gains come the next working day,
  so the cash does not move by the day's profit.
- A date beside the heading shows an earlier day.

**Built:** spec §8.11 (the figures) and §11.2 (the section).

**Found and fixed:** the bank statement filtered up to a day also listed the money that arrived at
the next day's midnight.

### 97. Whether gold and silver prices are live (23/12/2026)

**Asked:** the liveness of the silver and gold prices on the top bar and the price strip.

**Before:** nothing marked an MCX price that had stopped, and a spot price was only dimmed, after
three minutes.

**Decided (by the owner, 23/12/2026):** a price turns amber after 3 seconds (5 was too old), with
the other limits brought down to match: red after 9; spot silver 30 and 90.

**The builder's calls:**
- A dot before each price: green live, amber slow, red not updating, a grey ring while its market
  is shut. It is on GOLD, SILVER, XAUUSD and XAGUSD on the strip, and on an MCX tab's two tickers.
- Each is judged on its own last price, so one that stops shows while the others go on.
- Spot silver has limits of its own, from the ticks of 22 and 23/12/2026: it is quiet for more
  than 3 s about half the time, where the MCX contracts and spot gold seldom are.
- NIFTY and SENSEX have no dot: they were not asked for.

**Built:** spec §11.2 (the liveness dot). The spot price on an MCX tab's card uses the same words;
it used to say "closed" for any old price.

**Checked:** end to end on a replay of 22/12/2026 with prices withheld one at a time, and with both
markets shut. It also showed a real stop: no spot price from cTrader for 100 s from 14:06:29.

### 98. World gold and silver futures, and MCX against the world price (23/12/2026)

**Asked:** cTrader shows spot gold and silver; COMEX futures too, to match MCX's futures.

**Decided (by the owner, 23/12/2026):**
- For comparing price levels, for better signals and to see the contract itself; from a free source.
- cTrader was the first choice, but the account (Spotware's demo) lists no gold or silver futures
  (830 symbols, spot only). So the prices come from **Coinbase**, whose futures quotes are public.
- Coinbase is **added beside cTrader**. Nothing that was there is removed or changed.
- Each metal's prices stand together, in the order **MCX, future, spot**, on the rates strip and
  on the card. (The top bar and the chart's source list follow the same order: the builder's call.)

**Built: MCX against the world price in rupees.** An MCX tab's card says what the world price is in
MCX's unit, with the rupee and the import duty, and how far the contract is above or below it.
Spec §24.3.

**Built: the world futures.** Gold and silver futures from Coinbase's public feed, with no login,
beside the spot prices: `XAUUSD-F` and `XAGUSD-F` on the rates strip and in the top bar, a third
source for an MCX tab's chart, and on the card the future's price and MCX against it in rupees.
Spec §24.4.

**The builder's calls:**
- These are Coinbase Derivatives' own contracts, not COMEX's. On 23/12/2026 their trades matched
  COMEX's prices (median difference 0.00%), where spot sat about 0.4% lower.
- The most traded month is read, chosen again each day, so it rolls by itself. The page calls it
  `XAUUSD-F` whichever month it is; the hover and the card name the contract.
- The price is the middle of the best bid and ask, as for spot.
- The comparisons are shown only: no signal reads them.
- **The vote stays on spot.** `bullion.world_price` (`spot` or `future`) chooses what `world_metal`
  reads. With `future` and no live price the vote has no say; it never falls back to spot unseen.
- The duty is a parameter, `bullion.import_duty_pct`, 15% (10% customs duty and 5% AIDC, by press
  reports since 13/05/2026; for the owner to confirm).
- The rupee trades to 17:00. After that its last rate is used and the card says when it is from.
- With either price over three minutes old the card shows "—", not an old figure.
- Coinbase's data is for the owner's own use; showing it to others needs its permission. To check
  before an app with it is opened to anyone else (item 86).

**Left:** after about five recorded days, compare the vote on spot and on the futures, and decide
`bullion.world_price`.

### 99. The rates strip in groups (23/12/2026)

**Asked:** a gold hue behind gold's prices on the strip and a silver one behind silver's, in
colours that suit the dark and the light theme; and a way to show and hide the NIFTY and SENSEX,
gold and silver groups, as with the futures the strip has to scroll.

**Built:** three groups, each with a ▾ that hides it down to its name and count ("GOLD ▸ 3").
Spec §11.2 (RatesStrip).

**The builder's calls:**
- Each theme has its own two grounds, picked so that the green, red and muted text stay readable.
- The indices have no hue. All three groups may be hidden; the choice is kept in the browser.
- This is apart from the NSE and MCX labels on the tabs, which hide an exchange's tabs as well.

### 100. Code clean-up and one vocabulary (23/12/2026)

**Asked:** a clean-up and small refactoring, comments where they help a reader, and the old terms
(such as Journal) gone, so that the code uses the words of intent.md.

**Built:**
- **Journal** is the trades summary: `trade_stats`, and `GET /api/paper-trades/summary` in place of
  `/api/journal/stats`. The old page address `#journal` is gone; `#bank` opens the statement.
- **Margin used** reads **Margin held** on the Trade page. The build's `flavourGuard` is `appGuard`.
- Enhancement and milestone numbers are out of the comments and test names (some 1,000 of them);
  comments cite the spec instead, and those naming files that have moved are corrected.
- Two help texts in the Config drawer no longer speak of the US ETFs, which are not read any more.
- Unused code and pictures removed, with the page's reading of browser keys it stopped writing in
  November 2026.
- The Upstox and cTrader connections open their socket in one way, as Coinbase's does, where each
  had a second branch for the tests.
- The tests of the expiry week's chart wait for the chart to be drawn; on a busy machine they
  could run ahead of it and fail.

**Left as they are:** signal and bias (intent.md gives both names beside recommendation and market
view), and hint for the trade advice, whose name is in the database, the API and saved settings.

### 101. NIFTY's IV in percent (24/12/2026)

**Asked:** verify the IV feed.

**Found:** the feed is sound. On 24/12/2026 every option of the NIFTY window sent IV, on 99 % of
its ticks and changing every few seconds, within about a point of the IV worked out from the
premiums. But Upstox sends a fraction (0.097 for 9.7 %) and NIFTY's code took it for percent:
- the option chain's IV column read 0.1 on every row;
- `iv_change` was about 100 times too weak (it is switched off, so no bias was affected);
- a delta worked out here, when the feed sends IV but no delta, came out near 0 or 1.

**Built:** ticks and recorded minutes stay as the feed sends them, and what reads NIFTY's IV takes
it in percent, as gold's and silver's already did. The synthetic feed sends a fraction on every
market. Spec §19.2.

**The builder's calls:**
- `iv_change` stays off: switching it on is for a replay with `score` to argue.
- A synthetic day recorded before this holds NIFTY's IV in percent and replays 100 times too high;
  the live recordings do not.

### 102. The greeks: recorded, shown and tried in the signals (24/12/2026)

**Asked:** whether the app gets gamma, theta and vega besides delta; then all three steps:
show them, save them, and use them in the signals. Rho too.

**Found:** Upstox sends all five on every option tick, and the app kept delta only. Checked on the
live socket: theta is ₹ a calendar day, vega ₹ per point of IV, rho ₹ per point of the interest
rate. Gold's and silver's gamma is lost in Upstox's rounding to four decimals.

**Stage 1, record them (built):** on the ticks, in the per-minute option chain, and with each NIFTY
signal's outcome as the signal fired; NIFTY's, gold's and silver's options alike. Spec §19.2.

**Stage 2, show them (built):** an OI / Greeks switch on NIFTY's option chain, remembered in the
browser; one line of delta and daily decay on the signal card; and the raw values in the Data
drawer. Gold's and silver's are not on their panel, as their signals trade futures. The synthetic
feed sends greeks too. Spec §19.2.

**Stage 3, use them (built), both off:** `signal.max_decay_pct`, a limit on how much of its price an
option may stand to lose to time in half an hour, past which no signal fires; and
`signal.level_greeks`, which works target and stop out with gamma and decay as well as delta.
Both are in Config. Spec §21.5.

**Tried by replay (24/12/2026):** NIFTY's live rule over 26 days, one lot a signal, net of ₹60 a
trade: the 22 rebuilt days of 16/11 to 16/12 and the recorded 18, 21, 22 and 23/12.

| | Signals | To 05/12 | After 05/12 | All |
|---|---|---|---|---|
| Both off | 134 | −₹3,749 | +₹8,017 | +₹4,268 |
| Decay limit 1 % | 62 | +₹7,030 | +₹6,414 | +₹13,443 |
| Decay limit 3 % | 75 | +₹6,047 | +₹2,232 | +₹8,279 |
| Decay limit 5 % | 93 | +₹2,670 | +₹1,227 | +₹3,897 |
| Levels with all the greeks | 134 | +₹2,160 | +₹9,157 | +₹11,317 |

- *The decay limit* does better in the first half and worse in the second. It is close to "no
  signals on expiry day": 1 % and 3 % gain on five of the six expiry days (all
  rebuilt), and are ₹7,000 to ₹7,800 worse on the sixth, 22/12, the only one recorded live.
- *The levels* are ahead in both halves, but one day (23/11) gives ₹7,514 of the ₹7,049 gained;
  the other 25 days lose ₹465 between them. On the four recorded days they are ₹696 behind, and
  ₹2,298 behind on the shadow rule's 68 signals.
- A rebuilt day's prices inside a minute are a guess, which matters most to a near target or stop.

**So both stay off**, to be tried again once more expiry days have been recorded live.

**What the record says so far:** of 83 NIFTY signals (10 live, 73 shadow), the 38 on expiry days,
where decay is fastest, did better (24 targets, 10 stops) than the 45 others (8 and 24). A decay
limit would have cut the better ones. The sample is small.

**The builder's calls:**
- The four are stored on a tick only when one of them changes: about 55 MB a day, which goes when
  the ticks are pruned.
- Gamma and decay change what the index points are worth, never the points themselves.
- Where decay would bring the target nearer than the stop, delta's levels stay. The first replay
  had such levels late on expiry day: a target ₹3.85 away with its stop ₹30.20 away.

### 103. Paper trading NSE shares, as an app of its own (24/12/2026)

**Asked:** to trade shares listed on NSE under the rules that apply in real life.

**Decided (by the owner, 24/12/2026):**
- Trades by hand first. Signals for shares come later, as work of their own.
- The F&O stocks (218 on the day) from the start, and any NSE share the owner adds.
- Delivery, intraday buying, intraday short selling and margin funding (MTF); market and limit
  orders.
- Shares is an app of its own, like NIFTY and bullion, and runs with any other: `APP=` takes a list
  with commas (`APP=nse,shares`). `full` is every app, so it is never in a list.
- Every share's data is stored as it arrives. Disk space is dealt with when it runs short.

Every share trade is a paper trade: the rule against real orders stays. intent.md lists delivery and
order-book depth as out of scope for paper trading; this item changes that.

**The stages** (each is in plan.md, Milestone E103):
1. **App lists (built).** `nse,bullion` runs as one app with one page, and is what `full` is.
2. **See shares (built).** List, search, live prices, circuit limits, depth, charts, recording.
3. **Buy and sell (built).** Delivery and intraday buying, limit orders, charges, settlement,
   holdings.
4. **Company events (built).** Dividend, bonus and split; the rest wait for the owner.
5. **Short selling (built),** and the auction for a share that cannot be bought back.
6. **Margin funding (built).** Interest, pledge fees, margin calls, paying a loan off.
7. **Auctions (built).** Orders at night, the opening and closing auctions, and the session at the
   closing price.

**The builder's calls (stage 1):**
- The order typed does not matter: `bullion,nse` is `nse,bullion`, so its files and its log are the
  same ones.
- Files and folders have a dash for the comma: `dist/nse-bullion/`, `.env.nse-bullion`,
  `tradedisha-nse-bullion.log`. A list reads `.env` and its own file, not `.env.nse`.
- `make check` has a gate for the list too, about ten seconds more.

**The builder's calls (stage 2, spec §32):**
- One tab, "NSE shares", holds every share: one open on the left, the list and its search on the
  right. The tab has no Signal, Market view, Open paper trades or Signals today panel.
- Shares listed as funds (ETFs, such as gold and Nifty ones: 370 on the day) are left out: they are
  not shares of a company, and the rules on margin, tax and company events differ.
- An F&O stock is always on the list. One the owner added can be taken off; its recorded days stay.
- The list holds at most 1,200 shares, since one Upstox login takes 1,500 instruments.
- The page gets the list's prices once a second, and every move only for the open share, on a socket
  of its own, so 218 shares do not slow NIFTY's frames.
- The five levels are stored packed, and the previous close and day's range only when they change.
  A tick takes about 200 bytes: about 1.7 GB a day, 35 GB a month, if shares tick as often as NIFTY.
  How often they really do is not known until a live day is recorded.
- The minutes before a late start are fetched only for a share that is opened.

**The builder's calls (stage 3, spec §8.12, §32.5):**
- *Fills.* An order trades only with the five levels shown on the other side. What finds none waits,
  market orders included. A waiting limit order fills at its own price, and also when others trade
  at a worse price than its own; a trade at just its price does not count.
- *Money.* What a waiting order would need is kept free for it. Money from shares that have settled
  can be spent at once; from shares not yet settled, and an intraday profit, it arrives on the next
  settlement day. Bank holidays are kept in `market_days` beside the exchanges' own.
- *Charges.* Shares bought for delivery and sold the same day are charged again as intraday, as on a
  contract note. The depository charge is once a day for each share. The square-off fee is the ₹50
  the other trades pay; Upstox's page gives both ₹50 and ₹75.
- *Selling the day after buying* is allowed. Sources disagree on whether Upstox does.
- *Target and stop* are optional, and sell everything held at the market in place of a waiting sale.
- *The square-off.* An intraday share nobody buys by the close becomes a delivery holding. One
  missed while the app was off is sold at the last price recorded before 15:20, or delivered if
  there is none. The intraday times (15:15 to buy, 15:20 to sell) are parameters.
- *A share held or on order* stays on the list and cannot be taken off.
- *Testing feeds.* The intraday margins are made up on the synthetic feed and in a replay, and a
  replay trades intraday only.
- *The page.* The Trade page has a Shares view, and an app of shares alone opens on it. Each
  purchase counts by itself once sold, in a group of its own in Analytics. The buttons still open
  the ticket when the market is closed, which then says why the order is refused.

**The builder's calls (stage 4, spec §8.13, §32.5):**
- *What Upstox gives.* Asked on 24/12/2026 for four ISINs: about a year of events, Bosch's split and
  bonus of 23/12 among them, under its new ISIN alone. A split due on 08/01/2027 was not listed, so
  an event cannot be counted on beforehand; the shares held are asked about every hour.
- *Money.* A dividend arrives 30 days after the ex-date, since Upstox gives no payment date, and
  cannot be spent before. The 10 % tax is on the whole year's (April to March) once a company has
  paid more than ₹10,000. A part of a share is paid in cash at the last close.
- *Cost.* A split or bonus spreads what the shares cost over all of them, and keeps the purchase
  date. Income tax counts bonus shares as bought for nothing on the day they are given, so only
  their long or short term is counted from then.
- *Bonus shares* can be sold from the second trading day after the ex-date, split shares at once.
- *News that is late.* A share whose price is more than 8 % off its last close, or whose ISIN
  changed, with no event known, waits: no target, stop or sale until the event is known or the owner
  says what happened. The alternative was a stop sold on every split.
- *By hand.* Rights, mergers, demergers, consolidations and whatever is not understood wait for the
  owner, who corrects the holding (shares, cost, cash) or dismisses it. A correction can name
  another share, for one split off, and takes the target and stop off. A split Upstox lists only
  after a correction is not done by itself, as it may be counted in already: it waits for the owner.
- *Profit.* Dividends are a figure apart, "Company events", in the day view and in Analytics, and
  count in the bank's realised profit by their ex-date.

**The builder's calls (stage 5, spec §8.14, §32.5):**
- *The auction's rule.* NSE's and NSE Clearing's own pages did not open on 24/12/2026, so it is from
  others: a search engine's reading of NSE Clearing's page and Kotak's agree on the close-out price
  (the highest price from the sale to the auction, or 20 % above the auction day's settlement
  price), and Zerodha gives the auction on the next trading day and the penalty of 0.05 % and GST.
  Both figures are parameters. Still to be checked against NSE's own text.
- *The price paid* is that close-out price, as a rule the most it can cost: what an auction
  really finds is in no feed the app has. Upstox may add a fee of its own; none was found, so
  none is charged.
- *Kept aside* until then: the last price and 20 %, less what the shares were sold for.
- *One way at a time.* Intraday a share is held or short, never both, as at a broker. A sale of more
  than is held is refused rather than turned into a short one.
- *A holding is not used* to deliver a short nobody sold back, though a broker might.
- *On the page* a sale with nothing held opens as a short one, and says so in its heading; with a
  holding it sells that, and a short is chosen by picking Intraday.
- *Left out:* a split or bonus between the sale and the auction.

**The builder's calls (stage 6, spec §8.15, §32.5):**
- *The terms* are Upstox's own, read on 24/12/2026: its MTF terms and conditions, its charges page
  and its help pages. They give the interest (₹20 a day for each ₹40,000 begun, from the settlement
  of the purchase to that of the sale), the pledge fees, the sale once a loss passes 70 % of the
  margin, and that a sale's money can be used from the settlement day.
- *Days to meet a call.* Upstox names no number of its own, only that shares are sold within five
  working days of the call. The app gives all five; `trade.share_funding.call_days` can give fewer.
- *The margin each evening* is the loss so far and the list's percentage of what the shares are
  worth. The free money in the bank meets a shortfall by itself, as it does for futures.
- *A gain frees nothing.* The margin never goes below the part first put in.
- *The day's last price* is used once the last session is over (stage 7). For a share with a closing
  auction that is the exchange's closing price; for another it is the last trade.
- *Interest on all loans together.* Upstox does not say whether its slabs are counted for each share
  or for the account. The app counts the account's.
- *Sold the same day*, nothing was borrowed and nothing pledged, so it is charged as intraday.
- *Its other plan* (Plus), with slabs of ₹50,000, is not modelled; both figures are parameters.
- *Left out:* the ₹15 crore limit on a position, and a share that leaves the list, which a real
  broker wants closed within days.

**The builder's calls (stage 7, spec §8.16, §32.5):**
- *The times and the rules* are the exchange's, read on 24/12/2026: SEBI's circular of 16/01/2026 on
  the closing auction, NSE's questions and answers on it (in force since 07/12/2026), and the changes
  to the pre-open of 07/09/2026. All of them are parameters (`shares.sessions`).
- *The random end* of an auction's order entry is taken at its earliest moment, so the app never
  takes an order that the exchange might not.
- *A share of the auction.* Market orders and limits better than the price are filled, up to what the
  auction traded. A limit at just the price is not, as its place in the queue is not known. So the
  app fills at most what a real order would have.
- *A market order the opening auction did not fill* becomes a limit at the auction's price, as the
  exchange does, and may then not fill that day.
- *Overnight orders* are taken from 16:00 to 09:00. No current page of Upstox gives its own window;
  older ones say 16:05 to 08:57.
- *A market order that waits* keeps the most it can cost free, as a broker does, so at night a
  purchase needs up to a tenth more than its likely price, or a fifth for a share with wider limits.
- *After the close* only market orders, and only shares to keep, as Zerodha describes it.
- *Checked again in the morning.* What the new day no longer allows lapses with its reason.
- *The feed's own figures* for the closing auction are used as Upstox documents them. The app had
  recorded no share in one when this was built.
- *Left out:* stop orders in an auction (the exchange takes none), and an order's place in the
  queue.

**Put right after a code review (25/12/2026, spec §8.12, §8.13, §8.16):**
- *Fills that were not real.* A night order filled at midnight at the last morning's auction price,
  in an app left running. A limit order filled from volume traded before it was placed, and two
  orders each filled from the same volume.
- *Charges.* When one price filled both a sale and a waiting purchase whose first shares it sold, the
  purchase lost the charges that sale had changed.
- *Target and stop.* Buying more took off the level the new order did not give, and each part filled
  put back a stop moved by hand. Now an order's first part sets only what it gives.
- *A stop past the price paid.* The levels are checked at the limit and at the price the order would
  get, when it is placed and when it is changed. The builder's call: an order whose stop or target an
  auction's price has passed lapses with the reason, rather than being bought and sold at once.
- *The app's own orders.* The square-off and a sale for want of margin can be neither changed nor
  withdrawn; an order at a target or a stop can only be withdrawn.
- *The closing auction* takes a limit order changed to a market order.
- *Smaller:* the page heard of no order after one was placed with no page open; a part of a share was
  paid at an older close in an app left running over midnight; on the synthetic feed, shares bought
  after 15:20 were sold at a price from before they were bought.

## Open

### 8b. Chain parameters that are not read

Found in the docs review of 19/11/2026: `chain.strike_window` and
`chain.recenter_strikes` are parameters, so they show in the Parameters tab and can be
saved, but no code reads them. The option chain takes its width and re-centring from the
process settings `TRADEDISHA_STRIKE_WINDOW` and `TRADEDISHA_RECENTER_STRIKES` (defaults 10
and 2, restart needed). Editing them in the app does nothing.

To decide: wire the chain to the parameters (re-centring could take a new value at the
next minute close; the window width changes the subscriptions), or remove them from the
parameter model and `config/nse/params.toml` so the editor stops offering them.

### 47.13. What R means

Raised in the frontend code review of 10/12/2026 (item 47). The trades' analytics
(`modules/trade/lib/tradeStats.ts`) take the risk as `|entry − stop|`. The trade detail
takes it signed by side and shows no R when it is not positive. They agree for every normal
trade and differ only for one whose stop is on the wrong side of its entry (a typed stop, or
a fill past the stop). Which one is meant is the owner's call.

### 84.1. Signals that can no longer be traded

Raised with item 84 (20/12/2026). New signals now run up to the market's close, but a trade
is squared off at the latest ten minutes before its contract stops trading, and none opens
after that. So a NIFTY signal from 15:20 on expiry day, and a bullion signal in MCX's last
ten minutes, is shown but cannot be taken. To decide: leave them, or stop signals when
trades stop (by the cut-off parameters, or by a rule).

### Still to be seen live

Built and tested, but not yet watched in the running app on a live market:

- the full and NSE apps' live figures (item 79): `make bench-attach` in market hours;
- a whole trading day on the Analytics Token, and the 08:45 start (item 85);
- a live start that fetches the holiday lists, and the hourly refresh (item 88);
- Refresh on the expiry week's chart, pressed on the live feed (item 89);
- the morning's fetch of the FII and DII figures (item 93).

## Deferred

### Strike ladder (ATM ±3)

Signals that recommend, and score, options from three strikes in the money to three out
of the money instead of the ATM strike alone. Analysed on 17/11/2026 in
[strike_ladder_analysis.md](strike_ladder_analysis.md) (complexity, performance and data
needs); nothing is built.

### Chart zoom buttons

Zoom-in and zoom-out buttons on the charts. Left for now (decided 13/11/2026).

Notes:
- The chart is `frontend/src/core/components/PriceChart/PriceChart.tsx` (lightweight-charts).
- A "reset" or "fit the day" button alongside is worth considering when this is picked up.

### More evidence for gold and silver

Left for later when US prices were added (09/12/2026, items 17, 40 and 41; the MCX options
on GOLD and SILVER were then built as item 53): daily candles with OI (multi-day
levels, a volatility-sized target and stop); a volatility gauge from GLD and SLV options'
implied volatility to size targets and stops, once bullion signals are scored (the free
options feed is rough); FXE and FXY to widen the US-hours dollar; Alpaca news on the page;
CPER for silver. COMEX's own feed is
paid (CME) and not planned; item 98 reads Coinbase's futures instead.

### Signal alternatives not chosen

From item 6 (13/11/2026), kept for when the shadow scorecard is read: order flow as a
fourth evidence group in the bias (it would still fire only at the minute close, and
averaging dilutes it); tuning persistence and thresholds on the existing inputs (fewer
false signals only by making them later). Also left out then: the 30-level order book.

### NSE gold and silver ETFs

Nippon India's Gold BeES and Silver BeES were shown as rates and taken out "for now"
(item 78, 17/12/2026). They can come back as an NSE display of their own; git keeps their
tracker, removed in Milestone E78.
