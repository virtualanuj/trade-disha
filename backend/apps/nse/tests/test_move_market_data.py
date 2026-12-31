"""The running app moves the days before today into day files (spec §8.4)."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from datetime import date, time, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tradedisha.core import main
from tradedisha.core.clock import epoch_ms_now, ms_to_ist
from tradedisha.core.config import CoreSettings
from tradedisha.core.feed.provider import Tick
from tradedisha.core.main import create_app, moves_days
from tradedisha.core.parameters.model import ParameterSet
from tradedisha.core.store.day_files import DayFiles, day_span
from tradedisha.core.store.db import connect, installed_schemas, migrate, read_only
from tradedisha.core.store.feed_events import FeedEventLog
from tradedisha.core.store.move import Copied, move_days
from tradedisha.core.store.ticks import TickStore
from tradedisha.testsupport.app import accept_disclaimer, wait_until


def yesterdays_ticks(settings: CoreSettings) -> tuple[date, list[Tick]]:
    """Fifty index ticks recorded yesterday in the tests' database, as read back."""
    yesterday = ms_to_ist(epoch_ms_now()).date() - timedelta(days=1)
    start, _ = day_span(yesterday)
    conn = connect(settings.db_path)
    store = TickStore(conn)
    for i in range(50):
        store.add(Tick(key="NSE_INDEX|Nifty 50", ts=start + 36_000_000 + i * 1000, ltp=100.0 + i))
    store.flush()
    before = store.read_day(yesterday)
    conn.close()
    return yesterday, before


def left(settings: CoreSettings, day: date) -> int:
    """The day's ticks still in SQLite."""
    start, end = day_span(day)
    src = read_only(settings.db_path)
    try:
        found = src.execute("SELECT COUNT(*) FROM ticks WHERE ts >= ? AND ts < ?", (start, end))
        return int(found.fetchone()[0])
    finally:
        src.close()


def test_yesterdays_ticks_are_moved_once_the_time_has_come(
    settings: CoreSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    yesterday, before = yesterdays_ticks(settings)
    monkeypatch.setattr(main, "MOVE_CHECK_S", 0.05)
    moving = settings.model_copy(
        update={"move_market_data": True, "move_market_data_time": time(0, 0)}
    )

    with TestClient(create_app(moving)) as client:
        accept_disclaimer(client)
        wait_until(
            lambda: left(settings, yesterday) == 0,
            what="yesterday's ticks to leave SQLite",
            timeout=30,
        )
        said = f"day={yesterday.isoformat()} table=ticks rows=50"

        def logged() -> bool:
            events = client.get("/api/logs/feed-events?problems=false").json()
            return any(e["kind"] == "market_data_moved" and said in e["detail"] for e in events)

        wait_until(logged, what="the move in the feed log")
        usage = client.get("/api/data/usage").json()

    src = read_only(settings.db_path)
    assert DayFiles.of(src, "ticks").days() == [yesterday]
    assert TickStore(src).read_day(yesterday) == before
    src.close()
    assert usage["day_files_bytes"] > 0
    assert usage["tick_days"] >= 1


def test_nothing_moves_before_the_time_and_the_configurations_time_wins(
    settings: CoreSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    yesterday, before = yesterdays_ticks(settings)
    monkeypatch.setattr(main, "MOVE_CHECK_S", 0.05)
    asked = 0
    real = main.move_time

    def counted(cfg: CoreSettings, params: ParameterSet) -> time:
        nonlocal asked
        asked += 1
        return real(cfg, params)

    monkeypatch.setattr(main, "move_time", counted)
    late = settings.model_copy(
        update={"move_market_data": True, "move_market_data_time": time(23, 59, 59)}
    )
    with TestClient(create_app(late)) as client:
        accept_disclaimer(client)
        wait_until(lambda: asked >= 3, what="the app to look at the time a few times")
        assert left(settings, yesterday) == 50  # the settings' time has not come

        values = client.get("/api/parameters").json()["params"]
        values["core"]["storage"] = {"move_time": "00:00"}
        saved = client.put("/api/parameters", json={"tag": "move at midnight", "params": values})
        assert saved.status_code == 200, saved.text
        wait_until(
            lambda: left(settings, yesterday) == 0,
            what="yesterday's ticks to leave SQLite at the configuration's time",
            timeout=30,
        )

    src = read_only(settings.db_path)
    assert TickStore(src).read_day(yesterday) == before
    src.close()


FULL = "OSError: [Errno 28] No space left on device"


class Moves:
    """`move_days` in the app, its first attempts failing as told; the later ones are real."""

    def __init__(self, *failing: Callable[[Callable[[Copied], None]], None]) -> None:
        self.failing = list(failing)
        self.asked = 0

    async def __call__(
        self,
        conn: sqlite3.Connection,
        db_path: Path,
        before: date,
        *,
        memory_mb: int,
        report: Callable[[Copied], None],
    ) -> None:
        self.asked += 1
        if self.failing:
            self.failing.pop(0)(report)
            return
        await move_days(conn, db_path, before, memory_mb=memory_mb, report=report)


def raises(report: Callable[[Copied], None]) -> None:
    raise RuntimeError("the copy could not be started")


def disk_full(report: Callable[[Copied], None]) -> None:
    report(Copied("bias_minutes", "2026-11-12", error=FULL, reason="disk_full"))
    report(Copied("ticks", "2026-11-12", error=FULL, reason="disk_full"))


def one_table_moved(report: Callable[[Copied], None]) -> None:
    report(Copied("bias_minutes", "2026-11-12", 7))
    disk_full(report)


def moving_at_once(
    settings: CoreSettings, monkeypatch: pytest.MonkeyPatch, moves: Moves, *, retry_s: float
) -> CoreSettings:
    monkeypatch.setattr(main, "MOVE_CHECK_S", 0.05)
    monkeypatch.setattr(main, "MOVE_RETRY_S", retry_s)
    monkeypatch.setattr(main, "move_days", moves)
    return settings.model_copy(
        update={"move_market_data": True, "move_market_data_time": time(0, 0)}
    )


def a_few_more_looks(monkeypatch: pytest.MonkeyPatch) -> None:
    """Wait until the app has looked at the time five times more."""
    looks = 0
    real = main.move_time

    def counted(cfg: CoreSettings, params: ParameterSet) -> time:
        nonlocal looks
        looks += 1
        return real(cfg, params)

    monkeypatch.setattr(main, "move_time", counted)
    wait_until(lambda: looks >= 5, what="a few more looks")


def alerts(client: TestClient) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = client.get("/api/health").json()["alerts"]
    return found


@pytest.mark.parametrize("failure", [raises, disk_full, one_table_moved])
def test_a_move_that_fails_is_tried_again_and_then_not_that_day(
    settings: CoreSettings,
    monkeypatch: pytest.MonkeyPatch,
    failure: Callable[[Callable[[Copied], None]], None],
) -> None:
    yesterday, before = yesterdays_ticks(settings)
    moves = Moves(failure)
    with TestClient(
        create_app(moving_at_once(settings, monkeypatch, moves, retry_s=0.1))
    ) as client:
        wait_until(lambda: left(settings, yesterday) == 0, what="the second try", timeout=30)
        wait_until(lambda: alerts(client) == [], what="the alert to go")
        a_few_more_looks(monkeypatch)
        assert moves.asked == 2
        done = client.get("/api/health").json()["move_done"]["moved"]
        first = {"day": "2026-11-12", "table": "bias_minutes", "rows": 7}
        assert (first in done) == (failure is one_table_moved)  # an earlier try's day counts
        assert {"day": yesterday.isoformat(), "table": "ticks", "rows": 50} in done

    src = read_only(settings.db_path)
    assert TickStore(src).read_day(yesterday) == before
    src.close()


def test_a_full_disk_is_one_alert_that_says_what_failed_and_when_the_next_try_is(
    settings: CoreSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    moves = Moves(disk_full)
    write = FeedEventLog.write

    def full(self: FeedEventLog, ts: int, kind: str, detail: str, *, source: str = "core") -> None:
        if kind == "market_data_move_failed":
            raise sqlite3.OperationalError("database or disk is full")
        write(self, ts, kind, detail, source=source)

    monkeypatch.setattr(FeedEventLog, "write", full)  # the event cannot be written either
    with TestClient(
        create_app(moving_at_once(settings, monkeypatch, moves, retry_s=3600))
    ) as client:
        wait_until(lambda: alerts(client) != [], what="the alert")
        (alert,) = alerts(client)
        a_few_more_looks(monkeypatch)

    assert (alert["level"], alert["reason"]) == ("alert", "disk_full")
    assert alert["failed"] == [
        {"day": "2026-11-12", "table": "bias_minutes", "error": FULL},
        {"day": "2026-11-12", "table": "ticks", "error": FULL},
    ]
    assert alert["folder"].endswith("test.days")
    assert alert["free_bytes"] > 0
    assert alert["retry_ms"] >= alert["at_ms"] + 3_600_000
    assert moves.asked == 1  # not before the retry's time


def test_no_day_is_moved_in_a_replay_or_when_the_setting_is_off(settings: CoreSettings) -> None:
    assert not moves_days(settings)  # the tests' own default
    on = settings.model_copy(update={"move_market_data": True})
    assert moves_days(on)
    assert not moves_days(on.model_copy(update={"feed_provider": "replay"}))


def test_the_tests_database_has_no_day_files(settings: CoreSettings, tmp_path: Path) -> None:
    with TestClient(create_app(settings)) as client:
        assert client.get("/api/health").status_code == 200
    assert not (tmp_path / "test.days").exists()


def test_what_is_on_disk_adds_up(settings: CoreSettings, tmp_path: Path) -> None:
    yesterdays_ticks(settings)
    data = tmp_path / "data"  # the tests' own setting is the repository's folder
    data.mkdir()
    kept = {"data_dir": data, "backup_dir": data / "backups", "log_dir": data / "logs"}
    (data / "stray.bin").write_bytes(b"x" * 1234)
    with TestClient(create_app(settings.model_copy(update=kept))) as client:
        disk = client.get("/api/data/disk").json()

    data_lines = {d["id"]: d["bytes"] for d in disk["data"]}
    app = {a["id"]: a["bytes"] for a in disk["app"]}
    assert data_lines["books"] > 0
    assert data_lines["recorded"] > 0
    assert app["program"] > 0  # the environment the tests run in
    assert disk["data_bytes"] == sum(data_lines.values())
    assert disk["other"] == [{"name": "stray.bin", "bytes": 1234, "items": 1}]
    assert disk["app_bytes"] == sum(app.values())
    assert disk["other_bytes"] == sum(o["bytes"] for o in disk["other"])
    assert disk["total_bytes"] == disk["data_bytes"] + disk["app_bytes"] + disk["other_bytes"]


def test_a_database_not_yet_divided_is_not_shown_as_the_books(
    settings: CoreSettings, tmp_path: Path
) -> None:
    old = sqlite3.connect(settings.db_path, isolation_level=None)
    migrate(old, installed_schemas())  # every table in the one file, as before the two
    old.execute("INSERT INTO ticks (key, ts, ltp) VALUES ('NSE_INDEX|N', 1, 9.5)")
    old.close()
    data = tmp_path / "data"
    data.mkdir()
    kept = {"data_dir": data, "backup_dir": data / "backups", "log_dir": data / "logs"}
    with TestClient(create_app(settings.model_copy(update=kept))) as client:
        disk = client.get("/api/data/disk").json()
    assert [d["id"] for d in disk["data"]] == ["database", "day_files", "backups"]
