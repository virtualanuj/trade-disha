"""Pulled 1-minute candles as the ticks a live feed would have sent (E76 research).

Each candle becomes four ticks: the open, then the extreme it reached first, the other,
and the close (a rising candle is taken to dip first). A `CandleBuilder` fed them builds
the same candles back. Volume is cumulative over the day, as the feed sends it, and open
interest moves at the minute. An option's IV and delta are worked out against the
future's latest close (Black-76), since the history has neither. The path inside a minute
is a guess: the research report says so.
"""

from __future__ import annotations

import bisect
import heapq
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from tradedisha.core.feed.history import HistCandle
from tradedisha.core.feed.provider import Tick
from tradedisha.core.indicators.greeks import black76_iv, bs_delta, years_between_ms

TICK_OFFSETS_MS = (0, 20_000, 40_000, 59_000)  # open, first extreme, second, close


@dataclass(frozen=True)
class OptionLeg:
    strike: float
    call: bool
    expiry_ms: int  # the series' last trading instant (15:30 IST on expiry day)


def candle_path(c: HistCandle) -> tuple[float, float, float, float]:
    """Open, the two extremes in the order the candle's direction suggests, close."""
    return (c.o, c.l, c.h, c.c) if c.c >= c.o else (c.o, c.h, c.l, c.c)


def _split(volume: int) -> tuple[int, int, int]:
    """A minute's volume over the three ticks after the open; the last takes the rest."""
    part = volume // 3
    return part, part, volume - 2 * part


class _Futures:
    """The future's close by minute, read as of a minute: the latest at or before it."""

    def __init__(self, closes: Mapping[int, float]) -> None:
        self._ts = sorted(closes)
        self._px = [closes[t] for t in self._ts]

    def at(self, minute_ts: int) -> float | None:
        i = bisect.bisect_right(self._ts, minute_ts)
        return self._px[i - 1] if i else None


def _greeks(
    price: float, fut: float | None, leg: OptionLeg, ts: int
) -> tuple[float | None, float | None]:
    """(iv as a fraction, as the feed sends it; delta), or Nones where no IV fits."""
    if fut is None:
        return None, None
    t_years = years_between_ms(ts, leg.expiry_ms)
    iv_pct = black76_iv(price, fut, leg.strike, t_years, call=leg.call)
    if iv_pct is None:
        return None, None
    return iv_pct / 100, bs_delta(fut, leg.strike, t_years, iv_pct, 0.0, call=leg.call)


def key_ticks(
    candles: Sequence[HistCandle],
    *,
    traded: bool,
    leg: OptionLeg | None = None,
    future: Mapping[int, float] | None = None,
) -> list[Tick]:
    """One key's candles, in minute order, as ticks. `traded` is False for an index (no
    volume or OI); `leg` and `future` (the future's close by minute) give an option IV."""
    futures = _Futures(future or {})
    out: list[Tick] = []
    cum = 0
    prev_oi: int | None = None
    for c in sorted(candles, key=lambda x: x.minute_ts):
        vols = (0, *_split(c.v))
        fut = futures.at(c.minute_ts) if leg is not None else None
        for i, (offset, price) in enumerate(zip(TICK_OFFSETS_MS, candle_path(c), strict=True)):
            ts = c.minute_ts + offset
            cum += vols[i]
            iv, delta = _greeks(price, fut, leg, ts) if leg is not None else (None, None)
            oi = (prev_oi if i == 0 and prev_oi is not None else c.oi) if traded else None
            out.append(Tick(c.key, ts, price, cum if traded else None, oi, iv=iv, delta=delta))
        prev_oi = c.oi
    return out


def merge_keys(by_key: Mapping[str, Sequence[Tick]], *, last: str) -> list[Tick]:
    """Every key's ticks in time order; at one instant the `last` key (the index spot)
    comes after the rest, so the futures' and options' minute has closed when the spot
    closes its own and starts the bias."""
    return list(heapq.merge(*by_key.values(), key=lambda t: (t.ts, t.key == last, t.key)))
