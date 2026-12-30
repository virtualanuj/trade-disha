"""An expired expiry's contracts and their minutes with open interest (spec §17.5)."""

from __future__ import annotations

from datetime import date
from urllib.parse import unquote

import httpx
import pytest

from tradedisha.core.connections.sources import LoginNeededError
from tradedisha.testsupport.upstox import upstox_rest

EXPIRY = date(2026, 12, 8)
BASE = "https://api.upstox.com/v2/expired-instruments"


def _row(strike: float, side: str, token: int) -> dict[str, object]:
    return {
        "name": "NIFTY",
        "segment": "NSE_FO",
        "exchange": "NSE",
        "expiry": "2026-12-08",
        "instrument_key": f"NSE_FO|{token}|08-12-2026",
        "exchange_token": str(token),
        "trading_symbol": f"NIFTY {strike:.0f} {side} 08 DEC 26",
        "tick_size": 5,
        "lot_size": 65,
        "instrument_type": side,
        "underlying_symbol": "NIFTY",
        "strike_price": strike,
    }


async def test_an_expired_expirys_contracts_carry_their_live_keys() -> None:
    seen: list[str] = []

    def handle(req: httpx.Request) -> httpx.Response:
        seen.append(unquote(str(req.url)).replace("+", " "))
        rows = [_row(26_000, "CE", 101), _row(26_000, "PE", 102)]
        return httpx.Response(200, json={"status": "success", "data": rows})

    rest = upstox_rest(handle)
    got = await rest.expired_options("NSE_INDEX|Nifty 50", EXPIRY)
    await rest.close()
    assert [(i.instrument_key, i.strike, i.instrument_type) for i in got] == [
        ("NSE_FO|101", 26_000, "CE"),
        ("NSE_FO|102", 26_000, "PE"),
    ]
    assert {(i.name, i.expiry, i.lot_size) for i in got} == {("NIFTY", EXPIRY, 65)}
    assert seen == [
        f"{BASE}/option/contract?instrument_key=NSE_INDEX|Nifty 50&expiry_date=2026-12-08"
    ]


async def test_none_listed_is_an_empty_list() -> None:
    rest = upstox_rest(lambda _: httpx.Response(200, json={"status": "success", "data": None}))
    assert await rest.expired_options("NSE_INDEX|Nifty 50", EXPIRY) == []
    await rest.close()


async def test_an_expired_contracts_minutes_keep_their_open_interest() -> None:
    seen: list[str] = []

    def handle(req: httpx.Request) -> httpx.Response:
        seen.append(unquote(str(req.url)))
        rows = [
            ["2026-12-08T15:29:00+05:30", 10, 12, 9, 11, 65, 1000],
            ["2026-12-07T15:29:00+05:30", 9, 11, 8, 10, 130, 900],
        ]
        return httpx.Response(200, json={"status": "success", "data": {"candles": rows}})

    rest = upstox_rest(handle)
    got = await rest.expired_minutes("NSE_FO|101", EXPIRY, date(2026, 12, 7), EXPIRY)
    await rest.close()
    assert [(c.key, c.o, c.c, c.oi) for c in got] == [
        ("NSE_FO|101", 9, 10, 900),
        ("NSE_FO|101", 10, 11, 1000),
    ]
    assert seen == [f"{BASE}/historical-candle/NSE_FO|101|08-12-2026/1minute/2026-12-08/2026-12-07"]


async def test_a_refused_login_says_so() -> None:
    rest = upstox_rest(lambda _: httpx.Response(401, json={}))
    with pytest.raises(LoginNeededError):
        await rest.expired_options("NSE_INDEX|Nifty 50", EXPIRY)
    with pytest.raises(LoginNeededError):
        await rest.expired_minutes("NSE_FO|101", EXPIRY, EXPIRY, EXPIRY)
    await rest.close()
