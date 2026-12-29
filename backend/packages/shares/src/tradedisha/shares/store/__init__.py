"""The shares package's tables: its `migrations/NNN_*.sql`, registered in
`tradedisha.schemas`."""

from pathlib import Path

from tradedisha.core.store.db import Schema

SCHEMA = Schema(
    "shares",
    Path(__file__).parent / "migrations",
    recorded=("share_ticks", "share_days"),
)
