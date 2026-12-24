"""Daily candles, for a share's chart of days (spec §32.3)."""

from __future__ import annotations

from datetime import date
from urllib.parse import unquote

import httpx

from tradedisha.testsupport.clock import ist_ms
from tradedisha.testsupport.upstox import upstox_rest


async def test_daily_candles_come_oldest_first_each_at_its_days_midnight() -> None:
    seen: list[str] = []

    def handle(req: httpx.Request) -> httpx.Response:
        seen.append(unquote(str(req.url)))
        rows = [
            ["2026-12-23T00:00:00+05:30", 10, 12, 9, 11, 65, 0],
            ["2026-12-22T00:00:00+05:30", 9, 11, 8, 10, 130, 0],
        ]
        return httpx.Response(200, json={"status": "success", "data": {"candles": rows}})

    rest = upstox_rest(handle)
    got = await rest.daily("NSE_EQ|INE002A01018", date(2025, 12, 23), date(2026, 12, 23))
    await rest.close()

    assert [(c.minute_ts, c.open, c.close, c.volume) for c in got] == [
        (ist_ms(date(2026, 12, 22), 0), 9, 10, 130),
        (ist_ms(date(2026, 12, 23), 0), 10, 11, 65),
    ]
    assert seen == [
        "https://api.upstox.com/v3/historical-candle/NSE_EQ|INE002A01018"
        "/days/1/2026-12-23/2025-12-23"
    ]
