"""The sessions of a share's day on the exchange (spec §8.16): the opening auction, the trading
in between, the closing auction, the session at the closing price, and the night, when orders wait
for the next day. Pure: a clock and the exchange's times.

The times are minutes from the pre-open's start and from the close, so a special session keeps
them. The exchange stops taking an auction's orders at a random moment in its last two minutes;
here it is always the first of them.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Literal

from tradedisha.core.clock import MarketClock, ms_to_ist

MINUTE_MS = 60_000

Phase = Literal[
    "overnight",  # orders wait for the next trading day
    "opening",  # the opening auction takes orders
    "opening_limits",  # ...limit orders only, and its market orders stay as they are
    "opening_match",  # its price is worked out; no orders
    "open",  # continuous trading
    "closing_pause",  # the closing auction's reference price is worked out; no orders
    "closing",
    "closing_limits",
    "closing_match",
    "closed",  # between two sessions; no orders
    "post_close",  # trades at the closing price
]


@dataclass(frozen=True)
class SessionRules:
    """When the sessions change: the opening auction's in minutes from the pre-open's start, the
    others' in minutes from the close. And how far from its reference price the closing auction
    may trade."""

    opening_market: int = 5  # no more market orders
    opening_entry: int = 8  # no more orders
    closing_from: int = 1
    closing_market: int = 6
    closing_entry: int = 8
    closing_matched: int = 15  # every trade is confirmed
    post_close_from: int = 20
    post_close_until: int = 30
    closing_band_pct: float = 3.0


# what `ShareDay.moment` can be asked for: the fields of `SessionRules` that are times
Moment = Literal[
    "opening_market",
    "opening_entry",
    "closing_from",
    "closing_market",
    "closing_entry",
    "closing_matched",
    "post_close_from",
    "post_close_until",
]


class ShareDay:
    """Which session a moment is in. `enforced` False (the synthetic feed, by default): shares
    trade at any hour, and there are no auctions."""

    def __init__(
        self, clock: MarketClock, rules: Callable[[], SessionRules], *, enforced: bool
    ) -> None:
        self._clock = clock
        self.rules = rules
        self.enforced = enforced
        self._open = (0, 0)  # from and until when it is known to be continuous trading

    def phase(self, ts: int, *, auctioned: bool) -> Phase:
        """The session at a moment; `auctioned`: the share has a closing auction."""
        if not self.enforced or self._open[0] <= ts < self._open[1]:
            return "open"
        day, m = ms_to_ist(ts).date(), self.rules()
        if not self._clock.is_trading_day(day):
            return "overnight"
        opens, closes = self._clock.session_bounds(day)
        if ts < opens:
            since = (ts - self.starts(day)) / MINUTE_MS
            return _first(
                since,
                (
                    (0, "overnight"),
                    (m.opening_market, "opening"),
                    (m.opening_entry, "opening_limits"),
                ),
                "opening_match",
            )
        if ts < closes:
            # asked at every tick of every share, so kept for a minute
            self._open = (ts, min(ts + MINUTE_MS, closes))
            return "open"
        since = (ts - closes) / MINUTE_MS
        auction: tuple[tuple[int, Phase], ...] = (
            (m.closing_from, "closing_pause"),
            (m.closing_market, "closing"),
            (m.closing_entry, "closing_limits"),
            (m.closing_matched, "closing_match"),
        )
        after: tuple[tuple[int, Phase], ...] = (
            (m.post_close_from, "closed"),
            (m.post_close_until, "post_close"),
        )
        return _first(since, (*(auction if auctioned else ()), *after), "overnight")

    def order_day(self, ts: int) -> date:
        """The day an order placed at a moment is for."""
        day = ms_to_ist(ts).date()
        if not self.enforced or (self._clock.is_trading_day(day) and ts < self.over(day)):
            return day
        return self._clock.next_trading_day(day)

    def starts(self, day: date) -> int:
        """When the day's first session starts: the pre-open, or the open where it has none."""
        pre_open = self._clock.pre_open_ms(day)
        return self._clock.session_bounds(day)[0] if pre_open is None else pre_open

    def opens(self, day: date) -> int:
        """When continuous trading starts."""
        return self._clock.session_bounds(day)[0]

    def closes(self, day: date) -> int:
        """When continuous trading stops."""
        return self._clock.session_bounds(day)[1]

    def moment(self, day: date, name: Moment) -> int:
        """When one of the rules' times is on a day, epoch ms."""
        opens = name in ("opening_market", "opening_entry")
        start = self.starts(day) if opens else self.closes(day)
        minutes: int = getattr(self.rules(), name)
        return start + minutes * MINUTE_MS

    def over(self, day: date) -> int:
        """When the day's last session ends."""
        return self.moment(day, "post_close_until")


def _first(since: float, until: tuple[tuple[int, Phase], ...], rest: Phase) -> Phase:
    """The first session that ends after `since` minutes."""
    return next((phase for end, phase in until if since < end), rest)
