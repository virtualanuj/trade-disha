"""The move of market data by hand, with the app stopped (spec §8.4)."""

import json
import sqlite3
from datetime import date
from pathlib import Path

import pytest

from tradedisha.core.feed.provider import Tick
from tradedisha.core.store.day_files import DayFiles
from tradedisha.core.store.db import connect
from tradedisha.core.store.ticks import TickStore
from tradedisha.core.tools.move_market_data import main
from tradedisha.testsupport.clock import ist_ms

D1, D2 = date(2026, 11, 12), date(2026, 11, 13)


@pytest.fixture
def db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "live.sqlite"
    conn = connect(path)
    store = TickStore(conn)
    for day in (D1, D2):
        for i in range(300):
            store.add(Tick(key=f"K{i % 3}", ts=ist_ms(day, 10, i % 60, i % 7), ltp=100 + i / 7))
    store.flush()
    conn.close()
    monkeypatch.setattr(
        "tradedisha.core.tools.move_market_data.app_running", lambda host, port: False
    )
    return path


def _in_sqlite(path: Path) -> int:
    conn = connect(path)
    try:
        return int(conn.execute("SELECT COUNT(*) FROM ticks").fetchone()[0])
    finally:
        conn.close()


def test_the_days_before_are_moved_and_read_as_before(
    db: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    conn = connect(db)
    before = TickStore(conn).read_day(D1)
    conn.close()

    main(["--db", str(db), "--before", "2026-11-13"])

    out = capsys.readouterr().out
    assert "2026-11-12 ticks: 300 rows moved" in out
    assert "live.recorded.sqlite" in out  # compacted after
    assert _in_sqlite(db) == 300  # the day itself stays
    conn = connect(db)
    assert DayFiles.of(conn, "ticks").days() == [D1]
    assert TickStore(conn).read_day(D1) == before
    assert TickStore(conn).count() == 600
    conn.close()

    main(["--db", str(db), "--before", "2026-11-13"])  # again: nothing to move
    assert capsys.readouterr().out == ""


def test_the_copy_alone_deletes_nothing_and_says_each_day_in_a_line(
    db: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main(["--db", str(db), "--before", "2026-11-14", "--copy-only"])

    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert lines == [
        {"table": "ticks", "day": "2026-11-12", "rows": 300, "error": None, "reason": None},
        {"table": "ticks", "day": "2026-11-13", "rows": 300, "error": None, "reason": None},
    ]
    assert _in_sqlite(db) == 600


def test_it_refuses_while_the_app_is_up(db: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "tradedisha.core.tools.move_market_data.app_running", lambda host, port: True
    )
    with pytest.raises(SystemExit, match="stop it first"):
        main(["--db", str(db), "--before", "2026-11-14"])
    assert _in_sqlite(db) == 600


def test_a_day_whose_copy_fails_stays_and_the_command_says_so(
    db: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def never(conn: sqlite3.Connection, table: str, day: date) -> bool:
        return day != D1

    monkeypatch.setattr("tradedisha.core.tools.move_market_data.covered", never)

    with pytest.raises(SystemExit, match="1 day"):
        main(["--db", str(db), "--before", "2026-11-14"])

    assert "2026-11-12 ticks: NOT MOVED" in capsys.readouterr().out
    assert _in_sqlite(db) == 300  # D1 kept, D2 moved


def test_a_missing_database_is_refused(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="no database"):
        main(["--db", str(tmp_path / "nope.sqlite")])
