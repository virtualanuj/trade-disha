"""A stored NIFTY signal, as the outcome tracker and the signals API read one."""

from __future__ import annotations

from datetime import date

from tradedisha.core.engine.signal_common import Direction, Signal
from tradedisha.testsupport.clock import ist_ms

DAY = date(2026, 11, 12)
M = 60_000
OPT = "NSE_FO|1"


def at(h: int, m: int, s: int = 0) -> int:
    return ist_ms(DAY, h, m, s)


def make_signal(
    sid: str = "s1", *, fired: int | None = None, direction: Direction = "BUY_CE"
) -> Signal:
    ts = at(10, 0) if fired is None else fired
    return Signal(
        id=sid,
        index="NIFTY",
        minute_ts=ts - M,
        ts_fired=ts,
        direction=direction,
        instrument_key=OPT,
        trading_symbol="NIFTY 25000 CE",
        strike=25_000.0,
        expiry="2026-11-17",
        lot_size=75,
        entry_price=100.0,
        target_price=130.0,
        stop_price=85.0,
        target_basis="pct",
        target_points=None,
        stop_points=None,
        delta_used=None,
        bias=0.6,
        strength=60,
        breakdown_json="{}",
        expires_at=ts + 5 * M,
        status="active",
        status_ts=ts,
    )
