"""What a share's ticks add up to: its day, book and minutes (spec §32.2)."""

from __future__ import annotations

from datetime import date
from typing import Any

from tradedisha.core.connections.sources import Quote
from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.feed.provider import Tick
from tradedisha.core.market.candles import Candle
from tradedisha.shares.market.tracker import ShareTracker, merge_minutes
from tradedisha.testsupport.clock import ist_ms

DAY = date(2026, 12, 24)
KEY = "NSE_EQ|INE002A01018"
BOOK = ((99.9, 10, 100.1, 20), (99.8, 5, 0.0, 0))


def tick(h: int, m: int, s: int, ltp: float, **kw: Any) -> StampedTick:  # noqa: ANN401
    return StampedTick(Tick(key=KEY, ts=ist_ms(DAY, h, m, s), ltp=ltp, **kw), 0)


def test_a_field_the_feed_leaves_out_keeps_its_last_value() -> None:
    t = ShareTracker([KEY])
    t.on_tick(tick(10, 0, 0, 100.0, close_prev=98.0, day_open=99.0, volume=500, depth=BOOK))
    t.on_tick(tick(10, 0, 1, 101.0))
    s = t.states[KEY]
    assert (s.ltp, s.prev_close, s.day_open, s.volume, s.depth) == (101.0, 98.0, 99.0, 500, BOOK)


def test_a_feed_without_a_day_candle_gets_its_high_and_low_from_the_prices() -> None:
    t = ShareTracker([KEY])
    for i, p in enumerate((100.0, 103.0, 97.0, 99.0)):
        t.on_tick(tick(10, 0, i, p))
    s = t.states[KEY]
    assert (s.day_open, s.day_high, s.day_low) == (100.0, 103.0, 97.0)


def test_a_price_past_the_days_candle_it_came_with_widens_it() -> None:
    """The feed's candle can be a trade behind its price."""
    t = ShareTracker([KEY])
    t.on_tick(tick(10, 0, 0, 105.0, day_open=99.0, day_high=104.0, day_low=98.0))
    assert t.states[KEY].day_high == 105.0


def test_an_auction_is_over_once_the_feed_stops_sending_it() -> None:
    t = ShareTracker([KEY])
    t.on_tick(tick(9, 5, 0, 98.0, iep=101.5, ieq=400, ref_price=98.0))
    s = t.states[KEY]
    assert (s.ltp, s.iep, s.ieq, s.ref_price) == (98.0, 101.5, 400, 98.0)
    t.on_tick(tick(9, 9, 0, 101.5, volume=400))
    assert (s.ltp, s.iep, s.ieq, s.ref_price) == (101.5, None, None, None)


def test_another_shares_tick_is_left_alone() -> None:
    t = ShareTracker(["NSE_EQ|OTHER"])
    t.on_tick(tick(10, 0, 0, 100.0))
    assert KEY not in t.states
    assert t.candles.current(KEY) is None


def test_a_quote_gives_the_circuit_limits_and_a_price_before_the_first_tick() -> None:
    t = ShareTracker([KEY])
    q = Quote(100.0, 98.0, 99.0, 101.0, 97.0, 88.2, 107.8)
    t.on_quotes({KEY: q, "NSE_EQ|GONE": q})
    s = t.states[KEY]
    assert (s.lower_circuit, s.upper_circuit) == (88.2, 107.8)
    assert (s.ltp, s.prev_close, s.day_high) == (100.0, 98.0, 101.0)

    # once it ticks, a quote a second old never puts an older price back
    t.on_tick(tick(10, 0, 0, 102.0))
    t.on_quotes({KEY: q})
    assert s.ltp == 102.0


def test_only_what_changed_is_sent_and_once() -> None:
    t = ShareTracker([KEY, "NSE_EQ|2"])
    t.on_tick(tick(10, 0, 0, 100.0))
    t.on_tick(tick(10, 0, 1, 101.0))
    assert t.take_changed() == [KEY]
    assert t.take_changed() == []


def test_a_share_added_starts_empty_and_one_dropped_is_forgotten() -> None:
    t = ShareTracker([])
    t.add(KEY)
    assert t.states[KEY].ltp is None
    t.on_tick(tick(10, 0, 0, 100.0))
    t.drop(KEY)
    assert KEY not in t.states
    assert t.take_changed() == []


def c(minute: int, close: float, *, synthetic: bool = False, buy: int | None = None) -> Candle:
    ts = ist_ms(DAY, 10, minute)
    return Candle(KEY, ts, close, close, close, close, 10, synthetic, buy_volume=buy)


def test_fetched_minutes_win_over_built_ones_and_keep_their_sides() -> None:
    """The first minute built after a late start holds only its end."""
    built = [c(5, 50.5, buy=4), c(6, 51.0), c(7, 51.0, synthetic=True)]
    fetched = [c(4, 49.0), c(5, 50.0), c(7, 52.0)]
    got = merge_minutes(fetched, built)
    assert [(x.close, x.synthetic, x.buy_volume) for x in got] == [
        (49.0, False, None),
        (50.0, False, 4),
        (51.0, False, None),
        (52.0, False, None),
    ]
