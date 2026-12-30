"""Price helpers every market's snapshot uses: a change as a %, the day's range and where
a price sits in it, the price five minutes ago, and merging a partial tick into the last
full one.

Shared by bullion's cards (spec §22.1), the spot symbols' quotes (spec §23.2) and NIFTY's day
statistics (spec §18.3).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import fields
from operator import attrgetter

from tradedisha.core.feed.provider import Tick
from tradedisha.core.market.candles import MINUTE_MS, Candle

# The top bar's fast move: the price this long ago, and how stale that price may be.
MOVE_WINDOW_MS = 5 * MINUTE_MS
MOVE_SLACK_MS = 2 * MINUTE_MS


def price_ago(
    candles: Sequence[Candle], now_ms: int, window_ms: int = MOVE_WINDOW_MS
) -> float | None:
    """The price `window_ms` ago: the close of the newest 1-minute candle that had
    ended by then. None without one, or when that minute ended more than `MOVE_SLACK_MS`
    before the window start, so a gap or a closed market never reads as a fast move.
    `candles` are in time order."""
    start = now_ms - window_ms
    for c in reversed(candles):
        end = c.minute_ts + MINUTE_MS
        if end <= start:
            return c.close if start - end <= MOVE_SLACK_MS else None
    return None


def day_range(candles: Iterable[Candle], ltp: float | None) -> tuple[float | None, float | None]:
    """The day's high and low from its candles, widened by the latest tick, which may be
    ahead of the candle being formed."""
    day = list(candles)
    high = max((c.high for c in day), default=None)
    low = min((c.low for c in day), default=None)
    if ltp is not None:
        high = ltp if high is None else max(high, ltp)
        low = ltp if low is None else min(low, ltp)
    return high, low


def pct(value: float | None, base: float | None) -> float | None:
    if value is None or not base:
        return None
    return round((value - base) / base * 100, 2)


def diff(a: float | None, b: float | None) -> float | None:
    return None if a is None or b is None else round(a - b, 2)


def day_position(ltp: float | None, day: tuple[float, float, float]) -> float | None:
    """Where `ltp` sits in the day's (open, high, low): 0 at the low, 1 at the high."""
    _, d_high, d_low = day
    span = d_high - d_low if d_high and d_low else 0
    return round((ltp - d_low) / span, 3) if ltp is not None and span > 0 else None


def year_range(
    high: float | None, low: float | None, day: tuple[float, float, float]
) -> tuple[float | None, float | None]:
    """A range to yesterday, widened by today's (open, high, low)."""
    _, d_high, d_low = day
    hi = max(high, d_high) if high else None
    lo = min(low, d_low) if low and d_low else low
    return hi, lo


def widen_day(day: tuple[float, float, float], t: Tick) -> tuple[float, float, float]:
    """The day's (open, high, low) after `t`: the feed's day candle, else widened by price."""
    o, h, low = day
    return (
        t.day_open or o or t.ltp,
        t.day_high or max(h, t.ltp),
        t.day_low or (min(low, t.ltp) if low else t.ltp),
    )


def merge_tick(old: Tick | None, new: Tick) -> Tick:
    """`new` with every field it leaves as None ("unchanged") carried over from `old`."""
    if old is None:
        return new
    # every field in one pass, in the order the Tick takes them: this runs for every tick of
    # a metal and of its options
    return Tick(*[o if n is None else n for n, o in zip(_VALUES(new), _VALUES(old), strict=True)])


_VALUES = attrgetter(*(f.name for f in fields(Tick)))
