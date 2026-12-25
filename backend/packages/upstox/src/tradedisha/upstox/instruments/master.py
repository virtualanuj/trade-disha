"""The real instrument master: Upstox's daily files of what is tradable (spec §17.1, §23.1).

The file is public (no login). It is downloaded once per day into the data folder and kept,
so a recorded session can later be replayed against the instruments of its own day.
"""

from __future__ import annotations

import asyncio
import contextlib
import gzip
import json
import shutil
from collections.abc import Collection, Iterable, Mapping, Sequence
from datetime import date
from pathlib import Path
from typing import Any, Literal, cast

import httpx

from tradedisha.core.clock import ms_to_ist
from tradedisha.core.connections.sources import InstrumentRequest, Segment, futures, options
from tradedisha.core.instruments.models import Instrument, InstrumentType

MASTER_URL = "https://assets.upstox.com/market-quote/instruments/exchange/NSE.json.gz"
MCX_MASTER_URL = "https://assets.upstox.com/market-quote/instruments/exchange/MCX.json.gz"
PAISE = 100.0  # the master quotes tick size in paise
# The shares' series: EQ; BE, BZ and SZ, which settle trade by trade; SM and ST, the small
# companies'. The other NSE_EQ rows are bonds and government paper.
SHARE_SERIES = frozenset({"EQ", "BE", "BZ", "SM", "ST", "SZ"})
# A company's ISIN (IN9: shares with other voting rights). A fund's (INF), listed in the
# same series, is no share.
SHARE_ISINS = ("INE", "IN9")


def master_path(data_dir: Path, day: date) -> Path:
    return data_dir / f"instruments-{day.isoformat()}.json.gz"


def mcx_master_path(data_dir: Path, day: date) -> Path:
    return data_dir / f"mcx-instruments-{day.isoformat()}.json.gz"


def _expiry(r: Mapping[str, Any]) -> date:
    return ms_to_ist(int(r["expiry"])).date()


def _index(r: Mapping[str, Any]) -> Instrument:
    return Instrument(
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


def _nse_fo(r: Mapping[str, Any]) -> Instrument:
    kind = r["instrument_type"]
    return Instrument(
        instrument_key=str(r["instrument_key"]),
        trading_symbol=str(r["trading_symbol"]),
        exchange="NSE",
        segment="NSE_FO",
        name=str(r["underlying_symbol"]),
        instrument_type=cast(InstrumentType, kind),
        expiry=_expiry(r),
        strike=None if kind == "FUT" else float(r["strike_price"]),
        lot_size=int(r["lot_size"]),
        tick_size=float(r.get("tick_size", 5.0)) / PAISE,
    )


def _ncd_future(r: Mapping[str, Any]) -> Instrument:
    return Instrument(
        instrument_key=str(r["instrument_key"]),
        trading_symbol=str(r["trading_symbol"]),
        exchange="NSE",
        segment="NCD_FO",
        name=str(r["underlying_symbol"]),
        instrument_type="FUT",
        expiry=_expiry(r),
        strike=None,
        lot_size=int(r["lot_size"]),
        tick_size=float(r.get("tick_size", 0.25)) / PAISE,
    )


def _mcx(r: Mapping[str, Any]) -> Instrument:
    """An MCX future, or an option keeping the future it is written on (`underlying_key`):
    a series can be on a later future than the near month."""
    kind = r["instrument_type"]
    option = kind in ("CE", "PE")
    return Instrument(
        instrument_key=str(r["instrument_key"]),
        trading_symbol=str(r["trading_symbol"]),
        exchange="MCX",
        segment="MCX_FO",
        name=str(r["underlying_symbol"]),
        instrument_type=cast(InstrumentType, kind),
        expiry=_expiry(r),
        strike=float(r["strike_price"]) if option else None,
        lot_size=int(r["lot_size"]),
        tick_size=float(r.get("tick_size", 100.0)) / PAISE,
        qty_multiplier=float(r.get("qty_multiplier") or r["lot_size"]),
        underlying_key=str(r["underlying_key"]) if option else None,
    )


def _share(r: Mapping[str, Any]) -> Instrument:
    return Instrument(
        instrument_key=str(r["instrument_key"]),
        trading_symbol=str(r["trading_symbol"]),
        exchange="NSE",
        segment="NSE_EQ",
        name=str(r.get("short_name") or r["name"]),
        instrument_type="EQ",
        expiry=None,
        strike=None,
        lot_size=int(r["lot_size"]),
        tick_size=float(r.get("tick_size", 5.0)) / PAISE,
        series=str(r["instrument_type"]),
        closing_auction=bool(r.get("cas_eligible")),
    )


def _is_share(r: Mapping[str, Any], names: Collection[str]) -> bool:
    return (
        r.get("instrument_type") in SHARE_SERIES
        and str(r.get("isin", "")).startswith(SHARE_ISINS)
        and (not names or r.get("trading_symbol") in names)
    )


def _matches(r: Mapping[str, Any], q: InstrumentRequest) -> bool:
    """Upstox's rows, read as the request means them.

    An index row is matched on its `name`; a share on its symbol, and a request that names
    none takes every row of its kinds; a derivative on `underlying_symbol` (an MCX
    `name` is GOLD for every gold contract, minis and petals included). NCD and MCX rows
    marked `weekly` are left out: the weekly currency futures do not trade, and being
    nearer to expiry they would be picked as the near month; NIFTY's weekly options stay.
    """
    if r.get("segment") != q.segment:
        return False
    if q.segment == "NSE_INDEX":
        return r.get("instrument_type") == "INDEX" and r.get("name") in q.names
    if q.segment == "NSE_EQ":
        return _is_share(r, q.names)
    return _is_contract(r, q)


def _is_contract(r: Mapping[str, Any], q: InstrumentRequest) -> bool:
    """A derivative's row that trades and that the request asks for."""
    kind = r.get("instrument_type")
    named = not q.names or r.get("underlying_symbol") in q.names
    wanted = kind in q.kinds and named and bool(r.get("expiry"))
    if not wanted or q.segment == "NSE_FO":
        return wanted
    if r.get("weekly"):
        return False
    if q.segment == "NCD_FO":
        return kind == "FUT"
    return kind == "FUT" or bool(r.get("strike_price") and r.get("underlying_key"))


_BUILD = {
    "NSE_INDEX": _index,
    "NSE_FO": _nse_fo,
    "NCD_FO": _ncd_future,
    "MCX_FO": _mcx,
    "NSE_EQ": _share,
}


def parse_instruments(
    records: Iterable[Mapping[str, Any]], requests: Sequence[InstrumentRequest]
) -> list[Instrument]:
    """Every row some request asks for, in the file's order."""
    out: list[Instrument] = []
    for r in records:
        for q in requests:
            if _matches(r, q):
                out.append(_BUILD[q.segment](r))
                break
    return out


def parse_commodities(
    records: Iterable[Mapping[str, Any]], names: Iterable[str]
) -> list[Instrument]:
    """The MCX futures of each wanted commodity (spec §23.1)."""
    return parse_instruments(records, [futures("MCX_FO", names)])


def parse_commodity_options(
    records: Iterable[Mapping[str, Any]], names: Iterable[str]
) -> list[Instrument]:
    """The MCX options on each wanted commodity's futures."""
    return parse_instruments(records, [options("MCX_FO", names)])


def parse_currency_futures(
    records: Iterable[Mapping[str, Any]], names: Iterable[str]
) -> list[Instrument]:
    """NSE monthly currency futures (`NCD_FO`) of each wanted pair, e.g. USDINR (§16.1)."""
    return parse_instruments(records, [futures("NCD_FO", names)])


def read_instruments(path: Path, requests: Sequence[InstrumentRequest]) -> list[Instrument]:
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        return parse_instruments(json.load(fh), requests)


def read_commodities(path: Path, names: Iterable[str]) -> list[Instrument]:
    return read_instruments(path, [futures("MCX_FO", names)])


async def download_once(url: str, path: Path, transport: httpx.AsyncBaseTransport | None) -> None:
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


def file_for(segment: Segment) -> Literal["nse", "mcx"]:
    """Which of the day's files lists a segment: the NSE file holds the currency
    futures (`NCD_FO`) and the shares (`NSE_EQ`) too."""
    return "mcx" if segment == "MCX_FO" else "nse"


class UpstoxInstruments:
    """The `InstrumentSource` over Upstox's daily files, kept in `data_dir` so a recorded
    day replays against its own instruments."""

    def __init__(
        self, data_dir: Path, *, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self.data_dir = data_dir
        self._transport = transport

    def _path(self, file: str, day: date) -> Path:
        return (master_path if file == "nse" else mcx_master_path)(self.data_dir, day)

    def _groups(self, requests: Sequence[InstrumentRequest]) -> dict[str, list[InstrumentRequest]]:
        out: dict[str, list[InstrumentRequest]] = {}
        for q in requests:
            out.setdefault(file_for(q.segment), []).append(q)
        return out

    async def instruments(
        self, day: date, requests: Sequence[InstrumentRequest]
    ) -> list[Instrument]:
        """The day's instruments, downloading each file needed once a day."""
        out: list[Instrument] = []
        for file, qs in self._groups(requests).items():
            path = self._path(file, day)
            await download_once(
                MASTER_URL if file == "nse" else MCX_MASTER_URL, path, self._transport
            )
            out += await asyncio.to_thread(read_instruments, path, qs)
        return out

    def recorded(self, day: date, requests: Sequence[InstrumentRequest]) -> list[Instrument] | None:
        groups = self._groups(requests)
        paths = {f: self._path(f, day) for f in groups}
        if not all(p.exists() for p in paths.values()):
            return None
        return [i for f, qs in groups.items() for i in read_instruments(paths[f], qs)]

    def recorded_days(self, segment: Segment) -> list[date]:
        prefix = "mcx-instruments-" if file_for(segment) == "mcx" else "instruments-"
        days = []
        for p in self.data_dir.glob(f"{prefix}*.json.gz"):
            with contextlib.suppress(ValueError):
                days.append(date.fromisoformat(p.name.removeprefix(prefix).split(".")[0]))
        return sorted(days)

    def forget(self, day: date, holding: Collection[Segment]) -> list[str]:
        """The NSE file goes once none of its segments (the index's, the currency futures'
        and the shares') hold ticks that day, the MCX file once MCX holds none."""
        kept = {file_for(s) for s in holding}
        gone = []
        for file in ("nse", "mcx"):
            path = self._path(file, day)
            if file not in kept and path.exists():
                path.unlink()
                gone.append(path.name)
        return gone

    def copy_day(self, source_day: date, day: date, to_dir: Path) -> bool:
        """The NSE file only: research replays the index alone."""
        src = master_path(self.data_dir, source_day)
        if not src.exists():
            return False
        target = master_path(to_dir, day)
        if not target.exists():
            to_dir.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, target)
        return True
