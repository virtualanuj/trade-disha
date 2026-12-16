"""A cTrader Open API server in tests, and the messages it sends."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

from tradedisha.ctrader.feed import stream as ctrader

NOW = 1_796_828_430_000  # a minute and 30 s
MINUTE = NOW - NOW % 60_000
GOLD_ID, SILVER_ID = 41, 42


def ct_message(kind: int, payload: dict[str, Any] | None = None) -> str:
    return json.dumps({"payloadType": kind, "payload": payload or {}})


def trendbar(minute_ms: int, low: int, d_open: int, d_high: int, d_close: int) -> dict[str, Any]:
    return {
        "utcTimestampInMinutes": minute_ms // 60_000,
        "low": low,
        "deltaOpen": d_open,
        "deltaHigh": d_high,
        "deltaClose": d_close,
        "volume": 7,
    }


class FakeServer:
    """Answers each request as cTrader would; then plays `events` and ends (or drops)."""

    def __init__(
        self,
        events: list[str] | None = None,
        *,
        accounts: list[dict[str, Any]] | None = None,
        errors: dict[int, dict[str, Any]] | None = None,
        drop: bool = False,
    ) -> None:
        self.sent: list[dict[str, Any]] = []
        self._replies: list[str] = []
        self._events = list(events or [])
        self._accounts = accounts or [{"ctidTraderAccountId": 9001, "isLive": False}]
        self._errors = errors or {}
        self._drop = drop
        self.closed = False

    async def send(self, message: str) -> None:
        m = json.loads(message)
        self.sent.append(m)
        kind, p = m["payloadType"], m["payload"]
        if kind in self._errors:
            self._replies.append(ct_message(ctrader.ERROR_RES, self._errors[kind]))
            return
        reply = {
            ctrader.APP_AUTH_REQ: lambda: ct_message(ctrader.APP_AUTH_RES),
            ctrader.ACCOUNTS_BY_TOKEN_REQ: lambda: ct_message(
                ctrader.ACCOUNTS_BY_TOKEN_RES,
                {"permissionScope": "SCOPE_VIEW", "ctidTraderAccount": self._accounts},
            ),
            ctrader.ACCOUNT_AUTH_REQ: lambda: ct_message(ctrader.ACCOUNT_AUTH_RES),
            ctrader.SYMBOLS_LIST_REQ: lambda: ct_message(
                ctrader.SYMBOLS_LIST_RES,
                {
                    "symbol": [
                        {"symbolId": 1, "symbolName": "EURUSD"},
                        {"symbolId": GOLD_ID, "symbolName": "XAUUSD"},
                        {"symbolId": SILVER_ID, "symbolName": "xagusd"},
                    ]
                },
            ),
            ctrader.GET_TRENDBARS_REQ: lambda: self._bars(p),
            ctrader.SUBSCRIBE_SPOTS_REQ: lambda: ct_message(ctrader.SUBSCRIBE_SPOTS_RES),
        }.get(kind)
        if reply is not None:
            # a heartbeat in between, which the client skips
            self._replies += [ct_message(ctrader.HEARTBEAT), reply()]

    def _bars(self, p: dict[str, Any]) -> str:
        if p["period"] == ctrader.M1:
            rows = [
                trendbar(MINUTE - 120_000, 260_000_000, 100, 300, 200),
                trendbar(MINUTE - 60_000, 260_100_000, 0, 50_000, 40_000),
                trendbar(MINUTE, 260_150_000, 0, 0, 0),  # forming: dropped
            ]
        else:
            rows = [
                trendbar(MINUTE - 86_400_000, 259_000_000, 0, 0, 990_000),  # yesterday: 2599.90
                trendbar(MINUTE, 260_000_000, 0, 0, 0),
            ]
        return ct_message(ctrader.GET_TRENDBARS_RES, {"trendbar": rows})

    async def recv(self) -> str:
        return self._replies.pop(0)

    async def close(self) -> None:
        self.closed = True

    def __aiter__(self) -> AsyncIterator[str]:
        return self._iter()

    async def _iter(self) -> AsyncIterator[str]:
        while self._events:
            yield self._events.pop(0)
        if self._drop:
            raise ConnectionError("dropped")


def spot_event(sid: int, *, bid: int | None = None, ask: int | None = None, **kw: int) -> str:
    p: dict[str, Any] = {"ctidTraderAccountId": 9001, "symbolId": sid, **kw}
    if bid is not None:
        p["bid"] = bid
    if ask is not None:
        p["ask"] = ask
    return ct_message(ctrader.SPOT_EVENT, p)
