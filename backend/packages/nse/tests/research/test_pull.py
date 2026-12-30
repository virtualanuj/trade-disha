"""Which contracts each day needs, and the pull that fetches them once."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from tradedisha.core.feed.history import HistCandle
from tradedisha.nse.research.history import HistoryStore
from tradedisha.nse.research.pull import (
    SPOT_KEY,
    VIX_KEY,
    DayPlan,
    find_master,
    plan_day,
    plan_for,
    pull,
)
from tradedisha.testsupport.clock import ist_ms
from tradedisha.testsupport.master import write_nse_master
from tradedisha.upstox.instruments.master import UpstoxInstruments, master_path

D16, D17, D18 = date(2026, 11, 16), date(2026, 11, 17), date(2026, 11, 18)


class FakeUpstox:
    """Spot moves 24,990 to 25,010 each day; every other contract has one candle a day."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, date, date, date | None]] = []
        self.requests = 0

    def candles(
        self, key: str, frm: date, to: date, *, today: date, expiry: date | None = None
    ) -> list[HistCandle]:
        self.calls.append((key, frm, to, expiry))
        out = []
        d = frm
        while d <= to:
            t = ist_ms(d, 9, 15)
            if key in (SPOT_KEY, VIX_KEY):
                out.append(HistCandle(key, t, 25_000.0, 25_010.0, 24_990.0, 25_005.0, 0, None))
            else:
                out.append(HistCandle(key, t, 100.0, 101.0, 99.0, 100.5, 10, 500))
            d = date.fromordinal(d.toordinal() + 1)
        return out


def test_a_day_without_its_master_takes_the_nearest_earlier(tmp_path: Path) -> None:
    write_nse_master(tmp_path, D16)
    files = UpstoxInstruments(tmp_path)
    assert find_master([files], D16) == (D16, files)
    assert find_master([files], D18) == (D16, files)
    assert find_master([files], date(2026, 11, 1)) is None


def test_a_day_the_app_pruned_takes_the_copy_the_research_folder_kept(tmp_path: Path) -> None:
    """Pruning a day's ticks removes the app's instrument file for it; an earlier pull's copy
    still serves the rebuild, and the nearer file of the two wins."""
    out = tmp_path / "research"
    write_nse_master(out, D16)
    write_nse_master(tmp_path / "data", D18)
    app, kept = UpstoxInstruments(tmp_path / "data"), UpstoxInstruments(out)
    store = HistoryStore(sqlite3.connect(":memory:"))
    for day in (D16, D17, D18):
        t = ist_ms(day, 9, 15)
        store.add(
            SPOT_KEY, day, day, [HistCandle(SPOT_KEY, t, 25e3, 25_010.0, 24_990.0, 25e3, 0, None)]
        )

    assert plan_for(store, D17, instruments=[app], out_dir=out) == "no instrument master"
    for day in (D16, D17):  # its own copy, then the day before's
        plan = plan_for(store, day, instruments=[app, kept], out_dir=out)
        assert isinstance(plan, DayPlan)
        assert plan.future.expiry == date(2026, 11, 23)
    assert master_path(out, D17).exists()
    # the app's own file for the day is used when it is there
    assert isinstance(plan_for(store, D18, instruments=[app, kept], out_dir=out), DayPlan)
    assert master_path(out, D18).read_bytes() == master_path(tmp_path / "data", D18).read_bytes()


def test_a_day_plans_the_apps_future_and_the_strikes_its_chain_could_show(
    tmp_path: Path,
) -> None:
    write_nse_master(tmp_path / "data", D16)
    files = UpstoxInstruments(tmp_path / "data")
    out = tmp_path / "out"
    plan = plan_day(D16, files, D16, out, 25_000.0, 24_990.0, 25_010.0, margin_steps=2)
    assert plan.data_dir == out
    assert master_path(out, D16).exists()
    assert plan.future.expiry == date(2026, 11, 23)  # the near month on or after the day
    assert plan.options_expiry == D17  # the nearest weekly expiry
    strikes = sorted({o.strike or 0.0 for o in plan.options})
    # the day's 24,990 to 25,010, out to whole strikes, then two steps more each side
    assert strikes == [24_850.0, 24_900.0, 24_950.0, 25_000.0, 25_050.0, 25_100.0, 25_150.0]
    assert {o.instrument_type for o in plan.options} == {"CE", "PE"}


def test_on_its_expiry_day_the_chain_is_that_days_series(tmp_path: Path) -> None:
    write_nse_master(tmp_path / "data", D16)
    files = UpstoxInstruments(tmp_path / "data")
    plan = plan_day(D17, files, D16, tmp_path / "out", 25_000.0, 24_990.0, 25_010.0)
    assert plan.options_expiry == D17


def test_the_pull_fetches_each_contract_once_over_its_days(tmp_path: Path) -> None:
    write_nse_master(tmp_path / "data", D16)
    store = HistoryStore(sqlite3.connect(tmp_path / "r.sqlite"))
    up = FakeUpstox()
    reports = pull(
        up,
        store,
        [D16, D17],
        instruments=[UpstoxInstruments(tmp_path / "data")],
        out_dir=tmp_path / "out",
        today=date(2026, 12, 16),
    )
    assert [(r.day, r.spot, r.future, r.note) for r in reports] == [
        (D16, 1, 1, ""),
        (D17, 1, 1, ""),
    ]
    assert all(r.options == r.options_planned > 0 for r in reports)
    keys = [c[0] for c in up.calls]
    assert len(keys) == len(set(keys))  # one request per contract
    fut = next(c for c in up.calls if c[3] == date(2026, 11, 23) and c[0] != SPOT_KEY)
    assert (fut[1], fut[2]) == (D16, D17)  # the future over both days at once
    # 17/11 had no master of its own: it used 16/11's, copied under its own name
    assert master_path(tmp_path / "out", D17).exists()

    again = FakeUpstox()
    pull(
        again,
        store,
        [D16, D17],
        instruments=[UpstoxInstruments(tmp_path / "data")],
        out_dir=tmp_path / "out",
        today=date(2026, 12, 16),
    )
    assert again.calls == []  # resumable: nothing fetched twice


def test_a_day_with_no_spot_is_reported_not_planned(tmp_path: Path) -> None:
    store = HistoryStore(sqlite3.connect(tmp_path / "r.sqlite"))

    class Empty(FakeUpstox):
        def candles(
            self, key: str, frm: date, to: date, *, today: date, expiry: date | None = None
        ) -> list[HistCandle]:
            return []

    (r,) = pull(
        Empty(),
        store,
        [D16],
        instruments=[UpstoxInstruments(tmp_path)],
        out_dir=tmp_path / "out",
        today=date(2026, 12, 16),
    )
    assert r.note == "no spot candles"


def test_a_range_that_takes_in_today_is_fetched_again(tmp_path: Path) -> None:
    """Pulled before the close, today is incomplete: a later pull must not skip it."""
    write_nse_master(tmp_path / "data", D16)
    store = HistoryStore(sqlite3.connect(tmp_path / "r.sqlite"))
    for _ in range(2):
        up = FakeUpstox()
        pull(
            up,
            store,
            [D16],
            instruments=[UpstoxInstruments(tmp_path / "data")],
            out_dir=tmp_path / "out",
            today=D16,
        )
        assert SPOT_KEY in [c[0] for c in up.calls]
