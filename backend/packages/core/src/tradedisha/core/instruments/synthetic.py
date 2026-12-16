"""Building blocks for the generated instrument masters (the synthetic feed and tests).

Each market's synthetic master (nse, macro, bullion) is made from these, so a contract
two masters list (the MCX gold and silver futures, in macro and bullion) gets the same
key in both. Symbols follow the broker's: `GOLD FUT 05 FEB 27`, `GOLD 127000 CE 29 JAN 27`.
Nothing here models an exchange's calendar exactly: it only has to give a plausible near
and next month after any day.
"""

from __future__ import annotations

from calendar import monthrange
from collections.abc import Collection, Iterator
from datetime import date, timedelta

from tradedisha.core.instruments.models import Instrument, InstrumentType

EXCHANGE = {"MCX_FO": "MCX", "NCD_FO": "NSE"}


def next_weekdays(start: date, weekday: int, count: int) -> list[date]:
    """`count` dates on or after `start` falling on `weekday` (Mon=0)."""
    first = start + timedelta(days=(weekday - start.weekday()) % 7)
    return [first + timedelta(weeks=i) for i in range(count)]


def last_weekday_of_month(year: int, month: int, weekday: int) -> date:
    last = date(year, month, monthrange(year, month)[1])
    return last - timedelta(days=(last.weekday() - weekday) % 7)


def last_business_day(year: int, month: int) -> date:
    """The month's last Monday-to-Friday."""
    last = date(year, month, monthrange(year, month)[1])
    return last - timedelta(days=max(0, last.weekday() - 4))


def _months(start: date, months: Collection[int] | None) -> Iterator[tuple[int, int]]:
    """(year, month) from `start`'s month on, only `months` when given."""
    y, m = start.year, start.month
    while True:
        if months is None or m in months:
            yield y, m
        m += 1
        if m > 12:
            m, y = 1, y + 1


def monthly_expiries(start: date, weekday: int, count: int) -> list[date]:
    """Last `weekday` of each month, on or after `start`, for `count` months."""
    out: list[date] = []
    for y, m in _months(start, None):
        d = last_weekday_of_month(y, m, weekday)
        if d >= start:
            out.append(d)
        if len(out) == count:
            return out
    raise AssertionError("unreachable")


def day_of_month_expiries(
    start: date, day: int, count: int, months: Collection[int] | None = None
) -> list[date]:
    """The `day`th of each month (of `months`, when given) after `start`, `count` of them;
    0 means the month's last business day."""
    out: list[date] = []
    for y, m in _months(start, months):
        d = last_business_day(y, m) if day == 0 else date(y, m, min(day, monthrange(y, m)[1]))
        if d > start:
            out.append(d)
        if len(out) == count:
            return out
    raise AssertionError("unreachable")


def future_symbol(name: str, expiry: date) -> str:
    return f"{name} FUT {expiry:%d %b %y}".upper()


def option_symbol(name: str, strike: float, kind: str, expiry: date) -> str:
    return f"{name} {int(strike)} {kind} {expiry:%d %b %y}".upper()


def exchange_future(
    segment: str, name: str, expiry: date, *, lot: int, multiplier: float, tick: float
) -> Instrument:
    """A future of `segment` (MCX_FO, NCD_FO) keyed by its symbol."""
    sym = future_symbol(name, expiry)
    return Instrument(
        instrument_key=f"{segment}|{sym}",
        trading_symbol=sym,
        exchange=EXCHANGE[segment],
        segment=segment,
        name=name,
        instrument_type="FUT",
        expiry=expiry,
        strike=None,
        lot_size=lot,
        tick_size=tick,
        qty_multiplier=multiplier,
    )


def exchange_option(
    future: Instrument,
    strike: float,
    kind: InstrumentType,
    expiry: date,
    *,
    lot: int,
    multiplier: float,
    tick: float,
) -> Instrument:
    """An option written on `future`, on the same exchange."""
    sym = option_symbol(future.name, strike, kind, expiry)
    return Instrument(
        instrument_key=f"{future.segment}|{sym}",
        trading_symbol=sym,
        exchange=future.exchange,
        segment=future.segment,
        name=future.name,
        instrument_type=kind,
        expiry=expiry,
        strike=strike,
        lot_size=lot,
        tick_size=tick,
        qty_multiplier=multiplier,
        underlying_key=future.instrument_key,
    )
