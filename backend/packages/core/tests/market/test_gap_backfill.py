"""After a feed gap: the carried-forward minutes are fetched from Upstox and put in (E69)."""

import asyncio
from datetime import datetime
from urllib.parse import unquote

import httpx

from tradedisha.core.clock import IST, ist_to_ms
from tradedisha.core.feed.provider import Tick
from tradedisha.core.market.candles import CandleBuilder
from tradedisha.core.market.gap_backfill import GapQueue, carried_minutes, repair_gap

M = 60_000


def _ms(h: int, m: int) -> int:
    return ist_to_ms(datetime(2026, 11, 13, h, m, tzinfo=IST))


def _row(h: int, m: int, close: float) -> list[object]:
    return [f"2026-11-13T{h:02d}:{m:02d}:00+05:30", close, close + 2, close - 2, close, 50, 0]


def _gapped(key: str) -> CandleBuilder:
    """10:00 traded, 10:01 to 10:03 carried forward, 10:04 in progress."""
    b = CandleBuilder()
    b.apply(Tick(key=key, ts=_ms(10, 0), ltp=100.0))
    b.apply(Tick(key=key, ts=_ms(10, 4), ltp=110.0))
    return b


async def test_only_the_gap_minutes_of_keys_that_need_them_are_fetched() -> None:
    b = _gapped("A")
    b.apply(Tick(key="B", ts=_ms(10, 0), ltp=50.0))
    b.apply(Tick(key="B", ts=_ms(10, 1), ltp=51.0))  # B did not miss a minute
    asked: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        asked.append(unquote(request.url.raw_path.decode()))
        rows = [_row(10, m, 100 + m) for m in range(5)][::-1]  # 10:00 to 10:04, newest first
        return httpx.Response(200, json={"status": "success", "data": {"candles": rows}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
        got = await repair_gap(client, "tok", b, ["A", "B"], _ms(10, 0), _ms(10, 4))

    assert len(asked) == 1
    assert "/A/" in asked[0]
    assert [c.minute_ts for c in got.filled["A"]] == [_ms(10, 1), _ms(10, 2), _ms(10, 3)]
    assert got.failed == []
    assert got.still == []
    assert [c.close for c in b.closed("A")] == [100.0, 101, 102, 103]
    assert carried_minutes(b, "A", _ms(10, 0), _ms(10, 4)) == 0
    assert b.current("A") is not None


async def test_a_failed_key_keeps_its_carried_minutes_and_is_reported() -> None:
    b = _gapped("A")
    transport = httpx.MockTransport(lambda _: httpx.Response(500, json={}))
    async with httpx.AsyncClient(transport=transport) as client:
        got = await repair_gap(client, "tok", b, ["A"], _ms(10, 0), _ms(10, 4))

    assert got.failed == ["A"]
    assert got.still == ["A"]
    assert got.filled == {}
    assert carried_minutes(b, "A", _ms(10, 0), _ms(10, 4)) == 3


async def test_a_minute_upstox_does_not_have_stays_carried() -> None:
    """An untraded minute has no row: it stays carried forward and is reported."""
    b = _gapped("A")

    def handle(_: httpx.Request) -> httpx.Response:
        rows = [_row(10, 3, 103), _row(10, 1, 101)]
        return httpx.Response(200, json={"status": "success", "data": {"candles": rows}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
        got = await repair_gap(client, "tok", b, ["A"], _ms(10, 0), _ms(10, 4))

    assert len(got.filled["A"]) == 2
    assert got.still == ["A"]
    assert carried_minutes(b, "A", _ms(10, 0), _ms(10, 4)) == 1


async def test_rows_outside_the_gap_are_ignored() -> None:
    b = _gapped("A")

    def handle(_: httpx.Request) -> httpx.Response:
        rows = [_row(10, m, 100 + m) for m in range(5)][::-1]
        return httpx.Response(200, json={"status": "success", "data": {"candles": rows}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
        got = await repair_gap(client, "tok", b, ["A"], _ms(10, 2), _ms(10, 3))

    assert [c.minute_ts for c in got.filled["A"]] == [_ms(10, 2)]
    assert got.still == []  # only the range asked for counts


async def test_a_key_quiet_since_the_gap_has_its_minutes_added() -> None:
    """Not ticked since the feed came back: the gap's minutes were never made."""
    b = CandleBuilder()
    b.apply(Tick(key="A", ts=_ms(10, 0), ltp=100.0))
    b.flush_stale(_ms(10, 1) + 3_000)

    def handle(_: httpx.Request) -> httpx.Response:
        rows = [_row(10, m, 100 + m) for m in range(4)][::-1]
        return httpx.Response(200, json={"status": "success", "data": {"candles": rows}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
        got = await repair_gap(client, "tok", b, ["A"], _ms(10, 0), _ms(10, 4))

    assert [c.minute_ts for c in got.filled["A"]] == [_ms(10, 1), _ms(10, 2), _ms(10, 3)]
    assert got.still == []


async def test_a_key_last_seen_before_the_gap_is_not_fetched() -> None:
    b = CandleBuilder()
    b.apply(Tick(key="A", ts=_ms(9, 0), ltp=100.0))
    b.flush_stale(_ms(9, 1) + 3_000)
    transport = httpx.MockTransport(lambda _: httpx.Response(500, json={}))
    async with httpx.AsyncClient(transport=transport) as client:
        got = await repair_gap(client, "tok", b, ["A"], _ms(10, 0), _ms(10, 4))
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
    await asyncio.sleep(0)
    await asyncio.sleep(0)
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
