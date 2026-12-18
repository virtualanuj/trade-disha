"""Everything the API needs to reach, built once in the lifespan."""

from __future__ import annotations

import asyncio
import logging
import sqlite3
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from tradedisha.core.apps import AppDeclaration
from tradedisha.core.clock import MarketClock
from tradedisha.core.config import CoreSettings
from tradedisha.core.connections import AuthState, Connection
from tradedisha.core.events import EventBus, SessionReplaced
from tradedisha.core.market.news import NewsService
from tradedisha.core.market.session import Session
from tradedisha.core.metrics.latency import LatencyTracker
from tradedisha.core.parameters import ParameterService

if TYPE_CHECKING:
    from tradedisha.core.api.signals import SignalPart

log = logging.getLogger(__name__)


@dataclass
class AppState:
    """The long-lived objects, hung on `app.state.td` and reached through `api/deps.State`.

    `session` is swapped on a new trading day, so hold no reference to it across requests.
    """

    settings: CoreSettings
    conn: sqlite3.Connection
    clock: MarketClock
    events: EventBus
    latency: LatencyTracker
    # every connector installed, by name (core:connections.py); each session binds the
    # roles it needs to them
    connections: dict[str, Connection]
    session: Session
    params: ParameterService
    news: NewsService  # headlines (spec §12), apart from the feed
    # each market's signals, in the order they are listed (`api/signals.py`)
    signal_parts: list[SignalPart] = field(default_factory=list)
    app: AppDeclaration | None = None  # what the app is made of (`TRADEDISHA_APP`)
    # one start or swap at a time: two logins together must not both replace the session
    _start_lock: asyncio.Lock = field(default_factory=asyncio.Lock, init=False, repr=False)

    async def start_session(self) -> None:
        """Start the feed, as the Upstox login callback does (spec §14.1).

        A session started on an earlier IST day is replaced first (enhancement 45): left
        running overnight it would open the next morning on yesterday's instruments and a
        candle window of last evening's minutes. The fresh session starts as a process
        restart would (today's instrument file, expiries and strikes, the day's candles
        backfilled), and the WebSocket hub is told to follow it, even when that start
        fails: the old session is already stopped, and a retried login then starts the new
        one in place. Within a day `start` stays idempotent: a second login keeps the
        running session. Logins are taken one at a time, so two at once replace it once.
        """
        async with self._start_lock:
            old = self.session
            day = old.started_day
            if not old.started or day is None or day >= self.clock.today():
                await old.start()
                return
            log.info("new trading day: replacing the session started %s", day)
            await old.stop()
            self.session = old.fresh()
            try:
                await self.session.start()
            finally:
                await self.events.publish(SessionReplaced())

    def exchange_auth(self) -> AuthState:
        """The login of the connection the exchange feed is bound to: `not_required` on
        the synthetic and replay feeds."""
        if self.settings.feed_provider != "upstox":
            return "not_required"
        c = self.connections.get(self.settings.exchange_feed)
        return c.auth_state() if c is not None else "missing"

    def spot_auth(self) -> AuthState:
        """The spot connection's credentials (cTrader's, E65)."""
        c = self.connections.get(self.settings.spot_metals)
        return c.auth_state() if c is not None else "not_configured"
