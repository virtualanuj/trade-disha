# TradeDisha — Intent and Requirements

This document is the requirements of TradeDisha, version 1: what the trader needs and sees.
The design is in [spec.md](spec.md) and the implementation plan in [plan.md](plan.md).

## Purpose

TradeDisha is a personal trading assistant for NSE index options (NIFTY), MCX gold and
silver futures, and the shares listed on NSE.

While the index and the metals are open it watches them continuously, forms a view on
whether each is turning bullish or bearish, and when that view is strong enough it
recommends a specific trade: an option to buy on the index, or a future to buy or sell on
a metal. Every recommendation comes with the reasons behind it, so the trader can judge it
rather than follow it blindly. Shares have no recommendations: the trader watches them
live, and buys and sells them on paper by their own choice.

The trader places real orders themselves in their broker's app. TradeDisha never places a
real order. It offers paper trading instead, funded by a paper bank account, so the trader
can test the recommendations, and ideas of their own, with virtual money and build a track
record of how well they work.

The markets are kept apart, so that each can be run as an app of its own: the full suite,
the NSE index options alone, NSE's shares alone, gold and silver alone, or several of them
together, on the trader's own computer (see "The apps").

The code is shared under a licence that lets anyone use, change and fork it for personal,
non-commercial purposes, naming its author (see "The licence and the disclaimer").

## Who it is for

A single trader, looking at the app in a web browser through the trading day and the MCX
evening session. The app runs on the trader's own computer, where it asks nobody to sign
in. It is for that trader's own use, and is not a service offered to anyone else. Where
other machines can reach it, each person signs in (see "Signing in").

## What success looks like

- The trader opens the app in the morning and, within a minute, sees the live state of the
  market and a live option chain without needing to look anywhere else.
- When the app recommends a trade, the trader can see in one glance what the
  recommendation is, why it was made, and what entry, target and stop it suggests.
- The trader can paper-trade a recommendation with one click, or open a trade of their own
  choosing by hand, watch it live with advice on whether to hold it, close it when they
  choose, and later open it again to see why it was taken, how it played out on a chart,
  and how it stands beside every other paper trade, with hit rate and profit or loss, and
  every movement of the bank balance.
- The trader can buy and sell NSE's shares on paper under the prices, hours, charges and
  rules that hold in real life, and see at any time what they hold, what it has made, how it
  did beside the index, and the figures a tax return asks for.
- Over weeks of use, the paper trades (filled, charged and paid as a broker would) and the
  scores of the recommendations give an honest answer to the question "are these
  signals worth real money?", and show on which days and at which hours they do well.
- The trader can run one market's app on its own, or a few together, each using only what
  its markets need, and switch between them on the same computer with the whole history
  kept.

## What would make it a failure

- A recommendation whose reasons are hidden or vague.
- Market data that is stale, delayed, scraped, or otherwise not trustworthy, shown as if
  it were live.
- Paper trades that open on their own. A paper trade must only ever start because the
  trader clicked. (An order for shares may fill later than the click, but it is one the
  trader placed.)
- Any path by which the application places a real order, in any app, through any data
  provider.

## Qualities the application must have

These apply to the whole product, not to one feature.

1. **Modern, fast user interface.** A dense, high-contrast trading-terminal look, dark by
   default with a light option. Prices, the option chain, the meter and the chart update
   smoothly and continuously; the page never freezes, flickers, or needs a refresh, and a
   number changing on screen never makes the things beside it jump. The page draws once for
   each refresh of the screen, however many prices arrived meanwhile, and redraws only what
   changed. The dashboard shows first; the rest (the Trade page, the tickets, the panes of
   the menus) is loaded apart, so it holds nothing up and still opens at once. The top bar
   never scrolls sideways: on a narrow window it wraps onto a second line.
2. **Low latency.** A change in the market should be visible on screen within a quarter of
   a second of it reaching the application, and a new recommendation on the index should
   appear within a tenth of a second of the app seeing the minute close. The delay between each data
   provider and the application is outside the app's control, but it is measured and
   shown for each market the app runs (NSE, shares, MCX, the spot prices), so the trader
   always knows how fresh the data is. The app must stay this responsive for a full trading
   day without slowing down: the work a price sets off does not grow as the day goes on. That
   holds after hours in a browser tab left in the background. When the computer wakes from hours
   of sleep the app connects again by itself and is on live prices within a minute. A start
   in the middle of the day does not wait for what is only shown: the chart's finer bars are
   filled in behind it.
3. **Clean, maintainable code.** The code is written so that a competent developer who has
   never seen it can read it, change it, and trust it: small well-named parts, automated
   tests for all the trading logic, consistent style enforced by tools, and no hidden
   behaviour. Each market's logic is separate from every other market's, and code shared
   by the markets is in common parts that belong to none of them. While working, a change
   runs only the tests it needs; the full check runs every test, none twice. A change can be
   tried in the browser within seconds, with nothing built, without touching the app the
   trader uses (see "The live app and its updates"). The repository itself tells a developer,
   and their coding assistant, how to set it up and work on it.
4. **Tunable signal algorithm.** Everything that shapes a recommendation (the weight of
   each kind of evidence, the thresholds, the indicator settings, how targets and stops
   are sized, time cut-offs, and the size and the charges of a paper trade) can be changed
   by the trader in the app, without restarting; the saved values take effect from the next
   minute (see "Configuration").
5. **Honest about its own health.** When something goes wrong (a feed falls silent, a
   login lapses, a provider refuses, a day's data cannot be moved), the app says so on
   screen in plain words, keeps a lasting record the trader can read in the app, and carries
   on with what still works. A step that fails leaves what the app shows agreeing with what
   it has kept, and a request the app refuses says why.
6. **Known cost to run.** What each app needs (processor, memory, disk, network) is
   measured, not guessed, by a benchmark kept with the code and run again after changes. It
   plays the same recorded market through each app, on the trader's computer and in a small
   Linux server's limits, so the apps can be compared and a machine sized. The app's files
   and its larger answers are sent compressed, and the browser keeps the page's files, so a
   slow link costs little.

## Scope

Each part of the product has one home below: what the apps are and how they run (1), what
every app has (2), paper trading and its bank (3), and each market (4 to 6).

### 1. The apps

#### What an app is

- The suite is built as one codebase, from which one build makes an **app**. There are
  four: the full suite, NSE index options only, NSE shares only, and gold and silver only.
- Any of the last three can be run together as one app with one page, by naming them in a
  list (`nse,shares`). The order typed does not matter. The full suite is every market, so
  it is never in a list.
- An app contains only the code of its own markets and of the parts every market uses: the
  gold and silver app carries no index-options code and never runs any. Each app uses only
  the data connections, files and resources its markets need.
- Paper trading (the trades, their bank and the advice on them) is a part of its own, which
  an app can leave out: it then has recommendations and no trades. All four apps have it.
- In an app of several markets, a market after the first that cannot start is left out,
  with the reason in the log, and the others run.
- Each app has its own page, showing only its own markets: their tabs, rates, panels and
  tools. It opens on its first market.
- Each market is tuned by its own settings, so a change for one never moves another, and
  each app's settings tune only its own markets. Settings every market uses (the paper
  bank, the trades' charges and settlement, the trade advice, the headlines, the time at
  which finished days are moved) are shared by the apps on one machine.
- The paper bank of a machine shows every one of its movements in every app. A trade of a
  market the app does not run is shown as a plain line (its date, contract and side, and
  its money like any other line), without its detail or a way to open it.
- Each app needs the broker's login: a read-only token that lasts a year, or a login made
  each day from the browser (see "Operating hours and the broker login").

#### Where an app runs

- An app runs on the trader's own computer and is opened there in the browser.
- An app comes as a folder that is copied onto the machine and started there. The
  machine's history, settings and the lists the trader edits (holidays, US data releases,
  headline stocks) are kept apart from it, in one place on the machine (its home), so
  replacing the folder with another build keeps them.
- Each machine keeps one store of history for the apps run on it. One app runs on a
  machine at a time; the trader may switch between apps there, and each sees that
  machine's whole history. Nothing stops a second app from starting, so keeping to one is
  the trader's part: two at once would record some prices twice and could undo each
  other's settings.
- Apps on different machines run independently, each with its own history. Nothing is
  shared or copied between machines.
- The app does not know where it runs. A way of running it sets the app's settings, may put
  a proxy in front of it, and starts, stops or replaces it; the app never asks which it is,
  and answers at whatever address its page was opened from. Whether it may be stopped is
  asked of the app, which says which of its markets are open, so nothing outside it keeps
  market hours of its own.
- Who can reach the app decides whether people sign in (see "Signing in"). The broker's
  login and the spot-price provider's credentials are required either way.

#### The live app and its updates

The live app is the one the trader uses each day, on the live feed. How it is set up is in
[deploy.md](deploy.md).

- The live app has a home of its own on the computer, apart from the folder the code is
  developed in: its settings and credentials, its history, backups and logs, and the
  releases it has run. Development reads the live app's recordings and never writes to its
  home.
- A service of the computer keeps the live app running: from the login on, and again after
  a crash. The computer does not go to sleep by itself while it runs.
- A **release** puts another build in place of the one that runs, with one restart. It is
  built from committed code only, never from work in progress; the books are backed up
  first; and it keeps the app that runs (full, or one market's) unless another is named. A
  release that does not start is removed, and the one before runs again.
- The app can be rolled back to the release that ran before, but not past a release that
  changed how the history is stored: an app refuses a history made by a later build than
  itself.
- A page left open reloads itself when another build answers, so no page runs against a
  build it was not made for.
- A restart while a market is open is asked about first, naming the open markets. It costs
  about 20 seconds of prices, which the app marks as a gap; a paper trade whose target or
  stop is touched meanwhile fills after the gap.
- **Admin → App** shows which app runs, its markets and connections, its version, the
  build and since when it runs; the updates that wait, each with its title, author and time,
  and an **Upgrade** button; the last five releases with what each brought, and **Roll
  back**; and the changelog. An update is code published to the project's repository that
  the live app lacks; the Admin button is marked while one waits, while it is installed and
  when it failed. An upgrade installs exactly the update the pane showed, forwards only, and
  nothing upgrades by itself. The pane says when an update changes how the history is stored
  and cannot be rolled back, why a button cannot be pressed, and why the last request failed.
  The app itself replaces nothing and runs no command: it leaves the request for the
  computer's updater, and where there is none the pane shows the app and its build alone.
- A change can be tried without the live app: the app run from the code as it stands, in
  a home made for the trial and removed after it, on a page of its own. A trial runs on
  made-up prices, or replays a recorded day (from a chosen time, the hours before it played
  flat out, so the views are as they were), or runs beside the live app on its prices, read
  about a second behind from what that app records. It can take a copy of the live trades,
  bank and settings, as they stood before the day it plays, and never a login. A trial opens
  no connection to a broker and writes nothing to the live app's home.

### 2. Every app

#### Data

- Live prices, open interest and the order book (the quantities waiting to buy and to
  sell, and what has traded) from a reliable, official broker data feed that is free to
  use with a broker account.
- No scraping of websites, no unofficial feeds, no delayed data presented as live.
- Spot gold and silver come from a second official source, a broker's market-data
  connection (cTrader), and the world's gold and silver futures from a third, an exchange's
  public prices (Coinbase), which need no account. Both are used for prices only. The app
  can only ever ask them for market data, never trade through them.
- Market data, the app's own calculations, recommendations, paper trades and the paper
  bank's history are all kept on the machine the app runs on, so past days can be
  reviewed, and replayed, afterwards. MCX and world prices, and the shares', are each
  recorded apart from the NSE index, so neither the evening session nor hundreds of shares
  weigh on a replay of the NSE day.
- What cannot be made again (the trades, the bank, the recommendations and their scores,
  the settings, the users and the logins) is kept in a small file of its own, the books,
  apart from the bulky recorded market data. The recorded data holds no login or key.
- The app backs the books up by itself, on the same machine: at its start and through the
  day, one file for each day, the older days' files removed. A backup that fails is an alert
  in the app until one is good again, and is tried again at the next turn. A command makes
  one at any time. A history kept in one file runs as it is, without backups, until the
  trader divides it with a command; that is an alert too.
- A finished day's recorded prices and market views are moved by the app itself, once a
  day, into a compact file for that day (a day file), about a tenth of the size. Every row
  is compared with the day file before the day is taken out of where it was recorded. A
  moved day is read like any other: by the charts, a replay, the tools, and a settlement
  that falls due on it. The time of the move is a setting, and it never runs in a replay. A
  command moves every finished day at once, with the app stopped.
- A move that fails is tried again every half hour until it succeeds. Meanwhile the Admin
  button carries a number, and **Admin → Ops** says what happened, what to do about it
  (free space on a full disk, for one) and when it is tried again. Such an alert cannot be
  dismissed; it goes when the move succeeds. The pane also tells, as information, of the
  last move that went well and of a day file that did not match.
- When the app starts after a market has opened, it fills in the day's minutes, so the chart
  and the price trend are valid at once rather than after a warm-up. Evidence that compares
  the option chain, open interest or the order flow with minutes before has to gather them
  first, and carries no weight until then. When the feed drops and comes back, the minutes it
  missed are fetched from the provider (a share's when it is opened) and put in place of the
  flat minutes carried through the gap, so the chart and the view read the real market. What
  the app saw and decided during the gap is kept as it was.
- Raw tick data is the bulky part. The trader can delete raw ticks up to and including a
  chosen date from within the app, day files included, and the space goes back to the disk,
  without holding up the live prices meanwhile. An app deletes only its own markets' ticks.
  Ticks that more than one market reads (the near gold and silver futures, read by the
  index's other-market view and by the metals) are kept until every market that reads them
  has let them go, and the app says what is kept and for whom. Everything derived from them
  (minute candles, option-chain history, market views, recommendations, paper trades) is
  always kept.
- Each app keeps a lasting log of its warnings and errors, and a record of every feed
  event (starts, stops, silences, logouts, repairs, days moved), readable in the app. Every
  entry says which app, and which part of it, wrote it.

#### Market view (bias)

- For each index and each metal contract, the app maintains a continuously updated view:
  bullish, neutral, or bearish, with a strength. Shares have none.
- The view is refreshed every minute while that market is open.
- Each kind of evidence contributes a vote and a weight. The trader can see every vote.
  A reading that is not live (a market that is closed, a price that has gone stale)
  carries no weight, and its share goes to the evidence that is live.
- Each piece of evidence says where its data comes from: the instrument and the feed,
  the market's hours, the first and last minute of data the reading had, and its last
  tick.
- Any single piece of evidence can be switched off for one index or metal contract. It is
  still shown, but carries no weight, from the next minute.
- No market's view counts in another's. A small share of a view comes from other markets'
  prices (see "Other markets in the view").
- The model can take on further kinds of evidence. One whose worth is not known starts
  switched off: it is shown and its votes are kept, so that it can be measured before it
  carries any weight.
- How well each piece of evidence predicts can be measured on past data pulled from the
  broker, through the app's own calculations, before any weight is changed on that
  evidence.

#### Recommendations (signals)

- A recommendation states: the market, the exact contract, a suggested entry price, a
  target, a stop, the time it was issued, the configuration version it was made under, and
  a breakdown of the evidence that produced it.
- Targets and stops are sized by default from how far the market has been moving minute
  by minute (its average true range), so a stop sits outside the ordinary noise and the
  target is a set multiple of the stop. Each market can instead use fixed percentages,
  which also apply until the day has enough minutes to measure the range.
- Every target and stop is a price the exchange would take, a multiple of the contract's
  price step (its tick): ₹0.05 for an index option, ₹1 for a gold or silver future. This
  holds as issued, as worked out from the price at the moment, at a paper trade's fill and
  when the trader types them: a typed price between two steps goes to the nearest one and is
  not refused. Rounding never puts a level on the entry itself.
- Each market has a lower and an upper limit on the strength of view that issues a
  recommendation. A view stronger than the upper limit issues none: what it would have
  issued is listed greyed and marked "over limit", and how it turned out is worked out like
  the others', so the evidence keeps building. It cannot be paper-traded.
- A minute the app works out late, catching up after the feed was silent, issues no
  recommendation and ends none as reversed. Its view is still kept, and a waiting
  recommendation still lapses.
- Only one recommendation per index or metal contract is active at a time.
- While a recommendation waits, it shows both the entry, target and stop it was issued
  with and the same levels worked out from the price at the moment, updated every second.
- A recommendation lapses if it is not acted on within a short window, or if the market
  view reverses or weakens back to neutral. One still waiting when the app stops is not on
  offer after the restart, and the history lists it as lapsed.
- If the view is still strong enough when a recommendation ends (taken or lapsed), a fresh
  recommendation is issued at the current price. The trader is never left without a
  current recommendation while the view supports one.
- Open paper trades never block recommendations, in either direction. Whenever a
  recommendation is issued while paper trades are open on that market, it prominently
  shows the key facts of each open trade (which contract, entry price, current profit or
  loss, time held, and the advice on it) so the trader can decide whether to close one
  first.
- Recommendations follow the day of an intraday trade. Each market has a time of day after
  which no recommendation is issued, which the trader sets, and none is issued once the
  market's intraday day is over (see "Paper trading"), so none appears that could not be
  taken intraday. One still on offer at that moment can be taken to carry.
- The day's recommendations, and every earlier day's, can be read before the live feed has
  started.
- How the recommendations turned out is analysed from the recorded days by a command that
  makes every table again, so the next analysis starts from the same numbers. The index and
  the metals are analysed apart and never pooled. The analysis is kept as a document to
  build on ([research.md](research.md), Part 2), and it only recommends: it changes no
  setting.

#### The screen

- **Top bar**, in groups that look different from each other:
  - the app's name, which takes the trader back to the dashboard;
  - a status strip: whether the market on screen is open, with the time, whether the live
    data feed is healthy and how fresh it is, and in a replay the day it plays;
  - the open tab's **tickers**, shown prominently (on the index, its spot level and its
    future; on a metal, the contract, the metal's world future and its spot price; on the
    shares, the one that is open), each with its change. A ticker is marked while it is at
    the day's high or low, held for a few seconds after a touch so it never flickers, and,
    but for a share's, shows a fast move when the price has moved a set share in the last
    five minutes, stronger at twice that share;
  - on the right, the two pages (Dashboard, Trade): Trade with the count of open trades
    and, on hover, every open trade with its live profit or loss and their total; Dashboard
    with a small count of the panels minimised, named on hover;
  - the markets' own menus: **Equity**, in an app with shares (see "NSE shares");
  - the **Admin** menu: Config, Live Feeds, Storage, Logs, Latency, Ops, App, the broker's
    login and, in an app with gold and silver, the spot-price provider's credentials, each a
    pane that opens on the right. The Admin button carries the number of things to do in Ops,
    and a mark while an update of the app waits; beside it, a chip when the broker's yearly
    token or the spot-price provider's token is missing or has expired;
  - light or dark;
  - on its own, the only sign of the daily broker login: a green Logout while the login is
    valid, Login while it is missing or expired, and nothing on the yearly token or when the
    data needs no login;
  - last, where people sign in, the user's name, with Sign out.
- **Rates strip**, under the top bar on every page, in three groups: NIFTY and SENSEX; gold;
  silver. An app has the groups of its own markets, and the shares have none. Each metal's
  prices stand together, in the order MCX contract, world future, spot, the last two once they
  have a price, on a ground of the metal's own colour. Each has its price and change on the
  day. Each group can be hidden down to its name and count, so the strip fits without
  scrolling, and the app remembers the choice. Clicking NIFTY or an MCX price opens its tab;
  SENSEX and the world prices have none.
- **Whether a gold or silver price is live** is marked by a dot before it, on the strip and in
  the top bar: green while it arrives, amber when it is slow, red when it has stopped, a grey
  ring while its market is shut. Each price is judged on its own, so one that stops shows
  while the others go on.
- **Dashboard**, with its tabs grouped by exchange: NSE has NIFTY and Equity, the one tab for
  all the shares; MCX has GOLD, GOLDM, SILVER and SILVERM, where the same panels follow that
  contract. A tab shows only while its data is available. Each exchange's label shows or
  hides its tabs, and its rates on the strip with them (the world prices always stay); the
  app remembers the choice. Hiding is for the screen only: the hidden exchange's data,
  recommendations and trades carry on. The last exchange showing cannot be hidden, and hiding
  the one on screen moves to the first tab still shown. The dashboard shows, for the tab's
  market (the Equity tab has panels of its own, see "NSE shares"):
  - its summary (see each market's section);
  - the active recommendation, if any, with its details, live levels, the lots box, the
    choice of Intraday or Carry and the Paper trade action;
  - the market view: a bearish-to-bullish meter with its strength across the full width,
    with the evidence behind it underneath, each piece showing whether it is switched on
    and where its data comes from;
  - an intraday **chart** with the recommendation markers, and under it each bar's buying
    against selling volume, for display only. The bars can be 10 seconds, 30 seconds,
    1 minute or 5 minutes, with the chart's lines and volumes worked out on the chosen
    bars; one choice for every tab, remembered. The bar in progress moves every few
    seconds and is settled when its time is over; the lines are drawn to the last settled
    bar. A bar along the top shows the market view minute by minute, red, grey or green
    and deeper the stronger, with its number where it moves; on the 1-minute chart,
    hovering a bar shows that minute's view. The chart's controls and legend sit in a
    narrow column beside it, so the chart takes little height. The market view and
    recommendations always work on the minute;
  - the open paper trades with their live profit or loss and advice and the paper bank,
    always on the page, saying so when none are open; each trade's target and stop can be
    changed from here, the trade switched between Intraday and Carry, and its chart opened;
  - the day's recommendations, with what became of each (taken, lapsed or reversed) and, on
    the index, how its option did.
- **Right-hand column**: the market's live panel (the option chain on NIFTY, the MCX options
  on a metal, the list of shares), and below it the latest headlines. A panel minimised there
  goes to a narrow strip on the right edge, with its name written down it, and expands from
  there.
- **Trade** page, as described under "Paper trading".
- **The browser's own tab** names the app and what is on screen: the open tab, the page, or the
  pane that is open.
- **Live Feeds**: the raw ticks as each provider sent them, field by field, each with the
  connection it came on, filtered by group or name, with pause and clear; and the messages the
  page received. Its pane is nearly as wide as the window, and opens in a browser tab of its
  own for more room.
- **Storage**: everything the app has on the disk, in three groups whose lines add up to the
  total (the trader's data: the books, the recorded data, the day files and the backups; the
  app's own files: the program, the logs and the files downloaded from the brokers; and any
  other file in its data folder, by name), with the disk's free space; the recorded ticks of
  each market the app runs, with their days; and an action to delete the chosen markets' raw
  tick data up to and including a chosen date, which first shows how many days and how much
  space will be freed, and what is kept for another market, and asks for confirmation. Other
  files are listed for information and cannot be deleted from the page.
- **Logs**: the app's log, warnings and errors first, searchable and narrowed to one part
  of the app, each entry opening to its full message; and the feed's events in plain
  words, problems first, with each silence shown as one line with its length and whether
  the app was running through it. Both show the app's own entries, or at a switch every
  app's on the machine, each with the app that wrote it.
- **Latency**: for each market the app runs, the delay from a price reaching the app to the
  page painting it, added up against the quarter-second budget, with how it stands; each
  step of the way with its usual and worst figures against its own budget; the provider's
  own delay; and this browser's newest figures. It reads the last minute or the last
  fifteen. A small overlay with the same figures, for watching them while the page is used,
  opens from the page's address.
- **Ops** and **App**, as described under "Data" and "The live app and its updates".
- **Broker login**: the choice between the yearly token and the daily login, the token
  (masked once saved), when it was saved and until about when it lasts, and a test that
  tries the token for prices and for the live feed apart, and saves nothing.
- **Spot-price provider**: its credentials and token, which the trader pastes in and
  refreshes there without a restart, with the secrets masked.
- Everything on screen updates live without the trader refreshing the page. If the page
  loses its connection to the app it says so at once and reconnects by itself; a
  connection that has gone silent without closing is noticed and made again.
- The trader can resize the panels by dragging the borders between them (the main area
  against the right-hand column, the chart's height, the live panel against the
  headlines), and the app remembers the layout. A panel cannot be dragged so small that
  it disappears, and double-clicking a border puts it back.
- Every panel can be minimised to a single line with a short summary, and expanded again
  where it was; a minimised recommendation or open-trades panel opens itself when a
  recommendation arrives or a trade opens. The right-hand column gives its space to the
  main area when both of its panels are minimised. The app remembers all of this.
- The panels of the dashboard can be moved up and down into the order the trader prefers,
  each on its own, and the app remembers the order.
- Each card's details view opens and closes on its own, and each one is remembered.
- A pane with unsaved changes asks before it closes, whichever way it is closed. Escape
  in a box with text leaves the box first.
- **Footer**, on every page of every app but the one to sign in on: the author's name and the
  licence. It cannot be hidden.
- Dates are shown as DD/MM/YYYY everywhere on screen.

#### Configuration

- A wide panel on the right, about two thirds of the screen, opening below the top bar
  and the rates strip so the live prices stay in view. It has three tabs: the values; the
  evidence switches, each with a one-line explanation; and the versions, with the one in
  force marked. It shows the version in force and the minute from which it applies.
- Each value is explained on the lines below its name: what it does, what raising it and
  lowering it do, its default (and that the value in force differs, when it does) and the
  section of the documents that explains it, with the allowed range directly under its
  input box.
- The trader edits the values in the app and saves them under a tag of their own; each
  save is a numbered version, and so is each flip of an evidence switch. An invalid value
  is refused with the reason and the previous values stay. Any earlier version can be
  brought back: that changes the settings of the app's own markets, and those every market
  shares only when the trader ticks a box. The versions list shows those that changed
  something the app uses, or all of them at a box. Every recommendation shows the version it
  was made under, and hovering it shows that version's values.
- The panel closes with a clear button, by clicking outside it, or with Escape.
- A few values apply sooner than the next minute: the width of the index's option chain and
  when it re-centres, from the index's next price; the bank's opening balance, the shares'
  settings and the headlines' interval, at once.

#### Headlines

- The latest headlines from the broker. The broker carries news for individual NSE stocks
  only, not for indices, gold or silver, so the headlines are those of the heaviest NIFTY
  stocks, kept in a list the trader edits by hand.
- Newest first and grouped by day, with new ones marked and the freshest in accent, each
  with its stock's symbol, shaded apart when the stock is not in NIFTY (never in green or red,
  which mean bullish and bearish here).
- Headlines are a quick check on what is moving the market, never an input to the
  recommendations.

#### Other markets in the view

- The index view and the metal views each take a small share from other markets, read
  from the same broker: the rupee against the dollar (from the monthly NSE currency
  future), crude oil, and gold and silver. Each market's section says which it reads.
- The broker has no dollar index, and NSE's other currency futures trade too seldom to build
  one from, so the view uses the rupee instead.
- These readings rest outside their own markets' hours, like any reading that is not live.

#### Operating hours and the broker login

- The app follows NSE trading hours and holidays for the index and the shares, and MCX's hours
  (to 23:30, or 23:55 in the months the US is on winter time, set by hand) and holidays for
  gold and silver. Each market is judged by its own hours: a market that has closed is not
  treated as a broken feed, and one market's ticks never make the other look live. The top
  bar and the banner follow the market on screen.
- The app fetches both exchanges' holidays from the broker and keeps them, with the days
  that have other hours: an evening or a morning alone, or a special session such as
  Diwali's. On such a day everything that follows the market's close follows that day's. The
  days on which only the banks are shut are kept too, as nothing settles on them. A
  list the trader edits by hand stands in when none could be fetched, and wins for the days
  it names; the log says when the two disagree on whether, or from when, the exchange is open.
- Outside a market's hours the app shows its last known state and makes clear,
  prominently, that the market is closed. It works out no view and issues no recommendation
  for a closed market.
- The trader chooses how the app logs in to the broker: with a **read-only token** the
  broker issues for a year, which cannot place an order, or with a **daily login** made in
  the browser. The token is the default. Switching takes effect without a restart and keeps
  both, the choice is remembered, and the app never ends the token at the broker.
- When the login in use is missing, expired or refused, the app says so clearly and keeps
  working with whatever it can, rather than failing. On the daily login the trader can also
  log out at any time, which stops the live feed until the next login; logging in again
  restarts it without restarting the app.
- Each trading day starts afresh, with that day's contracts and strikes, even when the app
  was left running overnight: at the day's first login, or by itself before the market
  opens on the yearly token, trying again if it fails.
- The spot-price provider's token lasts weeks and is refreshed by the app before it
  expires. While it is missing or refused, the spot votes rest and the app says so.

#### The licence and the disclaimer

- The code is under the PolyForm Noncommercial License, with a notice naming the author:
  anyone may use, change, fork and share it for non-commercial purposes, and copies that
  are shared must carry the author's name. An individual trading their own account is
  personal use; selling the app or its signals, managing other people's money, or a paid
  service is commercial. Private use is asked to credit the author too, and the footer
  does.
- Once every day, before the app can be used, it shows a **disclaimer** to accept: that it
  is for personal study and information only, that its author is not a SEBI-registered
  adviser or analyst, that its signals are not recommendations to buy or sell, that markets
  carry risk, and that the author is not liable for any loss or damage, as far as the law
  allows.
- The disclaimer covers about two thirds of the window, with the app visible behind it,
  dimmed and out of use. The author's statement comes first, then the points. The trader
  ticks a box and presses Accept, beside it; a second button, at the bottom right, does not
  accept and closes the page.
- Until the day's disclaimer is accepted the app refuses every change. Meanwhile it carries
  on recording, working out views and recommendations, and watching open trades' targets
  and stops. A page left open overnight is covered again at midnight.
- Each acceptance is kept, with whether the page or the command line gave it. One counts
  for every browser and every app on the machine; changed wording is asked again.
- It can be accepted from the command line too, for scripts and tools, and for when a fault
  keeps the page from doing it.

#### Signing in

- Signing in is a setting, off by default: on the trader's own computer the app asks nobody.
  An app that other machines can reach with the sign-in off does not start, unless a second
  setting says that nothing else reaches its port (as in a container).
- With the sign-in on, a stranger gets the page to sign in on and nothing else: every price,
  trade and action waits. Only whether the app is up, and which markets are open, is told to
  anyone who asks.
- A person signs in with their name and the six-digit code from an authenticator app on
  their phone. A browser signs in once a day.
- Users are made on the command line alone, which shows the QR code to scan; there is no
  sign-up page. A user is saved only once a code from the phone has proved the scan. A user
  is given a new code to scan, for a lost phone, or removed, in the same way. For a machine
  other people will reach, the first user can be made before the app is put on it.
- Every user is equal: the same trades, bank and Admin. Each accepts the day's disclaimer
  for themselves.
- With the sign-in on and no user, the app does not start.
- Wrong codes are slowed down, first for the address they come from and then for the name.
- A sign-in is no permission to share: the broker's data, and Coinbase's, are for the
  trader's own use.
- Signed in to or not, the app answers only its own page. Another website open in the same
  browser can neither read the app's live data, trades and bank, nor change anything (but for
  the one case under "Out of scope").

### 3. Paper trading

Paper trades behave as real ones would at a broker: the prices they fill at, the hours
they keep, what they are charged and when their money moves. What follows is for options and
futures. Shares, which are held rather than traded to an end, have rules of their own
("NSE shares", below); the paper bank and the Trade page are the same.

#### Opening

- Every active recommendation has a "Paper trade" action, a box for the number of lots,
  filled with the default, and a choice of **Intraday** or **Carry** (below), Intraday
  unless the trader changes it. One click opens the trade; nothing happens unless the
  trader uses it.
- The trader can also open a paper trade by hand, with no recommendation behind it, from
  a ticket. The ticket shows the contract, the price now and the price it would open at,
  the lots and the quantity they make, the charges line by line, the money needed and the
  money free, the choice of Intraday or Carry with the last day it could be carried to, and
  the recommendation rule's target and stop at that price, which the trader can change
  before opening, with the net profit or loss the trade would make at each. Levels left as
  they are are worked out again at the fill. A trade by hand follows the same rules as a
  recommendation's trade. It cannot open after the time of day the trader has set for the
  market's last recommendation, not even to carry. A ticket the app refuses asks again by
  itself every few seconds while the refusal shows.
- Lots are a whole number from 1 to 100. A box starts at the lots that market's last trade
  was opened with, while the page stays open, else at the market's default.
- A paper trade fills as a real order would at the moment of the click: a purchase at the
  price sellers ask, a sale at the price buyers bid, or at the last traded price when there
  is no usable quote. It records how far that was from the recommended entry, and takes the
  target and stop worked out at its own fill.
- After the end of its market's intraday day (below) a trade opens only to carry, while its
  contract trades: from a recommendation still on offer, or by hand up to the time above. The
  app then offers Carry alone, with the reason, and never chooses it by itself: carrying is
  the trader's choice.

#### While it is open

- The target and stop of any open paper trade can be changed, from the dashboard or from
  the Trade page. A change must make sense at the price then, and every change is recorded.
- An open paper trade is tracked live and closes automatically when it reaches its target
  or hits its stop. A target needs a buyer at that price (a seller, for a future sold); a
  stop is set off by the last traded price and fills at the price then offered, which can
  be worse. The trader can also close a trade by hand, with one click, while its market
  is open, from the dashboard or from the Trade page.
- The **intraday day** of a market ends as it does at a broker: at a time the trader sets,
  and at the latest a set number of minutes before the contract stops trading, while there
  is still a price to close at. At that moment intraday trades are squared off, no intraday
  trade opens, and the market's recommendations stop.
- Each open paper trade carries advice: **Book profit**, **Cut loss** or **Hold**, with
  its reason. The advice weighs the trade's progress towards its target and its stop
  after charges, whether the market view still backs it, how much of its best move it has
  given back, and the time to the square-off. A view that has turned against the trade is
  one of the reasons. The advice never closes a trade or moves its levels. Every change
  of advice is kept, so a closed trade shows the advice it closed under and what the
  first Book profit or Cut loss would have made.
- Open trades show their net profit or loss at the target and at the stop, and so does
  the editor of their levels as new ones are typed.
- A paper trade cannot be opened or closed by hand while that market's live prices are
  unavailable, because there is no honest price to trade at.
- If the feed drops while a trade is open, target and stop are checked again from the
  first live price after it returns. A trade closed that way is marked as closed after a
  data gap.
- If the feed is still unavailable at square-off time, the trade is closed at the last
  price the app saw and marked as closed on a stale price, so nothing is hidden.
- An open trade's prices keep coming even when the option chain on screen has moved away
  from its strike.

#### Carried overnight

- A trade marked Carry is not squared off. It is held, with its target and stop, until it
  reaches one of them, the trader closes it, or its contract ends. An open trade can be
  switched either way; one switched back to Intraday after the square-off is squared off
  the next working day.
- A carried future is settled every evening at its last traded price: a loss leaves the
  bank at once, a gain arrives the next working day, and its margin is worked out again.
  Carrying a trade changes when its money moves, never how much it makes.
- When the bank cannot cover the margins of the futures held overnight, counting the money
  arriving by the next open, the app gives a **margin call**. An hour after that open it
  closes carried futures, the largest margin first, until the rest are covered, unless the
  trader has put money in or closed trades by then.
- What fell due while the app was off (a square-off, an evening's settlement, an expiry) is
  done at the next start, from recorded prices and dated as of its own day. Targets and
  stops crossed meanwhile are not looked for: the first live price decides.
- A replay of a recorded day cannot carry a trade, and leaves the carried ones alone.

#### Charges and money

- Each order pays what a broker and the exchange would charge for it: brokerage,
  transaction tax on the sale, exchange and regulator's fees, stamp duty on the purchase,
  GST, and a fee when the app closes the trade for the trader. The rates are settings the
  trader can correct, and a trade keeps the rates it opened with. Profit or loss is shown
  net of the charges, with the gross figure and each line of the charges alongside. Hit
  rate is based on the net figure.
- Paper trades are funded by one paper bank account, shared by every market. An option is
  paid for in full when it is bought; a future holds its margin, which is freed when it
  closes. A trade the bank cannot fund is refused with the reason, and the recommendation
  stays on offer.
- Money moves when it would at a broker. Losses and charges leave at once. What a trade
  brings in arrives the next working day of its market; until then, money from selling
  options can buy other options and nothing else.
- The bank's opening balance is part of the configuration. Raising it pays in the
  difference and lowering it takes the difference out; profit and loss made so far keeps
  counting. The balance can go below zero: by a futures loss larger than its margin, by
  options bought with sale money still on its way, or by taking out more than is free. While
  no money is free, no new trade opens until money arrives, is paid in, or trades close.

#### The Trade page

- One page holds the trades and the bank. The paper bank's figures (its cash, the margin
  held, the money arriving and the money free, and any margin call; with shares, also what is
  in them, what is borrowed and what is kept for waiting orders) stay in view on top. The
  unrealised result shows a dash while any trade or share in it has no price, never the sum
  of the others. Under them are four tabs: Trades, Shares (in an app with shares, see "NSE
  shares"), Analytics and Bank statement. The app of shares alone has no Trades tab.
- **Bank statement** lists every movement of money: the opening deposit, each payment in and
  out, for each trade what it paid, what was held and freed, each evening's settlement and
  what arrived, and for shares what was bought, sold, paid out by a company and borrowed, each
  with the bank's figures after it: cash, margin held, money arriving, and the balance, which
  is the cash less the margin. It can be narrowed by dates, kind of movement and market, which
  still shows each row's figures as the bank stood then. It reads newest first, or oldest
  first at a click, and the app remembers the choice.
- **Trades** lists every paper trade. Open trades come first, at the current price, each
  with its profit or loss so far, the time held, its advice and a Close action; they stand
  out from the closed ones, in the accent colour with a live marker.
  Closed trades follow, grouped by day, each day with its count, wins and losses and net
  result. Each trade is tagged call, put, long or short rather than coloured, since green
  and red mean profit and loss there. The list can be narrowed by market, dates, how a
  trade closed, and whether its exit was on a live price. Any trade opens to show its
  levels and fills, every target and stop it has had, its risk against reward, its net
  result at the target and the stop, its charges, what it moved in the bank and when, its
  evening settlements, its advice and the history of it, the recommendation it was taken on
  (or that it was opened by hand), what an index recommendation's option did afterwards, and
  the evidence as it stood at that minute.
- **Analytics** opens with **Today**: every trade held that day and the shares sold in it, each
  with its profit or loss, the day's net from closed and open trades, and the day's cash: at
  the start, in, out, now, and what arrives later. A trade counts on the day it closed, with its
  whole result. A date beside the heading shows an earlier day.
- The rest of Analytics is worked out from the trades the same filters leave, which hold
  across the two tabs until the page is reloaded. A summary comes first: net and gross result,
  charges, hit rate, average win and loss, profit factor, the average result per trade and in
  multiples of the risk taken (measured against the trade's first stop, the risk taken at
  the entry), the best and worst trade, the largest drawdown, the longest run
  of losses, how trades closed, the average time held and how many exits were not on a live
  price; open trades' live result is counted apart. A table breaks it down by market, in three
  groups: index options, gold and silver, and trades opened by hand. Trades opened by hand are
  kept out of the other two, so those still measure the recommendations; the bank counts them
  like any other trade. Shares sold are a group of their own.
- Analytics then shows the patterns in the closed trades: the five best and the five worst,
  each opening its chart, and how trades did by weekday, by nearness to their contract's
  expiry (the day itself, the trading day before, other days), by the hour they were opened
  and by how long they were held. Each row gives its number of days and trades, hit rate,
  net and net per trade, and names its best and worst day, since one bad day can look like
  a pattern.
- **A chart of each trade**, open or closed, opens from the trade on the Trade page and
  on the dashboard. It draws the traded option's or future's price for the time the trade
  was active (from a little before the entry to a little after the exit; an open trade's
  grows live), with the entry and exit marked and its entry, target, stop and exit as
  labels on the price scale. The underlying (the index for an option, the metal's spot
  price for a future) runs alongside on a scale of its own, coloured by whether it is
  moving towards the target or the stop. Each change of advice is marked where it
  happened, and a bar along the top shows the market view minute by minute, with its
  number where it moves. Hovering shows the time, the prices and the net result had the
  trade closed there. The underlying, the advice and the view bar can each be shown or
  hidden. A gap in the data breaks the line rather than drawing across it, with empty room
  of one width however long the gap was; a single price between two gaps still shows.

### 4. NSE index options (NIFTY)

#### The market

- NIFTY 50 index options, at the nearest weekly expiry, covering the strikes around the
  current market price.
- On expiry day the app keeps working the expiring contract for the whole session, since
  that is often the most active trading day. It takes up the next expiry on the next trading
  day.
- Expiry day has its own rules, because premiums decay fast and open-interest readings
  are distorted by positions being closed out:
  - targets and stops are set in index points;
  - recommendations have a last time of their own;
  - the expiring options stop trading at 15:30, on other days at 15:45;
  - open interest carries less weight, and the evidence breakdown makes clear that it is
    expiry day.
- The option chains of the next expiry and of past ones can be viewed in place of the current
  one. They are for reading only: the view, recommendations, scores and paper trades stay on
  the current expiry. The next expiry's is followed only while shown, and not in a replay of a
  recorded day.
- The index's own prices and view end at 15:30.
- For reading only, never recommended or traded: SENSEX.

#### Data

- The index, its near-month future, the option chain with each option's greeks, India VIX and
  NIFTY's sector indices, from the broker's feed.
- What foreign and domestic institutions bought and sold each day, from the broker, fetched each
  morning until the day before's figures are in.
- GIFT Nifty is available from the broker only with a two-minute delay, so it is used for
  the overnight gap at the open, not during the session.
- An option's change in open interest is measured from the last trading day's settled close.
  The broker has that figure only shortly before the market opens, so an app started earlier
  reads it again at the open.

#### Market view

- The index's view is built from these kinds of evidence:
  1. **Price trend**: the direction and momentum of the index itself.
  2. **Open interest**: where positions are building up in the option chain, the
     balance between puts and calls, and how that is shifting. A build-up is read by
     which way the premium moved: new open interest on a call whose premium rose is
     buying, not writing.
  3. **Premium behaviour**: whether call and put premiums, and their implied volatility,
     agree with the move in the index. A premium is compared with the same strike's
     earlier price, the strike at the money now, never with another strike's.
  4. **Other markets**, with a small weight: the rupee, crude oil and gold, and GIFT
     Nifty's overnight move, which counts at the open and then fades out. Silver is shown
     beside them, without a vote.
  5. **Foreign and domestic institutions** (FII and DII), among the other markets: what each
     bought and sold the trading day before, as the exchange publishes it in the evening:
     foreign ones by their index futures, domestic ones by their shares against their own
     usual. Both start switched off: over the days measured, neither foretold the next.
- Below the view, a live reading of order flow: the buying and selling pressure in the
  future's order book and trades and in the at-the-money options.

#### Recommendations

- When the view becomes strong enough, the app recommends buying a specific call option
  (bullish) or a specific put option (bearish), at the strike closest to the current
  index level, stating its strike, expiry and side. On the index the app recommends
  buying options only.
- The target and stop are worked out on the index's own range and carried to the option
  through how much the option moves with the index; on expiry day they are index points.
- What time costs an option can be brought in, by two choices in the configuration, both
  off: no recommendation of an option that would lose more than a set share of its price to
  time in the next half hour, and a target and stop that allow for that loss and for how the
  option's sensitivity changes along the way.
- Recommendations must come early and seldom be wrong. To know, the app keeps score:
  every index recommendation, taken or not, is followed, to the end of the intraday day at
  the latest, to see whether its option reached the target or the stop first, and how much
  of the move was already over when it appeared. A second way of deciding, which waits for
  the buying and selling pressure in the live order book to agree with the view before
  recommending inside the minute, runs silently beside the main one and is scored the same
  way; the trader chooses in the configuration which of the two recommends.

#### Paper trades

- A recommendation's trade buys its option. A trade by hand is a call or a put at any
  strike of the current expiry's chain, bought only, opened from its price in the chain.
- The option's lots come from one default for the index.
- An option can be carried to its expiry day. Held to the end, it is settled in cash at what
  it is worth against the index's average over its last half hour, 15:00 to 15:30.

#### On screen

- The index's summary: its spot level and its future, each on a card, with a details view
  that can be opened and closed: the day's open, high and low and where the price sits in
  that range, the 52-week high and low, the previous close and the change on the day, the
  futures premium over the index, India VIX, and the at-the-money strike; below it, NIFTY's
  sector indices (Auto, FMCG, IT, Pharma, Metal, Energy, Realty, Media, Financial Services
  and PSU Bank), each with its level and change, in a block that can be closed.
- **The pre-open**, in the spot's and the future's cards. From 09:00 to 09:15, while the
  exchange's opening auction runs, the prices that arrive are not trades, and each card says
  what its price is and its gap on the previous close: for the spot an estimate of the open
  and, from 09:08, the expected open once it has stood still for a minute; for the future its
  last trade, until the auction gives its one price. GIFT Nifty's overnight move stands
  beside the spot's. For half an hour after the open the cards keep how the day opened. It
  is for reading only: no view, recommendation or trade reads it.
- The **option chain** in the right-hand column, showing for each strike the call and put
  price, change, open interest, change in open interest, and implied volatility in percent, or
  at a switch the greeks (delta, gamma, theta, vega and rho) in their place. The
  at-the-money strike is highlighted and heavy open-interest build-up is visually
  emphasised. The put-call ratio and max-pain level are shown at the top. In place of the
  expiry date, a choice of the current and the next expiry, and under them the past ones.
  Each call and put price of the current expiry opens a ticket for a paper trade by hand.
- **A past expiry** shows in the same table as it closed on its last day, for reading only,
  with no trade buttons. Every expiry from the first recorded day on is offered. What the app
  recorded to the close is shown as recorded; any other is fetched once from the broker's
  history, whole or not at all, and kept. The broker's history has no implied volatility and
  no greeks, so a chain filled in from it shows none.
- A recommendation also shows how much its option moves with the index, and what it loses to
  time in a day.
- **The expiry week's chart**, opened from the option chain: the ten strikes nearest the
  index, calls or puts, minute by minute from the first trading day after the expiry before.
  - Its data comes from the broker's history, so the days the app was off are there. The
    first view of an expiry fetches it and keeps it; every other view reads what is kept,
    and only a Refresh button fetches again, never a finished day twice. It says up to when
    the data runs, and names any strike that could not be fetched. A past week stays viewable
    if it was opened while it was on.
  - Each strike has a colour of its own, which it keeps when a refresh moves the ten, and its
    last price and change stand above the chart. A click on a strike shows its candles and
    volume alone.
  - The days are told apart, dated, and each line is marked at the day's open, high, low and
    close. A click on a day fills the chart with that day alone.
  - The index's own line can be shown above the strikes, over the week or the day; the app
    remembers the choice.
- The chart's volume is the near-month future's.

### 5. MCX gold and silver

#### The market

- Gold and silver as traded in India: the near-month MCX futures of GOLD (₹ per 10 g) and
  SILVER (₹ per kg), and their minis GOLDM (100 g) and SILVERM (5 kg), the same price in
  smaller lots. The broker has no spot price for them, and these are what Indian markets
  quote.
- Each of the four contracts is a market of its own, with its own market view and
  recommendations from its own prices, open interest and order book, so a metal and its
  mini can disagree. A contract moves to the next month's on its expiry day.
- Gold and silver play no part in the index's recommendations, beyond gold's price as one
  of the index's other-market readings.

#### Data

- Each contract's price, open interest, order book and trades, from the broker's feed.
- The MCX options on GOLD and SILVER, as evidence only: never recommended or traded. A
  mini reads its metal's options. The series in use is the nearest one not about to
  expire, read around the price of the future it is written on.
- Spot gold and silver (XAUUSD and XAGUSD) from the spot-price provider: the middle of its
  bid and ask, with no volume.
- The world's gold and silver futures, in dollars, from Coinbase's public prices: for each metal
  the contract traded most, chosen again each day so that it moves to the next month by itself.
  They are Coinbase's own contracts, not COMEX's, and follow COMEX's price closely.
- After a restart during MCX hours, the day's recorded ticks rebuild the open-interest,
  order-flow and options readings at once, provided the recording runs up to the restart;
  after a longer stop they warm up afresh.

#### Market view

- A contract's view is built from its own price trend, the build-up of open interest in
  it, its order flow (buying against selling volume, and which way the order book leans),
  its metal's options (how the balance of puts and calls is changing, where the heaviest
  call and put open interest sits and whether it moves, and whether calls are being bid
  up against puts), and, with a small weight, other markets: the rupee, the other metal's
  trend (read from its full future) and the metal's world price. That is the spot price; the
  trader can choose the world future instead, and one never stands in for the other unseen.
- The view is worked out a few seconds after each minute, so it never competes with the
  index's work.

#### Recommendations

- When the view becomes strong enough, the app recommends buying the contract (bullish) or
  selling it (bearish). This is the one place the app recommends selling. Its paper trade
  opens that contract with its default lots, and the recommendation says how many.
- The target and stop are worked out on the contract's own range, in rupees either side
  of the entry.
- Around US economic data releases (inflation, jobs figures) a one-minute trend on gold
  and silver is mostly noise, so no metal recommendation is issued in a window around
  each release. The releases are kept in a list the trader edits by hand. The window can
  also end a recommendation already waiting and refuse a paper trade opened by hand, each
  as a choice in the configuration. The view is still worked out during the pause, and
  open trades are never touched. A line of the list the app cannot read is left out, the
  others still count, and the MCX tabs say which.
- A metal's recommendations are not followed live. How they turned out is worked out
  afterwards by the analysis of the recorded days, from the contract's prices minute by
  minute.

#### Paper trades

- A recommendation's trade, or a trade by hand from the contract's card, buys or sells the
  future. The ticket's lots start from that contract's default.
- Each contract has its own default lots. A mini takes its metal's margin rate and pause
  around US data, and has its own line in the summary.
- A future can be carried until the trading day before its delivery period, its contract's
  last few trading days, when it may be settled in metal. It is closed at that day's
  square-off.

#### On screen

- The contract's **card** across the panel: its price and change on the day, Buy and Sell for
  a trade by hand, the gold/silver ratio of the two full futures, and the metal's world future
  and spot price, each with its change, and each also in rupees in the contract's own unit,
  with the import duty, and how far the contract is above or below it. The comparison is for
  reading only, and shows nothing while either price is old. Behind its details toggle, the
  day's range, trading activity, the contract's range and price limits, and the next month's
  price and the gap to it.
- The **MCX options** panel in the right-hand column: the series in use and its expiry,
  the future it is written on and its price, and for each strike the call and put open
  interest, its change over the votes' window, price and implied volatility, with the
  at-the-money strike and both walls of heaviest open interest marked, and a summary of
  the put-call ratio and the skew.
- On the chart:
  - the London and US trading sessions, as faint labelled bands behind the bars, with the
    London gold-price auctions marked; worked out in each city's own time, so clock
    changes need no edits; shown or hidden by a box, remembered;
  - a choice of source, the same for every metal tab and remembered: the MCX contract, the
    metal's world future, or its spot price. The last two have no volume, VWAP or
    recommendation markers, and keep the sessions and the view bar.
- The volume under the chart is the contract's own.

### 6. NSE shares

#### The market

- The shares of companies listed on NSE. Any of them can be watched; those the app follows
  are its **list**: every share that has futures and options (some 220), the shares on the
  trader's watchlists, and any other share that is held or on order. It follows the exchange's
  own changes by itself, and a share whose listing a split has changed is found again by its
  symbol.
- ETFs and other funds are not on it: they are not shares of a company, and their margins, tax
  and company events differ.
- Shares are traded by hand. The app has no market view and no recommendations for them.

#### Watchlists

- A watchlist is a named list of shares, in the order they were added. There can be any number
  of them, a share can be on several, and any share on NSE can be put on one, a share with
  futures and options too.
- A share is followed and recorded from the moment it is put on its first watchlist. Taken
  off its last, it leaves the list, unless it has futures and options, is held or is on
  order; what was recorded of it stays.
- Watchlists are made, renamed, put in order and deleted in the app. A share is added by
  typing: the closest matches on NSE, by symbol and company, are offered as the trader
  types, and only one of them can be picked, so a name typed wrong adds nothing.

#### Data

- For every share on the list, all the time the app runs: its price, the day's range, volume
  and average price, and the five best buyers and sellers, from the broker's feed. All of it is
  recorded as it arrives, and is by far the most of what the app records.
- The day's circuit limits, the highest and lowest prices a share may trade at, asked for every
  minute, as they can change during the day.
- The broker's own lists of the day: which shares can be traded intraday, which it lends money
  on, and the trader's part of the price in each. What a list does not allow is refused.
- A year of daily prices for every share on the list, kept, so that a start asks only for
  the days it lacks: the 52-week high and low, a usual day's volume, and the day before's
  high, low and close. It is fetched behind the start, a few shares at a time, inside the
  broker's limits.
- For the share that is open, its headlines of the last days and its company events
  (dividends, bonuses, splits and the like), to come and of the past year, as the broker
  lists them.

#### Orders

- A share is bought and sold by orders for a number of shares, in one of three ways:
  - **Delivery**: paid in full and kept for as long as the trader wants;
  - **Intraday**: on a margin, bought and sold the same day, or sold first and bought back;
  - **Margin funding** (MTF): kept like a delivery, with a part of the price borrowed.
- An order is at the market or at a limit, and is good for its day. While it waits it can be
  changed or withdrawn, and the money it would need is kept free for it.
- An order trades as a real one would: only with the five best prices shown on the other side,
  never at the last price. A large order pays more, or fills in part and waits for the rest. At
  a circuit limit, where one side is empty, it waits.
- A waiting limit order fills at its own price when someone comes to it, or when others trade at
  a worse price than its own. A trade at just its price does not count, as its place in the
  queue is not known. What one of the trader's orders has taken, another does not get.
- An order that cannot be taken is refused with the reason, before it is sent: a price outside
  the day's circuit limits or off the share's price step, more shares than are held (but for a
  short sale), a share that has no intraday trading or lending, too little money, prices that
  are not live, a target or a stop on the wrong side of the price. Shares the exchange settles
  trade by trade cannot be sold before they have arrived.
- What is held of a share can have a target and a stop, either or both, given with the
  purchase or later. The target sells once a buyer pays it, and the stop once the last price
  reaches it, each everything at the market. They stay on overnight. Buying more leaves them
  as they are, unless the new order has its own.
- Intraday shares are closed by the app before the market closes, at a time the trader sets.
  Those nobody buys become a delivery holding, paid for in full.
- Shares carry no advice.

#### Selling short

- Intraday, shares can be sold first and bought back the same day, to earn when the price falls.
  Intraday a share is held or short, never both; a delivery holding is apart and is not touched.
- A short sale that nobody sells back, as at the upper circuit limit, goes to the exchange's
  auction on the next settlement day at the trader's cost. No feed gives what an auction pays,
  so the app takes the exchange's own price for shares its auction cannot find, as a rule the
  most it can cost, with the exchange's penalty. The money is kept aside until then.

#### Borrowing to buy

- With margin funding the trader pays the broker's percentage of the price, held as a margin, and
  borrows the rest at the broker's interest, charged every day until the shares are sold or the
  loan is paid off. Pledging the shares has its fee.
- Every evening the margin is worked out again at the closing price. What is missing is taken
  from the free money in the bank, and is free again when the price recovers; a gain frees
  nothing.
- When the bank cannot give it there is a **margin call**, with some days to put the money in.
  If it is not met the shares are sold; so they are at once when the loss has eaten too much
  of the margin.
- The trader can pay off the loan on a share at any time. The shares are then a delivery holding.

#### The hours

- Orders are taken at any hour, but for the minutes in which an auction is worked out and just
  after the close. One placed at night or on a holiday waits for the next trading day's opening
  auction, and is looked at again then: what the new day does not allow lapses, with its reason.
- In the **opening auction**, and for shares with futures and options the **closing auction**,
  everyone trades at one price. Market orders and limits better than that price are filled, up to
  what the auction traded. A limit at just the price is not, as its place in the queue is not
  known. The app stops taking an auction's orders at the earliest moment the exchange might.
- After the close shares to keep can be bought and sold for a few minutes at the closing price.
- What an order did not get in the opening auction goes on to the market. An order still waiting
  at the close lapses, but for a limit order that the closing auction takes.

#### Company events

- A dividend, a split or a bonus is applied on its day to the shares held the evening before.
  A split or bonus spreads what the shares cost over all of them and keeps the purchase date;
  the target and stop are divided as the price is, but for those the trader has set since the
  event's day, which are at the new price already. A dividend is paid on the shares as they
  were on its own day, also when it is heard of after a later split or bonus, and arrives in
  the bank some weeks later, less the tax held back. A part of a share is paid in money.
- Rights, mergers, demergers and whatever else the app does not understand change nothing by
  themselves. They wait for the trader, who corrects the holding (how many shares, what each
  cost, the money that came with it) or dismisses the event.
- News of an event can be late. When a share's price does not fit its last close, or its listing
  has changed, and no event says why, its target, stop and waiting sales wait until the event is
  known or the trader says what happened. A new sale is refused meanwhile, with the reason.
- What company events made is counted as profit, apart from what the trades made.

#### Charges and money

- Each order pays what a broker and the exchange would charge, delivery and intraday apart,
  line by line, with the depository's charge once a day for each share sold from the account.
  Shares bought for delivery and sold the same day are charged as intraday, as on a contract
  note.
- Shares and money change hands on the next day that the exchange and the banks are both open.
  Money from selling shares that have settled can be spent at once. From shares not yet settled
  or bought with borrowed money, and an intraday profit, it arrives on that day.
- The same paper bank pays for shares, options and futures.
- What fell due while the app was off is done at the next start, dated as of its own day. Limits,
  targets and stops crossed meanwhile are not looked for.
- A replay of a recorded day trades shares intraday only, with nothing borrowed, and leaves
  what is held alone.

#### On screen

- **One tab for them all**, Equity, with one share open. On the left, the share: its price,
  change and day's range, volume, average price and circuit limits, whether it is at one, and
  during an auction the price it would trade at; Buy and Sell; what is held of it and its
  waiting orders; its headlines and company events; and its chart, today by the minute or a
  year by the day. On the right, the five best buyers and sellers, a search over every share
  on NSE, and the list. The app remembers the share that was open. The recommendation,
  market view, open trades and day's recommendations panels are not on this tab.
- **The chart's lines**: on the minute chart the day's average price (VWAP) and two moving
  averages, with the day before's high, low and close marked across; on the daily chart two
  averages of the closes. The lines are drawn to the last finished minute, their periods are
  in the configuration, and one switch hides them all, remembered.
- **The list** shows every share, the shares with futures and options, or one watchlist in
  its own order, as the trader chooses. It can be ranked by the day's move, the gap at the
  open, the volume against a usual day's for the part of the session gone, or the nearness to
  the 52-week high or to the low, either way round. The order is taken every five seconds,
  not at every price, so a row can be read and clicked. The gap and the volume rank only once
  the day's trading has begun.
- **The Equity menu**, on the top bar, opens wide panes: Watchlists and, in an app with paper
  trading, Portfolio, Performance and Tax report (below).
- **Watchlists**: a tab for each watchlist with its shares, each with its price and change,
  open, high, low, previous close, volume and 52-week range, moving with the prices, and a
  last tab where the lists themselves are managed. A share's name opens it on the Equity tab.
  Buy and Sell on a row open the order's ticket for that share and side; nothing is ordered
  before the ticket is confirmed.
- **The ticket** shows, as the trader fills it in, what the order would trade at, the charges
  line by line, the money needed and free, what is held, when it settles, what would be
  borrowed and what that costs a day, and outside the market's hours what the order would wait
  for.
- **Shares**, on the Trade page: what is held, each share with its quantity, average, price at
  the moment, the day's change and the profit or loss if it were sold, opening to its
  purchases with their dates and whether a gain on each would be long term; and, while there
  are any, the shares bought with borrowed money, those of the day, those that wait for an
  auction, and the company events. Then the orders of today and for the next day, what was
  sold today, and any earlier days the trader picks.
- **In Analytics** each purchase counts once it is sold, by how it was charged and by share.

#### Portfolio, performance and tax

- **Portfolio**: every share kept from day to day, paid for in full or bought with borrowed
  money, in one table that moves with the prices: quantity, average, price, cost, worth, the
  day's move, the net profit or loss after the charges of selling, that as a return on the
  cost, and the share's weight in the whole. It sorts by symbol, worth, the day's move, the net,
  the return or the weight. The day's intraday positions are counted in a line under it, outside
  the totals. A total with a share that has no price is not shown. A share's symbol opens it on
  the Equity tab, where orders are placed.
- **Performance**: the return of the shares kept, day by day, beside NIFTY 50 over the same
  days, as two lines and a table, over one, three or six months, a year or all of it; with
  the largest fall, the worth, the money put in, and what was realised, is unrealised and
  came as dividends.
  - One record is written each trading evening, from the first evening shares are held;
    nothing is worked out for the days before it. An evening the app missed is written at
    the next start.
  - The return leaves out the timing of money: a day's purchases count from its start and
    its sales to its end, so money put in or taken out is neither a gain nor a loss. Charges
    count as a cost, and dividends on their day, before tax. The money of a holding corrected
    by hand counts as money put in or taken out. An evening once written stays: what is heard
    of after it, such as a late dividend, is in the next one.
  - It is the return of the shares themselves: borrowed money is shown and not taken off,
    and its interest is not in it. Intraday shares and short sales are not part of it.
- **Tax report**: a tax year's sales (1 April to 31 March), each in its group, with the
  figures a tax return is filled in from, and a file of them (CSV) to download.
  - Three groups: intraday (bought and sold the same day whatever the kind of order, short
    sales and shares the exchange bought in), short-term (held a year or less) and long-term.
  - A sale's gain is what it brought, less the cost, less the charges a return takes off.
    The transaction tax and the interest on borrowed money are shown apart.
  - Shares a bonus gave cost nothing here, and are held from the day they can be sold. The
    shares they came from carry the whole cost of the purchase, in a row of their own even when
    one order sells both. A short sale is in the year it was bought back.
  - Dividends are in the year they are paid, each with the tax held back. Cash for a part
    of a share and holdings corrected by hand are listed apart.
  - The report classifies and adds up. It works out no tax, and applies no exemption or
    set-off of losses.

## Out of scope

- Real order placement, including one-click or automatic ordering, in any app or through
  any provider.
- Option selling, spreads, and multi-leg strategies.
- In paper trading options and futures: physical delivery, the depth of the order book, and
  margin calls within the day. In all paper trading: working out income tax, beyond the tax
  a company holds back from a dividend (the tax report gives the figures alone).
- For shares: a view by sector (the app has nothing that says which sector a share is in); the
  shares that move most in the pre-open; dates of results and board meetings, which the broker
  does not list; stop orders in an auction; an order's place in the queue; a split or bonus
  between a short sale and its auction; the broker's limit on what it lends in all, and a share
  leaving its lending list.
- BANK NIFTY, stock futures and options, and recommendations or trades on other indices
  (FINNIFTY, MIDCPNIFTY, SENSEX, BANKEX). The app is built so another index could be added.
- For NIFTY: a place for the pre-open in its view, a re-weighted view, which the measurement
  did not support ([research.md](research.md), Part 1), and recommending options a few strikes in
  or out of the money instead of at the money (analysed in the same file, Part 3).
- The NSE gold and silver ETFs.
- US exchange prices (the US gold and silver ETFs, the US dollar, real yields, the
  miners) and COMEX's own feed, which is paid for. The spot prices and Coinbase's futures cover
  the world price of the metals.
- The institutions' dealing in anything but index futures and shares.
- A service hosted for anyone else, and mobile apps.
- Running an app on a cloud server, or reaching the trader's computer from elsewhere over a
  private network. The app is built so that it could (it does not know where it runs, and it
  has the sign-in), but no such deployment is part of version 1. [deploy.md](deploy.md) says
  what each would need.
- For the sign-in: a sign-up page, passwords and social logins, and users with roles, or
  with trades, a bank or settings of their own.
- Keeping out the reading by one kind of website: one that points a name of its own at the
  trader's computer could read what the app answers to a plain request. Even that one can
  neither follow the live prices nor change anything.
- A copy of the backup kept off the machine, and a backup of the recorded market data.
- Scripting the broker's daily login.
- Analytics by the strength of the recommendation, and advice drawn from the patterns.
- On the expiry week's chart: today's candles moving live, bars finer than a minute, and
  the MCX options.
- On the charts: zoom buttons. On the dashboard: one panel shown full screen, and panels
  re-ordered by dragging.
- For gold and silver: multi-day levels from daily candles with open interest, and a
  volatility gauge to size targets and stops.
- For a paper trade's stop: one confirmed over a few seconds with a hard stop further out, a
  pause after a stop, and break-even or trailing stops.
- Back-testing over historical data, beyond replaying recorded days and measuring the
  evidence on pulled history (data is stored so this becomes possible).

## The defaults the app ships with

A new installation starts on these. The values that shape the recommendations, the paper
trades and their charges are in the configuration, where the trader can change them.

**Every app**
- A recommendation lapses if not paper-traded: after five minutes on the index, two on the
  metals.
- Paper trades are one lot each by default, on the index and on each of GOLD, GOLDM,
  SILVER and SILVERM.
- A paper trade is Intraday unless Carry is chosen.
- Charges, from a discount broker's published list as read on 20/12/2026: ₹20 brokerage an
  order; tax on the sale, 0.15 % of an option's premium or 0.01 % of a future's value; the
  exchange's and the regulator's fees; stamp duty on the purchase; ₹50 when the app closes
  the trade for the trader; and 18 % GST on the brokerage and the fees. An option held to
  its expiry pays 0.15 % of what it is worth. The shares' charges are below.
- The paper bank opens with ₹25 lakh. A gold future, full or mini, holds a margin of 10 %
  of its value; a silver one 12 %.
- A margin call waits 60 minutes after the next open.
- Trade advice: Book profit past 80 % of the way to the target, Cut loss past 60 % of the
  way to the stop, Book profit after giving back half of a best move that reached 40 % of
  the way to the target, and in the last 10 minutes before the square-off book a profit
  or cut a loss the view no longer backs.
- Other markets carry 10 % of a view. Their moves are measured over 30 minutes (the metals'
  world price has a window of its own, below), and a price older than 3 minutes counts as not
  live.
- Ticker fast moves: 0.20 % in five minutes on NIFTY, 0.25 % on gold, 0.40 % on silver;
  twice that is a strong one. A day's high or low stays marked 15 seconds after the last
  touch.
- Headlines are asked for every fifteen minutes while logged in.
- The yearly token is taken to last a year from when it was saved, as the broker does not
  say when it was made. On it, a trading day starts from 08:45.
- The holiday lists are asked for before the feed starts, then hourly.
- A gold or silver price is marked slow after 3 seconds without one and stopped after 9.
  Spot silver, quieter by nature, has 30 and 90 seconds, and the world futures 10 and 30.
- A hover preview opens after about a quarter of a second, so passing the mouse across
  the top bar opens none.
- After a feed gap, the missed minutes are asked for a few seconds after the feed returns,
  and once more a minute later for any still missing.
- Raw tick data is kept until the trader deletes it; nothing is pruned automatically. Each
  app's log keeps 10 MB a file and five older files.
- The books are backed up at the app's start and every hour after, in place of the day's
  earlier backup, and 14 days' files are kept.
- Finished days are moved into day files from 08:00, or at the app's start when that is
  after it. The app looks every five minutes, and tries a failed move again after 30.
- The updates of the live app are looked for every five minutes. An upgrade asked for and
  not begun within ten minutes is dropped, and the buttons are refused when nothing has
  looked for fifteen.
- A sign-in ends at midnight IST, when the disclaimer is asked again. Five wrong codes stop
  their address for 5 minutes and then longer, and 20 in a day stop a name for the rest of it.
- A market's upper limit on the view is 1.0: none, until the trader sets one.
- A minute counts as worked out late when it is done later than its market's own age of a
  live feed after it was due: 5 seconds on the index, 15 on the metals.
- A refused ticket asks again every 5 seconds.
- Every panel starts expanded; the index details view and every card's details start
  closed, and the sectors block open. The chart starts at 1-minute bars with its
  view bar shown, from the MCX contract with the sessions shown on a metal; a trade's
  chart starts with the underlying, the advice and the view bar shown; the expiry week's
  chart starts with the index's line shown, the option chain on the current expiry with open
  interest, a share's chart with its lines, the list of shares with every share in the
  list's own order, the rates strip with all three groups, and the Bank statement newest
  first. These choices, the panel sizes, the order, what is minimised and which exchanges'
  tabs are hidden are remembered on the trader's computer.
- The 52-week high and low are worked out from a year of daily prices from the broker and
  include today.

**NSE index options**
- Strikes covered: eight either side of the current level, re-centred when the index has
  moved two strikes.
- A recommendation needs a view of 0.65; below 0.20 the view is neutral.
- Price trend carries 50 % of the view, open interest 30 % and premium behaviour 20 %,
  sharing what other markets leave; on expiry day open interest counts half. The change in
  implied volatility and the institutions' dealing start switched off. A premium that has
  risen 10 % is a full vote.
- Net buying by the institutions reads as bullish, and either can be turned round. Domestic ones
  are read against their average over 20 trading days.
- The two choices about what time costs an option are off. Both count 30 minutes.
- Target and stop: the stop 3 times the index's one-minute average true range (over 25
  minutes), carried to the option through how much it moves with the index; the target 1.5
  times the stop; the stop held between 8 % and 25 % of the premium. With fixed
  percentages, or before the range can be measured: +20 % and −15 % of the premium.
  Rounding to the price step: half a step rounds up, a level the rounding would put on the
  entry moves a step further out, and an option's stop is never below ₹0.05.
- Expiry-day target and stop: 40 and 20 index points.
- The intraday day ends at 15:25, and at the latest 5 minutes before the option stops
  trading (15:45, or 15:30 on its expiry day): the broker's own time for squaring off
  intraday trades, as a comparison of brokers gave it in December 2026. Recommendations stop
  then. A trade to carry can be opened by hand until 15:30, on expiry day too.
- The recommendation the minute decides is the one shown; the one that waits for the order
  book is scored beside it.
- GIFT Nifty's gap counts for the first 30 minutes, less and less, and the view goes with the
  gap, not against it.
- Each recommendation's option is followed for 30 minutes to score it.

**MCX gold and silver**
- A recommendation needs a view of 0.60; below 0.20 the view is neutral.
- Price trend carries 45 % of the view, open interest 15 %, order flow 15 %, the options
  15 % and other markets 10 %.
- Target and stop: the stop 10 times the contract's one-minute average true range (over
  25 minutes), the target twice the stop, the stop held between 0.4 % and 1.2 % of the
  price. With fixed percentages, or before the range can be measured: 1 % of the price
  each.
- The intraday day ends 30 minutes before MCX closes: at 23:00, or 23:25 while MCX closes at
  23:55. (The square-off time itself is set to 23:58, so the 30 minutes decide and follow
  MCX's close.) Recommendations run from 09:00 until then. A trade to carry can be opened by
  hand from the MCX open until 23:55, while MCX is open.
- The delivery period is a contract's last 3 trading days.
- The view is worked out 10 seconds after each minute.
- The options: the series rolls two days before it expires; ten strikes either side of
  the price, re-centred when the price moves three strikes; their readings compare the
  moment with 30 minutes before.
- The view reads the spot price, not the world future. Its move is measured over 15 minutes and
  counts in full at 0.25 %.
- The import duty in the comparison with the world price is 15 % (10 % customs duty and 5 %
  cess), for the trader to correct. Neither price may be over 3 minutes old. After 17:00, when
  the currency market is shut, the last rupee rate is used and its time is shown.
- After a restart, recorded ticks are used only if the recording ran to within 5 minutes
  of the restart.
- US data releases pause metal recommendations from 15 minutes before to 15 minutes
  after; ending a waiting recommendation and refusing a manual paper trade during the
  pause are both off. Release times are written in IST by hand, as MCX's winter close is
  changed by hand.
- The spot day for the tickers' high and low is the spot market's own: 18:00 to 17:00 New
  York time.

**NSE shares**
- The rules and rates are Upstox's and the exchange's as read on 24/12/2026. Most of the figures
  here are settings.
- The list holds at most 1,200 shares, what one broker login can carry beside the other markets.
- A ticket starts at one share, or one lot for a small company's.
- No order that opens intraday shares is taken from 15:15; the square-off is at 15:20.
- Charges: brokerage of ₹20 an order for delivery, and 0.1 % of the value, at most ₹20, for
  intraday; transaction tax of 0.1 % on a delivery's purchase and sale, and 0.025 % on an
  intraday sale; stamp duty of 0.015 % and 0.003 % on the purchase; ₹20 a day to the depository
  for each share sold; the exchange's and regulator's fees and GST; and ₹50 when the app squares
  off.
- Orders for the opening auction are taken from 09:00 to 09:08, at the market until 09:05; for
  the closing one from 15:31 to 15:38, at the market until 15:36. The session at the closing
  price is from 15:50 to 16:00, and orders after it are for the next trading day. The closing
  auction trades within 3 % of its reference price.
- A short sale nobody sells back costs the auction day's closing price and 20 %, or the highest
  price since the sale if that is more, and a penalty of 0.05 %.
- Margin funding: interest of ₹20 a day for every ₹40,000 borrowed, a part of one as a whole;
  ₹20 for pledging the shares, and again for freeing them; five trading days to meet a margin
  call; sold at once past a loss of 70 % of the margin.
- A dividend arrives 30 days after its day, as no payment date is published. 10 % tax is held
  back once a company has paid more than ₹10,000 in the tax year. Bonus shares can be sold
  from the second trading day after theirs, split shares at once.
- A price more than 8 % from its last close, with no event to say why, does not fit.
- The chart's lines: moving averages of 9 and 21 minutes on the minute chart, and of 20 and
  50 days on the daily one. A usual day's volume is the average of the last 20 days the share
  traded on.
- A share's headlines are kept a quarter of an hour and its company events for the day; six
  of each are shown at the most.
- The portfolio is measured against NIFTY 50.

## Before the first live day

What the trader sets up:

- The app itself, installed as the [README](../README.md) says ("Setup"). It starts on made-up
  prices: two lines of its settings file choose the live feed and give it a history of its own,
  so that made-up prices never mix with real ones ("Feed modes").
- A broker account with a free, official data API (Upstox is the provider), and the
  read-only token made on its developer page and saved in the app (Admin → Upstox); or, for the
  daily login, an API application registered there to obtain credentials.
- For spot gold and silver, an account with a cTrader broker (a demo account is enough)
  and an application registered for its market-data API, whose token the trader pastes
  into the app. Without it the app runs all the same, and the spot votes carry no weight.
  The world futures need no account.
- For gold and silver, two things that are kept by hand: MCX's closing hour, when the US
  changes its clocks, and the list of US data releases, which starts empty.
- To keep the live app apart from development on the trader's computer, its home and its
  service are set up once ([deploy.md](deploy.md)). Without them an app is started by hand
  from its folder.
- Where other machines can reach the app: the sign-in on, with its first user made on the
  command line beforehand.
