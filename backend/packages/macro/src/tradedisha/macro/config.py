"""Macro's process settings (`core:config.py`): MCX's hours and the currency calendar,
which every app has."""

from __future__ import annotations

from datetime import time
from pathlib import Path

from tradedisha.core.config import CoreSettings


class MacroSettings(CoreSettings):
    """The macro market's keys: MCX's hours, read by bullion too."""

    mcx_open: time = time(9, 0)
    """MCX's open (IST)."""
    mcx_close: time = time(23, 30)
    """MCX's close (IST): 23:55 while the US is on standard time (roughly November to
    March), 23:30 otherwise. Change it with the season."""
    mcx_holidays_file: Path = Path("config/macro/mcx-holidays.txt")
    """MCX's holidays by hand. The live feed fetches the list; a line here wins for its day."""
    currency_holidays_file: Path = Path("config/nse/nse-holidays.txt")
    """The currency futures' holidays: they trade on NSE, so NSE's file."""
