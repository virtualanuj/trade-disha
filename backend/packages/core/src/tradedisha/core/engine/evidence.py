"""Where each evidence row's data comes from, and what of it there was (E48). Spec §7.1.

The generic part: each market's own rows are in its engine (`index_infos`,
`bullion_infos`).

The engines know the instruments and the series each indicator read, so they attach an
`EvidenceInfo` to every result that did not bring its own (the macro and US rows bring
theirs from the session, which knows those contracts). Stored with the bias, shown on hover.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace

from tradedisha.core.indicators import EvidenceInfo, IndicatorResult
from tradedisha.core.market.candles import Candle

UPSTOX = "Upstox market feed"


def candle_info(source: str, hours: str, candles: Sequence[Candle]) -> EvidenceInfo:
    """A reading over 1-minute candles: their first and last minute."""
    if not candles:
        return EvidenceInfo(source, hours)
    return EvidenceInfo(source, hours, candles[0].minute_ts, candles[-1].minute_ts)


def with_info(
    results: Sequence[IndicatorResult], infos: Mapping[str, EvidenceInfo]
) -> list[IndicatorResult]:
    """Each result with its info: its own if it brought one, else the engine's by name."""
    return [
        r if r.info is not None or r.name not in infos else replace(r, info=infos[r.name])
        for r in results
    ]
