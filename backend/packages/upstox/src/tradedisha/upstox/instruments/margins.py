"""Upstox's daily lists of the shares it takes intraday orders in, and of those it lends on, with
the margin of each (spec §17.1). The files are public; a share not on one cannot be traded that
way."""

from __future__ import annotations

import asyncio
import gzip
import json
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import httpx

from tradedisha.upstox.instruments.master import download_once

_FOLDER = "https://assets.upstox.com/market-quote/instruments/exchange"
MARGINS_URL = f"{_FOLDER}/NSE_MIS.json.gz"
FUNDED_URL = f"{_FOLDER}/MTF.json.gz"

Parse = Callable[[Any], dict[str, float]]


def parse_margins(rows: Any) -> dict[str, float]:  # noqa: ANN401 -- the broker's JSON
    """The margin of an intraday order, % of its value, by instrument key. Raises ValueError
    for a file of another shape, or an empty one."""
    return _parse(rows, "intraday", lambda r: float(r["intraday_margin"] or 0))


def parse_funded(rows: Any) -> dict[str, float]:  # noqa: ANN401 -- the broker's JSON
    """The trader's own part of a purchase with borrowed money, % of its value, by instrument
    key. The broker calls it a leverage factor, but it is a percentage. Raises as above."""

    def own(r: Any) -> float:  # noqa: ANN401
        pct = float(r["mtf_bracket"] or 0) if r["mtf_enabled"] else 0.0
        return pct if pct < 100 else 0.0

    return _parse(rows, "margin funding", own)


def _parse(rows: Any, what: str, margin: Callable[[Any], float]) -> dict[str, float]:  # noqa: ANN401
    try:
        found = {str(r["instrument_key"]): margin(r) for r in rows}
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"the {what} list was not understood: {exc!r}") from exc
    out = {key: pct for key, pct in found.items() if pct > 0}
    if not out:
        raise ValueError(f"the {what} list is empty")
    return out


async def fetch_margins(
    data_dir: Path, day: date, transport: httpx.AsyncBaseTransport | None
) -> dict[str, float]:
    """The day's intraday list, downloaded once; earlier days' files go."""
    return await _fetch(MARGINS_URL, "intraday-margins-", parse_margins, data_dir, day, transport)


async def fetch_funded(
    data_dir: Path, day: date, transport: httpx.AsyncBaseTransport | None
) -> dict[str, float]:
    """The day's margin funding list, in the same way."""
    return await _fetch(FUNDED_URL, "funded-margins-", parse_funded, data_dir, day, transport)


async def _fetch(
    url: str,
    name: str,
    parse: Parse,
    data_dir: Path,
    day: date,
    transport: httpx.AsyncBaseTransport | None,
) -> dict[str, float]:
    path = data_dir / f"{name}{day.isoformat()}.json.gz"
    await download_once(url, path, transport)
    return await asyncio.to_thread(_read, path, name, parse)


def _read(path: Path, name: str, parse: Parse) -> dict[str, float]:
    for old in path.parent.glob(f"{name}*.json.gz"):
        if old != path:
            old.unlink(missing_ok=True)
    try:
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            return parse(json.load(fh))
    except (ValueError, OSError, EOFError):
        path.unlink(missing_ok=True)  # asked for again rather than trusted all day
        raise
