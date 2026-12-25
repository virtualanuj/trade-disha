"""Three shares with a broker behind them (needs `tradedisha.shares` and `tradedisha.upstox`): a
session on the live feed that asks it, and one that replays their recorded day."""

from __future__ import annotations

import gzip
import json
from collections.abc import Callable
from datetime import date
from functools import partial
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import httpx

from tradedisha.core.clock import DrivenClock
from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.feed.provider import Tick
from tradedisha.core.market.session import Session
from tradedisha.testsupport.clock import ist_ms
from tradedisha.testsupport.session import make_session, record
from tradedisha.testsupport.upstox import upstox_rest
from tradedisha.upstox.instruments.master import master_path

DAY = date(2026, 12, 24)
at = partial(ist_ms, DAY)
RELIANCE, TCS, KCK = (f"NSE_EQ|INE{n}" for n in ("002A01018", "467B01029", "0J1D01014"))
BOOK = ((2_949.9, 120, 2_950.1, 80),)


def share_row(symbol: str, key: str, series: str = "EQ") -> dict[str, Any]:
    """The share's row in Upstox's NSE file."""
    return {
        "segment": "NSE_EQ",
        "name": symbol,
        "short_name": symbol.title(),
        "isin": key.split("|")[1],
        "instrument_type": series,
        "instrument_key": key,
        "lot_size": 1,
        "tick_size": 10.0,
        "trading_symbol": symbol,
    }


FUTURE = {
    "segment": "NSE_FO",
    "instrument_type": "FUT",
    "instrument_key": "NSE_FO|1",
    "trading_symbol": "RELIANCE FUT",
    "underlying_symbol": "RELIANCE",
    "expiry": ist_ms(date(2026, 12, 29), 23, 59),
    "lot_size": 500,
    "tick_size": 10.0,
}
RECORDS = [
    share_row("RELIANCE", RELIANCE),
    share_row("TCS", TCS),
    share_row("KCK", KCK, "SM"),
    FUTURE,
]


def _quote(key: str) -> dict[str, Any]:
    return {
        "instrument_token": key,
        "last_price": 2_945.0,
        "net_change": 5.0,
        "ohlc": {"open": 2_941.0, "high": 2_960.0, "low": 2_935.0, "close": 2_945.0},
        "lower_circuit_limit": 2_646.0,
        "upper_circuit_limit": 3_234.0,
    }


def share_broker(asked: list[str]) -> Callable[[httpx.Request], httpx.Response]:
    """Upstox's file, quotes and candles for the three shares."""

    def handle(req: httpx.Request) -> httpx.Response:
        path = unquote(str(req.url))
        asked.append(path)
        if "/market-quote/quotes" in path:
            keys = req.url.params["instrument_key"].split(",")
            return httpx.Response(200, json={"data": {k: _quote(k) for k in keys}})
        if "/intraday/" in path:
            rows = [
                [f"2026-12-24T09:{m}:00+05:30", 2_900 + m, 2_999, 2_900, 2_930 + m, 7, 0]
                for m in range(59, 14, -1)
            ]
            return httpx.Response(200, json={"data": {"candles": rows}})
        return httpx.Response(200, content=gzip.compress(json.dumps(RECORDS).encode()))

    return handle


def live_session(tmp_path: Path, *, app: str = "shares") -> tuple[Session, DrivenClock, list[str]]:
    """A session at 10:00:30 on `share_broker`, its clock, and the paths the broker is asked."""
    session, driven = make_session(tmp_path, at(10, 0, 30), feed_provider="upstox", app=app)
    asked: list[str] = []
    session.connections = {"upstox": upstox_rest(share_broker(asked), tmp_path)}
    return session, driven, asked


def publish_share(session: Session, driven: DrivenClock, key: str, ts: int, ltp: float) -> None:
    """One tick of a share, its book with it; the clock moves to it."""
    driven.set_ms(ts)
    session.tick_bus.publish(StampedTick(Tick(key=key, ts=ts, ltp=ltp, depth=BOOK), ts))


def recorded_session(tmp_path: Path, app: str, **settings: Any) -> Session:  # noqa: ANN401
    """A recorded day: RELIANCE's ticks beside the day's own instrument file."""
    with gzip.open(master_path(tmp_path, DAY), "wt", encoding="utf-8") as fh:
        json.dump(RECORDS, fh)
    session, _ = make_session(
        tmp_path, ist_ms(date(2026, 12, 28), 9), feed_provider="replay", app=app, **settings
    )
    ticks = [
        Tick(key=RELIANCE, ts=at(10, 0, s), ltp=2_950.0 + s, depth=BOOK) for s in range(0, 60, 10)
    ]
    record(session, [*ticks, Tick(key=RELIANCE, ts=at(10, 1, 1), ltp=3_000.0)], table="share_ticks")
    return session
