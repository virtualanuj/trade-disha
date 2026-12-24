"""Shares bought with borrowed money (spec §8.15): what the loan costs a day, and the margin that
stands behind it. Pure sums."""

from __future__ import annotations

import math


def interest_for(borrowed: float, *, slab: float, each: float) -> float:
    """A day's interest: `each` rupees for every `slab` borrowed, a part of one as a whole."""
    return round(math.ceil(round(borrowed / slab, 9)) * each, 2)


def margin_for(*, cost: float, value: float, borrowed: float, pct: float) -> float:
    """What must stand behind the loan once the shares are worth `value`: the loss so far and
    `pct` of that value, and never less than the part the trader put in."""
    return round(max(cost - borrowed, cost - value + value * pct / 100), 2)


def too_far(*, cost: float, value: float, margin: float, limit_pct: float) -> bool:
    """Whether the loss has eaten more of the margin than the broker allows."""
    return cost - value > margin * limit_pct / 100
