"""Which futures month is "near" for a commodity or a currency: the rule bullion and macro
share (spec §6.6, §6.8)."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date

from tradedisha.core.instruments.models import Instrument


def resolve_commodity_months(
    master: Iterable[Instrument], name: str, today: date
) -> tuple[Instrument, Instrument | None] | None:
    """The near-month and next-month futures of `name` (spec §6.6), or None if none trade.

    Near is the nearest expiry strictly after today: it rolls on expiry day itself, when the
    expiring contract is in its delivery period and no longer the price people quote.
    """
    futures = sorted(
        (
            i
            for i in master
            if i.name == name
            and i.instrument_type == "FUT"
            and i.expiry is not None
            and i.expiry > today
        ),
        key=lambda i: i.expiry or today,
    )
    if not futures:
        return None
    return futures[0], (futures[1] if len(futures) > 1 else None)
