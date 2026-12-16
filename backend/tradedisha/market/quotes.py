"""Price helpers every market's snapshot uses: a change as a %, the day's range and where
a price sits in it, and merging a partial tick into the last full one.

Shared by bullion's cards (spec §6.6) and the NSE ETFs on the rates strip (spec §6.8).
"""

from __future__ import annotations

from dataclasses import fields, replace

from tradedisha.feed.provider import Tick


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
    carried = {f.name: getattr(old, f.name) for f in fields(Tick) if getattr(new, f.name) is None}
    return replace(new, **carried)
