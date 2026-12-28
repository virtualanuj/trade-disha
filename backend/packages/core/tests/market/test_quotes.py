"""A tick carrying only what changed, laid over the last one."""

from tradedisha.core.feed.provider import Tick
from tradedisha.core.market.quotes import merge_tick


def test_merge_tick_keeps_unchanged_fields() -> None:
    old = Tick(key="k", ts=1, ltp=10.0, oi=500, tbq=7)
    new = Tick(key="k", ts=2, ltp=11.0, tbq=9)
    assert merge_tick(old, new) == Tick(key="k", ts=2, ltp=11.0, oi=500, tbq=9)


def test_merge_tick_carries_every_field_the_new_tick_leaves_out() -> None:
    book = ((10.0, 5, 10.05, 7),)
    old = Tick(key="k", ts=1, ltp=10.0, volume=5, bid=9.9, iv=12.0, day_open=9.0, depth=book)
    new = Tick(key="k", ts=2, ltp=11.0, bid=10.9, rho=0.1)
    want = Tick(
        key="k", ts=2, ltp=11.0, volume=5, bid=10.9, iv=12.0, day_open=9.0, depth=book, rho=0.1
    )
    assert merge_tick(old, new) == want
    assert merge_tick(None, new) is new
