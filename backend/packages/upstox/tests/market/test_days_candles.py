"""A contract's candles over past days: a listed one's, and an expired one's by its expiry."""

from __future__ import annotations

from datetime import date
from urllib.parse import unquote

import httpx

from tradedisha.testsupport.upstox import upstox_rest


async def test_the_days_of_a_listed_and_of_an_expired_contract() -> None:
    seen: list[str] = []

    def handle(req: httpx.Request) -> httpx.Response:
        seen.append(unquote(str(req.url)))
        rows = [
            ["2026-12-17T09:15:00+05:30", 10, 12, 9, 11, 65, 1000],
            ["2026-12-16T15:44:00+05:30", 9, 11, 8, 10, 130, 900],
        ]
        return httpx.Response(200, json={"status": "success", "data": {"candles": rows}})

    rest = upstox_rest(handle)
    first, last = date(2026, 12, 16), date(2026, 12, 17)
    got = await rest.days("NSE_FO|58564", first, last)
    assert [(c.open, c.close, c.volume) for c in got] == [(9, 10, 130), (10, 11, 65)]
    await rest.days("NSE_FO|58564", first, last, expired_on=date(2026, 12, 22))
    await rest.close()
    base = "https://api.upstox.com"
    assert seen == [
        f"{base}/v3/historical-candle/NSE_FO|58564/minutes/1/2026-12-17/2026-12-16",
        f"{base}/v2/expired-instruments/historical-candle/NSE_FO|58564|22-12-2026"
        "/1minute/2026-12-17/2026-12-16",
    ]
