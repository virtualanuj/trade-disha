"""Feed events per package (spec §13): kinds come from their packages' declarations, each
row says which package and app wrote it, and an app shows its own unless asked for all."""

from __future__ import annotations

from tradedisha.core.api.logs import feed_events_out, shown
from tradedisha.core.store.db import connect
from tradedisha.core.store.feed_events import CORE_EVENT_KINDS, EventKind, FeedEventLog
from tradedisha.core.store.feed_events import FeedEventRow as Row

T = 1_796_978_000_000
KINDS = {
    k.kind: k
    for k in (
        *CORE_EVENT_KINDS,
        EventKind("alpha_down", "", market="ALPHA", edge="start"),
        EventKind("alpha_up", "", market="ALPHA", edge="end"),
        EventKind("alpha_late", "Alpha silent, seen late", problem=True, market="ALPHA"),
        EventKind("beta_note", "Beta noted"),
    )
}


def test_a_gap_is_paired_from_its_declared_edges() -> None:
    rows = [
        Row(T, "alpha_down", f"last_tick_ts={T - 4_000}", "alpha", "one"),
        Row(T + 50_000, "alpha_up", "gap_ms=54000", "alpha", "one"),
    ]
    [gap] = feed_events_out(rows, KINDS)
    assert (gap.kind, gap.market, gap.label) == ("gap", "ALPHA", "ALPHA feed silent")
    assert (gap.duration_ms, gap.from_ms, gap.ended) == (54_000, T - 4_000, "feed_back")
    assert (gap.source, gap.app, gap.problem) == ("alpha", "one", True)


def test_a_marketed_kind_carries_its_market_and_length() -> None:
    [late] = feed_events_out([Row(T, "alpha_late", "gap_ms=9000", "alpha")], KINDS)
    assert (late.market, late.duration_ms, late.from_ms) == ("ALPHA", 9_000, T - 9_000)
    assert (late.label, late.problem) == ("Alpha silent, seen late", True)


def test_labels_come_from_the_declaration_and_an_unknown_kind_reads_as_itself() -> None:
    got = feed_events_out(
        [Row(T, "beta_note", "x", "beta"), Row(T + 1, "gamma_thing", "y", "gamma")], KINDS
    )
    assert [(r.kind, r.label, r.problem) for r in got] == [
        ("gamma_thing", "gamma_thing", False),
        ("beta_note", "Beta noted", False),
    ]


def test_another_apps_stop_still_ends_a_gap_then_is_filtered_out() -> None:
    rows = [
        Row(T, "alpha_down", f"last_tick_ts={T}", "alpha", "one"),
        Row(T + 70_000, "session_stop", "ticks_written=3", "core", "two"),
    ]
    out = feed_events_out(rows, KINDS)
    mine = shown(out, packages={"core", "alpha"}, app="one")
    [gap] = mine
    assert (gap.ended, gap.duration_ms) == ("app_stopped", 70_000)


def test_an_app_shows_its_packages_its_own_core_rows_and_old_history() -> None:
    rows = [
        Row(T, "session_start", "mine", "core", "one"),
        Row(T + 1, "session_start", "theirs", "core", "two"),
        Row(T + 2, "session_start", "before the split", "core", None),
        Row(T + 3, "beta_note", "beta is not ours", "beta", "one"),
        Row(T + 4, "recentre", "alpha's, written by app two", "alpha", "two"),
    ]
    out = feed_events_out(rows, KINDS)
    mine = shown(out, packages={"core", "alpha"}, app="one")
    assert [r.detail for r in mine] == [
        "alpha's, written by app two",
        "before the split",
        "mine",
    ]
    assert len(shown(out, packages={"core", "alpha"}, app="one", all_apps=True)) == 5


def test_a_write_stores_its_source_and_app() -> None:
    conn = connect(":memory:", [])
    log = FeedEventLog(conn, "one")
    log.write(T, "beta_note", "x", source="beta")
    log.write(T + 1, "session_start", "y")
    assert log.recent(10) == [
        Row(T, "beta_note", "x", "beta", "one"),
        Row(T + 1, "session_start", "y", "core", "one"),
    ]
