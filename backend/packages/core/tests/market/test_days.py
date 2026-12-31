"""The exchanges' fetched holidays and other hours, under the home's own files."""

from __future__ import annotations

import logging
import sqlite3
from datetime import date, time
from pathlib import Path

import pytest

from tradedisha.core.market.days import MarketDay, MarketDays
from tradedisha.core.store.db import connect

XMAS = date(2026, 12, 25)
GURPURB = date(2026, 11, 24)
NEW_YEAR = date(2027, 1, 1)


def _file(tmp_path: Path, text: str = "") -> Path:
    f = tmp_path / "days.txt"
    f.write_text(text)
    return f


def _days() -> list[MarketDay]:
    return [
        MarketDay("MCX", XMAS, None, None, "Christmas"),
        MarketDay("MCX", GURPURB, time(17, 0), time(23, 55), "Guru Nanak Jayanti"),
        MarketDay("NSE", GURPURB, None, None, "Guru Nanak Jayanti"),
    ]


def test_fetched_days_are_kept_per_exchange_and_survive_a_restart(tmp_path: Path) -> None:
    conn = connect(tmp_path / "t.sqlite")
    assert MarketDays(conn).save(_days(), 1)
    mcx = MarketDays(conn).source("MCX", _file(tmp_path))()
    assert mcx.holidays == {XMAS}
    assert mcx.opens == {GURPURB: time(17, 0)}
    assert mcx.closes == {GURPURB: time(23, 55)}
    assert MarketDays(conn).source("NSE", _file(tmp_path))().holidays == {GURPURB}


def test_a_bank_holiday_shuts_no_exchange(tmp_path: Path) -> None:
    days = MarketDays(connect(":memory:"))
    eid = date(2026, 8, 26)
    days.save([MarketDay("BANKS", eid, None, None, "Id-E-Milad")], 1)
    for exchange in ("NSE", "MCX"):
        cal = days.source(exchange, _file(tmp_path))()
        assert not cal.holidays
        assert cal.banks_shut == {eid}


def test_a_save_reaches_a_calendar_already_handed_out(tmp_path: Path) -> None:
    days = MarketDays(connect(":memory:"))
    mcx = days.source("MCX", _file(tmp_path))
    assert mcx().holidays == frozenset()
    days.save(_days(), 1)
    assert mcx().holidays == {XMAS}


def test_a_new_list_replaces_only_its_own_years(tmp_path: Path) -> None:
    days = MarketDays(connect(":memory:"))
    days.save(_days(), 1)
    days.save([MarketDay("MCX", NEW_YEAR, time(9, 0), time(17, 0), "New Year")], 2)
    mcx = days.source("MCX", _file(tmp_path))
    assert mcx().holidays == {XMAS}  # 2026 is kept
    assert mcx().closes[NEW_YEAR] == time(17, 0)
    moved = date(2026, 12, 24)
    assert days.save([MarketDay("MCX", moved, None, None, "moved")], 3)
    assert mcx().holidays == {moved}


def test_the_same_list_again_and_an_empty_one_change_nothing(tmp_path: Path) -> None:
    days = MarketDays(connect(":memory:"))
    assert days.save(_days(), 1)
    assert not days.save(_days(), 2)
    assert not days.save([], 3)
    assert days.source("MCX", _file(tmp_path))().holidays == {XMAS}


def test_the_file_corrects_a_fetched_day(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    days = MarketDays(connect(":memory:"))
    days.save(_days(), 1)
    f = _file(tmp_path, "2026-12-25 17:00-23:30\n2026-11-24\n2026-12-31\n")
    with caplog.at_level(logging.WARNING):
        mcx = days.source("MCX", f)()
    assert mcx.holidays == {GURPURB, date(2026, 12, 31)}
    assert (mcx.opens, mcx.closes) == ({XMAS: time(17, 0)}, {XMAS: time(23, 30)})
    assert "25/12/2026" in caplog.text  # a file line that disagrees is worth a look


def test_a_file_line_without_a_close_keeps_the_fetched_one(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    days = MarketDays(connect(":memory:"))
    days.save(_days(), 1)
    with caplog.at_level(logging.WARNING):
        mcx = days.source("MCX", _file(tmp_path, "2026-11-24 17:00\n2026-12-25\n"))()
    assert mcx.closes == {GURPURB: time(23, 55)}
    assert caplog.text == ""  # they agree


def test_a_database_without_the_table_has_only_the_file(tmp_path: Path) -> None:
    """The tools read recordings made before the table."""
    old = sqlite3.connect(":memory:")
    cal = MarketDays(old).source("NSE", _file(tmp_path, "2026-12-25\n"))()
    assert cal.holidays == {XMAS}


def test_a_line_added_to_the_file_counts_without_a_restart(tmp_path: Path) -> None:
    days = MarketDays(connect(":memory:"))
    f = _file(tmp_path)
    mcx = days.source("MCX", f)
    before = mcx()
    days.look_again()
    assert mcx() is before  # nothing changed: a clock keeps the day it worked out
    f.write_text("2026-12-25  # Christmas\n")
    days.look_again()
    assert mcx().holidays == {XMAS}
    f.unlink()
    days.look_again()
    assert mcx().holidays == frozenset()


def test_a_file_that_cannot_be_read_leaves_the_calendar_as_it_was(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """A clock asks at every tick: a line half typed must not stop the prices."""
    days = MarketDays(connect(":memory:"))
    f = _file(tmp_path, "2026-12-25\n")
    mcx = days.source("MCX", f)
    assert mcx().holidays == {XMAS}
    f.write_text("2026-12-25\n2026-12-\n")
    days.look_again()
    days.look_again()
    assert mcx().holidays == {XMAS}
    assert caplog.text.count("days.txt not read") == 1  # said once, not at every look
    days.save(_days(), 1)  # the broker's new list, the file still wrong
    assert mcx().holidays == {XMAS}
    f.write_text("2026-12-31\n")
    days.look_again()
    assert mcx().holidays == {XMAS, date(2026, 12, 31)}
    assert mcx().opens == {GURPURB: time(17, 0)}  # with the list that came meanwhile


def test_a_line_that_only_closes_at_another_time_is_logged_too(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    days = MarketDays(connect(":memory:"))
    days.save(_days(), 1)
    with caplog.at_level(logging.WARNING):
        mcx = days.source("MCX", _file(tmp_path, "2026-11-24 17:00-23:30\n"))()
    assert mcx.closes == {GURPURB: time(23, 30)}
    assert "24/11/2026" in caplog.text
