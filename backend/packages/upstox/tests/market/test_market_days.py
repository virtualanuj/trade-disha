"""Upstox's market holidays as core's market days (shapes seen on 22/12/2026)."""

from __future__ import annotations

from datetime import date, time
from typing import Any

import httpx
import pytest

from tradedisha.core.connections.sources import MarketDaySource
from tradedisha.core.market.days import MarketDay
from tradedisha.testsupport.clock import ist_ms
from tradedisha.testsupport.upstox import upstox_rest

XMAS = date(2026, 12, 25)
GURPURB = date(2026, 11, 24)
DIWALI = date(2026, 11, 8)
EID = date(2026, 8, 26)


def _open(exchange: str, day: date, opens: tuple[int, int], closes: tuple[int, int]) -> Any:  # noqa: ANN401
    return {
        "exchange": exchange,
        "start_time": ist_ms(day, *opens),
        "end_time": ist_ms(day, *closes),
    }


ROWS = [
    {
        "date": "2026-12-25",
        "description": "Christmas",
        "holiday_type": "TRADING_HOLIDAY",
        "closed_exchanges": ["NSE", "NFO", "MCX"],
        "open_exchanges": [],
    },
    {
        "date": "2026-11-24",
        "description": "Guru Nanak Jayanti",
        "holiday_type": "TRADING_HOLIDAY",
        "closed_exchanges": ["NSE", "NFO"],
        "open_exchanges": [_open("MCX", GURPURB, (17, 0), (23, 55))],
    },
    {
        "date": "2026-11-08",
        "description": "Diwali Laxmi Pujan",
        "holiday_type": "SPECIAL_TIMING",
        "closed_exchanges": [],
        "open_exchanges": [_open("NSE", DIWALI, (14, 20), (15, 30))],
    },
    {
        "date": "2026-08-26",
        "description": "Id-E-Milad",
        "holiday_type": "SETTLEMENT_HOLIDAY",
        "closed_exchanges": ["CDS"],
        "open_exchanges": [_open("NSE", EID, (9, 15), (15, 30))],
    },
]


async def test_the_years_days_are_read_without_a_login() -> None:
    seen: list[httpx.Request] = []

    def handle(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return httpx.Response(200, json={"status": "success", "data": ROWS})

    rest = upstox_rest(handle)
    await rest.mark_expired()  # logged out
    assert isinstance(rest, MarketDaySource)
    days = await rest.market_days()
    await rest.close()
    assert days == [
        MarketDay("NSE", XMAS, None, None, "Christmas"),
        MarketDay("MCX", XMAS, None, None, "Christmas"),
        MarketDay("NSE", GURPURB, None, None, "Guru Nanak Jayanti"),
        MarketDay("MCX", GURPURB, time(17, 0), time(23, 55), "Guru Nanak Jayanti"),
        MarketDay("NSE", DIWALI, time(14, 20), time(15, 30), "Diwali Laxmi Pujan"),
        MarketDay("BANKS", EID, None, None, "Id-E-Milad"),  # both trade as usual
    ]
    assert seen[0].url.path == "/v2/market/holidays"
    assert "authorization" not in seen[0].headers


@pytest.mark.parametrize(
    "answer",
    [
        httpx.Response(500),
        httpx.Response(200, json={"status": "error"}),
        httpx.Response(200, json={"status": "success", "data": [{"date": "soon"}]}),
    ],
)
async def test_an_answer_that_cannot_be_read_raises(answer: httpx.Response) -> None:
    rest = upstox_rest(lambda _req: answer)
    with pytest.raises((httpx.HTTPError, ValueError)):
        await rest.market_days()
    await rest.close()
