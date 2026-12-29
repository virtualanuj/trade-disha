"""The lines on a share's chart (spec §32.7)."""

from __future__ import annotations

from hypothesis import given
from hypothesis import strategies as st

from tradedisha.core.indicators.series import ema
from tradedisha.core.market.candles import Candle
from tradedisha.shares.indicators.lines import day_lines, minute_lines, sma

KEY = "NSE_EQ|INE002A01018"


def bar(n: int, close: float, volume: int = 100) -> Candle:
    return Candle(KEY, n * 60_000, close, close, close, close, volume)


def test_a_plain_average_waits_for_its_period() -> None:
    assert sma([1, 2, 3, 4, 5], 3) == [None, None, 2, 3, 4]
    assert sma([], 3) == []


@given(st.lists(st.floats(1, 10_000), max_size=40), st.integers(1, 10))
def test_a_plain_average_is_the_mean_of_the_last_values(values: list[float], period: int) -> None:
    for i, got in enumerate(sma(values, period)):
        if i < period - 1:
            assert got is None
        else:
            assert got is not None
            want = sum(values[i - period + 1 : i + 1]) / period
            assert abs(got - want) < 1e-6 * max(1.0, abs(want))


def test_a_minutes_lines_are_the_two_averages_and_the_days_average_price() -> None:
    minutes = [bar(0, 100, 100), bar(1, 110, 300), bar(2, 120, 0), bar(3, 90, 100)]
    lines = minute_lines(minutes, 2, 3)
    closes = [100.0, 110.0, 120.0, 90.0]
    assert [p.minute_ts for p in lines] == [0, 60_000, 120_000, 180_000]
    assert [p.ema_fast for p in lines] == ema(closes, 2)
    assert [p.ema_slow for p in lines] == ema(closes, 3)
    # 100 at 100, 300 at 110, none, 100 at 90
    assert [p.vwap for p in lines] == [100.0, 107.5, 107.5, 104.0]
    assert {(p.supertrend, p.supertrend_dir) for p in lines} == {(None, 0)}


def test_a_days_lines_are_plain_averages_with_no_average_price() -> None:
    lines = day_lines([bar(n, c) for n, c in enumerate([10, 20, 30, 40])], 2, 4)
    assert [p.ema_fast for p in lines] == [None, 15, 25, 35]
    assert [p.ema_slow for p in lines] == [None, None, None, 25]
    assert {p.vwap for p in lines} == {None}
