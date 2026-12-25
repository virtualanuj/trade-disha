"""The Logs drawer: the feed events of the installed packages as it shows
them, and its two endpoints. The log file itself: `core/tests/test_logs.py`."""

import pytest
from fastapi.testclient import TestClient

from tradedisha.core.api.logs import FeedEventOut, feed_events_out
from tradedisha.core.logs import log_file
from tradedisha.core.modules import event_kinds
from tradedisha.core.store.feed_events import FeedEventLog, FeedEventRow
from tradedisha.testsupport.app import app_state, on_loop
from tradedisha.testsupport.logs import log_entry, write_log
from tradedisha.testsupport.settings import FullSettings

LOG_FILE = log_file("full")


# --- feed events, as the drawer shows them

T = 1_796_978_000_000  # a moment on 11/12/2026


def paired(rows: list[tuple[int, str, str]]) -> list[FeedEventOut]:
    """The rows (oldest first) as the drawer's, by the installed packages' kinds."""
    return feed_events_out([FeedEventRow(*r) for r in rows], event_kinds())


def test_a_gap_is_one_row_with_its_length() -> None:
    rows = [
        (T, "feed_gap_start", f"last_tick_ts={T - 5_200}"),
        (T + 60_000, "feed_gap_end", "gap_ms=65200"),
    ]
    [gap] = paired(rows)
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
    [gap] = paired(rows)
    assert gap.asleep is True
    assert gap.duration_ms == 536_066


def test_a_replays_recorded_tick_times_do_not_read_as_asleep() -> None:
    day = 86_400_000
    rows = [
        (T, "feed_gap_start", f"last_tick_ts={T - 30 * day}"),
        (T + 10_000, "feed_gap_end", "gap_ms=15000"),
    ]
    [gap] = paired(rows)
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
    gap = next(r for r in paired(rows) if r.kind == "gap")
    assert gap.market == "MCX"
    assert gap.ended == ended
    assert gap.from_ms == T
    assert gap.duration_ms == duration


def test_a_gap_still_open_is_ongoing() -> None:
    [gap] = paired([(T, "feed_gap_start", "last_tick_ts=None")])
    assert gap.ended is None
    assert gap.from_ms == T
    assert gap.duration_ms is None


def test_a_gap_whose_start_is_older_than_the_rows_read() -> None:
    [gap] = paired([(T, "feed_gap_end", "gap_ms=30000")])
    assert gap.from_ms == T - 30_000
    assert gap.duration_ms == 30_000


def test_newest_first_and_routine_events_are_not_problems() -> None:
    rows = [
        (T, "session_start", "provider=upstox keys=197"),
        (T + 1, "recentre", "NIFTY 25900 -> 26000"),
        (T + 2, "logout", "socket closed until the next login"),
        (T + 3, "feed_gap", "gap_ms=292565577"),
    ]
    got = paired(rows)
    assert [(r.kind, r.problem) for r in got] == [
        ("feed_gap", True),
        ("logout", True),
        ("recentre", False),
        ("session_start", False),
    ]
    assert got[0].duration_ms == 292_565_577
    assert got[0].market == "NSE"
    assert [r.label for r in got] == [
        "NSE feed silent, seen late",
        "Logged out",
        "Strikes re-centred",
        "Feed started",
    ]


# --- the API


def test_the_log_endpoint_reads_the_settings_folder(
    client: TestClient, settings: FullSettings
) -> None:
    write_log(
        settings.log_dir / LOG_FILE,
        log_entry(1, "WARNING", "feed gap"),
        {**log_entry(2, "ERROR", "boom"), "exc": "Traceback"},
        log_entry(3, "INFO", "started"),
    )
    body = client.get("/api/logs").json()
    assert body["path"] == str(settings.log_dir / LOG_FILE)
    assert body["more"] is False
    assert body["entries"] == [
        {
            "t": 2,
            "level": "ERROR",
            "logger": "tradedisha.x",
            "msg": "boom",
            "exc": "Traceback",
            "app": "full",
            "pkg": "x",
        },
        {
            "t": 1,
            "level": "WARNING",
            "logger": "tradedisha.x",
            "msg": "feed gap",
            "exc": None,
            "app": "full",
            "pkg": "x",
        },
    ]
    body = client.get("/api/logs", params={"level": "INFO", "q": "start", "limit": 5}).json()
    assert [e["msg"] for e in body["entries"]] == ["started"]


def test_the_log_endpoint_filters_by_package_and_reads_every_app(
    client: TestClient, settings: FullSettings
) -> None:
    write_log(settings.log_dir / LOG_FILE, log_entry(1, "ERROR", "mine", logger="tradedisha.nse.a"))
    write_log(settings.log_dir / log_file("bullion"), log_entry(2, "ERROR", "theirs"))
    body = client.get("/api/logs").json()
    assert [e["msg"] for e in body["entries"]] == ["mine"]
    body = client.get("/api/logs", params={"all_apps": True}).json()
    assert [(e["app"], e["msg"]) for e in body["entries"]] == [
        ("bullion", "theirs"),
        ("full", "mine"),
    ]
    body = client.get("/api/logs", params={"pkg": "nse", "all_apps": True}).json()
    assert [e["msg"] for e in body["entries"]] == ["mine"]


def test_the_log_endpoint_refuses_an_unknown_level(client: TestClient) -> None:
    assert client.get("/api/logs", params={"level": "LOUD"}).status_code == 422


def test_the_feed_events_endpoint(client: TestClient) -> None:
    td = app_state(client)
    log = FeedEventLog(td.conn, "full")
    for ts, kind, detail in (
        (T, "feed_gap_start", f"last_tick_ts={T - 3_000}"),
        (T + 9_000, "feed_gap_end", "gap_ms=12000"),
        (T + 10_000, "recentre", "NIFTY"),
    ):
        on_loop(client, log.write, ts, kind, detail, source="nse")

    every = client.get("/api/logs/feed-events", params={"problems": False}).json()
    kinds = [r["kind"] for r in every]
    assert kinds.index("recentre") < kinds.index("gap")  # newest first
    assert "session_start" in kinds  # the test app's own start

    problems = client.get("/api/logs/feed-events").json()
    assert [r["kind"] for r in problems] == ["gap"]
    assert problems[0]["duration_ms"] == 12_000
    assert problems[0]["from_ms"] == T - 3_000
    assert problems[0]["label"] == "NSE feed silent"
    assert (problems[0]["source"], problems[0]["app"]) == ("nse", "full")


def test_the_feed_events_endpoint_shows_this_apps_own_unless_asked_for_all(
    client: TestClient,
) -> None:
    td = app_state(client)
    for app, kind, detail, source in (
        ("bullion", "session_start", "the bullion app's", "core"),
        ("bullion", "recentre", "GOLD +4 -4", "bullion"),
        ("elsewhere", "odd", "a package not here", "zzz"),
    ):
        on_loop(client, FeedEventLog(td.conn, app).write, T, kind, detail, source=source)
    every = client.get("/api/logs/feed-events", params={"problems": False}).json()
    details = [r["detail"] for r in every]
    assert "GOLD +4 -4" in details  # bullion is one of the full app's markets
    assert "the bullion app's" not in details  # another app's core row
    assert "a package not here" not in details
    everything = client.get(
        "/api/logs/feed-events", params={"problems": False, "all_apps": True}
    ).json()
    odd = next(r for r in everything if r["kind"] == "odd")
    assert odd["label"] == "odd"  # declared nowhere: shown as it is
    assert "the bullion app's" in [r["detail"] for r in everything]
