"""The module seam (spec §2.2): what a market or a feature package adds to an app.

Each market package (`macro`, `nse`, `bullion`), and each feature (`trade`, the paper
trades), publishes one `AppModule` as `MODULE` in the `tradedisha.modules` entry-point
group. An app (`core:apps.py`) names its markets and features; the session builds each
market's `MarketPart` and drives it, and the API and the WebSocket hub take the module's
routers, signal part and frames. Core never imports one: it knows them only through these
classes, whose every hook does nothing by default.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Coroutine, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from importlib.metadata import entry_points
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from tradedisha.core.apps import AppDeclaration, UnknownAppError, find_app, installed_apps
from tradedisha.core.config import CoreSettings
from tradedisha.core.connections.connector import Connection, Role, installed_connectors
from tradedisha.core.connections.sources import InstrumentSource
from tradedisha.core.parameters.model import CORE_SECTION, ParamSection
from tradedisha.core.parameters.service import ParameterService
from tradedisha.core.store.feed_events import CORE_EVENT_KINDS, EventKind
from tradedisha.core.store.owners import TickStoreKind
from tradedisha.core.store.ticks import TickTable

if TYPE_CHECKING:
    from fastapi import APIRouter

    from tradedisha.core.api.frames import FrameSource
    from tradedisha.core.api.schemas import QuoteOut
    from tradedisha.core.api.signals import SignalPart
    from tradedisha.core.api.ws import WsHub
    from tradedisha.core.app_state import AppState
    from tradedisha.core.clock import MarketClock
    from tradedisha.core.engine.share_book import ShareBook
    from tradedisha.core.engine.trading import MarketTrading, Trading
    from tradedisha.core.feed.bus import StampedTick
    from tradedisha.core.feed.provider import SubscriptionChange
    from tradedisha.core.feed.synthetic import SyntheticUniverse
    from tradedisha.core.market.candles import CandleBuilder
    from tradedisha.core.market.days import MarketDays
    from tradedisha.core.market.session import Session

MODULE_GROUP = "tradedisha.modules"

# (name, builder, keys, stored in `candles_1m`): what a market's gap repair fills
GapBuilder = tuple[str, "CandleBuilder", list[str], bool]


@dataclass(frozen=True)
class Banner:
    """Why the screen is not live, from the app's first market (§4)."""

    code: str
    level: Literal["error", "info"]
    since_ms: int | None = None


class MarketPart:
    """A market's runtime part. The `Session` builds it with the session (no network) and
    drives it: `load` at start, the tick hooks on every tick, the housekeeping phases every
    half second. Every hook is optional."""

    name: str = ""
    # The hub owners the market wants keys under (`ConnectionHub.want` / `change`): a
    # side-market tick is recorded as needed by each market whose owner wants its key.
    owners: tuple[str, ...] = ()
    # The table the market's ticks are recorded in, and a replay plays: NSE's `ticks`,
    # the side markets' `bullion_ticks`, the shares' `share_ticks` (spec §6.3). The first
    # market's gives the replay day.
    table: TickTable | None = None

    # -- start and stop ---------------------------------------------------------------

    async def load(self, today: date) -> None:
        """Instruments, backfill, and the consumers onto the tick bus. A market the app
        cannot run without raises (the start fails and is taken back); the others fail
        soft."""

    def undo(self) -> None:
        """A failed start: back to the state before `load`, so a retry starts clean."""

    def stop(self) -> None:
        """The session is stopping: flush what is buffered."""

    def tasks(self) -> list[Coroutine[Any, Any, None]]:
        """Background loops to run while the session runs."""
        return []

    # -- keys and ticks ---------------------------------------------------------------

    def starting_keys(self) -> list[tuple[str, Role, list[str]]]:
        """(owner, role, keys) the feed starts with, in subscription order."""
        return []

    def side_key(self, key: str) -> bool:
        """A key of a side market: recorded in a table of its own (`core:store/ticks.py:table_for`),
        never the index pipeline."""
        return False

    def unrecorded(self, key: str) -> bool:
        """A key whose ticks are for the page alone and are not recorded."""
        return False

    def latency_market(self, key: str) -> str | None:
        """The market a side-market tick is timed under, if it is timed."""
        return None

    def note_tick(self, st: StampedTick) -> None:
        """Every exchange-side (not side-market) tick, before anything else hears it."""

    def uses_side_ticks(self) -> bool:
        """The market reads `bullion_ticks`: a replay plays them, a restart seeds from them."""
        return False

    def uses_share_ticks(self) -> bool:
        """The market reads `share_ticks`: a replay plays them."""
        return False

    def universes(self, walked: set[str]) -> list[SyntheticUniverse]:
        """The synthetic feed's walks. A key in `walked` has a source already; add yours."""
        return []

    # -- charts -----------------------------------------------------------------------

    def chart_session(self, key: str, ts: int) -> bool | None:
        """Whether a chart key's bar at `ts` is in its session; None: not this market's."""
        return None

    def minute_builder(self, key: str) -> CandleBuilder | None:
        """The builder that owns a chart key's 1-minute candles; None: not this market's."""
        return None

    # -- housekeeping, in three phases ------------------------------------------------

    def close_minutes(self, now_ms: int) -> None:
        """Close quiet minutes. Every market's run before any engine reads them."""

    def timers(self, now_ms: int) -> None:
        """Engines' and trades' timers: lapses, square-off, delayed evaluations."""

    def track_gaps(self) -> None:
        """Note an outage starting or ending (`feed_events`)."""

    def gap_builders(self, gap_market: str) -> list[GapBuilder]:
        """What a gap in `gap_market` (`nse` or `mcx`) repairs here."""
        return []

    def after_repair(self, gap_market: str, start_ms: int) -> None:
        """A repair filled minutes from `start_ms` on."""

    async def on_subscription_change(self, owner: str, change: SubscriptionChange) -> str | None:
        """A change applied to the hub: follow-up work, and the `feed_events` kind it is
        logged under. None: not this market's owner."""
        return None

    # -- connections ------------------------------------------------------------------

    def on_bind(self, role: Role, conn: Connection) -> None:
        """A connection was bound to `role`."""

    def before_restart(self, role: Role) -> None:
        """The connection bound to `role` is about to be reopened."""

    # -- liveness and health ----------------------------------------------------------

    def live(self) -> bool:
        """The market's feed is delivering now."""
        return False

    def banner(self, started: bool) -> Banner | None:
        """The market's banner when it is the app's first market (after the login ones)."""
        return None

    def health_key(self) -> tuple[object, ...]:
        """What the market adds to the health frame's change check."""
        return ()

    def health_part(self) -> dict[str, object]:
        """Fields the market adds to the health response."""
        return {}

    # -- paper trades -----------------------------------------------------------------

    def trading(self) -> MarketTrading | None:
        """What the market trades on paper, and its book once loaded; None: no trades."""
        return None

    def share_book(self) -> ShareBook | None:
        """The shares' orders and holdings (spec §30.1), once loaded; None: not this market's."""
        return None

    # -- the Live Feeds drawer --------------------------------------------------------

    def instrument_names(self) -> dict[str, str]:
        """Trading symbol per instrument key."""
        return {}

    def instrument_groups(self) -> dict[str, str]:
        """The drawer's group per key."""
        return {}

    def group_names(self) -> list[str]:
        """The market's groups, in the order the drawer lists them."""
        return []


class AppModule:
    """A market or feature package as an app sees it. Every hook is optional."""

    name: str = ""
    requires: tuple[str, ...] = ()
    # the package's process settings (`core:config.py`): its keys, on core's
    settings_model: type[CoreSettings] = CoreSettings
    # the latency hops the market records (`core:metrics/latency.py`, spec §12)
    latency_hops: tuple[str, ...] = ()
    # the market's section of the tunable parameters (`core:parameters/model.py`, §3.2)
    params: ParamSection | None = None
    # the kinds of feed event the market writes (`core:store/feed_events.py`, spec §12)
    event_kinds: tuple[EventKind, ...] = ()
    # the market's shares of the tick tables, listed and pruned in the Storage pane
    # (`core:store/owners.py`, spec §8.2)
    tick_stores: tuple[TickStoreKind, ...] = ()

    def routers(self) -> list[APIRouter]:
        """REST routers, under `/api`, included before core's."""
        return []

    def ws_routers(self) -> list[APIRouter]:
        """Socket routers, at the root."""
        return []

    def clock(
        self, settings: CoreSettings, source: Callable[[], datetime] | None, days: MarketDays
    ) -> MarketClock | None:
        """The market's clock on the app's time source (None: the wall clock), its holidays
        from `days` and the market's own file; the first
        market's is the app's clock (health, banner, the status pill). None: no hours."""
        return None

    def market(self, session: Session) -> MarketPart | None:
        """The market's runtime part, built with the session."""
        return None

    def trading(self, session: Session) -> Trading | None:
        """Who opens the markets' books of paper trades (`core:engine/trading.py`), built with
        the session before its markets; None: not this module."""
        return None

    def signal_part(self) -> SignalPart | None:
        """The market's signals in the generic signal API."""
        return None

    def frames(self, hub: WsHub) -> FrameSource | None:
        """The market's WebSocket frames and its part of `hello`."""
        return None

    def quotes(self, state: AppState) -> list[QuoteOut]:
        """The market's quotes on the rates strip (the `quotes` frame, `/api/quotes`)."""
        return []

    def research_names(self) -> tuple[str, ...]:
        """For research: the names (contracts) whose minutes are scored on the future each
        minute read, not on an index spot."""
        return ()

    def near_symbol(self, files: InstrumentSource, day: date, name: str) -> str:
        """For research: the future the app would have read for `name` on `day`, from the
        nearest recorded file on or before it ("" if none)."""
        return ""

    def symbol_keys(self, files: InstrumentSource) -> dict[str, str]:
        """For research: every recorded future's trading symbol (upper case) to its key."""
        return {}


def installed_modules() -> dict[str, AppModule]:
    """Every market module installed in this environment, by name."""
    out: dict[str, AppModule] = {}
    for ep in entry_points(group=MODULE_GROUP):
        module = ep.load()
        if isinstance(module, AppModule):
            out[ep.name] = module
    return out


def event_kinds() -> dict[str, EventKind]:
    """Every feed event kind by name: core's and every installed market's and connector's
    (installed, not only the app's, so another app's events still read as words and pair).
    A kind declared twice is an error."""
    declared = [
        *CORE_EVENT_KINDS,
        *(k for m in installed_modules().values() for k in m.event_kinds),
        *(k for c in installed_connectors().values() for k in c.event_kinds),
    ]
    out: dict[str, EventKind] = {}
    for k in declared:
        if k.kind in out:
            raise ValueError(f"feed event kind {k.kind!r} is declared twice")
        out[k.kind] = k
    return out


def tick_stores() -> list[TickStoreKind]:
    """Every installed market's tick stores (installed, not only the app's: a shared key's
    other owner may be a market the app does not load). A store id declared twice is an
    error."""
    out: dict[str, TickStoreKind] = {}
    for m in installed_modules().values():
        for k in m.tick_stores:
            if k.id in out:
                raise ValueError(f"tick store {k.id!r} is declared twice")
            out[k.id] = k
    return list(out.values())


def select_app(name: str) -> AppDeclaration:
    """The installed app `name` (`TRADEDISHA_APP`), or the installed apps of a list
    (`nse,bullion`) joined into one; refuses an unknown one, and one whose markets or
    features are not installed or miss a market they require."""
    app = find_app(name, installed_apps())
    modules = installed_modules()
    for kind, names in (("markets", app.markets), ("features", app.features)):
        missing = [m for m in names if m not in modules]
        if missing:
            raise UnknownAppError(
                f"app {app.name!r} needs {kind} not installed: {', '.join(missing)}"
            )
    for m in app.markets:
        absent = [r for r in modules[m].requires if r not in app.markets]
        if absent:
            raise UnknownAppError(f"market {m!r} requires {', '.join(absent)} in app {app.name!r}")
    return app


def app_modules(app: AppDeclaration) -> list[AppModule]:
    """The app's modules: its markets in the app's order, the order the session drives them,
    then its features."""
    modules = installed_modules()
    return [modules[m] for m in app.modules]


# -- parameters ------------------------------------------------------------------------------


def param_sections(modules: Iterable[AppModule]) -> list[ParamSection]:
    """Core's section, then the modules' in their order."""
    return [CORE_SECTION, *(m.params for m in modules if m.params is not None)]


def seed_file(home: Path, section: str) -> Path:
    """A section's seed file in the home folder: `config/<section>/params.toml`."""
    return home / "config" / section / "params.toml"


def parameter_service(
    conn: sqlite3.Connection,
    settings: CoreSettings,
    modules: Sequence[AppModule],
    *,
    seeds: Mapping[str, Path] | None = None,
) -> ParameterService:
    """The app's parameters (not loaded yet): its sections, each seeded from its file in the
    home folder unless `seeds` names another (a trial file), and every installed module's
    section for reading a version saved before the sections."""
    sections = param_sections(modules)
    files = {s.name: seed_file(settings.home, s.name) for s in sections}
    return ParameterService(
        conn,
        sections,
        {**files, **(seeds or {})},
        installed=param_sections(installed_modules().values()),
    )
