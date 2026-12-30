"""How a paper trade's orders move the bank's money (spec §29.3). Pure sums.

A purchase is paid for at once; what a sale brings in arrives the next working day. An option
is bought with its full premium. A future only holds its margin: its profit or loss is the one
thing paid, a loss at once and a profit the next working day. Charges are always paid at once,
an option sale's out of its own proceeds.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Opening:
    """What opening a trade does to the bank."""

    needed: float  # must be free, or the trade is refused
    held: float  # the margin kept aside while it is open
    cash: float  # leaves at once, so never above zero


@dataclass(frozen=True)
class Closing:
    """What closing a trade does to the bank, besides freeing its margin."""

    cash: float  # leaves at once, so never above zero
    arriving: float  # comes in the next working day, never below zero


def opening(*, value: float, charges: float, margin: float | None) -> Opening:
    """`value` is the opening order's worth; `margin` None for a contract paid in full (an
    option)."""
    if margin is None:
        paid = round(value + charges, 2)
        return Opening(needed=paid, held=0.0, cash=-paid)
    return Opening(needed=round(margin + charges, 2), held=margin, cash=-charges)


def closing(*, gross: float, charges: float, paid: float | None) -> Closing:
    """`gross` is the trade's P&L and `charges` its closing order's; `paid` what a contract
    paid in full was bought for, None for a future."""
    if paid is None:
        return Closing(cash=round(min(gross, 0.0) - charges, 2), arriving=max(gross, 0.0))
    proceeds = round(paid + gross - charges, 2)
    return Closing(cash=min(proceeds, 0.0), arriving=max(proceeds, 0.0))
