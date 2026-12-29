"""The shares market's process settings (`core:config.py`): the cash market's hours."""

from __future__ import annotations

from datetime import time
from pathlib import Path

from tradedisha.core.config import CoreSettings


class SharesSettings(CoreSettings):
    """The shares market's keys."""

    shares_open: time = time(9, 15)
    """When NSE's shares start trading (IST)."""
    shares_close: time = time(15, 30)
    """When their continuous trading stops (IST)."""
    shares_pre_open: time = time(9, 0)
    """Their pre-open (IST)."""
    shares_holidays_file: Path = Path("config/nse/nse-holidays.txt")
    """The shares' holidays: NSE's own file."""
    shares_live_max_tick_age_ms: int = 5_000
    """The shares count as live while their newest tick is younger than this."""
    shares_benchmark: str = "NSE_INDEX|Nifty 50"
    """The index the shares kept are measured against, by its instrument key; its name on the
    page is the part after the bar. Empty: none."""
    synthetic_shares: int = 20
    """How many F&O stocks the synthetic feed walks; 0 leaves shares out of it."""
    replay_shares: bool = False
    """Also replay the day's `share_ticks`. Off by default, as they are many times the
    index's; the shares app always does."""
