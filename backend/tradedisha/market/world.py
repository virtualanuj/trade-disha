"""World spot gold and silver for bullion (E65, spec §6.8): XAUUSD and XAGUSD from cTrader.

The ticks come from `feed/ctrader.py` on the same tick bus under `CT|<symbol>` keys, so they
are side markets like MCX and the US ETFs: never the index candles, index or MCX liveness,
or `ticks`; recorded in `bullion_ticks`, which is how a replay has them. The tracker is the
US tracker's shape (`market/us.py`): its own 1-minute candles, the latest quote and the
previous close, and each metal's series for the `world_metal` vote.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date

from tradedisha.feed.ctrader import KEY_PREFIX, Host, ct_key
from tradedisha.market.us import UsTracker

__all__ = ["KEY_PREFIX", "WORLD_HOURS", "WorldTracker"]

WORLD_HOURS = "about 23 hours a day, Monday to Friday (a short break each evening, New York)"


class WorldTracker(UsTracker):
    """Latest tick, previous close and 1-minute candles of spot gold and silver."""

    NAMES = ("gold", "silver")

    def __init__(self, symbols: Mapping[str, str], host: Host = "demo") -> None:
        """`symbols` is metal -> cTrader symbol, e.g. gold -> XAUUSD."""
        self.host = host
        super().__init__({n: s.upper() for n, s in symbols.items() if s})

    @staticmethod
    def _key(symbol: str) -> str:
        return ct_key(symbol)

    def _source(self, symbol: str) -> str:
        return f"{symbol} spot · cTrader ({self.host})"

    def _hours(self, day: date) -> str:
        return WORLD_HOURS
