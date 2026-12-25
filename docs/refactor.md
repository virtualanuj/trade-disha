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

**What is left to gain:** a changed default or constant still runs two tests in five, because every
test of the full app loads every package. That is stage 2.

## 3. Rules for a test that stays cheap

1. **Test at the lowest place that can run it**: a pure function in its package; a market's behaviour
   in its lean app; the full app only for what needs two markets at once or checks the whole suite.
2. **Start an app only to test the app.** Most of a market's logic can be called directly.
3. **A test that reads the repository's files** goes in `READS` (`testsupport:affected.py`), or no
   change to them will run it.
4. **Write to a running app through `on_loop`**, never from the test's own thread.
5. **Wait for a condition**, never sleep for a guess: the tests share the machine with seven others.
