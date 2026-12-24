"""Upstox's daily list of the shares it takes intraday orders in, and the margin of each (spec
§17.1). The file is public; a share not on it has no intraday."""

from __future__ import annotations

import asyncio
import gzip
import json
from datetime import date
from pathlib import Path
from typing import Any

import httpx

from tradedisha.upstox.instruments.master import download_once

MARGINS_URL = "https://assets.upstox.com/market-quote/instruments/exchange/NSE_MIS.json.gz"
_NAME = "intraday-margins-"


def parse_margins(rows: Any) -> dict[str, float]:  # noqa: ANN401 -- the broker's JSON
    """The margin of an intraday order, % of its value, by instrument key. Raises ValueError
    for a file of another shape, or an empty one."""
    try:
        out = {
            str(r["instrument_key"]): float(r["intraday_margin"])
            for r in rows
            if r["intraday_margin"]
        }
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"the intraday list was not understood: {exc!r}") from exc
    if not out:
        raise ValueError("the intraday list is empty")
    return out


async def fetch_margins(
    data_dir: Path, day: date, transport: httpx.AsyncBaseTransport | None
) -> dict[str, float]:
    """The day's list, downloaded once; earlier days' files go."""
    path = data_dir / f"{_NAME}{day.isoformat()}.json.gz"
    await download_once(MARGINS_URL, path, transport)
    return await asyncio.to_thread(_read, path)


def _read(path: Path) -> dict[str, float]:
    for old in path.parent.glob(f"{_NAME}*.json.gz"):
        if old != path:
            old.unlink(missing_ok=True)
    try:
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            return parse_margins(json.load(fh))
    except (ValueError, OSError, EOFError):
        path.unlink(missing_ok=True)  # asked for again rather than trusted all day
        raise
