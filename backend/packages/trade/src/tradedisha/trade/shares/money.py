"""What buying and selling shares do to the bank (spec §8.12). Pure sums.

Shares and money change hands on the next settlement day. Delivery is paid for in full when it
is bought. What a sale brings arrives on the settlement day; from shares already in the account
it can be used at once, and from shares still on their way it waits. Of shares bought and sold
the same day only the difference settles: what they cost is free again at once, a loss is paid
at once and a profit arrives. Charges come out of what a sale brings, or are paid at once.

Shares bought with borrowed money (spec §8.15) hold the trader's own part as a margin. A sale repays
the loan, and what is left, the margin with it, arrives on the settlement day.

Shares sold short (spec §8.14) are the same the other way round: the sale holds a margin, and the
purchase frees it and settles the difference.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from tradedisha.trade.shares.lots import Lot, Product


@dataclass(frozen=True)
class Move:
    """Changes to the bank, in rupees."""

    cash: float = 0.0  # now
    held: float = 0.0  # the margin kept aside
    due: float = 0.0  # arrives on the settlement day, never below zero
    usable: float = 0.0  # the part of `due` that can be spent already


def bought(product: Product, value: float, margin: float, charges: float) -> Move:
    if product != "DELIVERY":
        return Move(cash=round(0.0 - charges, 2), held=round(margin, 2))
    return Move(cash=round(-value - charges, 2))


def sold(lots: Iterable[Lot], today: str, charges: float) -> Move:
    """One sale's lots together. `charges` may be below zero: a purchase sold the same day is
    charged less than it was."""
    cash = held = usable = waits = profit = left = 0.0
    for x in lots:
        if x.intraday or x.short:
            cash += min(x.gross, 0.0) + (x.cost if x.product == "DELIVERY" else 0.0)
            held -= x.margin
            profit += max(x.gross, 0.0)
        elif x.product == "MTF":
            cash -= x.margin
            held -= x.margin
            left += x.margin + x.gross
        elif x.settles_on <= today:
            usable += x.proceeds
        else:
            waits += x.proceeds
    waits += max(left, 0.0)
    cash += min(left, 0.0)
    if 0 < charges <= usable + waits:
        from_waiting = min(charges, waits)
        waits -= from_waiting
        usable -= charges - from_waiting
    else:
        cash -= charges
    return Move(
        cash=round(cash, 2) + 0.0,  # never -0.0
        held=round(held, 2) + 0.0,
        due=round(usable + waits + profit, 2),
        usable=round(usable, 2),
    )
