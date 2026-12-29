"""Replays recorded ticks from the database, driving the market clock as it goes."""

from __future__ import annotations

import asyncio
import heapq
from collections.abc import AsyncIterator
from datetime import date

from tradedisha.core.clock import DrivenClock
from tradedisha.core.feed.provider import FeedHealth, Tick
from tradedisha.core.store.ticks import TickStore


class ReplayProvider:
    """`speed` is a multiple of real time; 0 means as fast as possible."""

    name = "replay"

    def __init__(
        self,
        stores: list[TickStore],
        day: date,
        *,
        speed: float = 1.0,
        from_ms: int | None = None,
        clock: DrivenClock | None = None,
        drop_ranges: list[tuple[int, int]] | None = None,
    ) -> None:
        """`stores` are played together, merged by time (`ticks`, `bullion_ticks`,
        `share_ticks`);
        up to `from_ms` (epoch ms) they are played flat out, whatever the speed, so that what is
        worked out from them is as it was by then;
        `clock` is moved to each tick's time; `drop_ranges` are epoch-ms [start, end)
        spans withheld for fault injection."""
        self._stores = stores
        self._day = day
        self._speed = speed
        self._from = from_ms or 0
        self._clock = clock
        self._drop = drop_ranges or []
        self._subscribed: set[str] = set()
        self._closed = False
        self._last_ts: int | None = None
        self._state = "disconnected"
        self.emitted = 0

    async def connect(self) -> None:
        self._state = "connected"

    async def subscribe(self, keys: list[str]) -> None:
        self._subscribed.update(keys)

    async def unsubscribe(self, keys: list[str]) -> None:
        self._subscribed.difference_update(keys)

    async def close(self) -> None:
        self._closed = True
        self._state = "disconnected"

    def health(self) -> FeedHealth:
        """Last emitted tick time and no reconnects: a replay never drops its socket."""
        return FeedHealth(
            self._state,  # type: ignore[arg-type]
            self._last_ts,
            0,
            len(self._subscribed),
            self.name,
        )

    def _dropped(self, ts: int) -> bool:
        return any(lo <= ts < hi for lo, hi in self._drop)

    async def ticks(self) -> AsyncIterator[Tick]:
        """The day's recorded ticks in time order, only subscribed keys once any are set."""
        # read as they are played: a full day held at once is two million ticks
        days = [store.iter_day(self._day) for store in self._stores]
        rows = heapq.merge(*days, key=lambda t: t.ts)
        prev_ts: int | None = None
        for tick in rows:
            if self._closed:
                return
            if self._subscribed and tick.key not in self._subscribed:
                continue
            since = None if prev_ts is None else max(prev_ts, self._from)
            if self._speed > 0 and since is not None and tick.ts > since:
                await asyncio.sleep((tick.ts - since) / 1000 / self._speed)
            elif self.emitted % 200 == 0:
                await asyncio.sleep(0)  # let other tasks run during fast replay
            prev_ts = tick.ts
            # the clock moves even through a dropped range, so the gap reads as a silent feed
            if self._clock is not None:
                self._clock.set_ms(tick.ts)
            if self._dropped(tick.ts):
                continue
            self._last_ts = tick.ts
            self.emitted += 1
            yield tick
        self._state = "disconnected"
