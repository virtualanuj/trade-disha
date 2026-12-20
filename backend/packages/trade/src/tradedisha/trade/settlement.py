"""The sums behind a trade carried overnight (spec §8.10). Pure.

A carried future is settled in cash every evening: the change in its profit or loss since the
last evening is paid, a loss at once and a gain on the next working day, as at a close
(`payments.py`). The margin it holds is worked out again at the same price. An option was paid
for when it was bought, so nothing moves until its expiry, when it is worth what it is in the
money.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Mark:
    """One evening's settlement: a `paper_trade_marks` row."""

    trade_id: str
    day: str  # the trading day, ISO
    ts: int  # when the contract stopped trading that day
    price: float  # its closing price
    gross: float  # the whole trade's P&L at that price, before charges
    cash: float  # leaves the bank at once, so never above zero
    arriving: float  # comes in on `arrives_on`, never below zero
    arrives_on: str | None
    held: float  # the change in the margin


def evening(  # noqa: PLR0913 -- one row's values
    *,
    trade_id: str,
    day: str,
    ts: int,
    price: float,
    gross: float,
    so_far: float,
    margin_before: float,
    margin: float,
    arrives_on: str,
) -> Mark:
    """The settlement of `day`. `gross` is the whole trade's P&L at `price`, `so_far` what the
    last evening left settled; paying the difference of the two keeps the sum exact."""
    change = round(gross - so_far, 2)
    arriving = max(change, 0.0)
    return Mark(
        trade_id=trade_id,
        day=day,
        ts=ts,
        price=price,
        gross=gross,
        cash=min(change, 0.0),
        arriving=arriving,
        arrives_on=arrives_on if arriving > 0 else None,
        held=round(margin - margin_before, 2),
    )


def payoff(*, call: bool, strike: float, index_price: float) -> float:
    """What one unit of an option pays at its expiry: how far it is in the money, or nothing."""
    return round(max(index_price - strike if call else strike - index_price, 0.0), 2)
