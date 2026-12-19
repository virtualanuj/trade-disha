"""MCX futures as Upstox's instrument file and its full quote describe them (needs
`tradedisha.upstox`)."""

from __future__ import annotations

from datetime import date
from typing import Any

from tradedisha.testsupport.clock import ist_ms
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
