"""Upstox's entry in `tradedisha.connectors` (core:connections.py): how to open it, its
routes (the login) and the research tool's offline sources (minute history, kept files)."""

from pathlib import Path

from tradedisha.core.connections import ConnectorDeclaration
from tradedisha.core.feed.history import HistorySource
from tradedisha.core.store.feed_events import EventKind
from tradedisha.upstox.api.auth import router
from tradedisha.upstox.config import UpstoxSettings
from tradedisha.upstox.connection import UpstoxConnection
from tradedisha.upstox.feed.history import UpstoxHistory
from tradedisha.upstox.instruments.master import UpstoxInstruments


def _history(db: Path, per_second: float) -> HistorySource:
    return UpstoxHistory.from_database(db, per_second=per_second)


CONNECTOR = ConnectorDeclaration(
    name="upstox",
    open=UpstoxConnection.open,
    routers=(router,),
    history=_history,
    instruments=UpstoxInstruments,
    settings_model=UpstoxSettings,
    # the session drops the socket after a logout until the next login
    event_kinds=(EventKind("logout", "Logged out", problem=True),),
)
