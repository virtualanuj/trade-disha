"""Upstox's entry in `tradedisha.connectors` (core:connections/connector.py): how to open it, its
routes (the login, Admin -> Upstox) and the research tool's offline sources (minute
history, kept files)."""

from pathlib import Path

from tradedisha.core.connections.connector import ConnectorDeclaration
from tradedisha.core.feed.history import HistorySource
from tradedisha.core.store.feed_events import EventKind
from tradedisha.upstox.api.admin import router as admin_router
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
    routers=(router, admin_router),
    # Upstox sends the browser back from its own site, so without the app's cookie; the route
    # takes only a `state` that a signed-in user's login was given
    open_paths=("/api/auth/callback",),
    history=_history,
    instruments=UpstoxInstruments,
    settings_model=UpstoxSettings,
    data_files=(
        "instruments-*.json.gz",
        "mcx-instruments-*.json.gz",
        "intraday-margins-*.json.gz",
        "funded-margins-*.json.gz",
    ),
    # the session drops the socket after a logout until the next login
    event_kinds=(
        EventKind("logout", "Logged out", problem=True),
        EventKind("login_change", "Login changed"),
    ),
)
