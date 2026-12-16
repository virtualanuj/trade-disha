"""FastAPI application factory and entry point."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from datetime import datetime

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from tradedisha.bullion.api.signals import BullionSignals
from tradedisha.bullion.api.snapshot import router as bullion_router
from tradedisha.core.api.analysis import router as analysis_router
from tradedisha.core.api.data import router as data_router
from tradedisha.core.api.health import router as health_router
from tradedisha.core.api.health import serves_frontend
from tradedisha.core.api.logs import router as logs_router
from tradedisha.core.api.metrics import router as metrics_router
from tradedisha.core.api.paper import router as paper_router
from tradedisha.core.api.raw import RawTap
from tradedisha.core.api.raw import router as raw_router
from tradedisha.core.api.signals import router as signals_router
from tradedisha.core.api.trade_path import router as trade_path_router
from tradedisha.core.api.ws import WsHub
from tradedisha.core.api.ws import router as ws_router
from tradedisha.core.app_state import AppState
from tradedisha.core.clock import IST, DrivenClock, MarketClock, load_holidays
from tradedisha.core.config import Settings, load_settings
from tradedisha.core.events import EventBus
from tradedisha.core.logs import setup_logging
from tradedisha.core.market.news import NewsService, load_news_stocks
from tradedisha.core.market.session import FeedSession
from tradedisha.core.metrics.latency import LatencyTracker, sample_loop_lag
from tradedisha.core.parameters import ParameterService
from tradedisha.core.store.db import connect
from tradedisha.ctrader.api.routes import router as ctrader_router
from tradedisha.ctrader.auth import CtraderCredentials
from tradedisha.nse.api.chain import router as chain_router
from tradedisha.nse.api.instruments import router as instruments_router
from tradedisha.nse.api.next_chain import router as next_chain_router
from tradedisha.nse.api.signals import NseSignals
from tradedisha.nse.api.signals import router as nse_signals_router
from tradedisha.nse.api.stats import router as stats_router
from tradedisha.upstox.api.auth import router as auth_router
from tradedisha.upstox.auth import AuthService

log = logging.getLogger(__name__)


def build_state(settings: Settings) -> AppState:
    """Construct every long-lived component. No I/O beyond opening the database."""
    driven: DrivenClock | None = None
    source = None
    if settings.feed_provider == "replay":
        driven = DrivenClock(datetime.now(tz=IST))
        source = driven
    clock = MarketClock(
        market_open=settings.market_open,
        market_close=settings.market_close,
        pre_open_start=settings.pre_open_start,
        holidays=load_holidays(settings.holidays_file),
        source=source,
    )
    conn = connect(settings.db_path)
    events = EventBus()
    latency = LatencyTracker()
    params = ParameterService(conn, settings.params_path)
    params.load()  # nothing saved yet and an invalid file -> refuse to start
    auth = AuthService(
        required=settings.feed_provider == "upstox", settings=settings, conn=conn, events=events
    )
    ctrader = CtraderCredentials(settings, conn, events)
    session = FeedSession(
        settings,
        conn,
        clock,
        bus=events,
        latency=latency,
        params=lambda: params.params,
        driven_clock=driven,
        auth=auth,
    )
    session.config_version = lambda: params.current.version
    session.ctrader = ctrader
    return AppState(
        settings=settings,
        conn=conn,
        clock=clock,
        events=events,
        latency=latency,
        auth=auth,
        ctrader=ctrader,
        session=session,
        params=params,
        news=build_news(settings, auth, events, params),
        signal_parts=[NseSignals(), BullionSignals()],
    )


def build_news(
    settings: Settings, auth: AuthService, events: EventBus, params: ParameterService
) -> NewsService:
    """The headlines poller (spec §6.7). A bad stock list is shown in the panel, not raised."""
    config_error = None
    try:
        stocks = load_news_stocks(settings.news_stocks_file)
    except ValueError as exc:
        log.error("headlines off: %s: %s", settings.news_stocks_file.name, exc)
        stocks, config_error = (), f"{settings.news_stocks_file.name}: {exc}"
    return NewsService(
        auth=auth,
        events=events,
        stocks=stocks,
        poll_seconds=lambda: params.params.news.poll_seconds,
        config_error=config_error,
    )


async def start_feed(state: AppState) -> None:
    """Start the feed now if we can; a live feed without a login waits for the callback."""
    cfg = state.settings
    if state.auth.state() in ("missing", "expired"):
        log.warning("feed=upstox waiting for login: open the app and press Login")
        return
    try:
        await state.session.start()
    except Exception:
        if cfg.feed_provider != "upstox":
            raise
        # Keep the app up so the trader can see the problem and log in again to retry.
        log.exception("the Upstox feed did not start")
        return
    log.info("feed=%s indices=%s", cfg.feed_provider, ",".join(state.session.resolved))


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the application. Settings can be injected for tests.

    Run for real (no settings: `uvicorn` calls the factory, in the reload worker too), it
    sets up the log: the terminal and the rotating file under `log_dir` (E60). Tests
    inject settings and leave the process's logging as it is.
    """
    if settings is None:
        cfg = load_settings()
        setup_logging(cfg.log_dir)
    else:
        cfg = settings

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        """Build the state and start the feed (or leave it waiting for a login), the WS hub,
        raw tap and headlines; on shutdown stop them all and close the database last."""
        state = build_state(cfg)
        app.state.td = state
        hub = WsHub(state)
        app.state.ws_hub = hub
        tap = RawTap(state)  # the Data drawer's broker ticks (enhancement 56)
        app.state.raw_tap = tap
        lag_task = asyncio.create_task(sample_loop_lag(state.latency), name="loop-lag")
        await start_feed(state)
        hub.start()
        tap.start()
        state.news.start()
        try:
            yield
        finally:
            await state.news.stop()
            await hub.stop()
            await tap.stop()
            await state.session.stop()
            lag_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await lag_task
            state.conn.close()

    app = FastAPI(title="TradeDisha", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    rest = (
        health_router,
        auth_router,
        ctrader_router,
        instruments_router,
        chain_router,
        analysis_router,
        nse_signals_router,  # before `signals_router`: its /signals/scorecard is no id
        signals_router,
        paper_router,
        trade_path_router,
        metrics_router,
        data_router,
        logs_router,
        stats_router,
        bullion_router,
    )
    for r in rest:
        app.include_router(r, prefix="/api")
    for r in (ws_router, raw_router, next_chain_router):  # the sockets, at the root
        app.include_router(r)
    if serves_frontend(cfg):
        # Last, so /api and /ws win. The web app uses hash routes, so no fallback is needed.
        app.mount("/", StaticFiles(directory=cfg.frontend_dist, html=True), name="web")
    return app


def run() -> None:
    """Start the development server."""
    settings = load_settings()
    uvicorn.run(
        "tradedisha.core.main:create_app",
        factory=True,
        host=settings.bind_host,
        port=settings.bind_port,
        reload=settings.reload,
    )
