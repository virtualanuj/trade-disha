"""Upstox's market holidays (`/v2/market/holidays`) as core's market days (spec §4.1). It
answers without a token, for the current year alone."""

from __future__ import annotations

from datetime import date
from typing import Any

import httpx

from tradedisha.core.clock import ms_to_ist
from tradedisha.core.market.days import BANKS, MCX, NSE, MarketDay

HOLIDAYS_URL = "https://api.upstox.com/v2/market/holidays"
BANK_HOLIDAY = "SETTLEMENT_HOLIDAY"  # NSE and MCX trade as usual


async def fetch_market_days(client: httpx.AsyncClient) -> list[MarketDay]:
    resp = await client.get(HOLIDAYS_URL, headers={"Accept": "application/json"})
    resp.raise_for_status()
    return parse_market_days(resp.json())


def parse_market_days(body: Any) -> list[MarketDay]:  # noqa: ANN401 -- the broker's JSON
    """NSE's and MCX's days; raises ValueError for an answer of another shape, so that half a
    list is never kept."""
    try:
        return [d for row in body["data"] for d in _days(row)]
    except (KeyError, TypeError) as exc:
        raise ValueError(f"market holidays not understood: {exc!r}") from exc


def _days(row: dict[str, Any]) -> list[MarketDay]:
    """One row of Upstox's list as each exchange's day: shut, or open at other hours. A bank
    holiday shuts neither, and only stops them settling."""
    day = date.fromisoformat(row["date"])
    note = str(row["description"])
    if row["holiday_type"] == BANK_HOLIDAY:
        return [MarketDay(BANKS, day, None, None, note)]
    hours = {o["exchange"]: o for o in row["open_exchanges"]}
    out = []
    for exchange in (NSE, MCX):
        if exchange in row["closed_exchanges"]:
            out.append(MarketDay(exchange, day, None, None, note))
        elif exchange in hours:
            o = hours[exchange]
            opens, closes = ms_to_ist(o["start_time"]).time(), ms_to_ist(o["end_time"]).time()
            out.append(MarketDay(exchange, day, opens, closes, note))
    return out
