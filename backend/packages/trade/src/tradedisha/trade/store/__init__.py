"""The trade package's own tables: its `migrations/NNN_*.sql`, registered in
`tradedisha.schemas`. The trades, their levels and hints, and the bank's ledger are in core's
baseline, from before the package was split off."""

from pathlib import Path

from tradedisha.core.store.db import Schema

SCHEMA = Schema("trade", Path(__file__).parent / "migrations")
