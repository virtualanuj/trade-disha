"""An NSE instrument file in tests, shaped like Upstox's."""

from __future__ import annotations

import gzip
import json
from datetime import date
from pathlib import Path
from typing import Any

from tradedisha.testsupport.clock import ist_ms
from tradedisha.upstox.instruments.master import master_path


def expiry_ms(d: date) -> int:
    return ist_ms(d, 23, 59, 59)


def _fo_record(
    sym: str, kind: str, expiry: date, strike: float, token: int, lot: int
) -> dict[str, Any]:
    return {
        "segment": "NSE_FO",
        "name": sym,
        "exchange": "NSE",
        "expiry": expiry_ms(expiry),
        "instrument_type": kind,
        "underlying_symbol": sym,
        "instrument_key": f"NSE_FO|{token}",
        "lot_size": lot,
        "tick_size": 5.0,
        "trading_symbol": f"{sym} {int(strike)} {kind} {expiry:%d %b %y}".upper(),
        "strike_price": strike,
    }


def nse_records() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = [
        {
            "segment": "NSE_INDEX",
            "name": "Nifty 50",
            "exchange": "NSE",
            "instrument_type": "INDEX",
            "instrument_key": "NSE_INDEX|Nifty 50",
            "trading_symbol": "NIFTY",
        },
        {
            "segment": "NSE_INDEX",
            "name": "Nifty Fin Service",
            "exchange": "NSE",
            "instrument_type": "INDEX",
            "instrument_key": "NSE_INDEX|Nifty Fin Service",
            "trading_symbol": "FINNIFTY",
        },
        {"segment": "NSE_EQ", "name": "X", "instrument_type": "EQ", "instrument_key": "NSE_EQ|X"},
    ]
    token = 40_000
    for expiry in (date(2026, 11, 23), date(2026, 12, 29)):
        token += 1
        out.append(_fo_record("NIFTY", "FUT", expiry, 0.0, token, 65))
    for expiry in (date(2026, 11, 10), date(2026, 11, 17), date(2026, 11, 23)):
        for i in range(-6, 7):
            for kind in ("CE", "PE"):
                token += 1
                out.append(_fo_record("NIFTY", kind, expiry, 25_000.0 + 50 * i, token, 65))
    out.append(_fo_record("FINNIFTY", "CE", date(2026, 11, 24), 25_000.0, 99_999, 60))
    return out


def write_nse_master(data_dir: Path, day: date) -> Path:
    """`nse_records()` saved as the day's instrument master in `data_dir`."""
    path = master_path(data_dir, day)
    data_dir.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8") as fh:
        json.dump(nse_records(), fh)
    return path
