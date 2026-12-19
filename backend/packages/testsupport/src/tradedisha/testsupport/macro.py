"""The macro markets in tests (needs `tradedisha.macro` and `tradedisha.upstox`): currency
futures and MCX crude, a tracker fed with them, and the macro part of a running app."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from tradedisha.core.clock import IST, ist_to_ms
from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.feed.provider import Tick
from tradedisha.core.instruments.models import Instrument
from tradedisha.core.market.candles import MINUTE_MS
from tradedisha.core.market.session import Session
from tradedisha.macro.market.part import MacroMarket
from tradedisha.macro.market.tracker import (
    MacroTracker,
    macro_contracts_from,
)
from tradedisha.testsupport.clock import ist_ms
from tradedisha.upstox.instruments.master import parse_commodities, parse_currency_futures

TODAY = date(2026, 11, 18)


def expiry_ms(d: date) -> int:
    return ist_ms(d, 12, 30)


def _ccy_record(underlying: str, expiry: date, token: int, kind: str = "FUT") -> dict[str, Any]:
    """Shaped like the real NSE.json.gz NCD_FO records (checked on 2026-11-18)."""
    return {
        "segment": "NCD_FO",
        "name": underlying,
        "exchange": "NSE",
        "expiry": expiry_ms(expiry),
        "instrument_type": kind,
        "underlying_symbol": underlying,
        "instrument_key": f"NCD_FO|{token}",
        "lot_size": 1,
        "tick_size": 0.25,
        "trading_symbol": f"{underlying} FUT {expiry:%d %b %y}".upper(),
    }


def crude_record(expiry: date, token: int, underlying: str = "CRUDEOIL") -> dict[str, Any]:
    return {
        "segment": "MCX_FO",
        "name": "CRUDE OIL",
        "exchange": "MCX",
        "expiry": expiry_ms(expiry),
        "instrument_type": "FUT",
        "underlying_symbol": underlying,
        "instrument_key": f"MCX_FO|{token}",
        "lot_size": 100,
        "tick_size": 100.0,
        "trading_symbol": f"{underlying} FUT {expiry:%d %b %y}".upper(),
    }


NSE_RECORDS = [
    _ccy_record("USDINR", date(2026, 11, 26), 1),
    _ccy_record("USDINR", date(2026, 12, 29), 2),
    _ccy_record("EURINR", date(2026, 11, 26), 3),
    _ccy_record("GBPINR", date(2026, 11, 26), 4),
    _ccy_record("JPYINR", date(2026, 11, 26), 5),
    _ccy_record("USDINR", date(2026, 11, 26), 6, kind="CE"),  # an option: not wanted
    {**_ccy_record("USDINR", date(2026, 11, 26), 7), "segment": "BCD_FO"},  # another exchange
    {**_ccy_record("USDINR", date(2026, 11, 20), 8), "weekly": True},  # weekly: does not trade
]
_MCX_RECORDS = [
    crude_record(date(2026, 11, 18), 10),  # expires today: rolls to the next
    crude_record(date(2026, 12, 17), 11),
    crude_record(date(2026, 11, 18), 12, "CRUDEOILM"),
]


def macro_contracts() -> dict[str, Instrument]:
    return macro_contracts_from(
        parse_currency_futures(NSE_RECORDS, ["USDINR", "EURINR", "GBPINR", "JPYINR"]),
        parse_commodities(_MCX_RECORDS, ["CRUDEOIL"]),
        TODAY,
    )


T0 = ist_to_ms(datetime(2026, 11, 18, 10, 0, tzinfo=IST))


def macro_tick(key: str, minute: int, ltp: float, sec: int = 30) -> StampedTick:
    t = Tick(key=key, ts=T0 + minute * MINUTE_MS + sec * 1000, ltp=ltp)
    return StampedTick(t, t.ts)


def fed_macro_tracker(prices: dict[str, list[float]]) -> MacroTracker:
    """A tracker that has seen one tick a minute of each named contract."""
    tracker = MacroTracker(macro_contracts())
    for name, series in prices.items():
        key = tracker.contracts[name].instrument_key
        for m, p in enumerate(series):
            tracker.on_tick(macro_tick(key, m, p))
    return tracker


def macro_of(session: Session) -> MacroMarket:
    """A session's macro market, which the test's app must have."""
    part = MacroMarket.of(session)
    assert part is not None, "the app has no macro market"
    return part
