"""The chart at other intervals: 5-minute bars from 1-minute candles, and the chart's
lines worked out over a whole series of bars, or a bar at a time as they close. Pure;
display only, never the bias."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from tradedisha.core.indicators.series import ema, supertrend, vwap_series
from tradedisha.core.market.candles import Candle
from tradedisha.core.parameters.model import Trend


@dataclass(frozen=True)
class ChartPoint:
    """The chart's lines at one bar: the same fields as the bias engine's overlay point."""

    minute_ts: int  # the bar's start
    ema_fast: float | None
    ema_slow: float | None
    vwap: float | None
    supertrend: float | None
    supertrend_dir: int


def aggregate(candles: Sequence[Candle], bar_ms: int) -> list[Candle]:
    """Group candles (oldest first) into bars of `bar_ms`: open of the first, close of the
    last, high and low over all, volumes summed. Sides are summed where every candle has
    them; a bar is synthetic only if every candle in it was."""
    out: list[Candle] = []
    group: list[Candle] = []

    def close() -> None:
        """The candles gathered in `group` as one bar on `out`."""
        first, last = group[0], group[-1]
        sided = all(g.buy_volume is not None and g.sell_volume is not None for g in group)
        out.append(
            Candle(
                first.key,
                first.minute_ts // bar_ms * bar_ms,
                first.open,
                max(g.high for g in group),
                min(g.low for g in group),
                last.close,
                sum(g.volume for g in group),
                all(g.synthetic for g in group),
                ticks=sum(g.ticks for g in group),
                buy_volume=sum(g.buy_volume or 0 for g in group) if sided else None,
                sell_volume=sum(g.sell_volume or 0 for g in group) if sided else None,
            )
        )

    for cd in candles:
        if group and cd.minute_ts // bar_ms != group[0].minute_ts // bar_ms:
            close()
            group = []
        group.append(cd)
    if group:
        close()
    return out


def overlay_series(
    price: Sequence[Candle], volume: Sequence[Candle], trend: Trend
) -> list[ChartPoint]:
    """One point per price bar. EMAs and the supertrend over the price bars, periods
    counted in bars; VWAP from the volume bars (an index's future, or the metal itself),
    the latest one at or before each price bar."""
    closes = [b.close for b in price]
    fast = ema(closes, trend.ema_fast)
    slow = ema(closes, trend.ema_slow)
    if len(price) >= trend.supertrend_period + 1:
        line, direction = supertrend(price, trend.supertrend_period, trend.supertrend_mult)
    else:
        line, direction = [None] * len(price), [0] * len(price)
    vw = vwap_series(volume)
    out: list[ChartPoint] = []
    j = -1
    for i, b in enumerate(price):
        while j + 1 < len(volume) and volume[j + 1].minute_ts <= b.minute_ts:
            j += 1
        out.append(
            ChartPoint(
                b.minute_ts,
                fast[i],
                slow[i],
                vw[j] if j >= 0 else None,
                line[i],
                direction[i],
            )
        )
    return out


class _Ema:
    """`series.ema`, a value at a time: the same numbers in the same order."""

    def __init__(self, period: int) -> None:
        self._period = period
        self._k = 2.0 / (period + 1)
        self._first: list[float] = []  # the values the seed is the mean of
        self._prev: float | None = None

    def add(self, value: float) -> float | None:
        if self._prev is None:
            self._first.append(value)
            if len(self._first) == self._period:
                self._prev = sum(self._first) / self._period
            return self._prev
        self._prev = value * self._k + self._prev * (1 - self._k)
        return self._prev


class _Supertrend:
    """`series.supertrend` over Wilder's ATR, a bar at a time."""

    def __init__(self, period: int, mult: float) -> None:
        self._period = period
        self._mult = mult
        self._first: list[float] = []  # the true ranges the first ATR is the mean of
        self._atr: float | None = None
        self._prev_close: float | None = None
        self._upper: float | None = None
        self._lower: float | None = None
        self._dir = 0

    def add(self, c: Candle) -> tuple[float | None, int]:
        pc = self._prev_close
        spread = c.high - c.low
        tr = spread if pc is None else max(spread, abs(c.high - pc), abs(c.low - pc))
        self._prev_close = c.close
        if self._atr is None:
            self._first.append(tr)
            if len(self._first) < self._period:
                return None, 0
            self._atr = sum(self._first) / self._period
        else:
            self._atr = (self._atr * (self._period - 1) + tr) / self._period
        hl2 = (c.high + c.low) / 2
        upper = hl2 + self._mult * self._atr
        lower = hl2 - self._mult * self._atr
        prev_close = c.close if pc is None else pc
        if self._upper is None or self._lower is None:
            self._upper, self._lower = upper, lower
            self._dir = 1 if c.close > upper else -1
        else:
            if upper < self._upper or prev_close > self._upper:
                self._upper = upper
            if lower > self._lower or prev_close < self._lower:
                self._lower = lower
            if self._dir == 1:
                self._dir = -1 if c.close < self._lower else 1
            else:
                self._dir = 1 if c.close > self._upper else -1
        return (self._lower if self._dir == 1 else self._upper), self._dir


class LineRun:
    """`overlay_series`, a bar at a time (spec §13.3): the lines at each new bar from what
    the bars before it left behind, where `overlay_series` runs over the whole day again. A
    bar's point is the one `overlay_series` gives for it over the same bars, to the last
    digit: every line is worked out in the same order from the same numbers."""

    def __init__(self, trend: Trend) -> None:
        self.trend = trend
        self._price: list[Candle] = []  # the price bars taken in
        self._volume: list[Candle] = []  # the volume bars the VWAP has taken in
        self._fast = _Ema(trend.ema_fast)
        self._slow = _Ema(trend.ema_slow)
        self._trend = _Supertrend(trend.supertrend_period, trend.supertrend_mult)
        self._pv = 0.0
        self._traded = 0
        self._vwap: float | None = None

    def follows(self, price: Sequence[Candle], volume: Sequence[Candle], trend: Trend) -> bool:
        """Whether `price` and `volume` are the bars taken in so far with more after them, on
        the same settings: if not (bars read in again, an earlier one changed, the oldest
        dropped), the lines are a new run's."""
        n, m = len(self._price), len(self._volume)
        return (
            trend == self.trend
            and len(price) >= n
            and len(volume) >= m
            and list(price[:n]) == self._price
            and list(volume[:m]) == self._volume
        )

    def extend(self, price: Sequence[Candle], volume: Sequence[Candle]) -> dict[int, ChartPoint]:
        """Take in the price bars after those already taken (`follows` must hold); returns the
        new bars' points by their start."""
        whole = len(price) >= self.trend.supertrend_period + 1  # as `overlay_series` has it
        out: dict[int, ChartPoint] = {}
        for b in price[len(self._price) :]:
            while len(self._volume) < len(volume):
                v = volume[len(self._volume)]
                if v.minute_ts > b.minute_ts:
                    break
                self._volume.append(v)
                self._pv += v.close * v.volume
                self._traded += v.volume
                self._vwap = round(self._pv / self._traded, 2) if self._traded else None
            fast = self._fast.add(b.close)
            slow = self._slow.add(b.close)
            line, direction = self._trend.add(b)
            if not whole:
                line, direction = None, 0
            self._price.append(b)
            out[b.minute_ts] = ChartPoint(b.minute_ts, fast, slow, self._vwap, line, direction)
        return out
