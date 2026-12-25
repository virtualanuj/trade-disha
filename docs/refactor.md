# TradeDisha — What a code change costs to test

How many tests a change to the code has to run, what decides that number, and what was done to
bring it down (enhancement 104, from 25/12/2026). The rules for keeping it down are in
section 3; how the tests are picked is in [spec.md](spec.md) §29.1.

## 1. Findings

Measured on the owner's Mac (12 cores) on 25/12/2026, before any change.

| | |
|---|---|
| Backend tests | 2,528 |
| ...run one after another | 55 s |
| Of these, tests that need the whole app (`apps/full/tests`) | 749 tests, 30 s |
| Page tests | 1,180 in 140 files, 11 s |
| Tests the app gates ran again in `make check` | 93 backend tests and 60 page tests |
| `make check` | 108 s |

**1. Nothing chose the tests, so a change to one line ran all of them.** The tests a change
really needs are few. By the functions each test runs:

| Change | Tests it needs |
|---|---|
| The code of one function | half need 23 or fewer; a quarter more than 109; one in ten more than 306; at most 1,164 |
| A function added to or taken out of a file, or its arguments changed | half need 91 or fewer |

**2. Choosing by folder or by import finds far too many.** For one changed file, weighted by how
often each file has changed so far, half of the changes need more than:

| Chosen by | Tests |
|---|---|
| The packages that depend on the changed one | 1,171 |
| The test files that import the changed file, directly or through others | 660 |
| The functions each test ran the last time | 161 |

**3. The whole-app tests are the expensive ones.** They are three in ten of the tests and more
than half of the time, and starting the full app runs code of every market. 329 of the 749 run
shares code and 403 bullion code, though few are about either. So a change to a shares function
needs 78 tests on average, most of them about something else.

**4. A few files are used by nearly everything**, whatever chooses the tests:
`core:connections.py` (464 tests run its code), `trade:trades.py` (674), `trade:bank.py` (689),
`core:modules.py` (530), `core:store/ticks.py` (436).

**5. Choosing by the functions a test runs misses definitions.** A setting's default, a
parameter's bounds or a table of constants is used without running any code of its file. Changed
alone, no test is chosen, or too few: a changed default in `nse:config.py` or a field in
`core:api/schemas.py` chose none, and one in `trade:parameters.py` 7. The same goes for a file
read as text (a document, SQL, TOML).

**6. The suite was ready to run in parallel** and never had. On eight processes every test
passed the first time, in 12 s.

**7. Some tests were slow for no reason.** The citation check read spec.md again for every citation
(2.0 s, now 0.2 s), and the check that no order path exists loaded the connectors again for every
import it looked at (1.4 s, now 0.2 s). Both read the whole source tree, so they run on every change.

**8. Some tests could fail at random.** 42 lines in 16 test files wrote to a running app's database
from the test's own thread, while the feed saved ticks on the app's loop with the same connection.
Now and then the two met and one failed (`cannot commit - no transaction is active`): in the
parallel runs about once in seven, always in `test_expiry_when.py`. The app itself writes on its
loop alone. The tests now do too (`testsupport:app.py:on_loop`).

## 2. What was done

### 2.1 Pick the tests, and stop repeating them

- **`make test`** runs what a change needs. It adds four things to testmon's choice: the tests that
  import a changed definition, the property tests that import a changed file (their random
  examples run different code each time, so a record of one run is not enough), the tests that
  read a changed file as text, and everything when it cannot tell. A test that failed runs again
  until it passes.
- **`make check` stays full**, and never picks. The backend tests run on up to eight processes. The
  app gates keep what only they can show, that a lean app does without the packages it leaves
  out: mypy, collection, the smoke test and the page's bundle. They no longer repeat tests.
- The page's tests are `vitest run --changed`, told to run them all when the test configuration
  changes: vitest's own pattern for that never matches a `vite.config.ts`.
- One scanner of imports (`testsupport:imports.py`) in place of the three that the boundary test,
  the order check and the gates each had.

| | Before | After |
|---|---|---|
| `make check` | 108 s | 54 s |
| Every backend test | 55 s | 12 s |
| `make test`, nothing changed | — | 2 s |
| ...one function of `nse:indicators/oi.py` | all, 55 s | 44 tests, 5 s |
| ...one function of `trade:trades.py` | all, 55 s | 137 tests, 9 s |
| ...a document | all, 55 s | 42 tests, 2 s |
| ...a default in `nse:config.py` | all, 55 s | 1,096 tests, 14 s |
| `make test`, the first run | — | 19 s |

About 25 of the tests in every run read the source tree as text (boundaries, citations, order
paths). They take about a second together.

**Is the choice safe?** It was tried on random breakages, one at a time, in a throwaway copy of the
code: a number, a word or a comparison changed in a function, a field's default or a constant.
Each time the full suite ran, then `make test`, and every test that failed in the first had to be
among those the second picked.

- The first 48 breakages that some test caught found the two gaps now closed: a property test
  that had drawn other examples while it was recorded, and six tests of tools that load every
  installed package. They also showed up finding 8. One broke the picker itself, which then
  stops with an error rather than passing.
- On the finished picker, 101 changes were tried and 55 broke at least one test. **Every failing
  test was picked, each time.** For a change in a function half the picks were 58 tests or fewer
  (at most 559); for a changed default or constant, half were 1,148 or fewer.

What it can still miss: a test that reads a file in a way nothing declares, and a function that a
test reaches only on some runs and that is not a property test. `make check`, before a commit, runs
everything.

### 2.2 Each test in the smallest app that can run it

`apps/full/tests` held 751 tests, nearly all of them there because the full app was the only one the
fixtures could start. 513 moved to the app of their one market (338 to `apps/nse`, 158 to
`apps/bullion`, 17 to `apps/shares`); 238 stay.

- **A test starts the app whose folder it is in.** `client`, `settings` and `mcx_client` read the
  app from the test's path, so moving a file is all it takes. A lean app starts only its own
  markets, and its tests pass where no others are installed.
- **29 files tested several markets.** Those whose tests were really separate were split by market
  under the same file name. What both halves need went to `testsupport` once.
- **What stays in `apps/full/tests`** needs two markets at once (one market's ticks never reach
  another's candles, one bank for all) or looks at the whole suite (the app lists, the gates, the
  settings, the parameter sections).
- **The picker follows the apps.** A changed definition in `shares` no longer picks the NSE app's
  tests, which pass without that package installed (the app's gate shows it).

| Tests that a changed definition picks, half of the files need no more than | Stage 1 | Stage 2 |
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

| `make test`, a default changed in | Stage 1 | Stage 2 |
|---|---|---|
| `nse:config.py` | 1,096 tests, 14 s | 672 tests, 10 s |
| `shares:config.py` | not measured | 434 tests, 8 s |

**No test was lost.** The names before and after were compared. One is gone: a case of a table that
needed an app without MCX prices, now a test of its own (`test_a_ticket_with_no_mcx_prices_says_why`).

**What the moves showed up:**

- **A fault in the bullion-only app.** Its 10 s and 30 s charts did not follow the price until the
  app was restarted. NSE's part gave the charts their ticks, for every market, so an app without NSE
  had none. No test saw it because every chart test ran in the full app. The session feeds them now.
- **A gap in a check.** The test that every route runs on the app's loop listed the packages to look
  at by hand, and had missed `trade` and `shares`. It finds them itself now; both were in order.
- **Two tests that could fail at random**, both because the running app closed a real minute in the
  middle of the test: one compared stored biases for the minute that had just ended, the other had
  its signal reversed before it was traded. The safety trial met the first; running it sixteen times
  across a minute's end showed the second. The tests no longer share a minute, or a signal, with
  the running engine.

**Is the choice still safe?** The same trial, with new random breakages: 115 changes tried, 55 broke
at least one test. For 54 every failing test was picked. For a change in a function half the picks
were 58 tests or fewer (at most 404); for a changed default or constant, half were 690 or fewer.

The last one is a limit, and harmless. It left an NSE module that could not be imported, and 132
tests of the bullion and shares apps failed without being picked: on this machine every market is
installed, and an app imports each one before it keeps its own. The run was red all the same, with
145 picked tests failing. Another market's app can only suffer from a market that does not load or
that clashes with another, and both fail that market's own tests or the full app's.

### 2.3 The costly files split

Four files held several things that change for different reasons, so a change to one ran the tests of
them all. Nothing the app does changed, and no old name was left behind to import from.

| File | Lines | Now |
|---|---|---|
| `core:connections.py` | 617 | a package: `sources.py` (what a market may ask for), `connector.py` (what a connector declares), `stand_in.py`, `hub.py` |
| `trade:trades.py` | 1,411 → 1,010 | the manager; the trade is in `paper_trade.py`, its tables in `trade_store.py`, the summary in `trade_stats.py` |
| `trade:bank.py` | 612 → 362 | the bank; the statement is in `statement.py` |
| `trade:shares/book.py` | 1,704 → 1,517 | the orders; why one is refused is in `refusals.py`, what is held in `positions.py` |

Tests that `make test` runs, before and after:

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

The gain is in adding functions. A constant or a default is followed by imports, and the running app
still imports all of these files.

A split does nothing for a change inside a function: those were picked by the function already.

**Is the choice still safe?** The same trial with new breakages: 88 changes tried, 45 broke at least
one test. For 44 every failing test was picked; the last was again a market that could not be
imported (§2.2).

**A check that would have gone quiet.** `core:tests/test_no_orders.py` forbids the paper trades to
import the connections, and knew the module by its exact name. It covers the whole package now. A
check that names a module does not fail when the module moves: look for those when moving one.

### 2.4 What was not split, and why

- **`core:market/session.py` (862 lines) and the markets' `market/part.py` (747 to 878).** Each is one
  class that every test of a running app goes through from start to end, so its parts would be
  run by the same tests.
- **`nse:parameters.py` and `bullion:parameters.py` (790 and 788).** One section each, read as a whole:
  a changed default can reach any signal.
- **What is left of `trade:shares/book.py` and `trade:trades.py`** is one class each, whose methods
  share the open orders and trades.
- **Candidates for another day**, by size and with less to gain: `trade:api/trades.py` (656),
  `ctrader:feed/stream.py` (628), `nse:engine/signals.py` (615), `core:modules.py` and
  `core:store/ticks.py` (both run by most tests).

## 3. Rules for a test that stays cheap

1. **Test at the lowest place that can run it**: a pure function in its package; a market's behaviour
   in its lean app; the full app only for what needs two markets at once or checks the whole suite
   (spec §29.2).
2. **Start an app only to test the app.** Most of a market's logic can be called directly.
3. **A test that reads the repository's files** goes in `READS` (`testsupport:affected.py`), or no
   change to them will run it.
4. **Write to a running app through `on_loop`**, never from the test's own thread.
5. **Wait for a condition**, never sleep for a guess: the tests share the machine with seven others.
6. **A running app closes real minutes.** Do not write rows for the minute that is ending now; use
   earlier ones.
