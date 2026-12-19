"""Percentile maths for the latency tracker."""

from tradedisha.core.metrics.latency import LatencyTracker, hop, market_hops, percentile
from tradedisha.core.store.db import connect


def test_percentile_nearest_rank() -> None:
    vals = [float(i) for i in range(1, 101)]
    assert percentile(vals, 0.50) == 50.0
    assert percentile(vals, 0.95) == 95.0
    assert percentile(vals, 0.99) == 99.0
    assert percentile([], 0.5) == 0.0


def test_tracker_ignores_negative_and_summarises() -> None:
    t = LatencyTracker()
    for v in (5, 10, 15, -3):
        t.record("src_to_in", v)
    s = t.summary("src_to_in")
    assert s.n == 3
    assert s.p50 == 10
    assert s.max == 15
    assert t.summary("in_to_out").n == 0


def test_a_tracker_keeps_the_apps_hops_alone_in_their_order() -> None:
    t = LatencyTracker(hops=["src_to_in_mcx", "loop_lag", "src_to_in_mcx"])
    t.record("src_to_in_mcx", 4.0)
    t.record("src_to_in", 9.0)  # a market the app does not load: dropped
    assert t.hops == ("src_to_in_mcx", "loop_lag")
    assert [(s.hop, s.n) for s in t.summaries()] == [("src_to_in_mcx", 1), ("loop_lag", 0)]
    assert t.summary("src_to_in").n == 0


def test_a_tracker_without_hops_summarises_what_it_was_given() -> None:
    t = LatencyTracker()
    t.record("b", 1.0)
    t.record("a", 2.0)
    assert [s.hop for s in t.summaries()] == ["b", "a"]


def test_hop_names_keep_nse_unsuffixed() -> None:
    assert hop("src_to_in", "nse") == "src_to_in"
    assert hop("in_to_out", "mcx") == "in_to_out_mcx"
    assert hop("recv_to_paint", "spot") == "recv_to_paint_spot"
    assert market_hops("spot") == (
        "src_to_in_spot",
        "in_to_out_spot",
        "out_to_recv_spot",
        "recv_to_paint_spot",
    )


def test_the_bullion_evaluation_lag_is_summarised_and_persisted() -> None:
    """Recorded each bullion minute since the desk was built, but never summarised: it was
    missing from the hops, so neither `/metrics` nor `latency_samples` had it."""
    t = LatencyTracker(hops=["bullion_eval_lag", "loop_lag"])
    t.record("bullion_eval_lag", 20_400.0)
    by = {s.hop: s for s in t.summaries()}
    assert by["bullion_eval_lag"].p50 == 20_400.0

    conn = connect(":memory:", [])
    t.persist_minute(conn, 0, app="bullion")
    rows = conn.execute("SELECT hop, app FROM latency_samples").fetchall()
    assert [tuple(r) for r in rows] == [("bullion_eval_lag", "bullion")]


def test_market_hops_are_summarised_and_persisted() -> None:
    t = LatencyTracker()
    t.record("in_to_out_mcx", 4.0)
    t.record("src_to_in_spot", 900.0)
    by = {s.hop: s for s in t.summaries()}
    assert by["in_to_out_mcx"].n == 1
    assert by["src_to_in_spot"].p50 == 900.0

    conn = connect(":memory:", [])
    t.persist_minute(conn, 0, app="full")
    hops = {r[0] for r in conn.execute("SELECT hop FROM latency_samples")}
    assert hops == {"in_to_out_mcx", "src_to_in_spot"}
