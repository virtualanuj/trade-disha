"""NIFTY's pre-open, for its price cards (spec §18.7). Display only: no indicator, signal or
paper trade reads it.

From 09:00 the exchange gathers orders for the opening auction. The index's value is then an
estimate of its open, worked out again as orders come and go; once they are matched it stands
still until 09:15. The future keeps its last trade until the auction gives it one price.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Literal

from tradedisha.core.clock import MarketClock, ms_to_ist
from tradedisha.core.feed.provider import Tick
from tradedisha.core.market.candles import MINUTE_MS

ORDERS_IN_MS = 8 * MINUTE_MS  # from the pre-open's start: the exchange takes no more orders
STILL_MS = MINUTE_MS  # the index is settled when it has not moved for this long after that
OPENED_FOR_MS = 30 * MINUTE_MS  # how long after the open the cards say how it opened

State = Literal["waiting", "estimate", "settled", "opened"]


@dataclass(frozen=True)
class PreOpenReading:
    """`waiting`: no price of this morning's yet. The gap is on the previous close."""

    state: State
    gap: float | None = None  # points
    gap_pct: float | None = None


def _gap(state: State, price: float, prev_close: float) -> PreOpenReading:
    points = price - prev_close
    return PreOpenReading(state, round(points, 2), round(points / prev_close * 100, 2))


@dataclass
class _Morning:
    """One key's pre-open so far."""

    start_ms: int
    price: float
    changed_ms: int
    moved: bool = False  # off its first price, which is yesterday's
    prev_close: float | None = None


class PreOpen:
    """Follows the spot and the future of each index through the pre-open."""

    def __init__(self, clock: MarketClock) -> None:
        self._clock = clock
        self._spot: dict[str, bool] = {}  # key followed -> the index itself, not its future
        self._mornings: dict[str, _Morning] = {}

    def follow(self, key: str, *, spot: bool) -> None:
        self._spot[key] = spot

    @property
    def keys(self) -> list[str]:
        return list(self._spot)

    def times(self, day: date) -> tuple[int, int] | None:
        """The day's pre-open, epoch ms; None on a day without one."""
        start = self._clock.pre_open_ms(day)
        if start is None or not self._clock.is_trading_day(day):
            return None
        return start, self._clock.session_bounds(day)[0]

    def on_tick(self, t: Tick) -> None:
        if t.key not in self._spot:
            return
        times = self.times(ms_to_ist(t.ts).date())
        if times is None or not times[0] <= t.ts < times[1]:
            return
        m = self._mornings.get(t.key)
        if m is None or m.start_ms != times[0]:
            m = self._mornings[t.key] = _Morning(times[0], t.ltp, t.ts)
        if t.ltp != m.price:
            m.price, m.changed_ms, m.moved = t.ltp, t.ts, True
        if t.close_prev is not None:  # one sent before the pre-open is the day before's
            m.prev_close = t.close_prev

    def reading(
        self,
        key: str,
        now_ms: int,
        *,
        prev_close: float | None = None,
        day_open: float | None = None,
    ) -> PreOpenReading | None:
        """What a card says now; None outside the pre-open and the half hour after the open,
        and while the previous close is not known. `prev_close` and `day_open` are the
        session's, read after the open alone, so a late start knows how the day opened."""
        times = self.times(ms_to_ist(now_ms).date())
        if times is None or key not in self._spot:
            return None
        start, opens = times
        if opens <= now_ms < opens + OPENED_FOR_MS:
            return _gap("opened", day_open, prev_close) if day_open and prev_close else None
        m = self._mornings.get(key)
        if not start <= now_ms < opens or m is None or m.start_ms != start:
            return None
        orders_in = now_ms >= start + ORDERS_IN_MS
        still = orders_in and now_ms - m.changed_ms >= STILL_MS
        return _spot_reading(m, still=still) if self._spot[key] else _future_reading(m)


def _spot_reading(m: _Morning, *, still: bool) -> PreOpenReading | None:
    """The index's own: at yesterday's close until the first estimate comes."""
    if not m.prev_close:
        return None
    if not m.moved and m.price == m.prev_close:
        return PreOpenReading("waiting")
    return _gap("settled" if still else "estimate", m.price, m.prev_close)


def _future_reading(m: _Morning) -> PreOpenReading | None:
    """The future's: at its last trade until the auction's one price, which is final."""
    if not m.prev_close:
        return None
    if not m.moved:
        return PreOpenReading("waiting")
    return _gap("settled", m.price, m.prev_close)
