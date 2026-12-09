"""Everything the API needs to reach, built once in the lifespan."""

from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass

from tradedisha.auth import AuthService
from tradedisha.clock import MarketClock
from tradedisha.config import Settings
from tradedisha.events import EventBus, SessionReplaced
from tradedisha.market.news import NewsService
from tradedisha.market.session import FeedSession
from tradedisha.metrics.latency import LatencyTracker
from tradedisha.parameters import ParameterService

log = logging.getLogger(__name__)


@dataclass
class AppState:
    settings: Settings
    conn: sqlite3.Connection
    clock: MarketClock
    events: EventBus
    latency: LatencyTracker
    auth: AuthService
    session: FeedSession
    params: ParameterService
    news: NewsService  # headlines (spec §6.7), apart from the feed

    async def start_session(self) -> None:
        """Start the feed, as the Upstox login callback does (spec §4).

        A session started on an earlier IST day is replaced first (enhancement 45): left
        running overnight it would open the next morning on yesterday's instruments and a
        candle window of last evening's minutes. The fresh session starts as a process
        restart would (today's instrument file, expiries and strikes, the day's candles
        backfilled), and the WebSocket hub is told to follow it. Within a day `start`
        stays idempotent: a second login keeps the running session.
        """
        old = self.session
        if old.started and old.started_day is not None and old.started_day < self.clock.today():
            log.info("new trading day: replacing the session started %s", old.started_day)
            await old.stop()
            self.session = old.fresh()
            await self.session.start()
            await self.events.publish(SessionReplaced())
            return
        await self.session.start()
