"""World spot gold and silver for bullion (E65, spec §24.2): XAUUSD and XAGUSD from cTrader.

The ticks come from the `spot_metals` connection (cTrader's `ctrader:feed/stream.py`) on the
same tick bus under `CT|<symbol>` keys (`core:connections.py:spot_key`), so they
are side markets like MCX: never the index candles, index or MCX liveness, or `ticks`;
recorded in `bullion_ticks`, which is how a replay has them. The tracker keeps its own
1-minute candles, the latest quote and the previous close, and gives each metal's series to
the `world_metal` vote (`indicators/macro.py`).

The world's futures (E98, spec §24.4) are a second tracker of the same kind, on the
`metal_futures` connection's `CB|<contract>` keys (Coinbase's), beside the spot one.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from tradedisha.core.connections import FUTURES_PREFIX, spot_key, world_future_key
from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.feed.provider import Tick
from tradedisha.core.indicators import EvidenceInfo
from tradedisha.core.market.candles import Candle, CandleBuilder
from tradedisha.core.market.quotes import day_range, price_ago
from tradedisha.macro.indicators.votes import MacroSeries
from tradedisha.macro.market.tracker import minute_closes, series_info

CANDLE_HISTORY = 1_440  # minutes of 1-minute candles kept: a whole spot day and more
WORLD_HOURS = "about 23 hours a day, Monday to Friday (a short break each evening, New York)"
FUTURES_HOURS = "around the clock, thinner at the weekend"
NAMES = ("gold", "silver")  # the name the bullion bias reads each symbol by
# The spot day (E70): 18:00 to 17:00 the next day, New York time, so 04:30 to 03:30 IST
# while the US is on standard time and 03:30 to 02:30 IST on daylight time. Days open
# Sunday to Thursday.
NEW_YORK = ZoneInfo("America/New_York")
SPOT_OPEN = time(18, 0)
SPOT_CLOSE = time(17, 0)
NO_OPEN_DAYS = (4, 5)  # Friday and Saturday evenings start no day


def spot_day(now_ms: int) -> tuple[int, int]:
    """The spot day `now_ms` is in, as epoch-ms bounds; in the hour's break and over the
    weekend, the day just ended, so its high and low stay on show until the next opens."""
    ny = datetime.fromtimestamp(now_ms / 1000, NEW_YORK)
    d = ny.date() if ny.time() >= SPOT_OPEN else ny.date() - timedelta(days=1)
    while d.weekday() in NO_OPEN_DAYS:
        d -= timedelta(days=1)
    start = datetime.combine(d, SPOT_OPEN, tzinfo=NEW_YORK)
    end = datetime.combine(d + timedelta(days=1), SPOT_CLOSE, tzinfo=NEW_YORK)
    return int(start.timestamp() * 1000), int(end.timestamp() * 1000)


def busiest_contracts(keys: Iterable[str], codes: Mapping[str, str]) -> dict[str, str]:
    """A recorded day's futures: each metal's contract from the recorded `CB|` keys, the most
    ticks first (a day a contract rolled has two)."""
    symbols = [k.removeprefix(FUTURES_PREFIX) for k in keys]
    found = {n: [s for s in symbols if s.partition("-")[0] == c] for n, c in codes.items()}
    return {n: own[0] for n, own in found.items() if own}


@dataclass(frozen=True)
class SpotQuote:
    """One spot symbol as the page shows it."""

    name: str  # gold, silver
    symbol: str  # XAUUSD
    ltp: float | None
    prev_close: float | None
    ts: int | None  # its last tick


class WorldTracker:
    """Latest tick, previous close and 1-minute candles of spot gold and silver, or of
    their world futures (`futures`)."""

    def __init__(
        self,
        symbols: Mapping[str, str],
        source: str,
        *,
        key_of: Callable[[str], str] = spot_key,
        kind: str = "spot",
        hours: str = WORLD_HOURS,
    ) -> None:
        """`symbols` is metal -> spot symbol, e.g. gold -> XAUUSD; a name not in `NAMES`,
        or with no symbol, is dropped. `source` names where the prices come from
        ("cTrader (demo)"), for the evidence, with `kind` and `hours`."""
        self._key_of, self.kind, self._hours = key_of, kind, hours
        self.source = source
        self.symbols = {n: s.upper() for n, s in symbols.items() if n in NAMES and s}
        self._name_of = {key_of(s): n for n, s in self.symbols.items()}
        self.keys: frozenset[str] = frozenset(self._name_of)
        self.candles = CandleBuilder(max_history=CANDLE_HISTORY)
        self._last: dict[str, Tick] = {}
        self._prev_close: dict[str, float] = {}

    def key(self, name: str) -> str | None:
        symbol = self.symbols.get(name)
        return None if symbol is None else self._key_of(symbol)

    @classmethod
    def futures(cls, symbols: Mapping[str, str], source: str) -> WorldTracker:
        """Of the contracts read for each metal, e.g. gold -> GOL-27JAN27."""
        return cls(symbols, source, key_of=world_future_key, kind="future", hours=FUTURES_HOURS)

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

    def day_range(self, name: str, start_ms: int, end_ms: int) -> tuple[float | None, float | None]:
        """The symbol's high and low over the minutes from `start_ms` to `end_ms`, the one in
        progress included: the spot day's (`spot_day`, E70), which `CANDLE_HISTORY` covers."""
        key = self.key(name)
        if key is None:
            return None, None
        bars = [c for c in self.candles.closed(key) if start_ms <= c.minute_ts < end_ms]
        cur = self.candles.current(key)
        if cur is not None and start_ms <= cur.minute_ts < end_ms:
            bars.append(cur)
        return day_range(bars, None)

    def price_ago(self, name: str, now_ms: int) -> float | None:
        """The symbol's price five minutes before `now_ms` (`quotes.price_ago`; E70)."""
        key = self.key(name)
        return None if key is None else price_ago(self.candles.closed(key), now_ms)

    def seed(self, name: str, candles: list[Candle]) -> None:
        """Closed minutes (backfill), so the window is full at once."""
        key = self.key(name)
        if key is not None:
            self.candles.seed(key, candles)

    def fill(self, name: str, candles: list[Candle]) -> list[Candle]:
        """The minutes a reconnect found missing (E69); see `CandleBuilder.fill`."""
        key = self.key(name)
        return [] if key is None else self.candles.fill(key, candles)

    def name_of_key(self, key: str) -> str | None:
        return self._name_of.get(key)

    def set_prev_close(self, name: str, price: float) -> None:
        if price > 0:
            self._prev_close[name] = price

    def last_tick_ts(self, name: str) -> int | None:
        t = self._last.get(name)
        return None if t is None else t.ts

    def quotes(self) -> list[SpotQuote]:
        """Every symbol loaded, priced or not: price and time are None before its first tick."""
        out: list[SpotQuote] = []
        for name, symbol in self.symbols.items():
            t = self._last.get(name)
            out.append(
                SpotQuote(
                    name,
                    symbol,
                    None if t is None else t.ltp,
                    self._prev_close.get(name),
                    None if t is None else t.ts,
                )
            )
        return out

    def info(self, name: str, *, upto_minute_ts: int) -> EvidenceInfo | None:
        """Where the symbol's evidence comes from and what of it there is (E48)."""
        key = self.key(name)
        if key is None:
            return None
        return series_info(
            f"{self.symbols[name]} {self.kind} · {self.source}",
            self._hours,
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
