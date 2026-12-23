"""Upstox's FII and DII activity (`/v2/market/fii`, `/v2/market/dii`) as core's institution
days (spec §19.6).

Two things are not as Upstox documents them (checked on 23/12/2026): `from` is the last day
of the range, which holds the 30 trading days up to it, and amounts are in ₹ crore. DIIs have
figures for shares alone. History starts on 01/04/2026.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import httpx

from tradedisha.core.clock import ms_to_ist
from tradedisha.core.market.institutions import Dealt, InstitutionDay, Investor
from tradedisha.upstox.market.backfill import _bearer, _check

URLS: dict[Investor, str] = {
    "FII": "https://api.upstox.com/v2/market/fii",
    "DII": "https://api.upstox.com/v2/market/dii",
}
SEGMENTS: dict[str, Dealt] = {"NSE_FO|INDEX_FUTURES": "index_futures", "NSE_EQ|CASH": "cash"}
ASKED: dict[Investor, tuple[str, ...]] = {"FII": tuple(SEGMENTS), "DII": ("NSE_EQ|CASH",)}


async def fetch_institution_days(
    client: httpx.AsyncClient, token: str, first: date, last: date
) -> list[InstitutionDay]:
    """Both investors' days from `first` to `last`, a page at a time from the latest back."""
    out: list[InstitutionDay] = []
    for investor in ASKED:
        to = last
        while to >= first:
            page = await _page(client, token, investor, to)
            out += [d for d in page if first <= d.day <= last]
            oldest = min((d.day for d in page), default=None)
            if oldest is None or oldest > to:
                break  # history starts here
            to = oldest - timedelta(days=1)
    return out


async def _page(
    client: httpx.AsyncClient, token: str, investor: Investor, to: date
) -> list[InstitutionDay]:
    resp = await client.get(
        URLS[investor],
        params={"data_type": ",".join(ASKED[investor]), "interval": "1D", "from": to.isoformat()},
        headers=_bearer(token),
    )
    return parse_institution_days(investor, _check(resp, f"{investor} activity"))


def parse_institution_days(
    investor: Investor,
    data: Any,  # noqa: ANN401 -- the broker's JSON
) -> list[InstitutionDay]:
    """Raises ValueError for an answer of another shape, so no wrong figure is kept."""
    try:
        return [
            _day(investor, SEGMENTS[kind], row) for kind in ASKED[investor] for row in data[kind]
        ]
    except (KeyError, TypeError) as exc:
        raise ValueError(f"{investor} activity not understood: {exc!r}") from exc


def _day(investor: Investor, segment: Dealt, row: dict[str, Any]) -> InstitutionDay:
    """One row of Upstox's figures: rupees bought and sold for cash, contracts for futures and
    options, which also carry the positions held."""
    day = ms_to_ist(int(row["time_stamp"])).date()
    if segment == "cash":
        return InstitutionDay(
            day, investor, segment, float(row["buy_amount"]), float(row["sell_amount"])
        )
    return InstitutionDay(
        day,
        investor,
        segment,
        float(row["buy_contracts"]),
        float(row["sell_contracts"]),
        int(row["total_long_contracts"]),
        int(row["total_short_contracts"]),
    )
