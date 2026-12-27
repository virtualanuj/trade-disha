# TradeDisha — Enhancements

The companion to [intent.md](intent.md): every improvement asked for after release
1.0.0, as it was asked, with what was decided, by whom and when, and where it was built.
The design is in [spec.md](spec.md) and the milestones in [plan.md](plan.md).

From time to time the owner compacts by hand: the enhancements are merged into intent.md
as if they had always been requirements, and the merged items are taken out of this file.
Until an item is merged, intent.md and this file together are the requirements. Wording
below such as "since", "now" or "superseded" is as of the request.

**Merged into intent.md and removed from here:** items 1 to 85 and 87 to 103. Their full
text, with the owner's decisions and the builder's calls, is in git:

| Items | Merged on | Read them with |
|---|---|---|
| 1 to 22 | 25/11/2026 | `git show f06ba34:docs/enhancements.md` |
| 23 to 32 | 27/11/2026 | the same |
| 8c, 33 to 47 | 10/12/2026 | the same |
| 48 to 76 | 16/12/2026 | `git show feef431:docs/enhancements.md` |
| 77 (the three apps) | 18/12/2026 | [tdv2.md](tdv2.md), its plan |
| 78 to 85, 87 to 92 | 22/12/2026 | `git show e915199:docs/enhancements.md` |
| 93 to 103 | 25/12/2026 | `git show 6181b43:docs/enhancements.md` |

What each merge changed in the requirements is in plan.md ("Docs baseline", "Milestone E77.11a" and
the two "Docs compaction" entries). The numbers carry on, so a reference to an earlier item (in
plan.md or a commit) still names one request. The next is **115**.

## Requests

### 86. Run an app on a cloud server (20/12/2026)

**Asked:** the live app, opened from anywhere, running on a server of the owner's own.

**Decided (by the owner, 20/12/2026):**
- Oracle's cloud (OCI), in Mumbai, on a free account; the owner has a domain.
- The server runs the full app by default, or the NSE or bullion app instead, one at a
  time. It has an Upstox account of its own; the Mac uses another.
- The page is behind the app's own sign-in (item 108, 25/12/2026), which replaced one username and
  password asked by Caddy. No social login.
- Everything is automated: Terraform for the cloud, scripts for the server, and
  `make deploy` to ship a new version from the Mac.

**To check first:**
- Coinbase's data (item 98) is for the owner's own use. Showing it to anyone else needs its
  permission.
- The plan is from before shares (item 103). Their ticks are an estimated 35 GB a month, too many
  for the disk it chose, and its commands do not know the `shares` app or a list of apps (the note
  at the top of deploy.md).

**Not built.** The plan is [deploy.md](deploy.md), Part 3; its first two parts were items
84 and 85. intent.md names it as planned ("The apps").

### 104. Run only the tests a change needs (25/12/2026)

**Asked:** "refactor code and test to minimise the tests to be run for a code change. use clean
code principals. save your findings in docs/refactor.md".

**Decided (by the owner, 25/12/2026):**
- pytest-testmon picks the backend tests, by the functions each test ran.
- The costly files, which most tests run through, are split.
- `make check` stays full, but leaner: it repeats no test, and runs them in parallel.

**The builder's calls:**
- `make test` is the picking; `make check` never picks.
- testmon misses what a test uses without running it, such as a setting's default, so
  `testsupport:affected.py` adds those tests from the imports. When it cannot tell, it runs
  everything.
- testmon's record stays on this machine. Its server option is never used.
- A test lives in the lowest place that can run it: its package, then a lean app, then the full app.

**Where:** the findings and figures are in [refactor.md](refactor.md), the design in spec §29 and
the stages in plan.md (E104).

### 105. Working on it from a new machine (25/12/2026)

**Asked:** "What are instructions for a developer cloing and using this repo on a new machine with
a different claude subscription to work on this repo?"

**Decided (by the owner, 25/12/2026):** the answer is kept in the repository, in README.md for people
and in CLAUDE.md for their Claude.

**The builder's calls:**
- Four rules that were only in the owner's own Claude settings and notes are in CLAUDE.md: uv alone,
  no design or plan files of their own, end-to-end tests from source, and the `user-login` branch
  left alone.
- Nobody copies another person's `.env` or `data/`: each developer has their own Upstox token.

**Where:** README.md ("On a new machine") and CLAUDE.md.

### 106. A licence, and the author's name on the page (25/12/2026)

**Asked:** "what license is right to allow users to fork and use the repo for personal use but no
commercial use and have to mention the original author even for personal use", then "what about
footer".

**Decided (by the owner, 25/12/2026):** the PolyForm Noncommercial License 1.0.0, with a
`Required Notice:` line naming the author, and a footer on the page.

**The builder's calls:**
- The licence makes the credit binding on copies that are shared. No common licence asks it of
  private use, so README.md requests it there and the footer shows it.
- README.md says that an individual trading their own account is personal use, and that selling the
  app or its signals, managing other people's money or a paid service is commercial.
- The footer is on every page of every app, and has no switch to hide it.

**Where:** `LICENSE`, README.md ("Licence"), `core/components/Footer/Footer.tsx`; spec §11.1.

### 107. A disclaimer to accept each day (25/12/2026)

**Asked:** "A disclaimer shown to user when using the app for the first time every day (opening the
app or performing first action in the app for the day) which user have to accept to go forward.
Disclaimer ensures no libility of the auther or any losses or damanges to the user." Then: "A way to
accept disclaimer from command line for scripts and tools and in case of user is locked out due to a
bug or error." And, once built: "discliamer should apear on the app screen in the center covering 75%
of the screen so app is visibile in the back but not usable until user accept. what about a path when
user doesn't want to accept and continue (a button which closes the app having the right label)" Then: "Improve the copy of Disclaimer,
heading should be simple. move the accept and continue button before I do not accept button. Improve
look and feel of the disclaimer box as well." And the owner's own wording to consider: "Shared for
personal study and informational discussion only. I am not a SEBI-registered Investment Adviser or
Research Analyst, and this is not a buy/sell recommendation or signal. Securities market investments
are subject to market risks; past performance does not guarantee future results. Do your own research
or consult a SEBI-registered professional before trading." Last, on seeing it: "Make The author, Anuj
Jain, is not a SEBI-registered Investment Adviser or Research Analyst. as a info text first sentence
in the disclaimer box. Points table follow that. move accept and continue button on the same raw as
the checkbox, place don't accept button on the bottom right side (leave reasonable gap between the
right edge and button). Make the box 10% smaller overall. make the text size a bit bigger for the
text" Then the first text became the owner's wording above, whole, naming the author: "Repetition is
fine."

**Decided (by the owner, 25/12/2026):**
- Each acceptance is kept in the database, and the server refuses changes until the day's is there.
- A page left open overnight is covered at midnight IST.
- The user ticks a box, then presses Accept.
- The command line can accept it too.
- The app shows behind it, dimmed and out of use, with the disclaimer over two thirds of the
  window (three quarters at first, then a tenth smaller).
- The owner's wording comes first, word for word, above the points, which say some of it again.
- Accept is beside the box; a second button, at the bottom right, does not accept and closes the app.

**The builder's calls:**
- The wording, "as far as the law allows": no disclaimer rules out all liability. A lawyer should
  read it before other people rely on the app.
- In the points, "not a signal" is "its signals are not recommendations", as the app calls them
  signals itself.
- One acceptance counts for every browser and app on the database; changed wording is asked again.
- The server carries on meanwhile: recording, signals, and open trades' targets and stops.
- Not accepting closes the page, not the server, which would leave open paper trades unwatched and a
  hole in the recordings. A browser may not let a page close its own tab: then a screen says that the
  app is closed.
- The command writes to the database itself, so it works when the page or the server's route does
  not. Each record says whether the page or the command accepted, as a scheduled `--yes` means that
  nobody read it.

**Where:** `core:disclaimer.py`, `core:api/disclaimer.py`, `core:api/deps.py`,
`core:tools/accept_disclaimer.py`, `core/components/Disclaimer/Disclaimer.tsx`; spec §10.5.

### 108. Sign in with an authenticator code (25/12/2026)

**Asked:** "authentication for user (refer user-login branch) using a simple QR code to sign-up and
using an authenticator app for 6 digit opt. Auth is required when the auth setting is on in config. By
default one User is created with the user mobile app already configured to generate otp. command line
to create additoinal users on need basis. Create the user either by command line command which is
needed before deployment to any cloud server."

**Decided (by the owner, 25/12/2026):**
- Every user is equal: the same trades, bank and Admin.
- The QR code comes from the command only. There is no sign-up page.
- It replaces the password that Caddy was to ask for on the server (item 86).
- A browser signs in each day.
- Users are kept in the database; a line in a server's settings carries the first one there.
- Each user accepts the day's disclaimer (item 107) for themselves.

**The builder's calls:**
- Off by default, so the owner's own machine asks for nothing.
- A sign-in ends at midnight IST, when the disclaimer is asked again.
- One key per user, saved only once a code from the phone proves the scan. A lost phone gets a new key.
- With the sign-in on and no user, the app does not start.
- Wrong codes stop an address for 5 minutes and then longer, and a name for the rest of the day after 20.
  Someone who knows a name could so keep it from signing in anew that day; a browser already in stays in.
- Written afresh from the `user-login` branch, which stays a proof of concept: no roles, invitations,
  terms, consents or banks of their own, and no second lock on Admin.

**To know before adding anyone else:** a sign-in is no permission to share. Upstox's API policy bars
showing its data to others, and Coinbase's data is for the owner's own use (item 86).

**This reverses** intent.md's "The app has no sign-in of its own" and "A sign-in in the app itself" under
"Out of scope"; to be merged there at the next compaction.

**Where:** `core:users.py`, `core:codes.py`, `core:store/users.py`, `core:api/signed_in.py`,
`core:api/session.py`, `core:tools/users.py`; `core/lib/session.ts`, `core/components/Gate/Gate.tsx`; spec
§10.6. Still to be seen: a real server (item 86).

### 109. Fixes from a review of the repository (26/12/2026)

**Asked:** "review repository". The owner approved the findings and their fixes.

**Found and put right:**
- A split or bonus listed late divided the target and the stop a second time where the trader had set
  them since the ex-date, at the new price. The next price then met the "target" and everything held
  was sold. The day each level is set is now kept, and only those from before the ex-date are divided.
- A dividend listed after a later split or bonus had been done was paid on the shares as they were after
  it: five times too much on a 1:5 split.
- With the sign-in off, any website open in the browser could connect to the app's sockets and read the
  live state, the trades and the bank, and send the POSTs that have no body (log out of Upstox, close a
  trade, pay off a loan). Another site's page is now refused in every app, signed in to or not.

**The builder's calls:**
- Levels set before their day was kept count as set before the ex-date, as they did.
- An app only its own machine can reach takes its page from `localhost` or a loopback address alone, so a
  site that points its own name at the machine is refused too. Reading by a plain GET that way is still
  possible; closing it needs a list of host names.

**Not reviewed:** NIFTY's and the metals' bias and signals, the cTrader and Coinbase connectors, and most
of the page's components.

**Where:** `trade:shares/events.py`, `trade:shares/actions.py`, `trade:shares/store.py`,
`core:api/signed_in.py`; spec §8.13 and §10.7.

### 110. The Data view: the source of each tick, and more room (26/12/2026)

**Asked:** how to find where an item under "All" in Admin → Data comes from; then, of what was
offered, a source column, a wider Data view for more columns, and a way to open Data in a new tab
for more room still.

**Decided:**
- **Source** is the connection the tick came on (`upstox`, `ctrader`, `coinbase`), beside the
  instrument.
- The Data drawer is nearly as wide as the window. The other drawers keep their widths.
- **Open in a new tab ↗** in the drawer's header opens the view on a page of its own (`#data`).

**The builder's calls:**
- The source is noted as the tick arrives, not worked out from its key. In a replay, and on the
  synthetic feed, it is therefore `replay` or `synthetic` on every row.
- The page has no button in the top bar: it is reached from the drawer, or by its address.

**Where:** `core:feed/bus.py`, `core:connections/hub.py`, `core:api/raw.py`,
`core/components/DataDrawer/`, `core/components/Drawer/`; spec §10.3 and §11.2.

### 111. The app and its deployment kept apart (26/12/2026)

**Asked:** "ensure the deployment doesn't affect the application, the app should be deployable to
local, cloud vm or exposed using tailscale. App and deployment are decoupled. deployment type doesn't
affect the app."

**Decided:**
- One bundle for every type of deployment. A deployment sets settings, may put a proxy in front, and
  starts, stops or replaces the bundle; the app never asks which it is.
- The plan for a server on OCI (item 86) stays as it is. The Mac over Tailscale is a second option
  beside it (deploy.md, Part 4); neither is set up.

**Found in the review:** the app already kept to this. Nothing tested it, deploy.md did not say it, and
`/api/up` told a deploy the first market's hours only, so that the full app would have been restarted
while MCX traded.

**Where:** `core:main.py`, `core:api/session.py`, `core:tests/test_boundaries.py`,
`apps/nse/tests/test_reached_through.py`; spec §2.4; [deploy.md](deploy.md).

### 112. An analysis of signal accuracy, kept to be built on (26/12/2026)

**Asked:** "Analyse the data and provide recommendation to better signal accuracy. Save your
analysis and recommendations in docs folder in a .md file so the next analysis work can take it as a
base and build along and on top of it."

**Decided (by the owner):**
- NIFTY, GOLD and SILVER; the minis are left out.
- NIFTY and MCX are two analyses, never pooled: their patterns, sensitivity, volumes and greeks
  differ.
- A command reruns every table, so the next analysis starts from the same numbers.
- NIFTY's history for 17/12 to 24/12 is pulled from Upstox, to test changes on a replay.
- It recommends only: no parameter or rule changes with it.

**The builder's calls:**
- Gold's and silver's signals, never scored by the app, are walked over the future's 1-minute
  candles; a minute that touches both levels is a stop.
- The level sizes in force changed four times in the period, so every metal signal is also scored on
  one fixed pair (a 0.5% stop, a 1% target).
- A finding is kept only when it shows in both halves of the period or in more than one look; the
  rest are listed as not confirmed.

**What it recommends** (the owner's to decide; none is applied): NIFTY: keep the threshold at 0.65,
stop new signals at 13:00, take none on the day before expiry. MCX: take no gold signal, leave
silver's levels, pass over a strength of 80 and over, try a last signal time of 20:00, list the US
releases.

**Where:** [signal_accuracy.md](signal_accuracy.md); `nse:research/signal_report.py`,
`nse:tools/research.py` (`signals`), `nse:research/pull.py`; spec §21.3; signal.md §11.

### 113. A range for the entry bias, in each market's parameters (26/12/2026)

**Asked:** "how about moving entry threshold to a range for all markets in config?" It follows
item 112, which found that gold's and silver's strongest readings did worst, and NIFTY's best.

**Decided (by the owner):**
- Each market has an upper limit beside its threshold. Signals above it are kept as shadow
  signals, so the evidence keeps building.

**The builder's calls:**
- The threshold stays as it is and the ceiling is added beside it (`bias.entry_ceiling`,
  `bullion.entry_ceiling`), so that no saved parameter version needs converting.
- The ceiling is 1.0 in both markets: no upper limit, and nothing changes, until the owner sets
  one. 0.80 for the metals is item 112's recommendation, and the owner's to apply.
- What the ceiling holds back is fired by a second engine of the same class, as the shadow rule's
  signals are. They are marked `above_ceiling` as well as `shadow`, tagged "over limit" on the page,
  and scored apart from the shadow rule's.
- The metals' ceiling is one value for all four contracts, as their other parameters are.

**Where:** `core:engine/signal_common.py`, `nse:engine/signals.py`, `nse:market/part.py`,
`bullion:engine/signals.py`, `bullion:engine/desk.py`, both `parameters.py`; `SignalHistory`,
`SignalCard`; spec §7.4; signal.md §7.8 and §19.

### 114. A review of the code's quality, and what it found put right (26/12/2026)

**Asked:** "Improve code quality, review and provide recommendations".

**Decided (by the owner):**
- All four matter: what could go wrong, how easy the code is to change, the tests, and speed.
- Bugs and risky error handling are fixed, and the one or two largest classes are split where the cut
  is clean. Nothing else changes in what the app does, and the larger restructuring is written up, not
  built (Deferred, below).
- The three faults found in the signals are all fixed: minutes caught up after an outage fire nothing,
  the premium votes compare one strike with itself, and the future's minute is taken by its time. New
  days will not compare exactly with the recorded ones.
- A trade's result in R is measured against its first stop, the risk taken at the entry.
- Closing a trade stays one click.
- An app that other machines can reach, with nobody asked to sign in, does not start.

**Found.** The gates were strict and green already, so the findings are what a linter cannot see. No
fault on the normal path lost money, and the share book's rule of one transaction a fill holds
everywhere. The faults were on the paths taken when something fails (a write, two restarts at once, an
outage ending), in three signal sums, and in copies of the same logic that had drifted apart.

**Built in five parts** (plan.md, milestones E114.1 to E114.5):
1. *What happens when something fails.* Both books write before they change what they hold in memory;
   a sale by hand waits while its share is left alone; two restarts of a stream at once leave one
   open; one market that cannot load no longer stops the others; one bad line in the US releases file
   no longer drops every pause; a prune no longer holds up the prices; cTrader's refused token is
   refreshed once, not without end, and a forgotten token is gone from the file; Upstox's abandoned
   socket is closed; and the app does not start open to other machines without the sign-in.
2. *The three signal faults*, tests first, with the recorded days scored before and after.
3. *Two classes split*: the share book's fill ledger, and one watch for a silent feed in place of
   three copies.
4. *The page*: one rule for unrealised profit, R against the first stop, errors that say what the
   server said, edits not lost by a stray Escape, and fewer redraws a second.
5. *Tests and tooling*: the trade lifecycle tested where it lives, the tests' `type: ignore`s removed,
   a lint rule for the wall clock, and a build that fails without touching the bundle that is there.

**The builder's calls:**
- The refusal to start has a way round, said outright: `TRADEDISHA_OPEN_BIND=true`. The benchmark's
  container (`make bench-docker`) listens on every address with the sign-in off, and only its own
  machine reaches its port; it sets the key. Nothing else does.
- A market after the first that cannot load is undone and logged, and the app starts without it. A
  broken later market is then only in the log, not a failed start. The first market still fails the
  start.
- Every save, refresh and forget of cTrader's credentials blanks the secret and tokens of the rows
  before it, not the forget alone: only the set in force holds any. Migration 002 does it once for a
  file from before.
- A refused cTrader token is replaced once for a stream, and only when it was the token that was
  refused. An account or a symbol cTrader refuses is not answered with a new token.
- A sale placed by hand while its share is in doubt is still accepted, and waits (spec §8.13).
- Upstox's wait before a reconnect starts again from one second only once a price has come. A feed
  that connects and drops with no price, at night say, is retried up to 30 s apart.
- A prune leaves half the event loop to the rest of the app, so it takes about half as long again
  (two minutes for 11.6 million rows) and the prices and the page do not stall.

- *The signals.* A minute counts as missed when it is worked out later than its market's own age of a
  live feed after it was due (5 s for NIFTY, 15 s after the offset for the metals), or, for NIFTY, when
  the index did not tick in it. It fires nothing, ends no signal as reversed and sets no side up; its
  bias is still stored and a signal on offer still lapses. The card's reason is the one it has for a
  silent feed. A metal's quiet minute is not missed for being quiet: it is an ordinary one when the
  contract's next tick, which closes it, comes within that age, and a missed one when it comes later.
- The premium votes follow the strike at the money now back through the window; `iv_change` is left
  comparing each minute's own at-the-money IV. "A 10 % rise is a full vote" became the parameter
  `premium.confirmation_full_rise`.
- The future's VWAP is taken at the minute too, not its close alone: one vote reads both.
- On expiry day an option with no delta, or one of 0, gets the percentage levels. Its levels were one
  tick either side of the entry.
- A replay flat out now closes a metal's minute when the clock says it has ended, as the app does
  live, so a contract that does not trade for a while into the next minute is worked out at its
  offset in both.

- *The two classes split.* The ledger reads the database alone, where the book's fill code read
  the book in memory: inside the transaction the database is what will be true. The book no
  longer reads itself again after a fill that failed; nothing was put in it.
- One rule for a silent feed, hours first: out of its hours a market has no outage, and "ticks
  have flowed" starts over. NIFTY's copy looked at the ticks first. They differ for a silence
  that begins before the open and runs into it: its start is no longer logged by the timer, and
  the tick that ends it logs it whole, with the same repair and the same marked fills.
- MCX and the shares gain what only NIFTY had: a silence no timer pass fell inside is logged
  when the next tick shows it (`bullion_gap`, `share_gap`), the open trades are marked first and
  the minutes are put back. Both ticks must be in the market's hours: MCX's price from before the
  open and its first trade at 09:00 are no silence (the review of the whole change found one logged
  every morning).
- The three streams share the wait before a reconnect and the closing of the socket left. Each
  keeps its own longest wait (30 s for the exchange feed, 60 s for the spot and world prices):
  the plan said to make them one, and the exchange feed should not wait longer than it did.
- Upstox's "a 401 means log in again" is in one place (`upstox:rest.py`). The last-price call,
  which tries a second address on any other failure, and the history tool, which waits when
  asked to slow down, keep their own.
- The metals' bias engine no longer keeps a history of chart lines that nothing read.

- *The page.* R against the first stop is the result and the average; "Risk : reward" in a
  trade's detail stays on the target and stop as they stand, beside which it is shown. A trade
  that filled at or past its first stop has no R (item 47.13, now closed).
- The bank shows "Unrealised —" while a trade or a share in it has no price. It showed the sum
  of the others.
- A drawer with unsaved work asks whichever way it is closed, the Close button too; the plan
  named Escape, the backdrop and the title. Escape in a box with text leaves the box first, in
  every drawer. Config's editor is kept while another of its tabs shows: without that, a click
  on Factors lost the same edits with no question.
- A ticket the server refuses is asked for again every 5 seconds while the refusal shows.
- Every failed call says the server's reason when it gave one. cTrader's calls go through the
  same code as the others, so one without a reason reads "request failed (502)", not the path.
- The lines of the US releases file that could not be read (part 1 put them in bullion's status)
  are a banner on the MCX tabs.
- Chart bars are not sent, and their lines not worked out, while no page takes them: the
  score tool and the tests paid for them. Reading a chart's ticks "by key" was already how the
  database ran it (0.7 s for two keys of a 2.3 million row day); nothing changed there.

- *Tests and tooling.* The book's life is tested in `trade` on signals made by hand; NIFTY's tests
  keep the five cases that need its engine, chain or parameters. The other NIFTY tests that use
  the paper harness (the bank, charges, levels, hints, lots, the day, carried trades) stay where
  they are, now with a bank behind every trade (Deferred, below).
- A test keeps the tests free of `type: ignore`, and another keeps each package's declared
  libraries equal to what its code imports; neither was in the plan, and without them both would
  drift back.
- Where a test puts something in place of a method on an object made for that test, it goes
  through one helper (`stand_in`), not `monkeypatch`: the helpers that build such sessions are
  called from some 25 places that would each have needed the fixture. Nothing is put back, as
  the object ends with the test.
- `make dev`: Ctrl-C was found to stop the backend already. What did not was the frontend ending
  by itself, and that is what was fixed.
- One `noqa` was added: Upstox's company events give a day with no time, which the new rule
  cannot tell from a time without its zone.

**Where (part 1):** `trade:trades.py`, `trade:trade_store.py`, `trade:shares/book.py`,
`trade:shares/events.py`, `trade:api/common.py`; `core:connections/hub.py`, `core:market/session.py`,
`core:store/ticks.py`, `core:main.py`, `core:logs.py`, `core:api/invalid.py`; `nse:market/part.py`;
`bullion:market/us_events.py`, `bullion:market/part.py`; `ctrader:connection.py`, `ctrader:auth.py`,
`ctrader:feed/stream.py`; `upstox:feed/client.py`; spec §6.1, §8.1, §8.12, §8.13, §9.2, §10.7, §14.2,
§10.1, §15.1, §15.2, §26, §28.

**Where (part 2):** `core:engine/signal_common.py` (`caught_up`), `core:market/candles.py` (`upto`,
`vwap(upto=)`), `nse:engine/signals.py`, `nse:engine/bias.py`, `nse:indicators/premium.py`,
`nse:market/chain.py`, `nse:parameters.py`, `bullion:engine/signals.py`, `bullion:engine/desk.py`;
spec §5.3, §20.1, §20.3, §21.1, §21.2, §26; signal.md §4.1, §4.3, §7.1, §19; signal_accuracy.md
(Faults, Log).

**Where (part 3):** `trade:shares/ledger.py`, `trade:shares/book.py`; `core:market/gap_watch.py`,
`nse:market/part.py`, `bullion:market/part.py`, `bullion:market/tracker.py`,
`shares:market/part.py`, `bullion:module.py`, `shares:module.py`; `core:feed/reconnect.py`,
`upstox:rest.py`, `upstox:feed/client.py`, `upstox:market/backfill.py`, `ctrader:feed/stream.py`,
`coinbase:feed/stream.py`; `bullion:engine/bias.py`; spec §4.2, §6.4, §8.12, §13.1, §23.2, §32.2.

**Where (part 4):** `trade:api/trades.py` (`first_stop`), `trade:trade_store.py`;
`modules/trade/lib/risk.ts`, `summary.ts`, `tradeStats.ts`, `useTradeRows.ts`, the Bank, OpenTrades,
TradeLog and TradeTicket components; `core/api/client.ts` (`refusalOf`), `connectors/ctrader/api.ts`;
`core/components/Drawer`, `ConfigDrawer`, `DataDrawer/Storage.tsx`, `Live/Live.tsx`, `TopBar`,
`PriceChart`, `BiasBar`; `modules/shares/components/ShareList`, `SharesLive`;
`modules/bullion/banner.ts`; `core:market/chart_bars.py`, `core:market/session.py`; spec §8.3,
§8.5, §11.2, §11.4, §13.3, §13.4, §27.1.

**Where (part 5):** `testsupport:trade_book.py`, `testsupport:paper.py`, `testsupport:app.py`
(`fastapi_app`, `stand_in`, `connected`), `testsupport:definitions.py`, `testsupport:affected.py`;
`trade:tests/test_book.py`, `core:tests/test_own_site.py`, `core:tests/test_typed_tests.py`,
`core:tests/test_boundaries.py`; `backend/pyproject.toml` and eight packages' `pyproject.toml`;
`nse:tools/research.py`; `scripts/build.sh`, `Makefile`; spec §2.3, §28, §29.1, §29.2. From the
review of the whole change: `trade:trades.py` (`_opened`), `core:market/gap_watch.py`; spec §4.2,
§8.1, §26.

### 115. The books in a file of their own, backed up daily (27/12/2026)

**Asked:** a review of how the data is stored, read and reported, and what would suit the app now
and later; then, of its six recommendations, the first two: the database split by lifetime, and a
backup. "Backup daily on the local machine only, backup on cloud server should be part of cloud
deployment task."

**The review found** (on the live file, 3.0 GB after nine recorded days): the two tick tables and
their four indexes are 2.4 GB, `bias_minutes` 365 MB, and everything that cannot be made again
(trades, the bank, signals, parameters, users, logins) under 50 MB, all in one file with no backup
anywhere, the broker's tokens travelling with every copy made for a replay. SQLite is the right
engine for one process on one machine; what was wrong was one file and one fate for three kinds of
data.

**Decided with the owner:** build the split and the daily local backup; a copy off the machine is
part of the cloud server's work (deploy.md, Part 3).

**The builder's calls:**

- One connection, two files: the recorded file is attached, and every statement goes on naming
  its tables plainly, so the stores, the engines and the tools' queries are unchanged.
- What is recorded: ticks, candles, chain and bias minutes, the option charts' candles, GIFT
  Nifty, the institutions' figures, the market days, the prune's own tables, feed events and
  latency. Signals and their outcomes are books: an outcome cannot be worked out again once its
  ticks are pruned.
- An existing database is not divided by the app: it runs as it was, says so in the log at each
  start, and takes no backup, until the owner runs `make split` with the app stopped. The split
  renames the file that is there to be the recorded one and copies only the books, so 3 GB of
  ticks are not rewritten.
- The day's backup is taken at the start and every hour, in place of the day's earlier one: one
  file a day, as asked, and an hour lost at most. 14 days are kept, in `data/backups/`.
- The backup holds the logins and keys, as the books do: it is on the same disk under the same
  account. Nothing on the page shows a failed backup; it is in the log.
- The tests take no backup unless they ask for one.

**Found on the way:** a research day rebuilt a second time kept the first run's ticks, since only
the books' file was removed before it was made again; fixed with its test.

**Not built** (the review's other recommendations, under Deferred): a tick file per day and closed
days archived to Parquet; `bias_minutes` made smaller; DuckDB for the research tools; the page's
reports from daily roll-ups. And: a migration cannot yet add an index to a recorded table that
already has rows (none does).

**Where:** `core:store/db.py` (`Schema.recorded`, `connect`, `read_only`, `schema_of`, `tables`,
`database_files`), `core:store/backup.py`, `core:tools/split.py`, `core:tools/backup.py`,
`core:tools/compact.py`, `core:store/ticks.py`, `core:store/owners.py`, `core:market/days.py`,
`core:api/data.py`, `core:main.py`, `core:config.py`; `nse:store/__init__.py`,
`shares:store/__init__.py`, `nse:tools/score.py`, `nse:tools/research.py`,
`nse:research/rebuild.py`, `testsupport:bench.py`; `Makefile`; spec §3.1, §9.1, §9.2, §9.3;
plan.md "Milestone E115".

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

### 84.1. Signals that can no longer be traded

Raised with item 84 (20/12/2026). New signals now run up to the market's close, but a trade
is squared off at the latest ten minutes before its contract stops trading, and none opens
after that. So a NIFTY signal from 15:20 on expiry day, and a bullion signal in MCX's last
ten minutes, is shown but cannot be taken. To decide: leave them, or stop signals when
trades stop (by the cut-off parameters, or by a rule).

### 98.1. Which world price the metals' view reads

Raised with item 98 (23/12/2026). `world_metal` reads the spot price; `bullion.world_price` can
make it the world future, whose trades matched COMEX's where spot sat about 0.4 % lower. To
decide: after about five recorded days, compare the vote on each.

The import duty in the card's comparison (`bullion.import_duty_pct`, 15 %: 10 % customs duty and
5 % AIDC) is by press reports since 13/05/2026, for the owner to confirm.

### 102.1. Time decay and the greeks in NIFTY's signals

Built and off (item 102, 24/12/2026): `signal.max_decay_pct` and `signal.level_greeks`. Over 26
replayed days neither earned its place: the decay limit was worse in the second half, and one day
gave all the levels' gain (the figures are in plan.md, Milestone E102). Of the six expiry days,
where decay matters most, only one was recorded live. To decide: try both again once more expiry
days have been recorded.

`iv_change` is off too, and was about 100 times too weak until item 101 put NIFTY's IV in percent.
Switching it on is for a replay with `nse:tools/score.py` to argue.

### 103.1. The auction for a short sale nobody sold back

Raised with item 103 (24/12/2026). NSE's and NSE Clearing's own pages did not open that day, so the
rule is from brokers' pages and a search engine's reading of the clearing house's: the highest price
since the sale, or 20 % above the auction day's close, and a penalty of 0.05 %. To check
against NSE's own text; both figures are parameters (`trade.share_auction`,
`trade.share_charges`).

### Still to be seen live

Built and tested, but not yet watched in the running app on a live market:

- the full and NSE apps' live figures (item 79): `make bench-attach` in market hours;
- a whole trading day on the Analytics Token, and the 08:45 start (item 85);
- a live start that fetches the holiday lists, and the hourly refresh (item 88);
- Refresh on the expiry week's chart, pressed on the live feed (item 89);
- the morning's fetch of the FII and DII figures (item 93);
- a live start with all three connections, Upstox, cTrader and Coinbase (item 98);
- shares (item 103): how often they tick, and so how fast the disk fills; Upstox's feed in the
  opening and the closing auction; fills, charges, interest and pledge fees beside a real contract
  note; a company event on a share held on its ex-date; a share locked at its circuit limit.

## Deferred

### Strike ladder (ATM ±3)

Signals that recommend, and score, options from three strikes in the money to three out
of the money instead of the ATM strike alone. Analysed on 17/11/2026 in
[strike_ladder_analysis.md](strike_ladder_analysis.md) (complexity, performance and data
needs); nothing is built.

### Signals for shares

Decided with item 103 (24/12/2026): shares are traded by hand first, and signals for them come
later, as work of their own. Every share on the list is recorded meanwhile (`share_ticks`).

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

### From the review of the code's quality (item 114)

Recommended on 26/12/2026 and not built, each with what would justify it:

- **The settlement desk out of `PaperTradeManager`** (about 250 lines, in the shape of `LoanDesk`), and
  the share book's other two seams (its sessions, its read-only views). When either class is next
  changed for a feature.
- **One signal lifecycle for NIFTY and the metals**: a `SignalBook` in core for what the two engines
  share (ending a signal, its expiry, the re-arm, the range). When a third market gets signals.
- **`Session`'s tick recorder and chart wiring** as units of their own.
- **Bullion signals scored live**, tick by tick as NIFTY's are, instead of on 1-minute bars in the
  research report. When the metals' signals are next analysed.
- **Chart lines kept as running state**, and **the bank's summary remembered** until the database
  changes. Both need a measurement first (`loop_lag` in `latency_samples`, `make bench`).
- **One reconnecting socket on the page** for `/ws`, `/ws/share` and `/ws/raw`, with a ping on the side
  sockets. It matters on a server, not on localhost.
- **The largest components split**: `TradeLog`, `TradeChart`, `OptionWeek`, `ShareBook`, `ConfigDrawer`;
  one hook for a form's submit, one shell for the tickets, and one IST helper in place of five copies
  of the offset sum.
- **Focus in drawers and tickets**: moved in, kept in, and put back on closing.
- **A narrow protocol for what `trade` is given**, so that "no network" is checked beyond its imports.
- **The rest of NIFTY's paper-trade tests moved to `trade`**: the bank, charges, levels, hints, lots,
  the day's end and carried trades are the book's own and need no market. `testsupport:trade_book.py`
  would need quotes, holidays and a settlement price first. When those tests are next changed.
- **A result in R that keeps its sign**: a small loss reads "0.0 R" in a trade's detail.
- **From the review of the data's storage (enhancement 115), not built**: ticks in a file per day
  (a prune becomes a file removed, one index in place of two), closed days archived to compressed
  Parquet and read back for a replay, to be measured on one day first; `bias_minutes` smaller (its
  breakdown compressed, or the votes as a narrow table); DuckDB over the files for the research
  tools, never in the running app; the page's reports read from daily roll-up rows written at the
  day's end. A server database (Postgres) only when more than one process or machine must write.
- **Found by the review of the whole change, each small and none on the ordinary path**: a hint is
  written before its trade, so while the trade's row cannot be written a hint row is added at every
  pass; the future's candle "up to a minute" leaves out a bar still open from the minute before
  (`core:market/candles.py`, `upto`); a signal is taken out of memory before its end is written
  (both engines' `_end`), so a write that fails leaves the two apart until a restart; and, not
  confirmed, cTrader credentials saved while a token refresh is on its way may be overwritten by it.
- **Two suspicions not confirmed**: whether USD/INR still counts as fresh after 17:00, and whether one
  401 turns the Analytics Token off. Each needs its query or test first.
- Smaller: the session times written into `nse:research/stats.py`; entry points read once; the latency
  rows' cap of 20,000 samples; `vitest --changed` after a commit.
