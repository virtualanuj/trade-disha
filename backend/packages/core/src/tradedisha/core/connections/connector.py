"""What a connector package implements and declares (spec §6.1): a connection, the roles one can be
bound to, and the `tradedisha.connectors` entry-point group."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from importlib.metadata import entry_points
from pathlib import Path
from typing import TYPE_CHECKING, Literal, Protocol, runtime_checkable

from tradedisha.core.clock import epoch_ms_now
from tradedisha.core.config import CoreSettings
from tradedisha.core.connections.sources import InstrumentSource
from tradedisha.core.feed.provider import MarketDataProvider
from tradedisha.core.store.feed_events import EventKind

if TYPE_CHECKING:
    import sqlite3

    import httpx
    from fastapi import APIRouter

    from tradedisha.core.events import EventBus
    from tradedisha.core.feed.history import HistorySource


CONNECTOR_GROUP = "tradedisha.connectors"

Role = Literal["exchange_feed", "spot_metals", "metal_futures"]
EXCHANGE_FEED: Role = "exchange_feed"  # NSE, MCX and NCD keys; required
SPOT_METALS: Role = "spot_metals"  # XAUUSD and XAGUSD; optional (only the world vote drops)
METAL_FUTURES: Role = "metal_futures"  # the world's gold and silver futures; optional
ROLES: tuple[Role, ...] = (EXCHANGE_FEED, SPOT_METALS, METAL_FUTURES)

# a connection's login: "not_required" on a feed that needs none (synthetic, replay)
# "refused": the broker takes it no more, whatever its date says
AuthState = Literal["missing", "valid", "expired", "refused", "not_required", "not_configured"]
# "daily": made by the trader in the browser, each trading day; "token": a lasting one saved
# in Admin, so nothing but the app itself starts a new day (`AppState.renew_session`)
LoginKind = Literal["daily", "token"]


# -- the connection -------------------------------------------------------------------


@runtime_checkable
class Connection(Protocol):
    """One broker connection: a login and a tick stream."""

    name: str

    @property
    def label(self) -> str:
        """How evidence and the page name the prices' source, e.g. cTrader (demo)."""
        ...

    def auth_state(self) -> AuthState: ...
    def login_kind(self) -> LoginKind: ...
    def open_stream(self) -> MarketDataProvider | None:
        """A new stream, not yet connected; None when it cannot open now (no credentials)."""

    def housekeeping(self, now_ms: int) -> Awaitable[bool] | None:
        """Periodic upkeep (a token refresh), called every half second: None when there is
        nothing to do, else the work, which says whether the stream must open again."""

    async def close(self) -> None:
        """Release what the connection holds beyond a stream (its REST client)."""


@runtime_checkable
class Droppable(Protocol):
    async def drop(self) -> None:
        """Close the socket but keep the stream, to reconnect after the next login."""


@dataclass
class ConnectorContext:
    """What a connector is opened with. `transport` lets tests fake the broker's REST."""

    settings: CoreSettings
    conn: sqlite3.Connection
    events: EventBus
    now_ms: Callable[[], int] = epoch_ms_now
    transport: httpx.AsyncBaseTransport | None = None


@dataclass(frozen=True)
class ConnectorDeclaration:
    """A connector package's entry in `tradedisha.connectors`."""

    name: str
    open: Callable[[ConnectorContext], Connection]
    # the connector's process settings (`core:config.py`): its keys, on core's
    settings_model: type[CoreSettings] = CoreSettings
    routers: tuple[APIRouter, ...] = ()
    # its paths that answer a browser not signed in (spec §9.6): a login's way back only
    open_paths: tuple[str, ...] = ()
    # the latency hops of the prices it brings (`core:metrics/latency.py`, spec §12)
    latency_hops: tuple[str, ...] = ()
    # the kinds of feed event it writes (`core:store/feed_events.py`, spec §12)
    event_kinds: tuple[EventKind, ...] = ()
    # names (patterns) of the files it downloads into the data folder, for Admin -> Storage
    data_files: tuple[str, ...] = ()
    # Offline sources for the command-line tools (research): built from the settings and
    # the database, with no app running.
    history: Callable[[Path, float], HistorySource] | None = None
    instruments: Callable[[Path], InstrumentSource] | None = None


def installed_connectors() -> dict[str, ConnectorDeclaration]:
    """Every connector installed in this environment, by name."""
    out: dict[str, ConnectorDeclaration] = {}
    for ep in entry_points(group=CONNECTOR_GROUP):
        decl = ep.load()
        if isinstance(decl, ConnectorDeclaration):
            out[ep.name] = decl
    return out


def bindings(settings: CoreSettings, names: Sequence[str]) -> dict[Role, str]:
    """Role -> connector for the live feed, from the settings; an empty or unknown name
    leaves the role unbound."""
    wanted: dict[Role, str] = {
        EXCHANGE_FEED: settings.exchange_feed,
        SPOT_METALS: settings.spot_metals,
        METAL_FUTURES: settings.metal_futures,
    }
    return {role: name for role, name in wanted.items() if name and name in names}
