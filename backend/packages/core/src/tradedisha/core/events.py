"""In-process event bus and the domain events that travel on it."""

from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, TypeVar

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class FeedHealthChanged:
    """The exchange feed's stream changed state."""

    state: str
    last_tick_ts: int | None
    reconnects: int
    subscribed: int
    provider: str


@dataclass(frozen=True)
class AuthChanged:
    state: str


@dataclass(frozen=True)
class CtraderChanged:
    """cTrader's credentials or its spot stream changed: the health frame follows."""

    state: str


@dataclass(frozen=True)
class WindowChanged:
    index: str
    atm: float
    strikes: tuple[float, ...]


@dataclass(frozen=True)
class ParametersChanged:
    version: int
    effective_from_minute_ts: int


@dataclass(frozen=True)
class NewsChanged:
    """The headlines list or its status changed (spec §11)."""


@dataclass(frozen=True)
class SessionReplaced:
    """A login on a new day replaced the earlier day's `Session` with a fresh, started
    one: whatever was wired to the old one wires itself to the new."""


@dataclass(frozen=True)
class CandlesRepaired:
    """A feed gap's carried-forward minutes were replaced with fetched ones: pages
    reload the candles they hold."""

    market: str  # nse, mcx or spot


@dataclass(frozen=True)
class AlertsChanged:
    """What the Ops pane shows changed (`AppState.alerts`, `backup_failed`, `move_done`):
    the health frame follows."""


@dataclass(frozen=True)
class UpdatesChanged:
    """What is known of the app's updates changed (spec §2.6): the health frame follows."""


Event = (
    FeedHealthChanged
    | AuthChanged
    | CtraderChanged
    | WindowChanged
    | ParametersChanged
    | NewsChanged
    | SessionReplaced
    | CandlesRepaired
    | AlertsChanged
    | UpdatesChanged
)
E = TypeVar("E", bound=Event)
Handler = Callable[[Any], Awaitable[None] | None]


class EventBus:
    """Typed publish/subscribe. Handlers may be sync or async; errors are logged, not raised."""

    def __init__(self) -> None:
        self._handlers: dict[type[object], list[Handler]] = defaultdict(list)

    def subscribe(
        self, event_type: type[E], handler: Callable[[E], Awaitable[None] | None]
    ) -> None:
        self._handlers[event_type].append(handler)

    async def publish(self, event: Event) -> None:
        """Run the handlers for the event's exact type in subscription order, awaiting each."""
        for handler in list(self._handlers[type(event)]):
            try:
                result = handler(event)
                if asyncio.iscoroutine(result):
                    await result
            except Exception:
                log.exception("event handler failed for %s", type(event).__name__)
