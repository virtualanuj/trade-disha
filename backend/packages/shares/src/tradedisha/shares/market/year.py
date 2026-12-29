"""What a year of a share's days says of it (spec §32.6): the range the list ranks it in, the
volume it usually trades and the day before's levels. Pure."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from tradedisha.core.market.candles import Candle

AVERAGE_OVER = 20  # the days a share's usual volume is the mean of


@dataclass(frozen=True, slots=True)
class ShareYear:
    """A share's year to yesterday."""

    high: float  # the 52-week high and low, before today
    low: float
    avg_volume: float | None  # a day's volume, the mean of the last `AVERAGE_OVER` it traded on
    prev_high: float  # the last day's
    prev_low: float
    prev_close: float


def year_of(days: Sequence[Candle]) -> ShareYear | None:
    """The year of daily candles, oldest first; None for a share with no day yet."""
    if not days:
        return None
    traded = [c.volume for c in days if c.volume > 0][-AVERAGE_OVER:]
    last = days[-1]
    return ShareYear(
        high=max(c.high for c in days),
        low=min(c.low for c in days),
        avg_volume=sum(traded) / len(traded) if traded else None,
        prev_high=last.high,
        prev_low=last.low,
        prev_close=last.close,
    )
