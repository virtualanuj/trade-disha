"""Chart bars and lines at other intervals: pure maths over candle series."""

from __future__ import annotations

from dataclasses import replace

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from tradedisha.core.engine.bias_common import compute_overlays
from tradedisha.core.indicators.chart import LineRun, aggregate, overlay_series
from tradedisha.core.market.candles import Candle
from tradedisha.core.parameters.model import Trend
from tradedisha.testsupport.clock import M

T0 = 1_700_000_100_000 // (5 * M) * (5 * M)  # a 5-minute boundary


def c(
    i: int,
    o: float,
    h: float,
    lo: float,
    cl: float,
    v: int = 0,
    *,
    bv: int | None = None,
    sv: int | None = None,
) -> Candle:
    return Candle("K", T0 + i * M, o, h, lo, cl, v, buy_volume=bv, sell_volume=sv)


# -- aggregate ----------------------------------------------------------------------------


def test_five_one_minute_candles_make_one_bar() -> None:
    ones = [
        c(0, 100, 101, 99, 100.5, 10, bv=6, sv=4),
        c(1, 100.5, 103, 100, 102, 20, bv=15, sv=5),
        c(2, 102, 102.5, 98, 99, 5, bv=1, sv=4),
        c(3, 99, 100, 97, 98, 0, bv=0, sv=0),
        c(4, 98, 99, 97.5, 98.5, 15, bv=5, sv=10),
        c(5, 98.5, 99, 98, 98.8, 3, bv=3, sv=0),  # starts the next bar
    ]
    first, second = aggregate(ones, 5 * M)
    assert (first.minute_ts, first.open, first.high, first.low, first.close) == (
        T0,
        100,
        103,
        97,
        98.5,
    )
    assert (first.volume, first.buy_volume, first.sell_volume) == (50, 27, 23)
    assert (second.minute_ts, second.open, second.close, second.volume) == (
        T0 + 5 * M,
        98.5,
        98.8,
        3,
    )


@pytest.mark.parametrize(
    ("flags", "synthetic"),
    [([True, True], True), ([True, False], False)],
)
def test_a_bar_is_synthetic_only_when_every_minute_was(flags: list[bool], synthetic: bool) -> None:
    minutes = [replace(c(i, 1, 1, 1, 1), synthetic=f) for i, f in enumerate(flags)]
    (bar,) = aggregate(minutes, 5 * M)
    assert bar.synthetic is synthetic


def test_no_sides_stays_unknown_and_empty_stays_empty() -> None:
    (bar,) = aggregate([c(0, 1, 1, 1, 1), c(1, 1, 2, 1, 2)], 5 * M)
    assert (bar.buy_volume, bar.sell_volume) == (None, None)
    assert aggregate([], 5 * M) == []


# -- overlay_series ---------------------------------------------------------------------------


def _walk(closes: list[float], step_ms: int = M) -> list[Candle]:
    return [Candle("K", T0 + i * step_ms, x, x + 1, x - 1, x, 10) for i, x in enumerate(closes)]


def test_one_point_per_bar_with_none_until_each_line_is_seeded() -> None:
    trend = Trend()
    price = _walk([100 + i for i in range(30)], 10_000)
    pts = overlay_series(price, price, trend)
    assert [x.minute_ts for x in pts] == [b.minute_ts for b in price]
    assert pts[0].ema_fast is None
    assert pts[trend.ema_fast - 1].ema_fast is not None
    assert pts[trend.ema_slow - 2].ema_slow is None
    assert pts[-1].supertrend is not None
    assert pts[-1].supertrend_dir == 1  # a steady climb


def test_vwap_is_taken_from_the_latest_volume_bar_at_or_before_each_price_bar() -> None:
    trend = Trend()
    price = _walk([100.0, 101.0, 102.0], 10_000)
    vol = [
        Candle("F", T0, 200.0, 200.0, 200.0, 200.0, 10),
        # no future bar at T0 + 10 s
        Candle("F", T0 + 20_000, 210.0, 210.0, 210.0, 210.0, 10),
    ]
    pts = overlay_series(price, vol, trend)
    assert [x.vwap for x in pts] == [200.0, 200.0, 205.0]


def test_no_volume_bars_means_no_vwap() -> None:
    pts = overlay_series(_walk([1.0, 2.0]), [], Trend())
    assert [x.vwap for x in pts] == [None, None]


@settings(max_examples=40, deadline=None)
@given(st.lists(st.floats(min_value=50, max_value=150), min_size=1, max_size=60))
def test_the_last_point_is_what_the_bias_engine_draws_on_the_same_minutes(
    closes: list[float],
) -> None:
    trend = Trend()
    spot = _walk(closes)
    last = overlay_series(spot, [], trend)[-1]
    want = compute_overlays(spot, None, trend)
    assert (last.minute_ts, last.supertrend_dir) == (want.minute_ts, want.supertrend_dir)
    for got, exp in [
        (last.ema_fast, want.ema_fast),
        (last.ema_slow, want.ema_slow),
        (last.supertrend, want.supertrend),
    ]:
        assert got == pytest.approx(exp) if exp is not None else got is None


# -- the lines a bar at a time ----------------------------------------------------------------

SMALL = Trend(ema_fast=3, ema_slow=5, supertrend_period=4, supertrend_mult=2.0)


def _bars(key: str, prices: list[tuple[float, float, float, int]]) -> list[Candle]:
    out = []
    for i, (mid, up, down, vol) in enumerate(prices):
        out.append(Candle(key, T0 + i * M, mid, mid + up, mid - down, mid + (up - down) / 2, vol))
    return out


_price = st.tuples(
    st.floats(50, 500, allow_nan=False),
    st.floats(0, 5, allow_nan=False),
    st.floats(0, 5, allow_nan=False),
    st.integers(0, 1_000),
)


@settings(max_examples=150, deadline=None)
@given(
    prices=st.lists(_price, min_size=1, max_size=60),
    volumes=st.lists(_price, min_size=0, max_size=60),
    steps=st.lists(st.integers(1, 7), min_size=1, max_size=60),
    lag=st.integers(0, 2),
)
def test_a_run_gives_each_new_bar_the_whole_series_point(
    prices: list[tuple[float, float, float, int]],
    volumes: list[tuple[float, float, float, int]],
    steps: list[int],
    lag: int,
) -> None:
    """Taken a few bars at a time, the volume bars up to `lag` behind the price bars, each
    new bar's point is `overlay_series`'s over the same bars, exactly."""
    price, volume = _bars("P", prices), _bars("V", volumes)
    run = LineRun(SMALL)
    n = 0
    for step in steps:
        before, n = n, min(n + step, len(price))
        seen_vol = volume[: max(n - lag, 0)]
        assert run.follows(price[:n], seen_vol, SMALL)
        new = run.extend(price[:n], seen_vol)
        assert list(new.values()) == overlay_series(price[:n], seen_vol, SMALL)[before:]


def test_a_run_over_a_metal_reads_its_own_volume() -> None:
    bars = _bars("K", [(100 + i, 1, 1, 10 * i) for i in range(12)])
    run = LineRun(SMALL)
    assert list(run.extend(bars, bars).values()) == overlay_series(bars, bars, SMALL)


def test_a_run_does_not_follow_changed_bars_or_settings() -> None:
    bars = _bars("K", [(100 + i, 1, 1, 10) for i in range(8)])
    run = LineRun(SMALL)
    run.extend(bars[:6], bars[:6])
    assert run.follows(bars, bars, SMALL)
    assert not run.follows(bars[:5], bars[:5], SMALL)  # fewer than it took in
    assert not run.follows(bars[1:], bars, SMALL)  # the oldest dropped
    changed = [replace(bars[2], close=1.0) if i == 2 else b for i, b in enumerate(bars)]
    assert not run.follows(changed, bars, SMALL)  # an earlier bar read in again
    assert not run.follows(bars, changed, SMALL)
    assert not run.follows(bars, bars, SMALL.model_copy(update={"ema_fast": 4}))
