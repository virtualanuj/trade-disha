"""The exchange's opening and closing auctions (spec §8.16): what one came to, read off the feed,
what paper orders get out of it, and what each session takes.

An auction gathers orders for some minutes and then trades all it can at one price. While it
gathers, the feed gives the price it would trade at (`iep`) and how many shares (`ieq`). How it
ended has to be worked out:

- In the morning the last price stays at yesterday's close, and the day's volume is only what
  would trade, until it has traded: then the day's average price appears.
- At the close the day's volume grows by what traded.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date

from tradedisha.core.clock import ms_to_ist
from tradedisha.core.engine.share_book import ShareQuote
from tradedisha.core.engine.share_sessions import Phase, ShareDay
from tradedisha.core.feed.provider import Tick
from tradedisha.trade.shares.orders import Order

BEFORE_OPEN: tuple[Phase, ...] = ("overnight", "opening", "opening_limits", "opening_match")
OPENING: tuple[Phase, ...] = ("opening", "opening_limits")
CLOSING: tuple[Phase, ...] = ("closing", "closing_limits")
LIMITS_ONLY: tuple[Phase, ...] = ("opening_limits", "closing_limits")


# -- what an auction gives ----------------------------------------------------------------------


@dataclass(frozen=True)
class Matched:
    """What an auction traded, and at which price."""

    price: float
    traded: int


def allot(orders: Iterable[Order], got: Matched) -> dict[str, int]:
    """The shares each of our orders on one side gets, by its id. Market orders come first, then
    limits better than the price, the best of them first; earlier orders go before later ones.
    Together they get no more than the auction traded. A limit at just its price gets nothing, as
    its place in the queue is not known."""
    ranked = []
    for n, o in enumerate(orders):
        better = 0.0
        if o.limit is not None:
            better = o.limit - got.price if o.side == "BUY" else got.price - o.limit
            if better < 1e-9:
                continue
        ranked.append((o.limit is not None, -better, n, o))
    left, out = got.traded, {}
    for *_, o in sorted(ranked, key=lambda r: r[:3]):
        qty = min(o.left, left)
        if qty > 0:
            out[o.id] = qty
            left -= qty
    return out


# -- how it ended ---------------------------------------------------------------------------------


@dataclass
class _Seen:
    """What the feed has said of a share's auction."""

    iep: float | None = None
    ieq: int | None = None
    ref: float | None = None
    matched: Matched | None = None

    def gathers(self, t: Tick) -> None:
        self.iep, self.ieq, self.ref = t.iep, t.ieq, t.ref_price or self.ref

    def last(self) -> Matched | None:
        """What it would have traded as its orders last stood."""
        return Matched(self.iep, self.ieq) if self.iep and self.ieq else None


@dataclass
class AuctionWatch:
    """The auctions of a day, share by share, from every tick of every share. Whoever asks says
    for which day: until its first tick, the ones known are still the last day's."""

    _day: date | None = None
    _opening: dict[str, _Seen] = field(default_factory=dict)
    _closing: dict[str, _Seen] = field(default_factory=dict)
    _volume: dict[str, int] = field(default_factory=dict)  # traded before the closing auction

    def see(self, day: date, phase: Phase, t: Tick) -> None:
        if day != self._day:
            self._day = day
            for kept in (self._opening, self._closing, self._volume):
                kept.clear()
        if phase in ("open", "closing_pause"):
            if t.volume is not None:
                self._volume[t.key] = t.volume
        elif phase in OPENING or (phase == "opening_match" and t.iep is not None):
            self._opening.setdefault(t.key, _Seen()).gathers(t)
        elif phase == "opening_match":
            seen = self._opening.setdefault(t.key, _Seen())
            if t.atp is not None:
                seen.matched = Matched(t.ltp, t.volume or seen.ieq or 0)
        elif phase in CLOSING or (phase == "closing_match" and t.iep is not None):
            if t.volume is not None:  # the app came on during the auction
                self._volume.setdefault(t.key, t.volume)
            self._closing.setdefault(t.key, _Seen()).gathers(t)
        elif phase == "closing_match" and t.key in self._closing:
            traded = (t.volume or 0) - self._volume.get(t.key, t.volume or 0)
            if traded > 0:
                self._closing[t.key].matched = Matched(t.ltp, traded)

    def _of(self, day: date, seen: dict[str, _Seen], key: str) -> _Seen | None:
        return seen.get(key) if day == self._day else None

    def saw_opening(self, day: date, key: str) -> bool:
        return self._of(day, self._opening, key) is not None

    def saw_closing(self, day: date, key: str) -> bool:
        return self._of(day, self._closing, key) is not None

    def reference(self, day: date, key: str) -> float | None:
        """What the closing auction's price limits are reckoned from, once the feed says."""
        seen = self._of(day, self._closing, key)
        return seen.ref if seen is not None else None

    def opening(self, day: date, key: str, *, over: bool) -> Matched | None:
        """What the opening auction traded. None: nothing, or it is not known yet; once
        trading has started (`over`) its last indicative price stands for a result that the feed
        did not send."""
        seen = self._of(day, self._opening, key)
        if seen is None:
            return None
        return seen.matched or (seen.last() if over else None)

    def closing(self, day: date, key: str) -> Matched | None:
        """What the closing auction traded, asked once its trades are confirmed."""
        seen = self._of(day, self._closing, key)
        return (seen.matched or seen.last()) if seen is not None else None


# -- what each session takes ---------------------------------------------------------------------


def no_orders(phase: Phase, day: ShareDay, on: date) -> str | None:
    """Why nothing is placed, changed or taken back in this session."""

    def at(ms: int) -> str:
        return f"{ms_to_ist(ms):%H:%M}"

    if phase == "opening_match":
        return f"the opening auction is being worked out: orders again from {at(day.opens(on))}"
    if phase == "closing_pause":
        return f"the closing auction takes orders from {at(day.moment(on, 'closing_from'))}"
    after = at(day.moment(on, "post_close_from"))
    if phase == "closing_match":
        return f"the closing auction is being worked out: orders again from {after}"
    if phase == "closed":
        return f"the market is closed: orders again from {after}"
    return None


def not_this_kind(phase: Phase, limit: float | None, day: ShareDay, on: date) -> str | None:
    """Why a session takes no market order, or no limit."""
    if phase == "post_close" and limit is not None:
        return "after the close shares trade at the closing price: give no limit"
    if phase in LIMITS_ONLY and limit is None:
        ended = day.moment(on, "opening_market" if phase == "opening_limits" else "closing_market")
        return (
            f"only limit orders now: the auction took market orders until {ms_to_ist(ended):%H:%M}"
        )
    return None


def closing_band(q: ShareQuote, tick: float, pct: float) -> tuple[float, float]:
    """The closing auction's price limits: so much either side of its reference price, in whole
    price steps, and never past the day's own."""
    ref = q.ref_price or q.ltp
    low = math.ceil(round(ref * (1 - pct / 100) / tick, 6)) * tick
    high = math.floor(round(ref * (1 + pct / 100) / tick, 6)) * tick
    return (
        round(max(low, q.lower_circuit or low), 2),
        round(min(high, q.upper_circuit or high), 2),
    )


def dearest(phase: Phase, q: ShareQuote, tick: float, pct: float) -> float:
    """The most a market order waiting for an auction can cost a share, which is what must be
    free for it: the day's upper limit, which at night is not known yet and is taken to be as far
    above the last price as today's is above yesterday's; at the close, the auction's."""
    if phase in BEFORE_OPEN:
        if q.upper_circuit and q.prev_close:
            return max(round(q.ltp * q.upper_circuit / q.prev_close, 2), q.ltp)
        return q.ltp
    if phase == "post_close":
        return q.ltp
    return closing_band(q, tick, pct)[1]
