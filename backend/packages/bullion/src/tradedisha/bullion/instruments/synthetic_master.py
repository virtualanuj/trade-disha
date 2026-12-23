"""Bullion's contracts for the synthetic feed: the gold and silver futures and their minis,
and the GOLD and SILVER options (spec §23.1, §24.1).

GOLD and SILVER come from macro's specs, so their keys are the ones macro reads. A mini
trades at its metal's quote; options are monthly, expiring on the month's last business
day, each series written on the metal's first future expiring after it, as on MCX.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import date

from tradedisha.bullion.market.tracker import METALS, BullionContract, family
from tradedisha.core.feed.synthetic import SyntheticUniverse
from tradedisha.core.instruments.models import Instrument, InstrumentType
from tradedisha.core.instruments.synthetic import day_of_month_expiries, exchange_option
from tradedisha.macro.instruments.synthetic_master import FUTURES, FutureSpec, synthetic_futures

# The minis: each its metal's quote in a smaller lot.
MINI_FUTURES: dict[str, FutureSpec] = {
    "GOLDM": FutureSpec("MCX_FO", 5, None, 100, 10.0, 1.0, FUTURES["GOLD"].anchor, 500.0),
    "SILVERM": FutureSpec(
        "MCX_FO", 0, frozenset({2, 4, 6, 8, 11}), 5, 5.0, 1.0, FUTURES["SILVER"].anchor, 1_000.0
    ),
}
STRIKES_EACH_SIDE = 30
SERIES_LISTED = 3
CARRY_PER_MONTH = 0.005  # a later future trades this much higher a month further out


@dataclass(frozen=True)
class OptionSpec:
    """How a metal's generated options are shaped: strike step, lot, rupees a point and tick."""

    step: float
    lot: int
    multiplier: float
    tick: float


OPTIONS: dict[str, OptionSpec] = {
    "GOLD": OptionSpec(500.0, 1, 100.0, 0.5),
    "SILVER": OptionSpec(1_000.0, 30, 30.0, 0.5),
}


def synthetic_futures_master(today: date) -> list[Instrument]:
    """GOLD, GOLDM, SILVER and SILVERM futures: three months of each."""
    metals = {m: FUTURES[m] for m in METALS}
    return synthetic_futures(today, {**metals, **MINI_FUTURES})


def synthetic_options(today: date, futures: Iterable[Instrument]) -> list[Instrument]:
    """GOLD's and SILVER's next `SERIES_LISTED` monthly series, centred on the metal's
    anchor, each on the metal's first future expiring after the series."""
    futs = sorted(futures, key=lambda f: f.expiry or today)
    out: list[Instrument] = []
    for metal, spec in OPTIONS.items():
        centre = round(FUTURES[metal].anchor / spec.step) * spec.step
        for expiry in day_of_month_expiries(today, 0, SERIES_LISTED):
            under = next(
                (f for f in futs if f.name == metal and f.expiry and f.expiry > expiry), None
            )
            if under is None:
                continue
            for i in range(-STRIKES_EACH_SIDE, STRIKES_EACH_SIDE + 1):
                kinds: tuple[InstrumentType, ...] = ("CE", "PE")
                for kind in kinds:
                    out.append(
                        exchange_option(
                            under,
                            centre + i * spec.step,
                            kind,
                            expiry,
                            lot=spec.lot,
                            multiplier=spec.multiplier,
                            tick=spec.tick,
                        )
                    )
    return out


def universes(
    contracts: Mapping[str, BullionContract],
    futures: Iterable[Instrument],
    options: Iterable[Instrument],
    *,
    is_open: Callable[[int], bool] | None = None,
) -> list[SyntheticUniverse]:
    """One walk per metal, on its near future: the metal's other futures and its mini's
    follow it with a carry by expiry, and its options price off it. Futures carry OI."""
    futs = list(futures)
    opts = list(options)
    out: list[SyntheticUniverse] = []
    for metal in METALS:
        if metal not in contracts:
            continue
        near = contracts[metal].near
        assert near.expiry is not None
        linked = tuple(
            (f.instrument_key, CARRY_PER_MONTH * (f.expiry - near.expiry).days / 30)
            for f in futs
            if family(f.name) == metal and f.expiry and f.instrument_key != near.instrument_key
        )
        legs = tuple(
            (o.instrument_key, float(o.strike), o.instrument_type)
            for o in opts
            if o.name == metal and o.strike is not None
        )
        spec = FUTURES[metal]
        out.append(
            SyntheticUniverse(
                index=metal,
                spot_key=None,
                fut_key=near.instrument_key,
                anchor=spec.anchor,
                step=spec.step,
                options=legs,
                linked=linked,
                fut_oi=True,
                iv_fraction=True,  # as the live MCX feed sends it
                is_open=is_open,
            )
        )
    return out
