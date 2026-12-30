"""Where the command-line tools find a recorded day's instrument file (spec §20.3).

An app keeps them in its data folder, beside its database. A tool may read another home's
database (`--db`), so it looks beside that one first, and then in the data folder of its own
settings, for a database copied without them. It only reads there: an offline source fetches
nothing, and what a replay needs is copied to a folder of the tool's own.
"""

from __future__ import annotations

from pathlib import Path

from tradedisha.core.connections.connector import ConnectorDeclaration, installed_connectors
from tradedisha.core.connections.sources import InstrumentSource
from tradedisha.nse.config import NseSettings


def exchange_connector(settings: NseSettings) -> ConnectorDeclaration:
    """The exchange connector, for its offline sources: its history and its kept files."""
    decl = installed_connectors().get(settings.exchange_feed)
    if decl is None or decl.history is None or decl.instruments is None:
        raise SystemExit(f"no connector {settings.exchange_feed!r} with history installed")
    return decl


def files_in(settings: NseSettings, *folders: Path) -> list[InstrumentSource]:
    """The instrument files kept in each of these folders, one source a folder."""
    make = exchange_connector(settings).instruments
    assert make is not None
    return [make(folder) for folder in dict.fromkeys(f.resolve() for f in folders)]


def instrument_files(settings: NseSettings, db: Path) -> list[InstrumentSource]:
    """The files for the days `db` recorded, the first to be asked first."""
    return files_in(settings, db.parent, settings.data_dir)
