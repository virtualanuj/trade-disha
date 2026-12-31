# Changelog

What changes for the user of TradeDisha, newest first. The requirements are in
[docs/intent.md](docs/intent.md) and the design in [docs/spec.md](docs/spec.md).

**Version 1** is the app those documents describe. A change made after it is written under
"Unreleased" until the next release, which is a git tag `release-X.Y.Z` with a section of its own
here. The tags carry on from `release-2.1.1`: those up to it mark steps in the building of version 1,
and what each one changed is in this file's history in git. Dates are ISO (YYYY-MM-DD).

No release places a real order: there is no order code in TradeDisha.

[Unreleased]: https://github.com/virtualanuj/trade-disha/compare/release-2.1.1...HEAD

## [Unreleased]

### Added

- **The live app by name:** `make live-proxy` opens it at `https://tradedisha.local` on the Mac, behind the
  same proxy a server would have. It needs the sign-in on, and the Mac is told once to trust its
  certificate. A phone on the same Wi-Fi can open it where the router lets it find the name. `make live-proxy-remove` takes it out again.

### Changed

- **An upgrade that fails no longer needs you.** The data is set aside before each upgrade. If the new
  release does not start, the one before runs again with your trades, settings and recordings exactly
  as they were, even when the upgrade had already changed them. Admin → App says so.
- **A backup of your books that fails** is now an alert in Admin → Ops, counted on the Admin button. It
  says why, what to do, how old the newest backup is and when the next try is. It was in the log
  alone.
- After an upgrade that changed the database, the data from before it is kept until the next one.
  `make rollback RESTORE=1` goes back to it, and asks first: what was done since is lost.
- The question before a restart in market hours now says it loses about 20 seconds of ticks, as
  measured on a release. It said 5.

### Fixed

- A signal that was waiting when the app stopped stayed "active" in the history for ever. It is now
  listed as lapsed, and so are the old ones, from the next start on.
- **Tax report:** shares a bonus gave now cost nothing, and the shares they came from carry the whole
  purchase with its charges. The two have a row each, even when one order sold both. It had split the
  cost between them, which could put a gain in the wrong group. Holdings and profits are as before.
- **Performance** of your shares counts the cash of a holding you correct by hand, and a dividend that
  is listed late, in the evening after it. A holding turned into cash had read as a loss of up to
  100 %, shares paid for in a rights issue as a gain, and a late dividend was never there.
- **Cash for a part of a share** after a bonus or split that is listed late is paid at the price from
  before it. It was paid too little.
- **Selling shares after a bonus** takes them in the order they came into the account. The bonus
  shares were sold before shares you had bought ahead of their listing, which could put a cost in the
  wrong tax year.
- **The research tools:** `fit` stopped with an error every time and runs again. `research` and `score`
  find a day's instrument file beside the database you give with `--db`; a live day had said "no
  signals". The count of signals that could not be scored follows `--from` and `--to`.
- **Replaying a day whose instrument file is gone** now says so on the page and in the log. Its
  contracts cannot be known, so NIFTY has its index but no option or future prices and no signals.
  Made-up shares are no longer listed for it. A synthetic day replayed after its expiry has its
  options again.
- **The change in open interest** of strikes that enter NIFTY's chain during the day: when Upstox did
  not answer at that moment, it was counted from then on instead of from the last close, for the rest
  of the day. The app now asks again until it has the figure, also after a login that had run out.
- **An option that has expired** is no longer signalled, and no paper trade opens in one. It could
  happen in an app left running overnight, before the day's login. The signal card says why.
- **`make try` with several apps** (`APP=nse,bullion`) replays the MCX prices too and reads that list's
  own settings file. The MCX tabs were empty.
- **Roll back** in Admin → App works after a release that changed the app (`make release APP=nse`): it goes
  back to the app that ran before. It had failed, or gone back to the wrong app.
- **cTrader refusing its login** shows as "cTrader refused" beside Admin. Only its own pane said so.
- **A holiday added by hand** to a holiday file counts within half a minute. It had waited for a restart.
  A line that changes only the closing time is in the log too.
- **NIFTY windows of 60 minutes** work: their vote had stayed "warming" for ever.
- **A re-arm distance** that would block a side of the signals for good can no longer be saved.
- **Config** says what a save applies to at once, and what from the next minute close.
- **Bonus shares** are marked in a holding's purchases and under "Sold today".
- **A share on the list only because you hold it** no longer offers to be removed, which was always refused.
- **R** in a trade's detail has two decimals, so a small loss keeps its sign.
- **On an MCX tab** the disabled Levels and Close buttons say that it is the bullion prices that are not live.
- **Replaying in the bullion app** a day whose MCX file is gone says so. It had said that the feed was not
  delivering prices, or that the NSE market was closed.
- **A second live app on one Mac**, installed under a service name of its own: an upgrade or a rollback from
  its page restarts that app. It would have restarted the first one's.
- **Live Feeds** shows a share's auction price and quantity. **Storage** no longer shows a database that is
  not yet divided as the books alone.
- **`make try APP=nse`** with a recorded day has the votes of USD/INR, crude, gold and silver.
- **The log** no longer fills with "Future exception was never retrieved" while the network is down.

## [Version 1] - 2026-12-30

A trading assistant for one person: NIFTY's options, the gold and silver futures on MCX and NSE's
shares, watched live, with recommendations explained and trades made on paper.

### The apps

- Four apps from one code base, each with its own page: everything together, NIFTY alone, the shares
  alone, gold and silver alone. Several can also run as one.
- Three feeds: live from Upstox, a recorded day played again, and made-up prices for trying the app
  at any hour.

### NIFTY

- Spot, future and the option chain around the money, with open interest, its change, IV, the greeks,
  the put/call ratio and max pain; the next expiry's chain; the closing chain of past expiries; the ten
  middle strikes drawn over the expiry week.
- India VIX, the sector indices, SENSEX, GIFT Nifty, the FII and DII figures, and the pre-open's
  expected open.
- A bias each minute from price trend, open interest, option premiums and other markets, with every
  vote shown and each one able to be switched off.
- Signals to buy a call or a put, with entry, target and stop, and a score of what the option did
  next. An order-flow rule is scored beside them, to be compared.

### Gold and silver

- GOLD, GOLDM, SILVER and SILVERM, each with its own bias, signals, chart and paper trades, and the
  options on GOLD and SILVER beside the chart.
- The world's spot prices from cTrader and futures from Coinbase, compared in rupees with import duty.
- Signals pause around the US data releases you list.

### Shares

- Every share with futures and options, and any other you put on a watchlist, with live prices, the
  five best buyers and sellers, circuit limits, charts, headlines and company events; the list ranked
  by the day's movers, gaps, volume and 52-week highs and lows.
- Orders on paper at the market or a limit, for delivery, intraday, sold first and bought back, or
  with borrowed money, in the auctions and at night too.
- Dividends, bonuses and splits applied on their day; the portfolio, its performance beside NIFTY 50,
  and a tax report.

### Paper trading

- Opened with one click from a signal or by hand, filled at the bid or the ask, with a broker's and
  the exchange's charges line by line, from one paper bank.
- Closed at the target, the stop, the end of the intraday day or by hand, or carried overnight with
  its evening settlement and margin calls.
- Book profit, Cut loss and Hold hints with their reason; a chart, analytics and a bank statement.

### Running it

- Every tunable value edited in the app and saved as a numbered version that can be brought back.
- Two files, the books and the recorded data; earlier days moved into day files a tenth of the size;
  the books backed up every hour.
- Panes for the storage, the logs, the raw feeds, the time a price takes to reach the screen, and the
  app itself, with its updates and a way back.
- A disclaimer to accept each day, and a sign-in with an authenticator's code where other machines can
  reach the app.
- Free for noncommercial use, naming its author (PolyForm Noncommercial License 1.0.0).

### Known limitations

- Not yet watched on a live market: share orders in the auctions, a company event on a share held, a
  past expiry fetched from Upstox, and the charges for shares beside a real contract note.
- A cloud server and the Mac over Tailscale are written down (docs/deploy.md) and not tried.
- The defects known and not yet fixed are in docs/enhancements.md. One of version 1: a signal still waiting when
  the app stops stays "active" in the history.
