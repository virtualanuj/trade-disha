"""What the institutions bought and sold on a day: FIIs (foreign) and DIIs (domestic). Spec
§19.6. The exchange publishes the figures each evening."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Literal

Investor = Literal["FII", "DII"]
Dealt = Literal["index_futures", "cash"]


@dataclass(frozen=True)
class InstitutionDay:
    """One kind of investor's dealing in one segment on one day: contracts for the index
    futures, ₹ crore for shares (`cash`)."""

    day: date  # the day traded
    investor: Investor
    segment: Dealt
    bought: float
    sold: float
    long: int = 0  # contracts held at the day's end; futures only
    short: int = 0

    @property
    def net(self) -> float:
        return self.bought - self.sold

    @property
    def held(self) -> int:
        return self.long + self.short

    @property
    def net_pct_of_turnover(self) -> float | None:
        """None when nothing was dealt."""
        turnover = self.bought + self.sold
        return self.net / turnover * 100 if turnover > 0 else None
