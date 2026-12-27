"""One market's outages (spec §4): when its feed goes quiet in its hours, and when it is back.

Each market judges itself on its own ticks against its own hours, so each has a watch of its
own; the rule is one. The watch names no market: it is given the clock, the age past which a
tick is old, whether the connection is up, whether the market is in its hours, the kinds it
writes to `feed_events`, and what to do when an outage starts and ends.

An outage is found two ways. The half-second timer (`track`) sees the feed go quiet and come
back. A silence no timer pass fell inside (a fast replay, a loop that stalled) is seen on the
next tick (`note_tick`), start and end at once.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass

from tradedisha.core.clock import epoch_ms_now
from tradedisha.core.store.feed_events import FeedEventLog

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class GapEvents:
    """The `feed_events` kinds a market writes for its outages, declared by its package
    (`EventKind`): `start` and `end` by the timer, `late` for one seen only on the next
    tick. `source` is the package that writes them."""

    source: str
    start: str
    end: str
    late: str


def _nothing() -> None:
    return None


def _nothing_to_repair(start_ms: int, end_ms: int) -> None:
    return None


class GapWatch:
    """Whether one market's ticks are fresh, and its outage in progress.

    `on_start` is called when an outage is found (the market marks its open trades, whose
    next fill is `after_gap`), `on_end(start, end)` when the feed is back (the minutes
    between are put back). Neither is called for a silence that ends with the market's
    hours: nothing came back."""

    def __init__(
        self,
        events: GapEvents,
        feed_log: FeedEventLog,
        *,
        now_ms: Callable[[], int],
        max_age_ms: Callable[[], int],
        connected: Callable[[], bool],
        expecting: Callable[[], bool],
        on_start: Callable[[], None] = _nothing,
        on_end: Callable[[int, int], None] = _nothing_to_repair,
    ) -> None:
        self._events = events
        self._feed_log = feed_log
        self._now_ms = now_ms
        self._max_age_ms = max_age_ms
        self._connected = connected
        self._expecting = expecting
        self._on_start = on_start
        self._on_end = on_end
        self.last_tick_ts: int | None = None  # the market's latest tick
        self.since: int | None = None  # start of the outage in progress, if any
        self.last_gap: tuple[int, int] | None = None  # (start, end) of the last finished one
        self._was_live = False  # ticks have flowed in these hours: a silence is an outage
        self._in_hours = False  # the latest tick came in the market's hours

    def fresh(self) -> bool:
        """The feed is delivering: connected, and a tick of this market arrived recently.
        The hours are not read: a market that ticks is fresh at any hour."""
        last = self.last_tick_ts
        if not self._connected() or last is None:
            return False
        return self._now_ms() - last <= self._max_age_ms()

    def note_tick(self, ts: int) -> None:
        """A tick of this market, before anything else hears it. One that comes after a
        silence the timer did not see is that outage, start and end. Both ends are in the
        hours: the price a broker sends before the open, and then the day's first trade,
        have no silence between them."""
        prev, flowing = self.last_tick_ts, self._in_hours
        self._in_hours = self._expecting()
        if prev is None or ts > prev:
            self.last_tick_ts = ts
        if (
            prev is not None
            and ts - prev > self._max_age_ms()
            and self.since is None
            and flowing
            and self._in_hours
        ):
            self.last_gap = (prev, ts)
            self._write(self._events.late, f"gap_ms={ts - prev}")
            self._on_start()
            self._on_end(prev, ts)

    def track(self) -> None:
        """A pass of the timer: note an outage's start, and its end."""
        if not self._expecting():
            # Silence out of hours is no outage, and one in progress ends with them: nothing
            # more comes today. The next hours start over, so quiet before their first tick
            # is none either.
            if self.since is not None:
                self._write(self._events.end, "market_closed")
            self.since, self._was_live = None, False
            return
        now = self._now_ms()
        if self.fresh():
            self._was_live = True
            if self.since is not None:
                start, self.since = self.since, None
                self.last_gap = (start, now)
                self._write(self._events.end, f"gap_ms={now - start}")
                log.warning("%s feed back after %.1f s", self._events.source, (now - start) / 1000)
                self._on_end(start, now)
        elif self.since is None and self._was_live:
            last = self.last_tick_ts
            self.since = last if last is not None else now
            self._write(self._events.start, f"last_tick_ts={last}")
            log.warning("%s feed gap: no ticks since %s", self._events.source, last)
            self._on_start()

    def _write(self, kind: str, detail: str) -> None:
        self._feed_log.write(epoch_ms_now(), kind, detail, source=self._events.source)
