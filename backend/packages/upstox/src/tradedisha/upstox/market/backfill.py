"""What the app missed by starting after the market opened. Spec §5.3.

Two things are fetched from Upstox REST: today's 1-minute candles for spot and futures, so
EMA/VWAP/supertrend have history at once, and the option-chain snapshot, whose previous
close OI is the baseline for "OI change since open".
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping
from datetime import date, datetime, timedelta
from typing import Any
from urllib.parse import quote

import httpx

from tradedisha.core.connections.sources import OptionSnapshot
from tradedisha.core.feed.history import HistCandle
from tradedisha.core.instruments.models import Instrument
from tradedisha.core.market.candles import MINUTE_MS, Candle
from tradedisha.upstox.feed.history import EXPIRED_MINUTES, expired_key, parse_rows
from tradedisha.upstox.rest import bearer, data_of

log = logging.getLogger(__name__)

INTRADAY_URL = "https://api.upstox.com/v3/historical-candle/intraday/{key}/minutes/1"
CHAIN_URL = "https://api.upstox.com/v2/option/chain"
DAILY_URL = "https://api.upstox.com/v3/historical-candle/{key}/days/1/{to}/{frm}"
MINUTES_URL = "https://api.upstox.com/v3/historical-candle/{key}/minutes/1/{to}/{frm}"
EXPIRED_OPTIONS_URL = "https://api.upstox.com/v2/expired-instruments/option/contract"
YEAR_DAYS = 365


# -- candles ----------------------------------------------------------------------


def parse_candles(key: str, rows: Iterable[list[Any]], *, before_ms: int) -> list[Candle]:
    """Upstox rows `[iso time, o, h, l, c, volume, oi]` -> closed candles, oldest first.

    The minute still in progress (`>= before_ms`) is left for the live feed to build.
    """
    out: list[Candle] = []
    for row in rows:
        minute = int(datetime.fromisoformat(str(row[0])).timestamp() * 1000)
        minute -= minute % MINUTE_MS
        if minute >= before_ms:
            continue
        out.append(
            Candle(
                key,
                minute,
                float(row[1]),
                float(row[2]),
                float(row[3]),
                float(row[4]),
                int(row[5] or 0),
            )
        )
    out.sort(key=lambda c: c.minute_ts)
    return out


async def fetch_intraday_candles(
    client: httpx.AsyncClient, token: str, key: str, *, before_ms: int
) -> list[Candle]:
    url = INTRADAY_URL.format(key=quote(key, safe=""))
    data = data_of(await client.get(url, headers=bearer(token)), "candle request")
    return parse_candles(key, (data or {}).get("candles") or [], before_ms=before_ms)


async def fetch_day_candles(
    client: httpx.AsyncClient, token: str, key: str, day: date
) -> list[Candle]:
    """A past day's 1-minute candles (the whole calendar day, IST), oldest first."""
    return await fetch_days_candles(client, token, key, day, day)


async def fetch_days_candles(
    client: httpx.AsyncClient,
    token: str,
    key: str,
    first: date,
    last: date,
    *,
    expired_on: date | None = None,
) -> list[Candle]:
    """The 1-minute candles of past days, oldest first. An expired contract's come from the
    expired-instruments API, whose keys carry the expiry."""
    template, asked = MINUTES_URL, key
    if expired_on is not None:
        template, asked = EXPIRED_MINUTES, expired_key(key, expired_on)
    url = template.format(key=quote(asked, safe=""), to=last.isoformat(), frm=first.isoformat())
    data = data_of(await client.get(url, headers=bearer(token)), "candle request")
    return parse_candles(key, (data or {}).get("candles") or [], before_ms=2**62)


async def fetch_daily_candles(
    client: httpx.AsyncClient, token: str, key: str, first: date, last: date
) -> list[Candle]:
    """One candle per trading day, oldest first, each at its day's midnight (IST)."""
    url = DAILY_URL.format(key=quote(key, safe=""), to=last.isoformat(), frm=first.isoformat())
    data = data_of(await client.get(url, headers=bearer(token)), "daily candle request")
    return parse_candles(key, (data or {}).get("candles") or [], before_ms=2**62)


def parse_range(
    rows: Iterable[list[Any]], *, traded_only: bool = False
) -> tuple[float, float] | None:
    """(highest high, lowest low) over daily candle rows `[time, o, h, l, c, volume, ...]`.

    `traded_only` skips days with no volume. A future's untraded days early in its life
    carry placeholder prices (an MCX gold contract showed 2,47,917 on such a day); an index
    has no volume at all, so it must not use this.
    """
    highs: list[float] = []
    lows: list[float] = []
    for row in rows:
        high, low = float(row[2]), float(row[3])
        if traded_only and not (len(row) > 5 and row[5]):
            continue
        if high > 0 and low > 0:
            highs.append(high)
            lows.append(low)
    return (max(highs), min(lows)) if highs else None


async def fetch_52w_range(
    client: httpx.AsyncClient, token: str, key: str, today: date, *, traded_only: bool = False
) -> tuple[float, float] | None:
    """The 52-week high and low up to yesterday, from a year of daily candles."""
    url = DAILY_URL.format(
        key=quote(key, safe=""),
        to=(today - timedelta(days=1)).isoformat(),
        frm=(today - timedelta(days=YEAR_DAYS)).isoformat(),
    )
    data = data_of(await client.get(url, headers=bearer(token)), "daily candle request")
    return parse_range((data or {}).get("candles") or [], traded_only=traded_only)


# -- option chain -----------------------------------------------------------------


def _side(leg: Mapping[str, Any] | None) -> OptionSnapshot | None:
    """One call or put leg of a chain row; None when the strike has no contract on that side.

    A missing or negative OI reads as None, never 0, so it cannot become a baseline.
    """
    if not leg or not leg.get("instrument_key"):
        return None
    md = leg.get("market_data") or {}

    def whole(name: str) -> int | None:
        v = md.get(name)
        return int(v) if isinstance(v, int | float) and v >= 0 else None

    return OptionSnapshot(str(leg["instrument_key"]), whole("oi"), whole("prev_oi"))


def parse_chain(rows: Iterable[Mapping[str, Any]]) -> dict[str, OptionSnapshot]:
    """Upstox option-chain rows (one per strike) -> every leg's OI, by instrument key."""
    out: dict[str, OptionSnapshot] = {}
    for row in rows:
        for name in ("call_options", "put_options"):
            snap = _side(row.get(name))
            if snap is not None:
                out[snap.key] = snap
    return out


async def fetch_option_chain(
    client: httpx.AsyncClient, token: str, underlying_key: str, expiry: date
) -> dict[str, OptionSnapshot]:
    """The whole chain for one expiry. Raises `LoginNeededError` on a 401."""
    resp = await client.get(
        CHAIN_URL,
        params={"instrument_key": underlying_key, "expiry_date": expiry.isoformat()},
        headers=bearer(token),
    )
    return parse_chain(data_of(resp, "option-chain request") or [])


# -- an expiry that has passed (spec §17.5) -------------------------------------------


def parse_expired_option(row: Mapping[str, Any]) -> Instrument:
    """One contract of an expired expiry, under the key it had while listed: Upstox gives
    `NSE_FO|42755|08-12-2026`, whose last part is the expiry."""
    segment, token, *_ = str(row["instrument_key"]).split("|")
    return Instrument(
        instrument_key=f"{segment}|{token}",
        trading_symbol=str(row["trading_symbol"]),
        exchange=str(row["exchange"]),
        segment=segment,
        name=str(row.get("underlying_symbol") or row["name"]),
        instrument_type="CE" if row["instrument_type"] == "CE" else "PE",
        expiry=date.fromisoformat(str(row["expiry"])),
        strike=float(row["strike_price"]),
        lot_size=int(row["lot_size"]),
        tick_size=float(row["tick_size"]) / 100,
    )


async def fetch_expired_options(
    client: httpx.AsyncClient, token: str, underlying_key: str, expiry: date
) -> list[Instrument]:
    resp = await client.get(
        EXPIRED_OPTIONS_URL,
        params={"instrument_key": underlying_key, "expiry_date": expiry.isoformat()},
        headers=bearer(token),
    )
    return [parse_expired_option(r) for r in data_of(resp, "expired contracts request") or []]


async def fetch_expired_minutes(
    client: httpx.AsyncClient, token: str, key: str, expiry: date, first: date, last: date
) -> list[HistCandle]:
    """As `fetch_days_candles` for an expired contract, but with the open interest."""
    url = EXPIRED_MINUTES.format(
        key=quote(expired_key(key, expiry), safe=""), to=last.isoformat(), frm=first.isoformat()
    )
    data = data_of(await client.get(url, headers=bearer(token)), "candle request")
    return parse_rows(key, (data or {}).get("candles") or [])
