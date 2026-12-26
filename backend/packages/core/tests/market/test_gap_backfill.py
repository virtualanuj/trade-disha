"""After a feed gap: the carried-forward minutes are fetched from the exchange feed's
candles and put in."""

import asyncio
from collections.abc import Callable
from datetime import date
from functools import partial

from tradedisha.core.feed.provider import Tick
from tradedisha.core.market.candles import Candle, CandleBuilder
from tradedisha.core.market.gap_backfill import GapQueue, carried_minutes, repair_gap
from tradedisha.testsupport.app import eventually
from tradedisha.testsupport.clock import ist_ms

at = partial(ist_ms, date(2026, 11, 13))


Row = tuple[int, int, float]  # hour, minute, close


def _candle(key: str, row: Row) -> Candle:
    h, m, close = row
    return Candle(key, at(h, m), close, close + 2, close - 2, close, 50)


def _row(h: int, m: int, close: float) -> Row:
    return (h, m, close)


class Source:
    """The exchange feed's candles: `rows` for every key, oldest first, those before
    `before_ms` only; or a failure."""

    def __init__(self, rows: Callable[[], list[Row]] | None) -> None:
        self.rows = rows
        self.asked: list[str] = []

    async def intraday(self, key: str, *, before_ms: int) -> list[Candle]:
        self.asked.append(key)
        if self.rows is None:
            raise RuntimeError("HTTP 500")
        candles = [_candle(key, r) for r in self.rows()]
        return [c for c in candles if c.minute_ts < before_ms]  # closed before it, as promised

    async def day(self, key: str, day: date) -> list[Candle]:
        raise NotImplementedError

    async def days(
        self, key: str, first: date, last: date, *, expired_on: date | None = None
    ) -> list[Candle]:
        raise NotImplementedError

    async def year_range(
        self, key: str, today: date, *, traded_only: bool = False
    ) -> tuple[float, float] | None:
        raise NotImplementedError


def _gapped(key: str) -> CandleBuilder:
    """10:00 traded, 10:01 to 10:03 carried forward, 10:04 in progress."""
    b = CandleBuilder()
    b.apply(Tick(key=key, ts=at(10, 0), ltp=100.0))
    b.apply(Tick(key=key, ts=at(10, 4), ltp=110.0))
    return b


async def test_only_the_gap_minutes_of_keys_that_need_them_are_fetched() -> None:
    b = _gapped("A")
    b.apply(Tick(key="B", ts=at(10, 0), ltp=50.0))
    b.apply(Tick(key="B", ts=at(10, 1), ltp=51.0))  # B did not miss a minute
    src = Source(lambda: [_row(10, m, 100 + m) for m in range(5)])  # 10:00 to 10:04
    got = await repair_gap(src, b, ["A", "B"], at(10, 0), at(10, 4))

    assert src.asked == ["A"]
    assert [c.minute_ts for c in got.filled["A"]] == [at(10, 1), at(10, 2), at(10, 3)]
    assert got.failed == []
    assert got.still == []
    assert [c.close for c in b.closed("A")] == [100.0, 101, 102, 103]
    assert carried_minutes(b, "A", at(10, 0), at(10, 4)) == 0
    assert b.current("A") is not None


async def test_a_failed_key_keeps_its_carried_minutes_and_is_reported() -> None:
    b = _gapped("A")
    got = await repair_gap(Source(None), b, ["A"], at(10, 0), at(10, 4))

    assert got.failed == ["A"]
    assert got.still == ["A"]
    assert got.filled == {}
    assert carried_minutes(b, "A", at(10, 0), at(10, 4)) == 3


async def test_a_minute_upstox_does_not_have_stays_carried() -> None:
    """An untraded minute has no row: it stays carried forward and is reported."""
    b = _gapped("A")

    src = Source(lambda: sorted([_row(10, 3, 103), _row(10, 1, 101)]))
    got = await repair_gap(src, b, ["A"], at(10, 0), at(10, 4))

    assert len(got.filled["A"]) == 2
    assert got.still == ["A"]
    assert carried_minutes(b, "A", at(10, 0), at(10, 4)) == 1


async def test_rows_outside_the_gap_are_ignored() -> None:
    b = _gapped("A")

    src = Source(lambda: sorted([_row(10, m, 100 + m) for m in range(5)]))
    got = await repair_gap(src, b, ["A"], at(10, 2), at(10, 3))

    assert [c.minute_ts for c in got.filled["A"]] == [at(10, 2)]
    assert got.still == []  # only the range asked for counts


async def test_a_key_quiet_since_the_gap_has_its_minutes_added() -> None:
    """Not ticked since the feed came back: the gap's minutes were never made."""
    b = CandleBuilder()
    b.apply(Tick(key="A", ts=at(10, 0), ltp=100.0))
    b.flush_stale(at(10, 1) + 3_000)

    src = Source(lambda: sorted([_row(10, m, 100 + m) for m in range(4)]))
    got = await repair_gap(src, b, ["A"], at(10, 0), at(10, 4))

    assert [c.minute_ts for c in got.filled["A"]] == [at(10, 1), at(10, 2), at(10, 3)]
    assert got.still == []


async def test_a_key_last_seen_before_the_gap_is_not_fetched() -> None:
    b = CandleBuilder()
    b.apply(Tick(key="A", ts=at(9, 0), ltp=100.0))
    b.flush_stale(at(9, 1) + 3_000)
    got = await repair_gap(Source(None), b, ["A"], at(10, 0), at(10, 4))
    assert got == type(got)()


# -- GapQueue: when the repair runs ---------------------------------------------------


class _Runs:
    def __init__(self, results: list[bool]) -> None:
        self.calls: list[tuple[str, int, int]] = []
        self.results = results
        self.gate: asyncio.Event | None = None

    async def __call__(self, market: str, start: int, end: int) -> bool:
        self.calls.append((market, start, end))
        if self.gate is not None:
            await self.gate.wait()
        return self.results.pop(0) if self.results else False


async def test_a_repair_runs_once_after_the_wait() -> None:
    runs = _Runs([False])
    q = GapQueue(runs, wait_s=0, retry_s=0)
    q.gap_ended("nse", 1_000, 200_000)
    await q.idle()
    assert runs.calls == [("nse", 1_000, 200_000)]


async def test_minutes_still_missing_are_tried_once_more() -> None:
    runs = _Runs([True, True])
    q = GapQueue(runs, wait_s=0, retry_s=0)
    q.gap_ended("mcx", 0, 300_000)
    await q.idle()
    assert runs.calls == [("mcx", 0, 300_000)] * 2  # and no third time


async def test_a_gap_shorter_than_a_minute_needs_nothing() -> None:
    runs = _Runs([])
    q = GapQueue(runs, wait_s=0, retry_s=0)
    q.gap_ended("nse", 0, 59_000)
    await q.idle()
    assert runs.calls == []


async def test_a_gap_ending_during_a_repair_is_repaired_after_it() -> None:
    runs = _Runs([False, False])
    runs.gate = asyncio.Event()
    q = GapQueue(runs, wait_s=0, retry_s=0)
    q.gap_ended("nse", 0, 120_000)
    await eventually(lambda: runs.calls == [("nse", 0, 120_000)], "the first repair to start")
    q.gap_ended("nse", 300_000, 420_000)  # while the first runs
    q.gap_ended("nse", 500_000, 620_000)  # widens the queued one
    q.gap_ended("mcx", 0, 120_000)  # another market runs on its own
    runs.gate.set()
    await q.idle()
    assert sorted(runs.calls) == [
        ("mcx", 0, 120_000),
        ("nse", 0, 120_000),
        ("nse", 300_000, 620_000),
    ]


async def test_stop_cancels_a_waiting_repair() -> None:
    runs = _Runs([])
    q = GapQueue(runs, wait_s=60, retry_s=0)
    q.gap_ended("nse", 0, 120_000)
    await q.stop()
    assert runs.calls == []
