"""MCX options on the metals, read from Upstox's MCX file."""

from __future__ import annotations

import gzip
import json
from datetime import date
from pathlib import Path
from typing import Any

from tradedisha.core.connections.sources import options
from tradedisha.upstox.instruments.master import parse_commodity_options, read_instruments

EXPIRY_MS = 1_798_482_599_000  # 28/12/2026 23:59:59 IST


def _row(**kw: Any) -> dict[str, Any]:  # noqa: ANN401
    row: dict[str, Any] = {
        "segment": "MCX_FO",
        "name": "SILVER",
        "exchange": "MCX",
        "expiry": EXPIRY_MS,
        "instrument_type": "PE",
        "underlying_symbol": "SILVER",
        "underlying_key": "MCX_FO|579304",
        "instrument_key": "MCX_FO|579520",
        "lot_size": 30,
        "tick_size": 50.0,
        "strike_price": 238000.0,
        "trading_symbol": "SILVER 238000 PE 28 DEC 26",
        "qty_multiplier": 30.0,
    }
    row.update(kw)
    return row


def test_options_of_the_wanted_metals_are_read_with_strike_and_underlying() -> None:
    [opt] = parse_commodity_options([_row()], ["GOLD", "SILVER"])
    assert opt.strike == 238000.0
    assert opt.instrument_type == "PE"
    assert opt.underlying_key == "MCX_FO|579304"
    assert opt.name == "SILVER"
    assert opt.instrument_key == "MCX_FO|579520"
    assert opt.expiry == date(2026, 12, 28)
    assert opt.tick_size == 0.5  # the file quotes it in paise
    assert opt.qty_multiplier == 30.0


def test_futures_other_metals_and_weekly_rows_are_left_out() -> None:
    rows = [
        _row(instrument_type="FUT", strike_price=0.0),
        _row(underlying_symbol="CRUDEOIL", instrument_type="CE"),
        _row(underlying_symbol="GOLD", instrument_type="CE", weekly=True),
        _row(segment="NSE_FO"),
    ]
    assert parse_commodity_options(rows, ["GOLD", "SILVER"]) == []


def test_the_cached_file_is_read(tmp_path: Path) -> None:
    path = tmp_path / "mcx.json.gz"
    with gzip.open(path, "wt", encoding="utf-8") as fh:
        json.dump([_row(), _row(instrument_type="CE", instrument_key="MCX_FO|1")], fh)
    assert {o.instrument_type for o in read_instruments(path, [options("MCX_FO", ["SILVER"])])} == {
        "CE",
        "PE",
    }
