"""ATR-sized target and stop (E55): the pure maths."""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from tradedisha.core.indicators.levels import atr_levels, atr_now, clamp_distance
from tradedisha.core.market.candles import Candle
from tradedisha.testsupport.clock import M


def bars(ranges: list[float], close: float = 100.0) -> list[Candle]:
    """Flat closes, each bar `range` high to low around the close."""
    return [
        Candle("S", i * M, close, close + r / 2, close - r / 2, close) for i, r in enumerate(ranges)
    ]


def test_atr_now_is_the_latest_wilder_atr() -> None:
    assert atr_now(bars([2.0] * 14), 14) == pytest.approx(2.0)
    # one wider bar after the seed moves it by a fourteenth of the difference
    assert atr_now(bars([2.0] * 14 + [16.0]), 14) == pytest.approx(3.0)


@pytest.mark.parametrize(
    ("ranges", "period"),
    [
        ([], 14),
        ([2.0] * 13, 14),  # warming: fewer bars than the period
        ([0.0] * 20, 14),  # a market that has not moved has no ATR to size from
    ],
)
def test_atr_now_is_none_while_warming_or_flat(ranges: list[float], period: int) -> None:
    assert atr_now(bars(ranges), period) is None


@pytest.mark.parametrize(
    ("raw", "ref", "lo", "hi", "want"),
    [
        (5.0, 100.0, 2.0, 10.0, 5.0),  # inside: kept
        (1.0, 100.0, 2.0, 10.0, 2.0),  # too tight: the floor
        (30.0, 100.0, 2.0, 10.0, 10.0),  # too wide: the cap
        (480.0, 160_000.0, 0.15, 1.0, 480.0),  # silver, 3 x ATR of 160
        (100.0, 160_000.0, 0.15, 1.0, 240.0),  # gold-quiet silver: 0.15 % floor
    ],
)
def test_clamp_distance(raw: float, ref: float, lo: float, hi: float, want: float) -> None:
    assert clamp_distance(raw, ref, lo, hi) == pytest.approx(want)


@pytest.mark.parametrize(
    ("side", "entry", "dist", "rr", "want"),
    [
        (1, 1_000.0, 10.0, 2.0, (1_020.0, 990.0)),  # long: target above, stop below
        (-1, 1_000.0, 10.0, 2.0, (980.0, 1_010.0)),  # short: mirrored
        (1, 150.0, 15.0, 1.5, (172.5, 135.0)),
    ],
)
def test_atr_levels(
    side: int, entry: float, dist: float, rr: float, want: tuple[float, float]
) -> None:
    assert atr_levels(side, entry, dist, rr) == pytest.approx(want)


@given(
    raw=st.floats(0.0, 1e6),
    ref=st.floats(1.0, 1e6),
    lo=st.floats(0.01, 50.0),
    span=st.floats(0.0, 50.0),
)
def test_a_clamped_distance_stays_within_its_bounds(
    raw: float, ref: float, lo: float, span: float
) -> None:
    hi = lo + span
    d = clamp_distance(raw, ref, lo, hi)
    assert ref * lo / 100 - 1e-9 <= d <= ref * hi / 100 + 1e-9


@given(
    side=st.sampled_from([1, -1]),
    entry=st.floats(1.0, 1e6),
    dist=st.floats(0.01, 1e4),
    rr=st.floats(0.5, 5.0),
)
def test_target_is_reward_risk_times_the_stop_on_the_trade_s_side(
    side: int, entry: float, dist: float, rr: float
) -> None:
    target, stop = atr_levels(side, entry, dist, rr)
    assert side * (target - entry) > 0
    assert side * (entry - stop) > 0
    assert abs(target - entry) == pytest.approx(rr * abs(entry - stop))
