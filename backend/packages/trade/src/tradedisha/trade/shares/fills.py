"""What an order for shares meets in the market (spec §8.12). Pure sums.

An order trades only with what the five visible levels show on the other side, never at the last
price, so a big one pays more or fills in parts, and at a circuit limit, where one side is empty,
it waits.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal

from tradedisha.core.feed.provider import Level

Side = Literal["BUY", "SELL"]


@dataclass(frozen=True)
class Fill:
    """Shares traded at one price."""

    price: float
    qty: int


@dataclass
class Taken:
    """What our orders have already taken on one side of a share's book. The real book never
    lost those shares, so without this the next tick would sell them to us again."""

    at: dict[float, int] = field(default_factory=dict)  # price -> shares

    def seen(self, shown: dict[float, int]) -> None:
        """Never more than a level still shows: when it shrinks, ours are taken to have gone
        last, and when it leaves the book it is forgotten."""
        self.at = {p: min(q, shown[p]) for p, q in self.at.items() if p in shown}


def match(
    side: Side,
    qty: int,
    limit: float | None,
    book: Sequence[Level] | None,
    taken: Taken,
    *,
    waiting: bool = False,
) -> list[Fill]:
    """What an order for `qty` gets from the book now, best price first; `taken` is updated.
    `limit` None is a market order. An order already `waiting` in the book is met at its own
    price by whoever comes to it, not at theirs."""
    buy = side == "BUY"
    shown: dict[float, int] = {}
    for bid, bid_qty, ask, ask_qty in book or ():
        price, size = (ask, ask_qty) if buy else (bid, bid_qty)
        if price > 0 and size > 0:
            shown[price] = shown.get(price, 0) + size
    taken.seen(shown)
    fills = []
    for price in sorted(shown, reverse=not buy):
        if qty <= 0 or (limit is not None and (price > limit if buy else price < limit)):
            break
        got = min(qty, shown[price] - taken.at.get(price, 0))
        if got <= 0:
            continue
        taken.at[price] = taken.at.get(price, 0) + got
        qty -= got
        fills.append(Fill(limit if waiting and limit is not None else price, got))
    return fills


def traded_through(side: Side, qty: int, limit: float, ltp: float, traded: int) -> list[Fill]:
    """What a waiting limit order gets when others trade at a worse price than its own: those
    shares would have come to it first. `traded` is the volume since the last tick. A trade at
    just its price does not count, as its place in the queue is not known."""
    through = ltp < limit if side == "BUY" else ltp > limit
    got = min(qty, traded)
    return [Fill(limit, got)] if through and got > 0 else []
