"""GOLD's options as Upstox's MCX file lists them on one day, and the near futures they are
written on (needs `tradedisha.bullion` and `tradedisha.upstox`)."""

from __future__ import annotations

import gzip
import json
from datetime import date
from functools import partial
from pathlib import Path
from typing import Any

from tradedisha.bullion.market.tracker import CONTRACTS, BullionTracker, contracts_from
from tradedisha.testsupport.clock import ist_ms
from tradedisha.testsupport.mcx_files import expiry_ms, fut_record, mcx_records
from tradedisha.upstox.instruments.master import mcx_master_path, read_commodities

DAY = date(2026, 11, 12)
GOLD_FUT = "MCX_FO|495213"  # the near GOLD future that day; the options are written on it
EXPIRY = date(2026, 11, 26)
STRIKES = [134_000.0 + 500 * i for i in range(9)]  # 134,000 to 138,000
at = partial(ist_ms, DAY)


def option_key(side: str, strike: float) -> str:
    return f"MCX_FO|9{int(strike)}{1 if side == 'CE' else 2}"


def _option(side: str, strike: float) -> dict[str, Any]:
    return {
        **fut_record("GOLD", "GOLD", EXPIRY, 0),
        "instrument_type": side,
        "instrument_key": option_key(side, strike),
        "strike_price": strike,
        "underlying_key": GOLD_FUT,
        "trading_symbol": f"GOLD {strike:.0f} {side} 26 NOV 26",
        "expiry": expiry_ms(EXPIRY),
    }


def write_options_file(tmp_path: Path, *, options: bool = True) -> None:
    """The day's file in `tmp_path`: the futures, and the options unless told otherwise."""
    rows = mcx_records()
    if options:
        rows += [_option(side, s) for s in STRIKES for side in ("CE", "PE")]
    with gzip.open(mcx_master_path(tmp_path, DAY), "wt", encoding="utf-8") as fh:
        json.dump(rows, fh)


def file_tracker(tmp_path: Path) -> BullionTracker:
    """A tracker of the futures in that file."""
    master = read_commodities(mcx_master_path(tmp_path, DAY), CONTRACTS)
    return BullionTracker(contracts_from(master, DAY))
