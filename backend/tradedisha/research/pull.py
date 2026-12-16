"""What to pull for each day, and the pull itself (E76).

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
import shutil
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Protocol

from tradedisha.instruments.models import Instrument
from tradedisha.instruments.resolve import resolve_index
from tradedisha.instruments.upstox_master import master_path, read_master
from tradedisha.research.history import HistCandle, HistoryStore, chunks

log = logging.getLogger(__name__)

SPOT_KEY = "NSE_INDEX|Nifty 50"
VIX_KEY = "NSE_INDEX|India VIX"
MASTER_LOOKBACK_DAYS = 10


class CandleSource(Protocol):
    def candles(
        self, key: str, frm: date, to: date, *, today: date, expiry: date | None = None
    ) -> list[HistCandle]: ...


@dataclass(frozen=True)
class DayPlan:
    day: date
    master: Path  # the master copied for the rebuild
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


def find_master(data_dir: Path, day: date) -> Path | None:
    """The day's recorded master, else the nearest earlier one."""
    for back in range(MASTER_LOOKBACK_DAYS + 1):
        path = master_path(data_dir, day - timedelta(days=back))
        if path.exists():
            return path
    return None


def plan_day(
    day: date,
    master_file: Path,
    out_dir: Path,
    spot_open: float,
    low: float,
    high: float,
    *,
    index: str = "NIFTY",
    margin_steps: int = 12,
) -> DayPlan:
    """The day's contracts, its master copied to `out_dir` under the day's name."""
    target = master_path(out_dir, day)
    if not target.exists():
        out_dir.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(master_file, target)
    master = read_master(target, [index])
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
    return DayPlan(day, target, r.future, r.options_expiry, options)


def plan_for(store: HistoryStore, day: date, *, data_dir: Path, out_dir: Path) -> DayPlan | str:
    """The day's plan from its pulled spot candles, or why there is none."""
    spot = store.day_candles(SPOT_KEY, day)
    master = find_master(data_dir, day)
    if not spot:
        return "no spot candles"
    if master is None:
        return "no instrument master"
    return plan_day(day, master, out_dir, spot[0].o, min(c.l for c in spot), max(c.h for c in spot))


def _fetch(
    src: CandleSource,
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
    src: CandleSource,
    store: HistoryStore,
    days: Sequence[date],
    *,
    data_dir: Path,
    out_dir: Path,
    today: date,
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
        plan = plan_for(store, day, data_dir=data_dir, out_dir=out_dir)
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
