"""Bullion's process settings (`core:config.py`)."""

from __future__ import annotations

from pathlib import Path

from tradedisha.macro.config import MacroSettings


class BullionSettings(MacroSettings):
    """The bullion market's keys (MCX's hours are macro's)."""

    us_events_file: Path = Path("config/bullion/us-events.txt")
    """US data releases (IST) that pause bullion signals."""
    bullion_live_max_tick_age_ms: int = 15_000
    """The bullion feed counts as live while its newest tick is younger than this, judged
    against MCX hours."""
    ctrader_symbols: dict[str, str] = {"gold": "XAUUSD", "silver": "XAGUSD"}  # noqa: RUF012 -- a pydantic field
    """The spot symbol each metal's world vote reads, from the spot connection."""
    coinbase_codes: dict[str, str] = {"gold": "GOL", "silver": "SLR"}  # noqa: RUF012 -- a pydantic field
    """The contracts each metal's world future is chosen from (the most traded month), by
    their code on the futures connection; a metal left out has none."""
