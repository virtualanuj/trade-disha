"""Macro's contracts for the synthetic feed: USD/INR, MCX crude, gold and silver.

Lot sizes, multipliers and ticks are the exchanges'; the expiry cycles are close to
them (MCX gold on the 5th of even months, silver on the 5th of March, May, July, September
and December, crude on the 19th, USD/INR at the month's end). Bullion builds its gold and
silver futures from the same specs, so the key both trackers read is one key.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import date

from tradedisha.core.feed.synthetic import SyntheticUniverse
from tradedisha.core.instruments.models import Instrument
from tradedisha.core.instruments.synthetic import day_of_month_expiries, exchange_future
from tradedisha.macro.market.tracker import CURRENCIES, macro_contracts_from

MONTHS_LISTED = 3


@dataclass(frozen=True)
class FutureSpec:
    """How one generated future is shaped: when it expires, its lot and where its price starts."""

    segment: str  # MCX_FO or NCD_FO
    day: int  # the day of the month it expires; 0 is the month's last business day
    months: frozenset[int] | None  # the months it expires in; None is every month
    lot: int
    multiplier: float  # rupees per point per lot
    tick: float
    anchor: float  # where the synthetic price starts and is pulled back to
    step: float  # the scale of its moves: the walk moves 0.4% of this a tick


FUTURES: dict[str, FutureSpec] = {
    "USDINR": FutureSpec("NCD_FO", 0, None, 1, 1.0, 0.0025, 90.5, 0.25),
    "CRUDEOIL": FutureSpec("MCX_FO", 19, None, 100, 100.0, 1.0, 5_400.0, 50.0),
    "GOLD": FutureSpec(
        "MCX_FO", 5, frozenset({2, 4, 6, 8, 10, 12}), 1, 100.0, 1.0, 127_000.0, 500.0
    ),
    "SILVER": FutureSpec(
        "MCX_FO", 5, frozenset({3, 5, 7, 9, 12}), 30, 30.0, 1.0, 152_000.0, 1_000.0
    ),
}


def synthetic_futures(today: date, specs: Mapping[str, FutureSpec] = FUTURES) -> list[Instrument]:
    """Each spec's next `MONTHS_LISTED` futures after `today`."""
    return [
        exchange_future(s.segment, name, exp, lot=s.lot, multiplier=s.multiplier, tick=s.tick)
        for name, s in specs.items()
        for exp in day_of_month_expiries(today, s.day, MONTHS_LISTED, s.months)
    ]


def synthetic_contracts(today: date) -> dict[str, Instrument]:
    """Macro name -> its near future, chosen as for the live files."""
    futures = synthetic_futures(today)
    currencies = [f for f in futures if f.name in CURRENCIES.values()]
    commodities = [f for f in futures if f.name not in CURRENCIES.values()]
    return macro_contracts_from(currencies, commodities, today)


def universes(
    contracts: Mapping[str, Instrument],
    *,
    skip: Iterable[str] = (),
    mcx_open: Callable[[int], bool] | None = None,
    currency_open: Callable[[int], bool] | None = None,
) -> list[SyntheticUniverse]:
    """One random walk per contract. A key in `skip` has another source (bullion's walk
    for the gold and silver near futures when bullion is loaded). The `*_open` checks,
    given when market hours are enforced, keep each contract quiet outside its hours."""
    skipped = set(skip)
    out: list[SyntheticUniverse] = []
    for c in contracts.values():
        if c.instrument_key in skipped:
            continue
        spec = FUTURES[c.name]
        out.append(
            SyntheticUniverse(
                index=c.name,
                spot_key=None,
                fut_key=c.instrument_key,
                anchor=spec.anchor,
                step=spec.step,
                is_open=currency_open if c.segment == "NCD_FO" else mcx_open,
            )
        )
    return out
