"""NSE's process settings (`core:config.py`): the indices, NSE's hours and the chain."""

from __future__ import annotations

from datetime import time
from pathlib import Path

from tradedisha.core.config import CoreSettings


class NseSettings(CoreSettings):
    """The NSE market's keys."""

    indices: list[str] = ["NIFTY"]  # noqa: RUF012 -- a pydantic field
    """The indices followed."""
    sector_indices: dict[str, list[str]] = {  # noqa: RUF012 -- a pydantic field
        "NIFTY": [
            "Nifty Auto",
            "Nifty FMCG",
            "Nifty IT",
            "Nifty Pharma",
            "Nifty Metal",
            "Nifty Energy",
            "Nifty Realty",
            "Nifty Media",
            "Nifty Fin Service",
            "Nifty PSU Bank",
        ],
    }
    """The sector indices on each index's panel (display only), as Upstox NSE_INDEX names
    per index. They are subscribed, so a change needs a restart."""
    market_open: time = time(9, 15)
    """NSE's open (IST)."""
    market_close: time = time(15, 30)
    """NSE's close for the index (IST): its candles, the bias and the signals."""
    derivatives_close: time = time(15, 45)
    """When index options stop trading (IST); on their own expiry day they stop at
    MARKET_CLOSE. A paper trade is squared off before it."""
    pre_open_start: time = time(9, 0)
    """NSE's pre-open (IST)."""
    holidays_file: Path = Path("config/nse/nse-holidays.txt")
    """NSE's holidays by hand. The live feed fetches the list; a line here wins for its day."""
    feed_live_max_tick_age_ms: int = 5_000
    """The index feed counts as live while its newest tick is younger than this."""
    strike_window: int = 10
    """The option chain's strikes either side of the centre."""
    recenter_strikes: int = 2
    """How many strikes spot moves before the chain re-centres. These two are what the
    chain uses (the chain.* parameters in Config are not read)."""
