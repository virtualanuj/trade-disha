"""The running app moves the days before today into day files (spec §9.4)."""

from __future__ import annotations

from datetime import date, time, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tradedisha.core import main
from tradedisha.core.clock import epoch_ms_now, ms_to_ist
from tradedisha.core.config import CoreSettings
from tradedisha.core.feed.provider import Tick
from tradedisha.core.main import create_app, moves_days
from tradedisha.core.parameters.model import ParameterSet
from tradedisha.core.store.day_files import DayFiles, day_span
from tradedisha.core.store.db import connect, read_only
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


def test_no_day_is_moved_in_a_replay_or_when_the_setting_is_off(settings: CoreSettings) -> None:
    assert not moves_days(settings)  # the tests' own default
    on = settings.model_copy(update={"move_market_data": True})
    assert moves_days(on)
    assert not moves_days(on.model_copy(update={"feed_provider": "replay"}))


def test_the_tests_database_has_no_day_files(settings: CoreSettings, tmp_path: Path) -> None:
    with TestClient(create_app(settings)) as client:
        assert client.get("/api/health").status_code == 200
    assert not (tmp_path / "test.days").exists()
