"""A future's ticks in tests, with the volume bought and sold in them."""

from __future__ import annotations

from tradedisha.core.feed.provider import Tick
from tradedisha.testsupport.clock import M


def minute_of_trades(key: str, t0: int) -> list[Tick]:
    """One minute of a future: 40 bought at the ask, 25 sold at the bid; then the next minute."""
    return [
        Tick(key=key, ts=t0, ltp=100.0, volume=1_000, bid=99.5, ask=100.0),
        Tick(key=key, ts=t0 + 1_000, ltp=100.0, volume=1_040, bid=99.5, ask=100.0),
        Tick(key=key, ts=t0 + 2_000, ltp=99.5, volume=1_065, bid=99.5, ask=100.0),
        Tick(key=key, ts=t0 + M, ltp=99.5, volume=1_065, bid=99.5, ask=100.0),
    ]
