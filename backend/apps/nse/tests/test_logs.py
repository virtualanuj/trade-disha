"""The Logs drawer (`core:api/logs.py`): NSE's feed gaps as it shows them, and its two endpoints.
The log file itself: `packages/core/tests/test_logs.py`."""

from fastapi.testclient import TestClient

from tradedisha.core.api.logs import FeedEventOut, feed_events_out
from tradedisha.core.modules import event_kinds
from tradedisha.core.store.feed_events import FeedEventLog, FeedEventRow
from tradedisha.testsupport.app import app_state, on_loop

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


def test_the_log_endpoint_refuses_an_unknown_level(client: TestClient) -> None:
    assert client.get("/api/logs", params={"level": "LOUD"}).status_code == 422


def test_the_feed_events_endpoint(client: TestClient) -> None:
    td = app_state(client)
    log = FeedEventLog(td.conn, "nse")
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
    assert (problems[0]["source"], problems[0]["app"]) == ("nse", "nse")
