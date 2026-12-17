"""The ctrader package's tables: its `migrations/NNN_*.sql`, registered in `tradedisha.schemas`."""

from pathlib import Path

from tradedisha.core.store.db import Schema

SCHEMA = Schema("ctrader", Path(__file__).parent / "migrations")
