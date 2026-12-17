"""MCX futures as the instrument file and a full quote describe them, and an app with a
bullion tracker attached."""

from __future__ import annotations

from datetime import date
from typing import Any

from fastapi.testclient import TestClient

from tradedisha.bullion.market.tracker import BullionContract, BullionTracker
from tradedisha.core.app_state import AppState
from tradedisha.core.connections import Quote
from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.feed.provider import Tick
from tradedisha.core.instruments.months import resolve_commodity_months
from tradedisha.core.market.candles import Candle
from tradedisha.testsupport.app import app_state
from tradedisha.testsupport.bullion import bullion_of
from tradedisha.testsupport.clock import ist_ms
from tradedisha.upstox.feed.client import parse_full_quote
from tradedisha.upstox.instruments.master import parse_commodities

TODAY = date(2026, 11, 16)


def expiry_ms(d: date) -> int:
    return ist_ms(d, 23, 59, 59)


def fut_record(underlying: str, name: str, expiry: date, token: int) -> dict[str, Any]:
    """Shaped like the real MCX.json.gz records (checked on 2026-11-16)."""
    return {
        "segment": "MCX_FO",
        "name": name,
        "exchange": "MCX",
        "expiry": expiry_ms(expiry),
        "instrument_type": "FUT",
        "asset_symbol": underlying,
        "underlying_symbol": underlying,
        "instrument_key": f"MCX_FO|{token}",
        "lot_size": 1,
        "tick_size": 100.0,
        "trading_symbol": f"{underlying} FUT {expiry:%d %b %y}".upper(),
        "strike_price": 0.0,
    }


def mcx_records() -> list[dict[str, Any]]:
    return [
        fut_record("GOLD", "GOLD", date(2026, 12, 4), 495213),
        fut_record("GOLD", "GOLD", date(2027, 2, 5), 559933),
        fut_record("GOLD", "GOLD", date(2027, 4, 5), 569424),
        fut_record("GOLDM", "GOLD", date(2026, 12, 4), 575011),  # a mini: same `name`, not wanted
        fut_record("GOLDM", "GOLD", date(2027, 1, 5), 575012),
        fut_record("GOLDPETAL", "GOLD", date(2026, 11, 30), 574841),
        fut_record("SILVER", "SILVER", date(2026, 12, 4), 495214),
        fut_record("SILVER", "SILVER", date(2027, 3, 5), 564619),
        fut_record("SILVERM", "SILVER", date(2026, 11, 30), 483080),
        {**fut_record("GOLD", "GOLD", date(2026, 12, 4), 1), "instrument_type": "CE"},
    ]


def mcx_master() -> list[Any]:
    return parse_commodities(mcx_records(), ["GOLD", "SILVER"])


# Upstox's answer for GOLD on 2026-11-16 (depth left out).
REAL_QUOTE: dict[str, Any] = {
    "ohlc": {"open": 135853.0, "high": 136055.0, "low": 134385.0, "close": 134914.0},
    "timestamp": "2026-11-16T14:53:59.574+05:30",
    "instrument_token": "MCX_FO|495213",
    "symbol": "GOLD26DECFUT",
    "last_price": 134914.0,
    "volume": 5040,
    "average_price": 135142.9,
    "oi": 15627.0,
    "net_change": -1791.0,
    "total_buy_quantity": 237.0,
    "total_sell_quantity": 153.0,
    "lower_circuit_limit": 132604.0,
    "upper_circuit_limit": 140806.0,
    "last_trade_time": "1794820957000",
    "oi_day_high": 0.0,
    "oi_day_low": 0.0,
}


def bullion_contract(metal: str, quote: Quote | None = None) -> BullionContract:
    months = resolve_commodity_months(mcx_master(), metal, TODAY)
    assert months is not None
    return BullionContract(metal, months[0], months[1], quote=quote)


def quoted_tracker(closed: list[tuple[str, Candle]] | None = None) -> BullionTracker:
    contracts = {
        "GOLD": bullion_contract("GOLD", parse_full_quote(REAL_QUOTE)),
        "SILVER": bullion_contract("SILVER"),
    }
    sink = closed if closed is not None else []
    return BullionTracker(contracts, on_candle=lambda m, c: sink.append((m, c)))


def stamped(key: str, ts: int, ltp: float, **kw: Any) -> StampedTick:  # noqa: ANN401
    return StampedTick(Tick(key=key, ts=ts, ltp=ltp, **kw), ts)


def with_bullion(client: TestClient) -> tuple[AppState, BullionTracker]:
    td = app_state(client)
    tracker = BullionTracker(
        {"GOLD": bullion_contract("GOLD"), "SILVER": bullion_contract("SILVER")},
        on_candle=bullion_of(td.session).on_candle,
    )
    bullion_of(td.session).tracker = tracker
    td.session.tick_bus.subscribe(tracker.on_tick)
    return td, tracker
