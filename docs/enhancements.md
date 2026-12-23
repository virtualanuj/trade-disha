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
(in the code, plan.md or a commit) still names one request. The next is **94**.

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

### 93. Admin opens with a one-time code (22/12/2026)

**Asked:** how can the Admin menu be secured? Clicking Admin should ask for a dynamic password
that comes from something only the authorised user has.

**Decided (by the owner):**
- The 6-digit code of an authenticator app, set up by scanning a QR code in the terminal.
- It covers all of Admin, and applies wherever it has been set up; until then Admin is as before.
- A new key does not end an old one: each works until the admin removes it.
- A server is deployed with keys made beforehand, so nobody logs in to it to pair a phone.
- The admin can switch the lock off though keys exist: on for the server, off on the Mac.

**The builder's calls:**
- One key per phone, by name. Keys are made on the machine only, never on the page. The page
  will not remove the last one, which would open Admin to everyone.
- Admin locks again after 15 minutes without use, and at a restart. Five wrong codes stop all
  codes for 5 minutes, then for longer each time, up to an hour.
- The keys for a server are never in git: they are in its settings file, which is ignored.
- Parameter values stay readable, as the signal cards show them; changing them is locked. The
  top bar's Login and Logout are locked too. Paper trades are not.

**Built** on 22/12/2026 (milestone E93; spec §14.5); the owner has opened Admin with a phone's
code. Still to be seen: a server started with keys made beforehand (item 86).

### 94. Registered users, by invitation (22/12/2026)

**Asked:** use the one-time codes for user registration, so others can use the app on the server.
The registration page has a disclaimer and terms the person must accept, which cover showing them
the signals.

**Decided with the owner:**

- People register by invitation and sign in with their phone number and an authenticator code. No SMS.
- Two types besides the owner: a trader has their own paper trades and bank; a viewer sees prices,
  charts and signals only.
- Sign-in is for the server only. The Mac opens straight in.
- The terms put a user's own decisions and losses on the user, and say the app is for education only.
- Users see live data. The owner gets the consents before going live.

**Checked, and told to the owner** (a reading, not legal advice): as things stand, sharing the live app
is not allowed. Upstox's API policy bars showing its data to others, paper trading platforms
included. SEBI's circular of 08/05/2026 allows price data for education only when it is 30 days old.
Signals given as a business may need research analyst registration. Neither the terms nor the words
"education only" change that. The sources are in the plan of this item (plan.md, E94).

**This reverses** intent.md's "Out of scope" (other users, a sign-in in the app); to be merged there
at the next compaction.

**The builder's calls:** on the live feed or a replay nobody else can be invited until the owner has
recorded both consents and filled in the terms' blanks. At most 10 people. Sessions last 7 days and
links 48 hours. The server's Caddy password stays in front. A viewer is not shown the trades'
parameters, as they hold the bank's opening balance.

For the traders: every one starts with the same opening balance, default lots and charges, from the
shared settings, and a changed opening balance is a deposit in every bank. Taking a signal ends it
for that trader alone; the others can take it until it lapses, and no new signal fires on that market
before then. Nobody sees another trader's trades in the app, the owner included. The open trades of
someone removed run to their own exits.

**Built:** accounts, registration, sign-in, the terms and viewers (E94.1, spec §14.6), and each
trader's own trades and bank (E94.2, spec §8.11).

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
- Refresh on the expiry week's chart, pressed on the live feed (item 89).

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
CPER for silver. COMEX futures are paid (CME) and not planned.

### Signal alternatives not chosen

From item 6 (13/11/2026), kept for when the shadow scorecard is read: order flow as a
fourth evidence group in the bias (it would still fire only at the minute close, and
averaging dilutes it); tuning persistence and thresholds on the existing inputs (fewer
false signals only by making them later). Also left out then: targets and stops sized
from theta, gamma and vega, and the 30-level order book.

### NSE gold and silver ETFs

Nippon India's Gold BeES and Silver BeES were shown as rates and taken out "for now"
(item 78, 17/12/2026). They can come back as an NSE display of their own; git keeps their
tracker, removed in Milestone E78.
