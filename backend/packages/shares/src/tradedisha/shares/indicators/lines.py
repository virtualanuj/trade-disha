"""The lines on a share's chart (spec §32.7): on its minutes the day's average price and two
moving averages, as the index's chart has them; on its days two plain averages. Pure; display
only."""

from __future__ import annotations

from collections.abc import Sequence

from tradedisha.core.indicators.chart import ChartPoint
from tradedisha.core.indicators.series import ema, vwap_series
from tradedisha.core.market.candles import Candle


def sma(values: Sequence[float], period: int) -> list[float | None]:
    """The mean of the last `period` values at each; None until there are that many."""
    out: list[float | None] = []
    total = 0.0
    for i, v in enumerate(values):
        total += v
        if i >= period:
            total -= values[i - period]
        out.append(total / period if i >= period - 1 else None)
    return out


def minute_lines(minutes: Sequence[Candle], fast: int, slow: int) -> list[ChartPoint]:
    """A point a closed minute, oldest first: the two exponential averages of the closes and
    the volume-weighted average price of the day so far. No supertrend."""
    closes = [c.close for c in minutes]
    points = zip(minutes, ema(closes, fast), ema(closes, slow), vwap_series(minutes), strict=True)
    return [ChartPoint(c.minute_ts, f, s, v, None, 0) for c, f, s, v in points]


def day_lines(days: Sequence[Candle], fast: int, slow: int) -> list[ChartPoint]:
    """A point a day: the plain averages of the last `fast` and `slow` closes, in the fields the
    minute chart's two averages have. No average price: a day is not a part of one session."""
    closes = [c.close for c in days]
    points = zip(days, sma(closes, fast), sma(closes, slow), strict=True)
    return [ChartPoint(c.minute_ts, f, s, None, None, 0) for c, f, s in points]
