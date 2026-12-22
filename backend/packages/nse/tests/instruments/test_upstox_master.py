"""Parsing the Upstox instrument file into what the resolver consumes."""

import gzip
import json
from datetime import date
from pathlib import Path

import httpx

from tradedisha.nse.engine.signals import OPTION_TICK
from tradedisha.nse.instruments.resolve import index_requests, resolve_index
from tradedisha.testsupport.master import nse_records
from tradedisha.upstox.instruments.master import (
    UpstoxInstruments,
    master_path,
    parse_instruments,
)

TODAY = date(2026, 11, 13)


def test_parse_keeps_only_the_wanted_index_and_maps_fields() -> None:
    master = parse_instruments(nse_records(), index_requests(["NIFTY"]))

    assert {i.name for i in master} == {"Nifty 50", "NIFTY"}
    opt = next(i for i in master if i.instrument_type == "CE")
    assert opt.instrument_key.startswith("NSE_FO|")
    assert opt.expiry == date(2026, 11, 10)
    assert opt.lot_size == 65
    assert opt.tick_size == OPTION_TICK == 0.05  # targets and stops are rounded to it (E92)
    fut = next(i for i in master if i.instrument_type == "FUT")
    assert fut.strike is None


def test_resolver_works_on_the_parsed_master() -> None:
    master = parse_instruments(nse_records(), index_requests(["NIFTY"]))
    r = resolve_index(master, "NIFTY", TODAY, 25_031.0, strike_window=2)

    assert r.spot.instrument_key == "NSE_INDEX|Nifty 50"
    assert r.future.expiry == date(2026, 11, 23)
    assert r.options_expiry == date(2026, 11, 17)  # the 10th has passed
    assert r.strike_step == 50
    assert r.atm == 25_050
    assert [p.strike for p in r.strikes] == [24_950, 25_000, 25_050, 25_100, 25_150]
    assert r.lot_size == 65


async def test_master_is_downloaded_once_per_day(tmp_path: Path) -> None:
    calls = 0

    def handle(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, content=gzip.compress(json.dumps(nse_records()).encode()))

    files = UpstoxInstruments(tmp_path, transport=httpx.MockTransport(handle))
    first = await files.instruments(TODAY, index_requests(["NIFTY"]))
    second = await files.instruments(TODAY, index_requests(["NIFTY"]))

    assert calls == 1
    assert first == second
    assert master_path(tmp_path, TODAY).exists()
