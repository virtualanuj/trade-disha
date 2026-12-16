"""MCX silver options in tests: the series, their keys and ticks."""

from __future__ import annotations

from datetime import date

from tradedisha.core.feed.provider import Tick
from tradedisha.core.instruments.models import Instrument
from tradedisha.testsupport.clock import ist_ms

FUT = "MCX_FO|SILVERMAR"  # the future SILVER's options are written on
DEC, JAN = date(2026, 12, 28), date(2027, 1, 25)
STRIKES = [float(s) for s in range(230_000, 251_000, 1_000)]  # 230k to 250k, 1,000 apart


def ist_ms_on(day: date, hh: int, mm: int) -> int:
    return ist_ms(day, hh, mm)


T0 = ist_ms_on(date(2026, 12, 20), 10, 0)


def option_key(side: str, strike: float, expiry: date = DEC) -> str:
    return f"MCX_FO|SILVER{expiry:%m%d}{strike:.0f}{side}"


def option_instruments(
    metal: str, expiry: date, underlying: str, strikes: list[float]
) -> list[Instrument]:
    return [
        Instrument(
            instrument_key=option_key(side, s, expiry)
            if metal == "SILVER"
            else f"MCX_FO|G{s:.0f}{side}",
            trading_symbol=f"{metal} {s:.0f} {side} {expiry:%d %b %y}".upper(),
            exchange="MCX",
            segment="MCX_FO",
            name=metal,
            instrument_type=side,
            expiry=expiry,
            strike=s,
            lot_size=30,
            tick_size=0.5,
            qty_multiplier=30.0,
            underlying_key=underlying,
        )
        for s in strikes
        for side in ("CE", "PE")
    ]


OPTIONS = option_instruments("SILVER", DEC, FUT, STRIKES) + option_instruments(
    "SILVER", JAN, FUT, STRIKES
)


def fut_tick(ts: int, ltp: float, k: str = FUT) -> Tick:
    return Tick(key=k, ts=ts, ltp=ltp)


def opt_tick(
    ts: int, side: str, strike: float, ltp: float, oi: int, iv: float | None = None
) -> Tick:
    return Tick(key=option_key(side, strike), ts=ts, ltp=ltp, oi=oi, iv=iv)


T0_DAY = date(2026, 12, 20)
