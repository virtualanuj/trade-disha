"""Instrument records and the resolved subscription set for one index."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Literal

InstrumentType = Literal["INDEX", "FUT", "CE", "PE", "EQ"]


@dataclass(frozen=True, slots=True)
class Instrument:
    """One row of the broker's instrument master, keyed by `instrument_key` (e.g. "NSE_FO|...")."""

    instrument_key: str
    trading_symbol: str
    exchange: str
    segment: str
    name: str  # underlying name, e.g. NIFTY; a share's company
    instrument_type: InstrumentType
    expiry: date | None
    strike: float | None
    lot_size: int
    tick_size: float
    # Rupees per point of price per lot. MCX quotes GOLD per 10 g on a 1 kg lot, so 100;
    # index options are quoted per unit, so the lot size is the multiplier there.
    qty_multiplier: float = 1.0
    # The future an MCX option is written on; None for everything else.
    underlying_key: str | None = None
    # A share's series on NSE (EQ, or BE and BZ, which settle trade by trade); else None.
    series: str | None = None
    # A share whose closing price is found in the exchange's closing auction (spec §8.16).
    closing_auction: bool = False


@dataclass(frozen=True, slots=True)
class StrikePair:
    strike: float
    ce: Instrument
    pe: Instrument


@dataclass(frozen=True, slots=True)
class ResolvedIndex:
    """An index's subscription set for the day: spot, the nearest future, and CE/PE pairs
    ATM ± the strike window at the nearest options expiry (narrower at the chain's edge).
    """

    index: str
    spot: Instrument
    future: Instrument
    options_expiry: date
    is_expiry_day: bool
    strike_step: float
    atm: float
    strikes: tuple[StrikePair, ...]
    lot_size: int

    @property
    def all_keys(self) -> list[str]:
        keys = [self.spot.instrument_key, self.future.instrument_key]
        for pair in self.strikes:
            keys.append(pair.ce.instrument_key)
            keys.append(pair.pe.instrument_key)
        return keys

    @property
    def option_keys(self) -> list[str]:
        return [
            k for pair in self.strikes for k in (pair.ce.instrument_key, pair.pe.instrument_key)
        ]
