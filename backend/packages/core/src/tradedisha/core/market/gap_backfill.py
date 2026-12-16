"""The minutes a feed gap missed, fetched from Upstox once the feed is back (E69, spec §6.5).

While the socket is down, each quiet minute becomes a carried-forward (synthetic) candle,
or, for a key that has not ticked since, no candle yet. Once the feed is back this fetches
today's 1-minute candles of each key that has such a minute and puts the real ones in with
`CandleBuilder.fill`. Each key fails on its own: its carried minutes simply stay.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field

import httpx

from tradedisha.core.market.candles import MINUTE_MS, Candle, CandleBuilder
from tradedisha.upstox.market.backfill import fetch_intraday_candles

log = logging.getLogger(__name__)


@dataclass
class GapRepair:
    """What one pass did: the candles put in by key, the keys whose fetch failed and the
    keys with a gap minute still missing or carried forward (a retry may find them)."""

    filled: dict[str, list[Candle]] = field(default_factory=dict)
    failed: list[str] = field(default_factory=list)
    still: list[str] = field(default_factory=list)

    @property
    def candles(self) -> list[Candle]:
        return [c for got in self.filled.values() for c in got]


def carried_minutes(builder: CandleBuilder, key: str, start_ms: int, end_ms: int) -> int:
    """How many of `key`'s closed minutes in [start_ms, end_ms) were carried forward."""
    return sum(1 for c in builder.closed(key) if c.synthetic and start_ms <= c.minute_ts < end_ms)


def _needs(builder: CandleBuilder, key: str, start_ms: int, end_ms: int) -> bool:
    """A minute of the gap carried forward, or not made at all: the minute after the key's
    last closed one is in the gap and has no candle (the key has not ticked since)."""
    if carried_minutes(builder, key, start_ms, end_ms):
        return True
    closed = builder.closed(key)
    if not closed:
        return False
    nxt = closed[-1].minute_ts + MINUTE_MS
    cur = builder.current(key)
    return start_ms <= nxt < end_ms and (cur is None or cur.minute_ts > nxt)


async def repair_gap(
    client: httpx.AsyncClient,
    token: str,
    builder: CandleBuilder,
    keys: Iterable[str],
    start_ms: int,
    end_ms: int,
) -> GapRepair:
    """Fetch and fill the minutes of [start_ms, end_ms) each key missed. `end_ms` is the
    start of the minute in progress: nothing from it on is asked for."""
    first = start_ms - start_ms % MINUTE_MS
    out = GapRepair()
    for key in keys:
        if not _needs(builder, key, first, end_ms):
            continue
        try:
            got = await fetch_intraday_candles(client, token, key, before_ms=end_ms)
        except Exception as exc:
            log.warning("gap backfill failed for %s: %s", key, type(exc).__name__)
            out.failed.append(key)
            out.still.append(key)
            continue
        put = builder.fill(key, [c for c in got if c.minute_ts >= first])
        if put:
            out.filled[key] = put
        if _needs(builder, key, first, end_ms):
            out.still.append(key)
    return out


GapRun = Callable[[str, int, int], Awaitable[bool]]


class GapQueue:
    """When a market's repair runs: `wait_s` after its gap ends (the candle API needs a
    moment for the last minute), once more `retry_s` later for minutes still missing, one
    task per market at a time. A gap ending while one is queued widens it; one ending while
    a repair runs is repaired after it. `run(market, start, end)` returns whether minutes
    are still missing."""

    def __init__(self, run: GapRun, *, wait_s: float = 5.0, retry_s: float = 60.0) -> None:
        self._run = run
        self.wait_s = wait_s
        self.retry_s = retry_s
        self._pending: dict[str, tuple[int, int]] = {}
        self._tasks: dict[str, asyncio.Task[None]] = {}

    def gap_ended(self, market: str, start_ms: int, end_ms: int) -> None:
        """A gap shorter than a minute carried no minute forward: nothing to do."""
        if end_ms - start_ms < MINUTE_MS:
            return
        self._widen(market, start_ms, end_ms)
        task = self._tasks.get(market)
        if task is None or task.done():
            self._tasks[market] = asyncio.create_task(self._drive(market), name=f"gap-{market}")

    def _widen(self, market: str, start_ms: int, end_ms: int) -> None:
        had = self._pending.get(market)
        self._pending[market] = (
            (min(had[0], start_ms), max(had[1], end_ms)) if had else (start_ms, end_ms)
        )

    async def _drive(self, market: str) -> None:
        await asyncio.sleep(self.wait_s)
        retried = False
        while market in self._pending:
            start, end = self._pending.pop(market)
            try:
                missing = await self._run(market, start, end)
            except Exception:
                log.exception("gap backfill for %s failed", market)
                missing = False
            if missing and not retried:
                retried = True
                self._widen(market, start, end)
                await asyncio.sleep(self.retry_s)

    async def idle(self) -> None:
        """Wait for every repair queued (tests)."""
        while running := [t for t in self._tasks.values() if not t.done()]:
            await asyncio.gather(*running)

    async def stop(self) -> None:
        tasks = list(self._tasks.values())
        for t in tasks:
            t.cancel()
        for t in tasks:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await t
        self._tasks.clear()
        self._pending.clear()
