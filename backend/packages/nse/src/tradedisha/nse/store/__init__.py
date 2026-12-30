"""The nse package's tables: its `migrations/NNN_*.sql`, registered in `tradedisha.schemas`."""

from pathlib import Path

from tradedisha.core.store.db import Schema

SCHEMA = Schema(
    "nse",
    Path(__file__).parent / "migrations",
    recorded=(
        "ticks",
        "chain_minutes",
        "gift_nifty",
        "option_contracts",
        "option_candles",
        "option_charts",
        "institution_days",
        "expiry_closes",
    ),
)
