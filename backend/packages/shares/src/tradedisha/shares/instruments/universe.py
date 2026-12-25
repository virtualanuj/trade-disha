"""Every share listed on NSE, which of them have futures and options, and the search that
finds one to add (spec §32.1). Pure: over instruments the exchange connection has read."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from tradedisha.core.connections.sources import InstrumentRequest, all_shares, futures
from tradedisha.core.instruments.models import Instrument

SEARCH_LIMIT = 20


def requests() -> list[InstrumentRequest]:
    """What a day's universe is read from: the shares, and every NSE future (their names
    say which shares are F&O stocks)."""
    return [all_shares(), futures("NSE_FO", ())]


@dataclass(frozen=True)
class Universe:
    """The day's shares, by key, and the F&O stocks among them, by symbol."""

    shares: Mapping[str, Instrument]
    fno: tuple[str, ...]  # keys, in the order of their symbols
    _symbols: Mapping[str, Instrument] = field(repr=False)

    @classmethod
    def build(cls, instruments: Iterable[Instrument]) -> Universe:
        """From the rows `requests` brings, in any order."""
        shares: dict[str, Instrument] = {}
        underlyings: set[str] = set()
        for i in instruments:
            if i.instrument_type == "EQ":
                shares[i.instrument_key] = i
            else:
                underlyings.add(i.name)
        symbols = {i.trading_symbol: i for i in shares.values()}
        fno = [symbols[s].instrument_key for s in sorted(underlyings & symbols.keys())]
        return cls(shares, tuple(fno), symbols)

    def by_symbol(self, symbol: str) -> Instrument | None:
        return self._symbols.get(symbol.strip().upper())

    def search(self, text: str, *, limit: int = SEARCH_LIMIT) -> list[Instrument]:
        """The shares whose symbol or company has `text` in it: the symbol itself first, then
        symbols that start with it, then those that hold it, then companies."""
        wanted = " ".join(text.upper().split())
        if not wanted:
            return []
        found: list[tuple[int, str, Instrument]] = []
        for symbol, i in self._symbols.items():
            if symbol == wanted:
                rank = 0
            elif symbol.startswith(wanted):
                rank = 1
            elif wanted in symbol:
                rank = 2
            elif wanted in i.name.upper():
                rank = 3
            else:
                continue
            found.append((rank, symbol, i))
        return [i for _, _, i in sorted(found, key=lambda f: f[:2])[:limit]]
