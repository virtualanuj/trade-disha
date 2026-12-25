"""Coinbase's public market data over REST: which gold and silver future is read, and
its recent 1-minute candles. No login and no key: only the public product paths are named.

The contracts are Coinbase Derivatives' dated futures (gold `GOL`, silver `SLR`), in
dollars per troy ounce. The product id `GOL-27JAN27-CDE` is the symbol `GOL-27JAN27` here.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from datetime import datetime

import httpx

from tradedisha.core.connections.sources import FuturesContract
from tradedisha.core.market.candles import MINUTE_MS, Candle

BASE_URL = "https://api.coinbase.com"
PRODUCTS_PATH = "/api/v3/brokerage/market/products"  # the public list, not an account's
VENUE = "cde"  # Coinbase Derivatives Exchange
VENUE_SUFFIX = "-CDE"
PAGE_MINUTES = 300  # the most candles one request gives
LOOKBACK_MINUTES = 60  # how far back a quiet start looks for the last trade
EXPIRY_MARGIN_MS = 86_400_000  # a contract in its last day is not started on
TIMEOUT_S = 15.0


def product_id(symbol: str) -> str:
    return f"{symbol}{VENUE_SUFFIX}"


def number(v: object) -> float | None:
    """Coinbase's numbers are strings; None for an absent, broken or non-positive one."""
    try:
        n = float(v) if isinstance(v, (str, int, float)) else 0.0
    except ValueError:
        return None
    return n if 0 < n < float("inf") else None


def utc_ms(v: object) -> int | None:
    """An ISO time with its zone, as epoch ms."""
    try:
        at = datetime.fromisoformat(v) if isinstance(v, str) else None
    except ValueError:
        return None
    return None if at is None or at.tzinfo is None else int(at.timestamp() * 1000)


def _contract(row: object, now_ms: int) -> tuple[str, float, int, FuturesContract] | None:
    """(root code, day volume, expiry, contract) of a dated contract with over a day to run."""
    d = row.get("future_product_details") if isinstance(row, dict) else None
    if not isinstance(row, dict) or not isinstance(d, dict):
        return None
    pid, expiry = str(row.get("product_id") or ""), utc_ms(d.get("contract_expiry"))
    if (
        d.get("venue") != VENUE
        or d.get("contract_expiry_type") != "EXPIRING"
        or not pid.endswith(VENUE_SUFFIX)
        or expiry is None
        or expiry <= now_ms + EXPIRY_MARGIN_MS
    ):
        return None
    contract = FuturesContract(
        pid.removesuffix(VENUE_SUFFIX),
        datetime.fromisoformat(str(d["contract_expiry"])).date(),
        number(d.get("settlement_price")),
    )
    return str(d.get("contract_code")), number(row.get("volume_24h")) or 0.0, expiry, contract


def front_contracts(
    rows: Iterable[object], codes: Mapping[str, str], now_ms: int
) -> dict[str, FuturesContract]:
    """Each metal's most traded contract over the last 24 hours (the nearer expiry when
    equal), so the choice rolls by itself as trading moves to the next one."""
    found = [c for r in rows if (c := _contract(r, now_ms)) is not None]
    out: dict[str, FuturesContract] = {}
    for name, code in codes.items():
        own = [c for c in found if c[0] == code]
        if own:
            out[name] = max(own, key=lambda c: (c[1], -c[2]))[3]
    return out


def parse_candles(key: str, rows: object) -> list[Candle]:
    """1-minute candles, oldest first (Coinbase sends the newest first), without their
    volume: the live minutes are made from quotes and have none."""
    out: list[Candle] = []
    for r in rows if isinstance(rows, list) else []:
        if not isinstance(r, dict) or (start := number(r.get("start"))) is None:
            continue
        o, h, lo, c = (number(r.get(k)) for k in ("open", "high", "low", "close"))
        if o is None or h is None or lo is None or c is None:
            continue
        out.append(Candle(key, int(start) * 1000, o, h, lo, c, 0))
    out.sort(key=lambda c: c.minute_ts)
    return out


def carried(candles: Sequence[Candle], end_ms: int) -> list[Candle]:
    """One candle a minute from the first to `end_ms`: Coinbase leaves out a minute with no
    trade, and the last price stands through it, as in the app's own candles."""
    out: list[Candle] = []
    for i, c in enumerate(candles):
        out.append(c)
        p, nxt = c.close, candles[i + 1].minute_ts if i + 1 < len(candles) else end_ms
        out += [
            replace(c, minute_ts=m, open=p, high=p, low=p)
            for m in range(c.minute_ts + MINUTE_MS, nxt, MINUTE_MS)
        ]
    return out


class CoinbaseRest:
    """The public endpoints. `transport` lets tests stand in for Coinbase."""

    def __init__(self, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport
        self._client: httpx.AsyncClient | None = None

    async def close(self) -> None:
        client, self._client = self._client, None
        if client is not None:
            await client.aclose()

    async def _get(self, path: str, params: Mapping[str, str | int]) -> dict[str, object]:
        if self._client is None:
            self._client = httpx.AsyncClient(
                base_url=BASE_URL, timeout=TIMEOUT_S, transport=self._transport
            )
        resp = await self._client.get(path, params=dict(params))
        resp.raise_for_status()
        body = resp.json()
        return body if isinstance(body, dict) else {}

    async def contracts(self, codes: Mapping[str, str], now_ms: int) -> dict[str, FuturesContract]:
        body = await self._get(PRODUCTS_PATH, {"product_type": "FUTURE", "limit": 500})
        rows = body.get("products")
        return front_contracts(rows if isinstance(rows, list) else [], codes, now_ms)

    async def minutes(self, symbol: str, key: str, start_ms: int, end_ms: int) -> list[Candle]:
        """Every minute from `start_ms` up to, not with, `end_ms`, oldest first; the ones
        before the first trade found are missing."""
        path = f"{PRODUCTS_PATH}/{product_id(symbol)}/candles"
        found: list[Candle] = []
        lo = start_ms - LOOKBACK_MINUTES * MINUTE_MS
        while lo < end_ms:
            hi = min(lo + PAGE_MINUTES * MINUTE_MS, end_ms)
            body = await self._get(
                path,
                {
                    "start": lo // 1000,
                    "end": hi // 1000 - 1,  # both ends are included
                    "granularity": "ONE_MINUTE",
                    "limit": PAGE_MINUTES,
                },
            )
            found += parse_candles(key, body.get("candles"))
            lo = hi
        return [c for c in carried(found, end_ms) if c.minute_ts >= start_ms]
