"""What the shares' ticks add up to (spec §32.2): each one's price, day, book and circuit
limits as they stand, and its 1-minute candles. Display only."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace

from tradedisha.core.connections.sources import Quote
from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.feed.provider import Level, Tick
from tradedisha.core.market.candles import Candle, CandleBuilder, SessionTest

# the tick fields taken over as they come; the feed leaves out what has not changed
_KEPT = ("volume", "ltq", "atp", "tbq", "tsq", "depth", "day_open", "day_high", "day_low")


@dataclass(slots=True)
class ShareState:
    """One share as it stands; None until the feed or a quote has said it."""

    key: str
    ltp: float | None = None
    ts: int | None = None  # its last tick, epoch ms; None: only a quote so far
    t_in: int | None = None  # when the backend took that tick in
    prev_close: float | None = None
    day_open: float | None = None
    day_high: float | None = None
    day_low: float | None = None
    volume: int | None = None  # the day's
    ltq: int | None = None
    atp: float | None = None  # the day's average traded price
    tbq: int | None = None
    tsq: int | None = None
    depth: tuple[Level, ...] | None = None
    lower_circuit: float | None = None
    upper_circuit: float | None = None
    # its opening or closing auction as the orders stand (spec §8.16); None: there is none on
    iep: float | None = None
    ieq: int | None = None
    ref_price: float | None = None

    def apply(self, t: Tick, t_in: int) -> None:
        for name in _KEPT:
            value = getattr(t, name)
            if value is not None:
                setattr(self, name, value)
        if t.close_prev is not None:
            self.prev_close = t.close_prev
        self.ltp, self.ts, self.t_in = t.ltp, t.ts, t_in
        self.iep, self.ieq, self.ref_price = t.iep, t.ieq, t.ref_price
        if t.iep is not None:  # an auction gathers orders: the last price is no trade of now
            return
        # a feed that sends no day candle, or one a trade behind its price
        self.day_open = t.ltp if self.day_open is None else self.day_open
        self.day_high = t.ltp if self.day_high is None else max(self.day_high, t.ltp)
        self.day_low = t.ltp if self.day_low is None else min(self.day_low, t.ltp)

    def quoted(self, q: Quote) -> None:
        """A quote's circuit limits; and its price and day, until the share ticks."""
        self.lower_circuit = q.lower_circuit or self.lower_circuit
        self.upper_circuit = q.upper_circuit or self.upper_circuit
        if self.ts is None:
            self.ltp, self.prev_close = q.ltp, q.prev_close
            self.day_open, self.day_high, self.day_low = q.day_open, q.day_high, q.day_low


class ShareTracker:
    """The shares on the list: their states, and one candle builder for them all."""

    def __init__(self, keys: Iterable[str], *, session: SessionTest | None = None) -> None:
        """`session` keeps the candles inside the exchange's hours."""
        self.states = {k: ShareState(k) for k in keys}
        self.candles = CandleBuilder(session=session)
        self._changed: set[str] = set()

    def on_tick(self, st: StampedTick) -> None:
        state = self.states.get(st.tick.key)
        if state is None:
            return
        state.apply(st.tick, st.t_in)
        self.candles.apply(st.tick)
        self._changed.add(state.key)

    def on_quotes(self, quotes: Mapping[str, Quote]) -> None:
        for key, q in quotes.items():
            state = self.states.get(key)
            if state is None:
                continue
            before = replace(state)
            state.quoted(q)
            if state != before:
                self._changed.add(key)

    def add(self, key: str) -> None:
        self.states.setdefault(key, ShareState(key))

    def drop(self, key: str) -> None:
        self.states.pop(key, None)
        self._changed.discard(key)

    def take_changed(self) -> list[str]:
        """The shares that moved since the last call."""
        out = sorted(self._changed)
        self._changed.clear()
        return out


def merge_minutes(fetched: Sequence[Candle], built: Sequence[Candle]) -> list[Candle]:
    """The broker's minutes over the ones built here, oldest first: the first built after a
    late start holds only its end, and one a feed gap missed holds nothing. A built minute's
    buy and sell volume, which the broker does not give, stays with it."""
    out = {c.minute_ts: c for c in built}
    for c in fetched:
        own = out.get(c.minute_ts)
        if own is not None:
            c = replace(c, buy_volume=own.buy_volume, sell_volume=own.sell_volume)  # noqa: PLW2901
        out[c.minute_ts] = c
    return [out[m] for m in sorted(out)]
