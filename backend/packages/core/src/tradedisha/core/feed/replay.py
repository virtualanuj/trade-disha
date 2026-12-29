"""Replays recorded ticks from the database, driving the market clock as it goes."""

from __future__ import annotations

import asyncio
import heapq
from collections.abc import AsyncIterator
from datetime import date

from tradedisha.core.clock import DrivenClock, epoch_ms_now, ist_to_ms
from tradedisha.core.feed.provider import FeedHealth, Tick
from tradedisha.core.store.ticks import TickStore, day_bounds_ms

# Following an app that records (`follow`): how often its new rows are read, and how far the clock
# stays behind the wall's. The app writes a tick within a second of its time, and a minute must
# not be closed before its last ticks are read.
POLL_S = 0.25
BEHIND_MS = 1_500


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
        follow: bool = False,
    ) -> None:
        """`stores` are played together, merged by time (`ticks`, `bullion_ticks`,
        `share_ticks`);
        up to `from_ms` (epoch ms) they are played flat out, whatever the speed, so that what is
        worked out from them is as it was by then;
        `clock` is moved to each tick's time; `drop_ranges` are epoch-ms [start, end)
        spans withheld for fault injection. `follow`: the day is today, and another app is
        recording it into the stores. What it has is played flat out, whatever the speed, then
        each new row as it is recorded, until the day is over."""
        self._stores = stores
        self._day = day
        self._speed = speed
        self._from = from_ms or 0
        self._clock = clock
        self._drop = drop_ranges or []
        self._follow = follow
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

    def _play(self, tick: Tick) -> bool:
        """The clock at the tick's time, and whether the tick is given out. The clock moves even
        through a dropped range, so the gap reads as a silent feed."""
        self._set_clock(tick.ts)
        if self._dropped(tick.ts):
            return False
        self._last_ts = tick.ts
        self.emitted += 1
        return True

    def _set_clock(self, ms: int) -> None:
        """Never back when following: ticks come a little out of order, from several tables."""
        if self._clock is None or (self._follow and ms < ist_to_ms(self._clock())):
            return
        self._clock.set_ms(ms)

    def _wanted(self, tick: Tick) -> bool:
        return not self._subscribed or tick.key in self._subscribed

    async def ticks(self) -> AsyncIterator[Tick]:
        """The day's recorded ticks in time order, only subscribed keys once any are set."""
        marks = [store.mark() if self._follow else None for store in self._stores]
        if self._follow and self._clock is not None:
            self._clock.set_ms(day_bounds_ms(self._day)[0])  # back to its start, once
        speed = 0.0 if self._follow else self._speed
        # read as they are played: a full day held at once is two million ticks
        days = [s.iter_day(self._day, upto=m) for s, m in zip(self._stores, marks, strict=True)]
        rows = heapq.merge(*days, key=lambda t: t.ts)
        prev_ts: int | None = None
        for tick in rows:
            if self._closed:
                return
            if not self._wanted(tick):
                continue
            since = None if prev_ts is None else max(prev_ts, self._from)
            if speed > 0 and since is not None and tick.ts > since:
                await asyncio.sleep((tick.ts - since) / 1000 / speed)
            elif self.emitted % 200 == 0:
                await asyncio.sleep(0)  # let other tasks run during fast replay
            prev_ts = tick.ts
            if self._play(tick):
                yield tick
        if self._follow:
            async for tick in self._recorded_since([m or 0 for m in marks]):
                yield tick
        self._state = "disconnected"

    async def _recorded_since(self, marks: list[int]) -> AsyncIterator[Tick]:
        """What the other app records from the marks on, until the day is over."""
        end = day_bounds_ms(self._day)[1]
        while not self._closed:
            now = epoch_ms_now()  # before the read: what is recorded after it is not in it
            new: list[Tick] = []
            for i, store in enumerate(self._stores):
                rows, marks[i] = store.read_new(self._day, marks[i])
                new += rows
            for tick in sorted(new, key=lambda t: t.ts):
                if not self._wanted(tick):
                    continue
                if self.emitted % 200 == 0:
                    await asyncio.sleep(0)
                if self._play(tick):
                    yield tick
            if now >= end:
                return
            self._set_clock(now - BEHIND_MS)
            await asyncio.sleep(POLL_S)
