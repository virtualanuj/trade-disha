"""Upstox's daily list of the shares it takes intraday orders in (spec §17.1)."""

from __future__ import annotations

import gzip
import json
from datetime import date
from pathlib import Path

import httpx
import pytest

from tradedisha.testsupport.upstox import upstox_rest
from tradedisha.upstox.instruments.margins import parse_margins

DAY = date(2026, 12, 24)
ROWS = [
    {
        "segment": "NSE_EQ",
        "instrument_key": "NSE_EQ|INE040A01034",
        "trading_symbol": "HDFCBANK",
        "intraday_margin": 20.0,
        "intraday_leverage": 5.0,
    },
    {"instrument_key": "NSE_EQ|INE1", "trading_symbol": "SLOW", "intraday_margin": 50.0},
    {"instrument_key": "NSE_EQ|INE2", "trading_symbol": "NONE", "intraday_margin": 0},
]


def _files(folder: Path) -> list[str]:
    return [p.name for p in folder.iterdir()]


def test_each_shares_margin_is_read_by_its_key() -> None:
    assert parse_margins(ROWS) == {"NSE_EQ|INE040A01034": 20.0, "NSE_EQ|INE1": 50.0}


@pytest.mark.parametrize("rows", [{"error": "x"}, [{"trading_symbol": "HDFCBANK"}], []])
def test_a_file_of_another_shape_is_refused(rows: object) -> None:
    with pytest.raises(ValueError, match="intraday"):
        parse_margins(rows)


async def test_a_file_that_cannot_be_read_is_asked_for_again(tmp_path: Path) -> None:
    rest = upstox_rest(lambda _req: httpx.Response(200, content=b"<html>"), data_dir=tmp_path)
    with pytest.raises(OSError, match="gzip"):
        await rest.intraday_margins(DAY)
    await rest.close()
    assert _files(tmp_path) == []


async def test_the_list_is_downloaded_once_a_day_and_only_the_newest_kept(tmp_path: Path) -> None:
    seen: list[httpx.Request] = []

    def handle(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return httpx.Response(200, content=gzip.compress(json.dumps(ROWS).encode()))

    rest = upstox_rest(handle, data_dir=tmp_path)
    old = tmp_path / "intraday-margins-2026-12-23.json.gz"
    old.write_bytes(b"")
    first = await rest.intraday_margins(DAY)
    assert await rest.intraday_margins(DAY) == first == parse_margins(ROWS)
    await rest.close()
    assert [r.url.path for r in seen] == ["/market-quote/instruments/exchange/NSE_MIS.json.gz"]
    assert "authorization" not in seen[0].headers
    assert _files(tmp_path) == ["intraday-margins-2026-12-24.json.gz"]
