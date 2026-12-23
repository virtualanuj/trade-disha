"""Rank IC per day, its t across days, the fit and the weighted bias (E76)."""

from __future__ import annotations

import json
import math
from datetime import date
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from tradedisha.core.store.db import connect
from tradedisha.nse.research.stats import (
    IcRow,
    Minute,
    combine,
    fit,
    ic_table,
    matched_threshold,
    moves_by_source,
    moves_from,
    ranks,
    read_minutes,
    spearman,
    summarize,
)
from tradedisha.testsupport.clock import ist_ms

D1, D2 = date(2026, 12, 8), date(2026, 12, 9)


def test_ranks_share_ties() -> None:
    assert ranks([10, 20, 20, 5]) == [2.0, 3.5, 3.5, 1.0]


def test_spearman_against_a_hand_worked_table() -> None:
    # ranks differ by -1, 1, -1, 1, 0: 1 - 6 * 4 / (5 * 24) = 0.8
    assert spearman([1, 2, 3, 4, 5], [2, 1, 4, 3, 5]) == pytest.approx(0.8)
    assert spearman([1, 2, 3], [30, 20, 10]) == pytest.approx(-1.0)


def test_spearman_has_no_answer_without_spread_or_points() -> None:
    assert spearman([1, 1, 1], [1, 2, 3]) is None
    assert spearman([1, 2], [1, 2]) is None


def test_summarize_gives_the_mean_its_t_over_days_and_the_share_positive() -> None:
    mean, t, positive = summarize([0.1, 0.3])
    assert mean == pytest.approx(0.2)
    assert t == pytest.approx(2.0)  # 0.2 / (0.1414 / sqrt 2)
    assert positive == 1.0
    assert summarize([0.1])[1] is None  # one day has no spread
    assert summarize([0.1, -0.1, 0.3])[2] == pytest.approx(2 / 3)


def _minutes(day: date, n: int) -> tuple[list[Minute], dict[int, float]]:
    """Spot moves +1, -1, +2, -2...; factor `good` foretells each next move, `bad` the
    opposite, `none` is missing."""
    start = ist_ms(day, 9, 15)
    closes: dict[int, float] = {}
    minutes: list[Minute] = []
    px = 100.0
    moves = [(1 + i % 3) * (1 if i % 2 == 0 else -1) for i in range(n)]
    for i in range(n):
        ts = start + i * 60_000
        closes[ts] = px
        nxt = moves[i]
        minutes.append(Minute(ts, nxt / 3, {"trend": nxt / 3}, {"good": nxt / 3, "bad": -nxt / 3}))
        px += nxt
    closes[start + n * 60_000] = px
    return minutes, closes


def test_the_ic_table_has_the_bias_each_group_and_each_factor() -> None:
    m1, c1 = _minutes(D1, 12)
    m2, c2 = _minutes(D2, 12)
    rows = {r.name: r for r in ic_table(m1 + m2, moves_from(c1 | c2), horizons=(1,), min_obs=5)}
    assert set(rows) == {"bias", "group:trend", "good", "bad"}
    assert rows["good"].ic == pytest.approx(1.0)
    assert rows["good"].within == pytest.approx(1.0)
    assert rows["bad"].ic == pytest.approx(-1.0)
    assert rows["good"].t is None  # two days are too few for its error
    assert rows["good"].days == 2
    assert rows["good"].minutes == 24
    assert rows["good"].positive == 1.0


def test_a_day_with_too_few_minutes_is_left_out() -> None:
    m1, c1 = _minutes(D1, 12)
    m2, c2 = _minutes(D2, 3)
    rows = {r.name: r for r in ic_table(m1 + m2, moves_from(c1 | c2), horizons=(1,), min_obs=5)}
    assert rows["good"].days == 1


def test_reading_the_days_direction_is_not_timing_it() -> None:
    """Up days read high and down days low, but within each day the higher reading comes
    before the smaller move: right over the month, wrong inside the day."""
    minutes: list[Minute] = []
    closes: dict[int, float] = {}
    for d, sign in enumerate((1, -1, 1, -1)):
        start = ist_ms(date(2026, 12, 7 + d), 9, 15)
        px = 100.0
        for i in range(10):
            ts = start + i * 60_000
            closes[ts] = px
            score = sign * (0.5 + 0.04 * i)
            minutes.append(Minute(ts, score, {}, {}))
            px += sign * (10 - i) * (1 + 0.5 * d) + (0.1 if i % 2 else -0.1)
        closes[start + 10 * 60_000] = px
    (row,) = [r for r in ic_table(minutes, moves_from(closes), horizons=(1,), min_obs=5)]
    assert row.ic > 0.5
    assert row.within is not None
    assert row.within < -0.5
    assert row.positive is not None
    assert row.positive < 0.5
    assert row.t is not None
    assert row.t > 0


def test_a_factor_that_holds_all_day_is_ranked_across_days_alone() -> None:
    """The FII and DII votes are one figure a day (E93)."""
    minutes: list[Minute] = []
    closes: dict[int, float] = {}
    for d, held in enumerate((0.5, -0.5, 0.2, -0.2)):
        m, c = _minutes(date(2026, 12, 7 + d), 12)
        minutes += [Minute(x.ts, x.bias, {}, {"daily": held}) for x in m]
        closes |= {ts: 100 + (i * held) for i, ts in enumerate(sorted(c))}
    rows = {r.name: r for r in ic_table(minutes, moves_from(closes), horizons=(1,), min_obs=5)}
    row = rows["daily"]
    assert row.ic > 0.95
    assert (row.days, row.within, row.within_t, row.positive) == (4, None, None, None)


def test_minutes_outside_the_session_and_moves_past_its_close_are_left_out() -> None:
    late = ist_ms(D1, 15, 29)
    closes = {late: 1.0, late + 60_000: 2.0}
    assert moves_from(closes)(Minute(late, 0.0, {}, {}), 1) is None  # 15:30 is closed


def _row(name: str, ic: float, t: float | None) -> IcRow:
    return IcRow(name, 30, 10, 3000, ic, t, 0.0, None, 0.6)


def test_fit_keeps_factors_with_evidence_weighted_by_their_ic_sign_kept() -> None:
    rows = [
        _row("bias", 0.06, 3.0),  # not a factor
        _row("group:trend", 0.08, 3.0),
        _row("vwap_position", 0.08, 2.5),
        _row("max_pain_drift", -0.04, -2.2),
        _row("pcr", -0.02, -1.0),  # no evidence: out
        _row("gift_nifty", 0.5, None),  # one day: out
    ]
    assert fit(rows, horizon=30, min_t=2.0) == {"vwap_position": 0.67, "max_pain_drift": -0.33}
    assert fit(rows, horizon=15, min_t=2.0) == {}  # nothing at that horizon


@given(
    st.dictionaries(
        st.sampled_from(["a", "b", "c", "d", "e", "f"]),
        st.tuples(st.floats(-0.3, 0.3), st.floats(-10, 10)),
        min_size=1,
    )
)
def test_fitted_weights_sum_to_one_in_size(table: dict[str, tuple[float, float]]) -> None:
    rows = [_row(name, mean, t) for name, (mean, t) in table.items()]
    w = fit(rows, horizon=30, min_t=2.0)
    if w:
        assert sum(abs(v) for v in w.values()) == pytest.approx(1.0)
        assert all(v != 0 for v in w.values())


def test_combine_is_the_weighted_mean_of_the_factors_present() -> None:
    w = {"a": 0.5, "b": -0.25, "c": 0.25}
    assert combine({"a": 1.0, "b": 1.0, "c": 0.0}, w) == pytest.approx(0.25)
    # `c` missing: the others' weights stand alone
    assert combine({"a": 1.0, "b": 1.0}, w) == pytest.approx((0.5 - 0.25) / 0.75)
    assert combine({"z": 1.0}, w) is None


@given(
    st.dictionaries(st.sampled_from("abcdef"), st.floats(-1, 1), min_size=1),
    st.dictionaries(st.sampled_from("abcdef"), st.floats(-1, 1).filter(lambda x: x != 0)),
)
def test_a_combined_bias_stays_within_one(
    scores: dict[str, float], weights: dict[str, float]
) -> None:
    value = combine(scores, weights)
    assert value is None or -1.0 <= value <= 1.0


def test_the_matched_threshold_fires_as_often_as_the_champion() -> None:
    champion = [0.1, 0.2, 0.55, 0.6, -0.7, 0.3, -0.1, 0.05, 0.52, 0.0]  # 4 of 10 at 0.50
    challenger = [0.01, 0.02, 0.03, -0.04, 0.05, 0.06, 0.07, -0.08, 0.09, 0.10]
    thr = matched_threshold(champion, 0.50, challenger)
    assert sum(abs(v) >= thr for v in challenger) == 4
    assert math.isclose(thr, 0.07)


def test_minutes_are_read_with_ok_factors_only(tmp_path: Path) -> None:
    conn = connect(tmp_path / "db.sqlite")
    breakdown = {
        "group_scores": {"trend": 0.4, "oi": 0.0},
        "indicators": [
            {"name": "ema_cross", "group": "trend", "score": 0.4, "quality": "ok"},
            {"name": "pcr", "group": "oi", "score": 0.0, "quality": "missing"},
        ],
    }
    ten = ist_ms(D1, 10, 0)
    for ts in (ten, ist_ms(D1, 18, 0)):  # the second is after the close
        conn.execute(
            "INSERT INTO bias_minutes (idx, minute_ts, bias, label, strength, breakdown_json)"
            " VALUES ('NIFTY', ?, 0.3, 'Bullish', 30, ?)",
            (ts, json.dumps(breakdown)),
        )
    (m,) = read_minutes(conn, "NIFTY")
    assert (m.ts, m.bias, dict(m.groups), dict(m.factors)) == (
        ten,
        0.3,
        {"trend": 0.4, "oi": 0.0},
        {"ema_cross": 0.4},
    )


def test_a_rolling_market_moves_on_the_contract_each_minute_read() -> None:
    feb = "GOLD FUT 05 FEB 27, 1-minute candles · Upstox market feed"
    dec = "GOLD FUT 05 DEC 26, 1-minute candles · Upstox market feed"
    t0 = ist_ms(D1, 10, 0)
    t1, t2 = t0 + 60_000, t0 + 120_000
    series = {
        "GOLD FUT 05 DEC 26": {t0: 1.0, t1: 2.0, t2: 3.0},
        "GOLD FUT 05 FEB 27": {t1: 20.0, t2: 30.0},
    }
    move = moves_by_source(series)
    assert move(Minute(t0, 0.0, {}, {}, dec), 1) == 1.0
    assert move(Minute(t1, 0.0, {}, {}, feb), 1) == 10.0  # never 30 - 2
    assert move(Minute(t2, 0.0, {}, {}, feb), 1) is None
    assert move(Minute(t0, 0.0, {}, {}, "SILVER FUT, x"), 1) is None
