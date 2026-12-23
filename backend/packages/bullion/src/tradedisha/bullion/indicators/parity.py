"""MCX gold and silver against the world price (E98, spec §24.3).

MCX quotes gold in rupees per 10 g and silver in rupees per kg; the world price is in dollars
per troy ounce. In MCX's units with the import duty added, the two can be compared. Display
only: no vote reads it.
"""

from __future__ import annotations

GRAMS_PER_OUNCE = 31.1034768  # a troy ounce
GOLD_GRAMS, SILVER_GRAMS = 10.0, 1000.0  # what an MCX price is for


def world_in_rupees(contract: str, usd: float, usdinr: float, duty_pct: float) -> float:
    """A world price ($ per troy ounce) as rupees in `contract`'s MCX unit, duty paid."""
    grams = SILVER_GRAMS if contract.startswith("SILVER") else GOLD_GRAMS
    return usd * usdinr / GRAMS_PER_OUNCE * grams * (1 + duty_pct / 100)


def premium_pct(mcx: float | None, world: float) -> float | None:
    """How far MCX is above (+) or below (-) the world price in rupees, in %."""
    return None if mcx is None or world <= 0 else (mcx / world - 1) * 100
