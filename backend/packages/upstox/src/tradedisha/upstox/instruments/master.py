"""The real instrument master: Upstox's daily files of what is tradable (spec §5.1, §6.6).

The file is public (no login). It is downloaded once per day into the data folder and kept,
so a recorded session can later be replayed against the instruments of its own day.
"""

from __future__ import annotations

import asyncio
import gzip
import json
from collections.abc import Iterable, Mapping
from datetime import date
from pathlib import Path
from typing import Any, cast

import httpx

from tradedisha.core.clock import ms_to_ist
from tradedisha.core.instruments.models import Instrument, InstrumentType
from tradedisha.nse.instruments.resolve import INDEX_SPOT_NAMES

MASTER_URL = "https://assets.upstox.com/market-quote/instruments/exchange/NSE.json.gz"
MCX_MASTER_URL = "https://assets.upstox.com/market-quote/instruments/exchange/MCX.json.gz"
PAISE = 100.0  # the master quotes tick size in paise


def master_path(data_dir: Path, day: date) -> Path:
    return data_dir / f"instruments-{day.isoformat()}.json.gz"


def mcx_master_path(data_dir: Path, day: date) -> Path:
    return data_dir / f"mcx-instruments-{day.isoformat()}.json.gz"


def parse_master(records: Iterable[Mapping[str, Any]], indices: Iterable[str]) -> list[Instrument]:
    """Keep the spot index plus the futures and options of each wanted index."""
    wanted = set(indices)
    spot_names = {INDEX_SPOT_NAMES.get(i, i) for i in wanted}
    out: list[Instrument] = []
    for r in records:
        segment = r.get("segment")
        kind = r.get("instrument_type")
        if segment == "NSE_INDEX" and kind == "INDEX" and r.get("name") in spot_names:
            out.append(
                Instrument(
                    instrument_key=str(r["instrument_key"]),
                    trading_symbol=str(r.get("trading_symbol", r["name"])),
                    exchange="NSE",
                    segment="NSE_INDEX",
                    name=str(r["name"]),
                    instrument_type="INDEX",
                    expiry=None,
                    strike=None,
                    lot_size=1,
                    tick_size=0.05,
                )
            )
        elif (
            segment == "NSE_FO"
            and kind in ("FUT", "CE", "PE")
            and r.get("underlying_symbol") in wanted
            and r.get("expiry")
        ):
            out.append(
                Instrument(
                    instrument_key=str(r["instrument_key"]),
                    trading_symbol=str(r["trading_symbol"]),
                    exchange="NSE",
                    segment="NSE_FO",
                    name=str(r["underlying_symbol"]),
                    instrument_type=cast(InstrumentType, kind),
                    expiry=ms_to_ist(int(r["expiry"])).date(),
                    strike=None if kind == "FUT" else float(r["strike_price"]),
                    lot_size=int(r["lot_size"]),
                    tick_size=float(r.get("tick_size", 5.0)) / PAISE,
                )
            )
    return out


def read_master(path: Path, indices: Iterable[str]) -> list[Instrument]:
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        return parse_master(json.load(fh), indices)


def parse_commodities(
    records: Iterable[Mapping[str, Any]], names: Iterable[str]
) -> list[Instrument]:
    """The MCX futures of each wanted commodity (spec §6.6).

    Matched on `underlying_symbol`: `name` is GOLD for every gold contract, minis and
    petals included.
    """
    wanted = set(names)
    return [
        Instrument(
            instrument_key=str(r["instrument_key"]),
            trading_symbol=str(r["trading_symbol"]),
            exchange="MCX",
            segment="MCX_FO",
            name=str(r["underlying_symbol"]),
            instrument_type="FUT",
            expiry=ms_to_ist(int(r["expiry"])).date(),
            strike=None,
            lot_size=int(r["lot_size"]),
            tick_size=float(r.get("tick_size", 100.0)) / PAISE,
            qty_multiplier=float(r.get("qty_multiplier") or r["lot_size"]),
        )
        for r in records
        if r.get("segment") == "MCX_FO"
        and r.get("instrument_type") == "FUT"
        and r.get("underlying_symbol") in wanted
        and r.get("expiry")
        and not r.get("weekly")
    ]


def parse_commodity_options(
    records: Iterable[Mapping[str, Any]], names: Iterable[str]
) -> list[Instrument]:
    """The MCX options on each wanted commodity's futures (E53).

    Matched on `underlying_symbol`, like the futures. Each keeps the future it is written
    on (`underlying_key`): a series can be on a later future than the near month. Weekly
    rows are left out, as for the futures.
    """
    wanted = set(names)
    return [
        Instrument(
            instrument_key=str(r["instrument_key"]),
            trading_symbol=str(r["trading_symbol"]),
            exchange="MCX",
            segment="MCX_FO",
            name=str(r["underlying_symbol"]),
            instrument_type=cast(InstrumentType, r["instrument_type"]),
            expiry=ms_to_ist(int(r["expiry"])).date(),
            strike=float(r["strike_price"]),
            lot_size=int(r["lot_size"]),
            tick_size=float(r.get("tick_size", 100.0)) / PAISE,
            qty_multiplier=float(r.get("qty_multiplier") or r["lot_size"]),
            underlying_key=str(r["underlying_key"]),
        )
        for r in records
        if r.get("segment") == "MCX_FO"
        and r.get("instrument_type") in ("CE", "PE")
        and r.get("underlying_symbol") in wanted
        and r.get("expiry")
        and r.get("strike_price")
        and r.get("underlying_key")
        and not r.get("weekly")
    ]


def parse_currency_futures(
    records: Iterable[Mapping[str, Any]], names: Iterable[str]
) -> list[Instrument]:
    """NSE monthly currency futures (`NCD_FO`) of each wanted pair, e.g. USDINR (spec §6.8).

    Weekly futures (`weekly: true`) are skipped: they do not trade, and being nearer to
    expiry they would otherwise be picked as the near month and leave the macro group with
    no price.
    """
    wanted = set(names)
    return [
        Instrument(
            instrument_key=str(r["instrument_key"]),
            trading_symbol=str(r["trading_symbol"]),
            exchange="NSE",
            segment="NCD_FO",
            name=str(r["underlying_symbol"]),
            instrument_type="FUT",
            expiry=ms_to_ist(int(r["expiry"])).date(),
            strike=None,
            lot_size=int(r["lot_size"]),
            tick_size=float(r.get("tick_size", 0.25)) / PAISE,
        )
        for r in records
        if r.get("segment") == "NCD_FO"
        and r.get("instrument_type") == "FUT"
        and r.get("underlying_symbol") in wanted
        and r.get("expiry")
        and not r.get("weekly")
    ]


def read_currency_futures(path: Path, names: Iterable[str]) -> list[Instrument]:
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        return parse_currency_futures(json.load(fh), names)


def read_commodities(path: Path, names: Iterable[str]) -> list[Instrument]:
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        return parse_commodities(json.load(fh), names)


def read_commodity_options(path: Path, names: Iterable[str]) -> list[Instrument]:
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        return parse_commodity_options(json.load(fh), names)


async def _download_once(url: str, path: Path, transport: httpx.AsyncBaseTransport | None) -> None:
    """Fetch `url` to `path` unless today's copy is already there."""
    if await asyncio.to_thread(path.exists):
        return
    async with httpx.AsyncClient(transport=transport, timeout=60, follow_redirects=True) as client:
        resp = await client.get(url)
        resp.raise_for_status()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".part")
    tmp.write_bytes(resp.content)
    tmp.replace(path)  # never leave a half-written file to be trusted tomorrow


async def load_upstox_master(
    data_dir: Path,
    day: date,
    indices: Iterable[str],
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> list[Instrument]:
    """Today's master, downloading it first if this is the first start of the day."""
    path = master_path(data_dir, day)
    await _download_once(MASTER_URL, path, transport)
    return await asyncio.to_thread(read_master, path, list(indices))


async def load_mcx_master(
    data_dir: Path,
    day: date,
    names: Iterable[str],
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> list[Instrument]:
    """Today's MCX futures for `names`, downloading the MCX file once a day."""
    path = mcx_master_path(data_dir, day)
    await _download_once(MCX_MASTER_URL, path, transport)
    return await asyncio.to_thread(read_commodities, path, list(names))


async def load_currency_master(
    data_dir: Path,
    day: date,
    names: Iterable[str],
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> list[Instrument]:
    """Today's NSE currency futures for `names`, from the NSE file (downloaded once a day)."""
    path = master_path(data_dir, day)
    await _download_once(MASTER_URL, path, transport)
    return await asyncio.to_thread(read_currency_futures, path, list(names))
