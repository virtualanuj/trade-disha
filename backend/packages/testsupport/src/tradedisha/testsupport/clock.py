"""Market times in tests."""

from __future__ import annotations

from datetime import date, datetime

from tradedisha.core.clock import IST, ist_to_ms

M = 60_000  # a minute in milliseconds


def ist_ms(day: date, h: int, m: int = 0, s: int = 0) -> int:
    """Epoch milliseconds of `h:m:s` IST on `day`."""
    return ist_to_ms(datetime(day.year, day.month, day.day, h, m, s, tzinfo=IST))
