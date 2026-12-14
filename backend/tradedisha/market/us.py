"""US prices for bullion (E30, spec §6.8): the gold and silver ETFs and the dollar ETF.

GLD, SLV and UUP from Alpaca's free IEX feed (`feed/alpaca.py`). Their ticks are put on the
same tick bus under `US|<symbol>` keys, so they are side markets like MCX: never the index
candles, index or MCX liveness, or `ticks`; recorded in `bullion_ticks`, which is how a replay
has them. The tracker keeps its own 1-minute candles, the latest quote and the previous US
close, and gives the bullion bias each metal's US read (`indicators/macro.py`).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from tradedisha.clock import IST
from tradedisha.feed.alpaca import KEY_PREFIX, Bar, us_key
from tradedisha.feed.bus import StampedTick
from tradedisha.feed.provider import Tick
from tradedisha.indicators import EvidenceInfo
from tradedisha.indicators.macro import MacroSeries
from tradedisha.market.candles import Candle, CandleBuilder
from tradedisha.market.macro import minute_closes, series_info

__all__ = ["KEY_PREFIX", "UsQuote", "UsTracker", "us_key"]

NEW_YORK = ZoneInfo("America/New_York")
US_OPEN, US_CLOSE = time(9, 30), time(16, 0)  # the regular session, New York time
CANDLE_HISTORY = 900  # minutes: the US session and its extended hours
# the name the bullion bias reads each US symbol by
NAMES = ("gold", "silver", "dollar", "real_yield", "gold_miners", "silver_miners")


def us_hours(day: date) -> str:
    """The US regular session, and what it is in IST on `day` (it moves with US summer
    time), as shown with the evidence (E48)."""

    def ist(t: time) -> str:
        return f"{datetime.combine(day, t, tzinfo=NEW_YORK).astimezone(IST):%H:%M}"

    return f"09:30 to 16:00 New York ({ist(US_OPEN)} to {ist(US_CLOSE)} IST)"


@dataclass(frozen=True)
class UsQuote:
    """One US symbol as the page shows it."""

    name: str  # gold, silver, dollar
    symbol: str  # GLD
    ltp: float | None
    prev_close: float | None
    ts: int | None  # its last tick


class UsTracker:
    """Latest tick, previous close and 1-minute candles of each US symbol.

    `market/world.py:WorldTracker` is the same for cTrader's spot metals: a subclass sets
    `NAMES`, `_key`, `_source` and `_hours`."""

    NAMES: tuple[str, ...] = NAMES

    def __init__(self, symbols: Mapping[str, str]) -> None:
        """`symbols` is name -> ticker; a name not in `NAMES`, or with no ticker, is dropped."""
        self.symbols = {n: s for n, s in symbols.items() if n in self.NAMES and s}
        self._name_of = {self._key(s): n for n, s in self.symbols.items()}
        self.keys: frozenset[str] = frozenset(self._name_of)
        self.candles = CandleBuilder(max_history=CANDLE_HISTORY)
        self._last: dict[str, Tick] = {}
        self._prev_close: dict[str, float] = {}

    @staticmethod
    def _key(symbol: str) -> str:
        return us_key(symbol)

    def _source(self, symbol: str) -> str:
        return f"{symbol} (US ETF) · Alpaca IEX feed"

    def _hours(self, day: date) -> str:
        return us_hours(day)

    def key(self, name: str) -> str | None:
        symbol = self.symbols.get(name)
        return None if symbol is None else self._key(symbol)

    def on_tick(self, st: StampedTick) -> None:
        """Any other key is ignored. An older tick never replaces the last one; a tick with
        no previous close keeps the one already known."""
        t = st.tick
        name = self._name_of.get(t.key)
        if name is None:
            return
        last = self._last.get(name)
        if last is None or t.ts >= last.ts:
            self._last[name] = t
        if t.close_prev:
            self._prev_close[name] = t.close_prev
        self.candles.apply(t)

    def seed(self, name: str, bars: list[Bar]) -> None:
        """Today's closed bars (backfill), so the window is full at once."""
        key = self.key(name)
        if key is not None:
            candles = [
                Candle(key, b.minute_ts, b.open, b.high, b.low, b.close, b.volume) for b in bars
            ]
            self.candles.seed(key, candles)

    def set_prev_close(self, name: str, price: float) -> None:
        if price > 0:
            self._prev_close[name] = price

    def last_tick_ts(self, name: str) -> int | None:
        t = self._last.get(name)
        return None if t is None else t.ts

    def quotes(self) -> list[UsQuote]:
        """Every symbol loaded, priced or not: price and time are None before its first tick."""
        out: list[UsQuote] = []
        for name, symbol in self.symbols.items():
            t = self._last.get(name)
            out.append(
                UsQuote(
                    name,
                    symbol,
                    None if t is None else t.ltp,
                    self._prev_close.get(name),
                    None if t is None else t.ts,
                )
            )
        return out

    def info(self, name: str, *, upto_minute_ts: int, day: date) -> EvidenceInfo | None:
        """Where the symbol's evidence comes from and what of it there is (E48)."""
        key = self.key(name)
        if key is None:
            return None
        return series_info(
            self._source(self.symbols[name]),
            self._hours(day),
            minute_closes(self.candles, key, upto_minute_ts),
            self.last_tick_ts(name),
        )

    def series(
        self, name: str, *, upto_minute_ts: int, now_ms: int, max_age_ms: int
    ) -> MacroSeries | None:
        """The symbol's closes up to the minute evaluated; None before its first tick."""
        key = self.key(name)
        if key is None:
            return None
        closes = minute_closes(self.candles, key, upto_minute_ts)
        if not closes:
            return None
        last = self.last_tick_ts(name)
        fresh = last is not None and now_ms - last <= max_age_ms
        return MacroSeries(tuple(c for _, c in closes), fresh)
