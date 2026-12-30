"""GIFT Nifty's overnight snapshot (spec §18.5): when it is fetched, from which day, and how it
is stored."""

from __future__ import annotations

from datetime import date, datetime, time
from typing import Any

import httpx
import pytest

from tradedisha.core.clock import IST, MarketCalendar, MarketClock, ist_to_ms
from tradedisha.core.store.db import connect
from tradedisha.nse.indicators.gift import GiftSnapshot
from tradedisha.nse.market.gift import GiftNifty
from tradedisha.nse.store.gift import GiftStore
from tradedisha.testsupport.upstox import upstox_rest

MONDAY = date(2026, 11, 16)


FRIDAY = date(2026, 11, 13)


def _at(d: date, hh: int, mm: int) -> datetime:
    return datetime.combine(d, time(hh, mm), tzinfo=IST)


def _clock(now: datetime, holidays: frozenset[date] = frozenset()) -> MarketClock:
    return MarketClock(
        market_open=time(9, 15),
        market_close=time(15, 30),
        pre_open_start=time(9, 0),
        calendar=MarketCalendar(holidays),
        source=lambda: now,
    )


def _row(d: date, hh: int, mm: int, close: float) -> list[Any]:
    """Shaped like Upstox's rows for GLOBAL_INDEX|SGX NIFTY (checked on 2026-11-19)."""
    return [_at(d, hh, mm).isoformat(), close, close, close, close, 0, 0]


def _upstox(seen: list[str], prev: list[list[Any]], today: list[list[Any]]) -> httpx.MockTransport:
    def handle(req: httpx.Request) -> httpx.Response:
        seen.append(req.url.path)
        rows = today if "/intraday/" in req.url.path else prev
        return httpx.Response(200, json={"status": "success", "data": {"candles": rows}})

    return httpx.MockTransport(handle)


def test_the_store_round_trips_a_snapshot() -> None:
    store = GiftStore(connect(":memory:"))
    snap = GiftSnapshot(MONDAY, 1, 25000.0, 2, 25100.0)
    assert store.get(MONDAY) is None
    store.put(snap, 99)
    store.put(snap, 100)  # a second fetch replaces, never duplicates
    assert store.get(MONDAY) == snap


async def test_fetch_reads_the_previous_nse_day_and_stores_the_snapshot() -> None:
    conn = connect(":memory:")
    gift = GiftNifty(GiftStore(conn), _clock(_at(MONDAY, 9, 17)))
    seen: list[str] = []
    prev = [_row(FRIDAY, 15, 31, 1.0), _row(FRIDAY, 15, 28, 25000.0), _row(FRIDAY, 9, 0, 2.0)]
    today = [_row(MONDAY, 9, 15, 3.0), _row(MONDAY, 9, 14, 24900.0), _row(MONDAY, 6, 30, 4.0)]
    snap = await gift.fetch(upstox_rest(_upstox(seen, prev, today)))

    assert snap is not None
    assert (snap.ref_close, snap.preopen_price) == (25000.0, 24900.0)
    assert snap.move_pct == pytest.approx(-0.4)
    assert any("2026-11-13/2026-11-13" in p for p in seen)  # Friday: the weekend skipped
    assert any("GLOBAL_INDEX%7CSGX%20NIFTY" in p or "GLOBAL_INDEX|SGX NIFTY" in p for p in seen)
    assert GiftStore(conn).get(MONDAY) == snap
    assert gift.snapshot(MONDAY) == snap


async def test_fetch_without_a_price_stores_nothing() -> None:
    conn = connect(":memory:")
    gift = GiftNifty(GiftStore(conn), _clock(_at(MONDAY, 9, 17)))
    assert await gift.fetch(upstox_rest(_upstox([], [], []))) is None
    assert GiftStore(conn).get(MONDAY) is None


def test_previous_trading_day_skips_holidays() -> None:
    clock = _clock(_at(MONDAY, 9, 17), frozenset({FRIDAY}))
    gift = GiftNifty(GiftStore(connect(":memory:")), clock)
    assert gift.previous_trading_day(MONDAY) == date(2026, 11, 12)


@pytest.mark.parametrize(
    ("now", "due"),
    [
        (_at(MONDAY, 9, 0), False),  # before the open
        (_at(MONDAY, 9, 15), False),  # the 09:14 candle may not be in yet
        (_at(MONDAY, 9, 16), True),
        (_at(MONDAY, 15, 30), False),  # NSE shut
        (_at(date(2026, 11, 15), 10, 0), False),  # Sunday
    ],
)
def test_due_once_nse_is_open(now: datetime, due: bool) -> None:
    gift = GiftNifty(GiftStore(connect(":memory:")), _clock(now))
    assert gift.due(ist_to_ms(now)) is due


async def test_not_due_again_until_the_retry_interval_or_once_stored() -> None:
    conn = connect(":memory:")
    now = _at(MONDAY, 9, 20)
    gift = GiftNifty(GiftStore(conn), _clock(now))
    await gift.fetch(upstox_rest(_upstox([], [], [])))
    t = ist_to_ms(now)
    assert not gift.due(t + 60_000)
    assert gift.due(t + 120_000)
    GiftStore(conn).put(GiftSnapshot(MONDAY, 1, 1.0, 2, 1.0), 0)
    assert not gift.due(t + 120_000)


async def test_the_pre_opens_move_is_for_the_cards_alone() -> None:
    conn = connect(":memory:")
    now = _at(MONDAY, 9, 6)
    gift = GiftNifty(GiftStore(conn), _clock(now))
    t = ist_to_ms(now)
    assert gift.move_pct(t) is None
    assert gift.peek_due(t)
    assert not gift.peek_due(ist_to_ms(_at(MONDAY, 8, 59)))
    assert not gift.peek_due(ist_to_ms(_at(MONDAY, 9, 15)))

    await gift.peek(
        upstox_rest(
            _upstox([], [_row(FRIDAY, 15, 28, 25000.0)], [_row(MONDAY, 9, 5, 25050.0)]),
        )
    )

    assert gift.move_pct(t) == pytest.approx(0.2)
    assert not gift.peek_due(t + 60_000)
    assert gift.peek_due(t + 120_000)
    assert GiftStore(conn).get(MONDAY) is None  # never stored
    assert gift.due(ist_to_ms(_at(MONDAY, 9, 16)))  # the vote still fetches its own


def test_a_stored_reading_is_not_shown_before_the_open() -> None:
    conn = connect(":memory:")
    GiftStore(conn).put(GiftSnapshot(MONDAY, 1, 25000.0, 2, 25100.0), 0)
    gift = GiftNifty(GiftStore(conn), _clock(_at(MONDAY, 9, 6)))  # a replay has it already
    assert gift.move_pct(ist_to_ms(_at(MONDAY, 9, 6))) is None
    assert gift.move_pct(ist_to_ms(_at(MONDAY, 9, 15))) == pytest.approx(0.4)
