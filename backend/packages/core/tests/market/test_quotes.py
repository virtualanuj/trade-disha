"""A tick carrying only what changed, laid over the last one."""

from tradedisha.core.feed.provider import Tick
from tradedisha.core.market.quotes import merge_tick


def test_merge_tick_keeps_unchanged_fields() -> None:
    old = Tick(key="k", ts=1, ltp=10.0, oi=500, tbq=7)
    new = Tick(key="k", ts=2, ltp=11.0, tbq=9)
    assert merge_tick(old, new) == Tick(key="k", ts=2, ltp=11.0, oi=500, tbq=9)
