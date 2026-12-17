"""Percentile maths for the latency tracker."""

from tradedisha.core.metrics.latency import LatencyTracker, percentile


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
