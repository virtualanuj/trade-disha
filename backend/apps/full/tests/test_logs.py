"""The app's log file and the Logs drawer's reads (enhancement 60)."""

import json
import logging
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tradedisha.core.api.logs import feed_events_out
from tradedisha.core.logs import LOG_FILE, read_entries, setup_logging
from tradedisha.core.store.ticks import FeedEventLog
from tradedisha.testsupport.app import app_state
from tradedisha.testsupport.settings import FullSettings


@pytest.fixture
def restore_logging() -> Iterator[None]:
    """setup_logging changes the process's loggers: put them back after the test."""
    loggers = [logging.getLogger(), logging.getLogger("uvicorn")]
    saved = [(lg, list(lg.handlers), lg.level, lg.propagate) for lg in loggers]
    yield
    for lg, handlers, level, propagate in saved:
        for h in lg.handlers:
            if h not in handlers:
                h.close()
        lg.handlers[:] = handlers
        lg.setLevel(level)
        lg.propagate = propagate


def lines(path: Path) -> list[dict[str, object]]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]


def write(path: Path, *entries: dict[str, object], junk: str | None = None) -> None:
    """A log file holding `entries` oldest first, with an unreadable line if `junk`."""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(json.dumps(e) + "\n" for e in entries)
    path.write_text(text + (junk or ""), encoding="utf-8")


def entry(t: int, level: str, msg: str, logger: str = "tradedisha.x") -> dict[str, object]:
    return {"t": t, "level": level, "logger": logger, "msg": msg}


# --- writing


@pytest.mark.usefixtures("restore_logging")
def test_each_record_is_one_json_line_with_its_traceback(tmp_path: Path) -> None:
    path = setup_logging(tmp_path)
    log = logging.getLogger("tradedisha.test")
    log.info("started\nsecond line")
    try:
        raise ValueError("bad tick")
    except ValueError:
        log.exception("tick %s failed", "NIFTY")

    got = lines(path)
    assert [g["level"] for g in got] == ["INFO", "ERROR"]
    assert got[0]["msg"] == "started\nsecond line"  # kept whole, on one line of the file
    assert got[1]["logger"] == "tradedisha.test"
    assert got[1]["msg"] == "tick NIFTY failed"
    exc = got[1]["exc"]
    assert isinstance(exc, str)
    assert "Traceback" in exc
    assert "ValueError: bad tick" in exc
    assert "exc" not in got[0]
    t = got[1]["t"]
    assert isinstance(t, int)
    assert t > 1_700_000_000_000  # epoch ms


@pytest.mark.usefixtures("restore_logging")
def test_debug_is_left_out(tmp_path: Path) -> None:
    path = setup_logging(tmp_path)
    logging.getLogger("tradedisha.test").debug("noise")
    assert not path.exists() or path.read_text(encoding="utf-8") == ""


@pytest.mark.usefixtures("restore_logging")
def test_a_second_setup_replaces_the_first(tmp_path: Path) -> None:
    setup_logging(tmp_path / "a")
    second = setup_logging(tmp_path / "b")
    logging.getLogger("tradedisha.test").warning("once")

    assert [g["msg"] for g in lines(second)] == ["once"]
    first = tmp_path / "a" / LOG_FILE
    assert not first.exists() or first.read_text(encoding="utf-8") == ""
    files = [
        h for h in logging.getLogger().handlers if type(h).__module__ == "tradedisha.core.logs"
    ]
    assert len(files) == 2  # the terminal and the file, once each


@pytest.mark.usefixtures("restore_logging")
@pytest.mark.parametrize("propagate", [False, True])
def test_the_servers_own_errors_reach_the_file_once(tmp_path: Path, propagate: bool) -> None:
    # uvicorn sets its loggers up not to pass records up to the root logger
    logging.getLogger("uvicorn").propagate = propagate
    path = setup_logging(tmp_path)
    logging.getLogger("uvicorn.error").error("Exception in ASGI application")
    assert [g["logger"] for g in lines(path)] == ["uvicorn.error"]


# --- reading


def test_newest_first_from_warning_up_by_default(tmp_path: Path) -> None:
    write(
        tmp_path / LOG_FILE,
        entry(1, "INFO", "a"),
        entry(2, "WARNING", "b"),
        entry(3, "ERROR", "c"),
        entry(4, "INFO", "d"),
    )
    got, more = read_entries(tmp_path)
    assert [e.msg for e in got] == ["c", "b"]
    assert more is False


@pytest.mark.parametrize(
    ("level", "want"),
    [("INFO", ["d", "c", "b", "a"]), ("WARNING", ["c", "b"]), ("ERROR", ["c"])],
)
def test_the_level_is_a_floor(tmp_path: Path, level: str, want: list[str]) -> None:
    write(
        tmp_path / LOG_FILE,
        entry(1, "INFO", "a"),
        entry(2, "WARNING", "b"),
        entry(3, "ERROR", "c"),
        entry(4, "INFO", "d"),
    )
    got, _ = read_entries(tmp_path, min_level=level)
    assert [e.msg for e in got] == want


def test_text_matches_message_module_or_traceback_in_any_case(tmp_path: Path) -> None:
    tb = {**entry(3, "ERROR", "failed"), "exc": "Traceback\nKeyError: 'NIFTY'"}
    write(
        tmp_path / LOG_FILE,
        entry(1, "WARNING", "feed gap"),
        entry(2, "WARNING", "other", logger="tradedisha.nse.market.flow"),
        tb,
    )
    assert [e.msg for e in read_entries(tmp_path, text="GAP")[0]] == ["feed gap"]
    assert [e.msg for e in read_entries(tmp_path, text="flow")[0]] == ["other"]
    got = read_entries(tmp_path, text="keyerror")[0]
    assert [e.msg for e in got] == ["failed"]
    assert got[0].exc == "Traceback\nKeyError: 'NIFTY'"


def test_the_limit_stops_the_read_and_says_there_is_more(tmp_path: Path) -> None:
    write(tmp_path / LOG_FILE, *(entry(i, "WARNING", str(i)) for i in range(10)))
    got, more = read_entries(tmp_path, limit=3)
    assert [e.msg for e in got] == ["9", "8", "7"]
    assert more is True
    _, more = read_entries(tmp_path, limit=10)
    assert more is False


def test_older_files_are_read_after_the_current_one(tmp_path: Path) -> None:
    write(tmp_path / f"{LOG_FILE}.2", entry(1, "ERROR", "oldest"))
    write(tmp_path / f"{LOG_FILE}.1", entry(2, "ERROR", "older"))
    write(tmp_path / LOG_FILE, entry(3, "ERROR", "now"))
    got, _ = read_entries(tmp_path)
    assert [e.msg for e in got] == ["now", "older", "oldest"]


def test_lines_that_are_not_entries_are_skipped(tmp_path: Path) -> None:
    # a plain-text line, and the end of a line still being written
    write(
        tmp_path / LOG_FILE,
        entry(1, "ERROR", "kept"),
        junk='2026-12-11 14:00:00 WARNING x plain\n{"t": 2, "level": "ERR',
    )
    got, _ = read_entries(tmp_path)
    assert [e.msg for e in got] == ["kept"]


def test_long_lines_across_read_blocks(tmp_path: Path) -> None:
    long = "x" * 5000
    write(tmp_path / LOG_FILE, *(entry(i, "ERROR", f"{i}{long}") for i in range(5)))
    got, _ = read_entries(tmp_path, block=1024)
    assert [e.msg[:1] for e in got] == ["4", "3", "2", "1", "0"]
    assert all(len(e.msg) == 5001 for e in got)


def test_no_file_yet_reads_as_empty(tmp_path: Path) -> None:
    assert read_entries(tmp_path / "nothing") == ([], False)


# --- feed events, as the drawer shows them

T = 1_796_978_000_000  # a moment on 11/12/2026


def test_a_gap_is_one_row_with_its_length() -> None:
    rows = [
        (T, "feed_gap_start", f"last_tick_ts={T - 5_200}"),
        (T + 60_000, "feed_gap_end", "gap_ms=65200"),
    ]
    [gap] = feed_events_out(rows)
    assert gap.kind == "gap"
    assert gap.market == "NSE"
    assert gap.from_ms == T - 5_200
    assert gap.duration_ms == 65_200
    assert gap.ended == "feed_back"
    assert gap.asleep is False  # seen 5 s after the last tick: the app was running
    assert gap.problem is True
    assert gap.t == T + 60_000


def test_a_gap_seen_long_after_its_last_tick_means_the_app_was_not_running() -> None:
    # the 14:23 → 14:31 gap of 11/12/2026: logged 9 min late, when the computer woke
    rows = [
        (T + 532_000, "feed_gap_start", f"last_tick_ts={T}"),
        (T + 536_000, "feed_gap_end", "gap_ms=536066"),
    ]
    [gap] = feed_events_out(rows)
    assert gap.asleep is True
    assert gap.duration_ms == 536_066


def test_a_replays_recorded_tick_times_do_not_read_as_asleep() -> None:
    day = 86_400_000
    rows = [
        (T, "feed_gap_start", f"last_tick_ts={T - 30 * day}"),
        (T + 10_000, "feed_gap_end", "gap_ms=15000"),
    ]
    [gap] = feed_events_out(rows)
    assert gap.asleep is False


@pytest.mark.parametrize(
    ("end", "ended", "duration"),
    [
        ((T + 100_000, "bullion_gap_end", "market_closed"), "market_closed", 100_000),
        ((T + 100_000, "session_stop", "ticks_written=5"), "app_stopped", 100_000),
        ((T + 100_000, "session_start", "provider=upstox keys=9"), "app_stopped", None),
    ],
)
def test_how_a_bullion_gap_ended(
    end: tuple[int, str, str], ended: str, duration: int | None
) -> None:
    rows = [(T + 10_000, "bullion_gap_start", f"last_tick_ts={T}"), end]
    gap = next(r for r in feed_events_out(rows) if r.kind == "gap")
    assert gap.market == "MCX"
    assert gap.ended == ended
    assert gap.from_ms == T
    assert gap.duration_ms == duration


def test_a_gap_still_open_is_ongoing() -> None:
    [gap] = feed_events_out([(T, "feed_gap_start", "last_tick_ts=None")])
    assert gap.ended is None
    assert gap.from_ms == T
    assert gap.duration_ms is None


def test_a_gap_whose_start_is_older_than_the_rows_read() -> None:
    [gap] = feed_events_out([(T, "feed_gap_end", "gap_ms=30000")])
    assert gap.from_ms == T - 30_000
    assert gap.duration_ms == 30_000


def test_newest_first_and_routine_events_are_not_problems() -> None:
    rows = [
        (T, "session_start", "provider=upstox keys=197"),
        (T + 1, "recentre", "NIFTY 25900 -> 26000"),
        (T + 2, "logout", "socket closed until the next login"),
        (T + 3, "feed_gap", "gap_ms=292565577"),
    ]
    got = feed_events_out(rows)
    assert [(r.kind, r.problem) for r in got] == [
        ("feed_gap", True),
        ("logout", True),
        ("recentre", False),
        ("session_start", False),
    ]
    assert got[0].duration_ms == 292_565_577
    assert got[0].market == "NSE"


# --- the API


def test_the_log_endpoint_reads_the_settings_folder(
    client: TestClient, settings: FullSettings
) -> None:
    write(
        settings.log_dir / LOG_FILE,
        entry(1, "WARNING", "feed gap"),
        {**entry(2, "ERROR", "boom"), "exc": "Traceback"},
        entry(3, "INFO", "started"),
    )
    body = client.get("/api/logs").json()
    assert body["path"] == str(settings.log_dir / LOG_FILE)
    assert body["more"] is False
    assert body["entries"] == [
        {"t": 2, "level": "ERROR", "logger": "tradedisha.x", "msg": "boom", "exc": "Traceback"},
        {"t": 1, "level": "WARNING", "logger": "tradedisha.x", "msg": "feed gap", "exc": None},
    ]
    body = client.get("/api/logs", params={"level": "INFO", "q": "start", "limit": 5}).json()
    assert [e["msg"] for e in body["entries"]] == ["started"]


def test_the_log_endpoint_refuses_an_unknown_level(client: TestClient) -> None:
    assert client.get("/api/logs", params={"level": "LOUD"}).status_code == 422


def test_the_feed_events_endpoint(client: TestClient) -> None:
    td = app_state(client)
    log = FeedEventLog(td.conn)
    log.write(T, "feed_gap_start", f"last_tick_ts={T - 3_000}")
    log.write(T + 9_000, "feed_gap_end", "gap_ms=12000")
    log.write(T + 10_000, "recentre", "NIFTY")

    every = client.get("/api/logs/feed-events", params={"problems": False}).json()
    kinds = [r["kind"] for r in every]
    assert kinds.index("recentre") < kinds.index("gap")  # newest first
    assert "session_start" in kinds  # the test app's own start

    problems = client.get("/api/logs/feed-events").json()
    assert [r["kind"] for r in problems] == ["gap"]
    assert problems[0]["duration_ms"] == 12_000
    assert problems[0]["from_ms"] == T - 3_000
