"""Coinbase's public market data in tests: its product list, its candles and its socket,
as measured on 23/12/2026."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from typing import Any

import httpx

NOW = int(datetime(2026, 12, 23, 6, 30, 30, tzinfo=UTC).timestamp() * 1000)
MINUTE = NOW - NOW % 60_000


def product(
    code: str,
    day: str,
    expiry: str,
    volume: str,
    *,
    settlement: str = "3607.5",
    kind: str = "EXPIRING",
    venue: str = "cde",
) -> dict[str, Any]:
    """One row of the futures list: `product("GOL", "27JAN27", "2027-01-27T18:30:00Z", "15992")`."""
    return {
        "product_id": f"{code}-{day}-CDE",
        "price": "3604.5",
        "volume_24h": volume,
        "future_product_details": {
            "venue": venue,
            "contract_code": code,
            "contract_expiry": expiry,
            "contract_expiry_type": kind,
            "settlement_price": settlement,
        },
    }


PRODUCTS = [
    product("BIT", "29JAN27", "2027-01-29T16:00:00Z", "99999"),
    product("GOL", "29MAR27", "2027-03-29T17:30:00Z", "40"),
    product("GOL", "27JAN27", "2027-01-27T18:30:00Z", "15992"),
    product("SLR", "24FEB27", "2027-02-24T18:30:00Z", "10274", settlement="41.86"),
    product("SLR", "28APR27", "2027-04-28T17:30:00Z", "8"),
]


def candle(minute_ms: int, close: float) -> dict[str, str]:
    c = str(close)
    row = {"low": c, "high": c, "open": c, "close": c, "volume": "3"}
    return {"start": str(minute_ms // 1000), **row}


class Rest:
    """Coinbase's REST behind an httpx transport: every request is kept in `asked`."""

    def __init__(
        self,
        products: list[dict[str, Any]] | None = None,
        candles: list[dict[str, str]] | None = None,
    ) -> None:
        self.products = PRODUCTS if products is None else products
        self.candles = candles or []
        self.failing = False
        self.asked: list[httpx.URL] = []

    def _answer(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(request.url)
        if self.failing:
            return httpx.Response(503)
        if request.url.path.endswith("/candles"):
            lo, hi = (int(request.url.params[k]) for k in ("start", "end"))
            rows = [c for c in self.candles if lo <= int(c["start"]) <= hi]
            return httpx.Response(200, json={"candles": rows[::-1]})  # newest first
        return httpx.Response(200, json={"products": self.products})

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self._answer)


def ticker(
    symbol: str, bid: str, ask: str, *, last: str = "3604.5", at: str = "06:30:31.727783152"
) -> str:
    """A `ticker` message for one contract (`GOL-27JAN27`), its time on 23/12/2026 UTC."""
    row = {
        "type": "ticker",
        "product_id": f"{symbol}-CDE",
        "price": last,
        "best_bid": bid,
        "best_ask": ask,
    }
    return json.dumps(
        {
            "channel": "ticker",
            "timestamp": f"2026-12-23T{at}Z",
            "sequence_num": 0,
            "events": [{"type": "update", "tickers": [row]}],
        }
    )


HEARTBEAT = json.dumps({"channel": "heartbeats", "events": [{"heartbeat_counter": 1}]})


class FakeSocket:
    """Plays `messages`; then drops, or with `hold` stays open and silent."""

    def __init__(self, messages: list[str] | None = None, *, hold: bool = False) -> None:
        self.sent: list[dict[str, Any]] = []
        self.closed = False
        self._messages = list(messages or [])
        self._hold = hold

    async def send(self, message: str) -> None:
        self.sent.append(json.loads(message))

    async def recv(self) -> str:
        if self._messages:
            return self._messages.pop(0)
        if self._hold:
            await asyncio.Event().wait()
        raise ConnectionError("dropped")

    async def close(self) -> None:
        self.closed = True
