"""The spot day, and what the tracker of spot gold and silver keeps of it (E70)."""

from __future__ import annotations

from datetime import date

import pytest

from tradedisha.bullion.market import world as world_mod
from tradedisha.bullion.market.world import WorldTracker, spot_day
from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.feed.provider import Tick
from tradedisha.core.market.candles import MINUTE_MS
from tradedisha.ctrader.connection import spot_candles
from tradedisha.ctrader.feed import stream as ctrader_mod
from tradedisha.ctrader.feed.stream import Bar
from tradedisha.testsupport.clock import ist_ms

SOURCE = "cTrader (demo)"


D0 = 20_000 * 86_400_000  # a UTC midnight


OPEN, CLOSE = D0 + 3_600_000, D0 + 20 * 3_600_000  # a spot day, as epoch ms


def _tick(tracker: WorldTracker, ts: int, ltp: float, key: str = "CT|XAUUSD") -> None:
    tracker.on_tick(StampedTick(Tick(key, ts, ltp), ts))


def _ist(y: int, mo: int, d: int, h: int, mi: int) -> int:
    return ist_ms(date(y, mo, d), h, mi)


@pytest.mark.parametrize(
    ("now", "start", "end"),
    [
        # US standard time (November to March): 18:00 to 17:00 New York is 04:30 to 03:30 IST
        (_ist(2026, 12, 15, 12, 0), _ist(2026, 12, 15, 4, 30), _ist(2026, 12, 16, 3, 30)),
        (_ist(2026, 12, 16, 3, 0), _ist(2026, 12, 15, 4, 30), _ist(2026, 12, 16, 3, 30)),
        # US daylight time (March to November): 03:30 to 02:30 IST
        (_ist(2026, 7, 15, 10, 0), _ist(2026, 7, 15, 3, 30), _ist(2026, 7, 16, 2, 30)),
        # the hour's break between days: still the day just ended
        (_ist(2026, 12, 16, 4, 0), _ist(2026, 12, 15, 4, 30), _ist(2026, 12, 16, 3, 30)),
        (_ist(2026, 12, 16, 4, 30), _ist(2026, 12, 16, 4, 30), _ist(2026, 12, 17, 3, 30)),
        # the weekend: Thursday evening's day, to Friday's close, until Sunday 18:00
        (_ist(2026, 12, 19, 12, 0), _ist(2026, 12, 18, 4, 30), _ist(2026, 12, 19, 3, 30)),
        (_ist(2026, 12, 21, 4, 0), _ist(2026, 12, 18, 4, 30), _ist(2026, 12, 19, 3, 30)),
        (_ist(2026, 12, 21, 4, 30), _ist(2026, 12, 21, 4, 30), _ist(2026, 12, 22, 3, 30)),
    ],
)
def test_the_spot_day_runs_from_18_00_to_17_00_new_york(now: int, start: int, end: int) -> None:
    assert spot_day(now) == (start, end)


def test_the_day_range_is_over_the_spot_day_only() -> None:
    world = WorldTracker({"gold": "XAUUSD", "silver": "XAGUSD"}, SOURCE)
    assert world.day_range("gold", OPEN, CLOSE) == (None, None)
    bars = [
        Bar(OPEN - MINUTE_MS, 1, 2700.0, 2500.0, 2600.0, 0),  # the day before: not counted
        Bar(OPEN, 1, 2610.0, 2590.0, 2600.0, 0),
        Bar(OPEN + MINUTE_MS, 1, 2605.0, 2595.0, 2600.0, 0),
    ]
    world.seed("gold", spot_candles("XAUUSD", bars))
    assert world.day_range("gold", OPEN, CLOSE) == (2610.0, 2590.0)
    _tick(world, OPEN + 5 * MINUTE_MS, 2620.0)  # the minute in progress counts too
    assert world.day_range("gold", OPEN, CLOSE) == (2620.0, 2590.0)
    assert world.day_range("silver", OPEN, CLOSE) == (None, None)  # each symbol its own
    _tick(world, CLOSE + MINUTE_MS, 2700.0)  # the next day: not counted
    assert world.day_range("gold", OPEN, CLOSE) == (2620.0, 2590.0)
    assert world.day_range("platinum", OPEN, CLOSE) == (None, None)


def test_a_whole_spot_day_of_minutes_is_kept_and_fetched() -> None:
    """The spot day is 23 hours: its first minute must still be there at its close."""
    assert world_mod.CANDLE_HISTORY >= 23 * 60
    assert ctrader_mod.HISTORY_MINUTES >= 23 * 60


def test_the_price_five_minutes_ago_comes_from_the_spot_minutes() -> None:
    world = WorldTracker({"gold": "XAUUSD"}, SOURCE)
    minute = D0 + 600 * MINUTE_MS
    bars = [Bar(minute - (10 - i) * MINUTE_MS, 1, 1, 1, 2600.0 + i, 0) for i in range(10)]
    world.seed("gold", spot_candles("XAUUSD", bars))
    # 10 bars ending at `minute`; five minutes back the minute that had ended is the 5th
    assert world.price_ago("gold", minute) == 2604.0
    assert world.price_ago("silver", minute) is None
