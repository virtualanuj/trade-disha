"""Everything the API needs to reach, built once in the lifespan."""

from __future__ import annotations

import asyncio
import logging
import sqlite3
import time as _time
from dataclasses import dataclass, field
from datetime import datetime, time
from typing import TYPE_CHECKING

from tradedisha.core.apps import AppDeclaration
from tradedisha.core.clock import IST, MarketClock, epoch_ms_now
from tradedisha.core.config import CoreSettings
from tradedisha.core.connections.connector import AuthState, Connection, LoginKind
from tradedisha.core.connections.sources import MarketDaySource
from tradedisha.core.disclaimer import Disclaimer
from tradedisha.core.events import EventBus, SessionReplaced
from tradedisha.core.market.news import NewsService
from tradedisha.core.market.session import Session
from tradedisha.core.metrics.latency import LatencyTracker
from tradedisha.core.ops_alerts import BackupFailed, MoveDone, OpsAlert
from tradedisha.core.parameters import ParameterService
from tradedisha.core.users import Users

if TYPE_CHECKING:
    from tradedisha.core.api.signals import SignalPart

log = logging.getLogger(__name__)

# On a lasting token the app starts each day itself: once the day's contracts are out, and
# before the first market opens (MCX and NSE's pre-open, 09:00)
NEW_DAY_AT = time(8, 45)
MARKETS_OPEN = time(9, 0)

# The holiday list is asked for hourly, as an exchange can add a day at short notice; sooner
# after a failure. A start waits this long for it at most.
DAYS_EVERY_S = 3600.0
DAYS_RETRY_S = 600.0
DAYS_TIMEOUT_S = 5.0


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
    # every connector installed, by name (core:connections/connector.py); each session binds the
    # roles it needs to them
    connections: dict[str, Connection]
    session: Session
    params: ParameterService
    news: NewsService  # headlines (spec §11), apart from the feed
    disclaimer: Disclaimer  # accepted once a day before anything can be changed (spec §9.5)
    users: Users | None = None  # who may sign in (spec §9.6); None: `sign_in` is off
    # each market's signals, in the order they are listed (`api/signals.py`)
    signal_parts: list[SignalPart] = field(default_factory=list)
    app: AppDeclaration | None = None  # what the app is made of (`TRADEDISHA_APP`)
    # each market's own hours, by its name; `clock` is the first one's (`/up`, spec §2.4)
    market_clocks: dict[str, MarketClock] = field(default_factory=dict)
    # what the admin has to see to (the Ops pane), with `AlertsChanged`: of the move, replaced
    # whole by each, and of the books' backup, None once one is good
    alerts: list[OpsAlert] = field(default_factory=list)
    backup_failed: BackupFailed | None = None
    move_done: MoveDone | None = None  # the last move that went well, since the app started
    # when the holiday list is next asked for, on the process's own timer
    _days_due: float = field(default=0.0, init=False, repr=False)
    # one start or swap at a time: two logins together must not both replace the session
    _start_lock: asyncio.Lock = field(default_factory=asyncio.Lock, init=False, repr=False)

    async def start_session(self, since: datetime | None = None) -> None:
        """Start the feed, as the Upstox login callback does (spec §13.1).

        A session started on an earlier IST day is replaced first: left
        running overnight it would open the next morning on yesterday's instruments and a
        candle window of last evening's minutes. The fresh session starts as a process
        restart would (today's instrument file, expiries and strikes, the day's candles
        backfilled), and the WebSocket hub is told to follow it, even when that start
        fails: the old session is already stopped, and a retried login then starts the new
        one in place. Within a day `start` stays idempotent: a second login keeps the
        running session. Logins are taken one at a time, so two at once replace it once.
        With `since`, a session started before it is replaced too (`renew_session`).
        """
        async with self._start_lock:
            old = self.session
            day = old.started_day
            early = since is not None and old.started_at is not None and old.started_at < since
            if not old.started or day is None or (day >= self.clock.today() and not early):
                await old.start()
                return
            log.info("new trading day: replacing the session started %s", day)
            await old.stop()
            self.session = old.fresh()
            try:
                await self.session.start()
            finally:
                await self.events.publish(SessionReplaced())

    async def renew_session(self) -> bool:
        """On a lasting token nobody logs in each morning, so the app starts the new day
        itself (spec §13.4): from 08:45, a session that is an earlier day's,
        or that has not started, is started for today. One started today before 08:45 (a
        restart just after midnight) is renewed only until the markets open. True when it
        started one; a start that fails raises, and the next call tries again."""
        if self.exchange_login() != "token" or self.exchange_auth() != "valid":
            return False
        now = self.clock.now()
        due = datetime.combine(now.date(), NEW_DAY_AT, tzinfo=IST)
        if now < due:
            return False
        s = self.session
        if s.started and s.started_day == now.date():
            early = s.started_at is not None and s.started_at < due
            if not early or now.time() >= MARKETS_OPEN:
                return False
        await self.start_session(since=due)
        return True

    async def refresh_market_days(self) -> None:
        """Keep the exchanges' holidays and special sessions current from the exchange feed's
        broker (spec §4.1), on the live feed. Every clock reads the new list at
        once. A failure leaves the last list in place, and is tried again later."""
        now = _time.monotonic()
        source: object = self.connections.get(self.settings.exchange_feed)
        if (
            self.settings.feed_provider != "upstox"
            or now < self._days_due
            or not isinstance(source, MarketDaySource)
        ):
            return
        self._days_due = now + DAYS_RETRY_S
        try:
            async with asyncio.timeout(DAYS_TIMEOUT_S):
                days = await source.market_days()
            if self.session.market_days.save(days, epoch_ms_now()):
                log.info("market holidays updated: %d days", len(days))
        except Exception as exc:
            log.warning("market holidays not fetched: %s", type(exc).__name__)
            return
        self._days_due = now + DAYS_EVERY_S

    def exchange_login(self) -> LoginKind:
        """How the exchange feed's connection is logged in to."""
        c = self.connections.get(self.settings.exchange_feed)
        return c.login_kind() if c is not None else "daily"

    def exchange_auth(self) -> AuthState:
        """The login of the connection the exchange feed is bound to: `not_required` on
        the synthetic and replay feeds."""
        if self.settings.feed_provider != "upstox":
            return "not_required"
        c = self.connections.get(self.settings.exchange_feed)
        return c.auth_state() if c is not None else "missing"

    def spot_auth(self) -> AuthState:
        """The spot connection's credentials (cTrader's)."""
        c = self.connections.get(self.settings.spot_metals)
        return c.auth_state() if c is not None else "not_configured"
