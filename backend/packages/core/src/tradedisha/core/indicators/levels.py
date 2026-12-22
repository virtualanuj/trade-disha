"""ATR-sized target and stop (E55). Spec §21.2, §26; signal.md §8, §20.

A fixed-percentage stop ignores how fast the market is moving: tight in a fast market it is
taken out by an ordinary spike, wide in a quiet one it gives back more than the move
warrants. Here the stop is a multiple of the recent 1-minute ATR, held between a floor and
a cap as a percentage of the price it is taken from, and the target is a fixed multiple
of the stop (reward to risk). The engines turn these raw levels into prices on the exchange's tick.
"""

from __future__ import annotations

from collections.abc import Sequence

from tradedisha.core.indicators.series import atr
from tradedisha.core.market.candles import Candle


def atr_now(candles: Sequence[Candle], period: int) -> float | None:
    """The latest Wilder ATR of `candles`; None while there are fewer than `period` of
    them, or when the market has not moved (nothing to size a stop from)."""
    series = atr(candles, period)
    value = series[-1] if series else None
    return value if value is not None and value > 0 else None


def clamp_distance(raw: float, ref: float, min_pct: float, max_pct: float) -> float:
    """`raw` held between `min_pct` and `max_pct` percent of `ref`."""
    return min(max(raw, ref * min_pct / 100), ref * max_pct / 100)


def atr_levels(side: int, entry: float, dist: float, reward_risk: float) -> tuple[float, float]:
    """(target, stop) `dist` against the trade and `reward_risk` x `dist` for it; `side` is
    +1 for a long (any bought option), -1 for a short future."""
    return entry + side * reward_risk * dist, entry - side * dist
