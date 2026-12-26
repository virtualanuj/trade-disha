"""What to pull for each day, and the pull itself.

Each NSE trading day needs NIFTY spot and India VIX, the near-month future the app would
read that day, and the calls and puts of the nearest weekly expiry on every strike the
chain could have shown: the day's range widened by the chain's window and its re-centring
(`margin_steps`). The future and expiry come from the day's own instrument master through
`resolve_index`, exactly as the app picks them; a day the app did not record takes the
nearest earlier master, whose contracts were all still listed.
"""

from __future__ import annotations

import logging
import math
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from tradedisha.core.connections.sources import InstrumentSource
from tradedisha.core.feed.history import HistorySource
from tradedisha.core.instruments.models import Instrument
from tradedisha.nse.instruments.resolve import index_requests, resolve_index
from tradedisha.nse.research.history import HistoryStore, chunks

log = logging.getLogger(__name__)

SPOT_KEY = "NSE_INDEX|Nifty 50"
VIX_KEY = "NSE_INDEX|India VIX"
MASTER_LOOKBACK_DAYS = 10


@dataclass(frozen=True)
class DayPlan:
    """The contracts to pull for one past day."""

    day: date
    data_dir: Path  # where the day's instrument file was kept for the rebuild's replay
    future: Instrument
    options_expiry: date
    options: tuple[Instrument, ...]  # every call and put to pull for the day


@dataclass(frozen=True)
class DayReport:
    day: date
    spot: int  # candles
    future: int
    options: int  # contracts with any candle
    options_planned: int
    note: str = ""


def find_master(instruments: InstrumentSource, day: date) -> date | None:
    """The day whose instrument file serves `day`: its own, else the nearest earlier."""
    kept = set(instruments.recorded_days("NSE_FO"))
    for back in range(MASTER_LOOKBACK_DAYS + 1):
        if day - timedelta(days=back) in kept:
            return day - timedelta(days=back)
    return None


def plan_day(  # noqa: PLR0913 - the day, its file, and the range the chain could show
    day: date,
    instruments: InstrumentSource,
    master_day: date,
    out_dir: Path,
    spot_open: float,
    low: float,
    high: float,
    *,
    index: str = "NIFTY",
    margin_steps: int = 12,
) -> DayPlan:
    """The day's contracts, `master_day`'s instrument file kept in `out_dir` under the
    day's name."""
    instruments.copy_day(master_day, day, out_dir)
    master = instruments.recorded(master_day, index_requests([index])) or []
    r = resolve_index(master, index, day, spot_open, strike_window=1)
    step = r.strike_step
    lo = math.floor(low / step) * step - margin_steps * step
    hi = math.ceil(high / step) * step + margin_steps * step
    options = tuple(
        i
        for i in master
        if i.name == index
        and i.instrument_type in ("CE", "PE")
        and i.expiry == r.options_expiry
        and i.strike is not None
        and lo <= i.strike <= hi
    )
    return DayPlan(day, out_dir, r.future, r.options_expiry, options)


def plan_for(
    store: HistoryStore,
    day: date,
    *,
    instruments: InstrumentSource,
    out_dir: Path,
    kept: InstrumentSource | None = None,
) -> DayPlan | str:
    """The day's plan from its pulled spot candles, or why there is none. `kept` is the
    files an earlier pull copied into the research folder: the app's own file for a day
    goes when that day's ticks are pruned, and the copy still serves. Of the two, the file
    nearer the day is used, the app's on a tie."""
    spot = store.day_candles(SPOT_KEY, day)
    if not spot:
        return "no spot candles"
    found = [(find_master(src, day), src) for src in (instruments, kept) if src is not None]
    masters = [(m, src) for m, src in found if m is not None]
    if not masters:
        return "no instrument master"
    master, source = max(masters, key=lambda found: found[0])
    return plan_day(
        day, source, master, out_dir, spot[0].o, min(c.l for c in spot), max(c.h for c in spot)
    )


def _fetch(
    src: HistorySource,
    store: HistoryStore,
    key: str,
    frm: date,
    to: date,
    *,
    today: date,
    expiry: date | None = None,
) -> None:
    for a, b in chunks(frm, to):
        # a range that takes in today is fetched again: today may not have closed
        if b >= today or not store.pulled(key, a, b):
            store.add(key, a, b, src.candles(key, a, b, today=today, expiry=expiry))


def pull(
    src: HistorySource,
    store: HistoryStore,
    days: Sequence[date],
    *,
    instruments: InstrumentSource,
    out_dir: Path,
    today: date,
    kept: InstrumentSource | None = None,
) -> list[DayReport]:
    """Pull every day's contracts into `store`, skipping what is already there; a report
    per day."""
    if not days:
        return []
    for key in (SPOT_KEY, VIX_KEY):
        _fetch(src, store, key, days[0], days[-1], today=today)
    plans: list[DayPlan] = []
    reports: dict[date, DayReport] = {}
    for day in days:
        plan = plan_for(store, day, instruments=instruments, out_dir=out_dir, kept=kept)
        if isinstance(plan, str):
            reports[day] = DayReport(day, len(store.day_candles(SPOT_KEY, day)), 0, 0, 0, plan)
        else:
            plans.append(plan)
    wanted: dict[tuple[str, date | None], list[date]] = defaultdict(list)
    for p in plans:
        wanted[(p.future.instrument_key, p.future.expiry)].append(p.day)
        for o in p.options:
            wanted[(o.instrument_key, o.expiry)].append(p.day)
    for n, ((key, expiry), on) in enumerate(sorted(wanted.items(), key=lambda kv: kv[1][0])):
        if n % 50 == 0:
            log.info("pulling contract %d of %d", n + 1, len(wanted))
        _fetch(src, store, key, min(on), max(on), today=today, expiry=expiry)
    for p in plans:
        opts = sum(1 for o in p.options if store.day_candles(o.instrument_key, p.day))
        reports[p.day] = DayReport(
            p.day,
            len(store.day_candles(SPOT_KEY, p.day)),
            len(store.day_candles(p.future.instrument_key, p.day)),
            opts,
            len(p.options),
        )
    return [reports[d] for d in days]
