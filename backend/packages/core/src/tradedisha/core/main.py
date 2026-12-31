"""FastAPI application factory and entry point."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import sqlite3
from collections.abc import AsyncIterator, Coroutine, Mapping
from datetime import date, datetime, time
from importlib.metadata import PackageNotFoundError, version
from typing import cast, get_args

import uvicorn
from fastapi import Depends, FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from tradedisha.core.api.analysis import router as analysis_router
from tradedisha.core.api.app_info import router as app_info_router
from tradedisha.core.api.data import router as data_router
from tradedisha.core.api.deps import require_disclaimer
from tradedisha.core.api.disclaimer import router as disclaimer_router
from tradedisha.core.api.health import router as health_router
from tradedisha.core.api.health import serves_frontend
from tradedisha.core.api.invalid import invalid_request
from tradedisha.core.api.logs import router as logs_router
from tradedisha.core.api.metrics import router as metrics_router
from tradedisha.core.api.page import PageFiles
from tradedisha.core.api.quotes import router as quotes_router
from tradedisha.core.api.raw import RawTap
from tradedisha.core.api.raw import router as raw_router
from tradedisha.core.api.session import router as session_router
from tradedisha.core.api.signals import router as signals_router
from tradedisha.core.api.signed_in import OwnSite, SignedIn, is_loopback
from tradedisha.core.api.ws import WsHub
from tradedisha.core.api.ws import router as ws_router
from tradedisha.core.app_state import AppState
from tradedisha.core.apps import AppDeclaration
from tradedisha.core.appsettings import env_files, load_settings, unread_keys
from tradedisha.core.clock import IST, DrivenClock, MarketClock, epoch_ms_now, ms_to_ist
from tradedisha.core.config import CoreSettings
from tradedisha.core.connections.connector import (
    EXCHANGE_FEED,
    Connection,
    ConnectorContext,
    ConnectorDeclaration,
    bindings,
    installed_connectors,
)
from tradedisha.core.disclaimer import Disclaimer
from tradedisha.core.engine.signal_common import SignalStore
from tradedisha.core.events import AlertsChanged, EventBus, UpdatesChanged
from tradedisha.core.logs import setup_logging
from tradedisha.core.market.days import MarketDays
from tradedisha.core.market.news import NewsFeed, NewsService, load_news_stocks
from tradedisha.core.market.session import Session
from tradedisha.core.metrics.latency import CORE_HOPS, LatencyTracker, sample_loop_lag
from tradedisha.core.modules import AppModule, app_modules, parameter_service, select_app
from tradedisha.core.ops_alerts import backup_failed, move_alerts, move_done
from tradedisha.core.parameters import ParameterService
from tradedisha.core.parameters.model import ParameterSet
from tradedisha.core.store.backup import keep_backing_up
from tradedisha.core.store.day_files import configure as configure_day_files
from tradedisha.core.store.db import connect, installed_schemas, schema_versions
from tradedisha.core.store.move import Copied, move_days, reason_of
from tradedisha.core.updates import Kind, request_file
from tradedisha.core.users import UserError, Users

log = logging.getLogger(__name__)

UPDATES_LOOK_S = 30.0  # how often the app looks at what its deployment wrote (`watch_updates`)
MOVE_CHECK_S = 300.0  # how often the app looks for finished days to move (`move_earlier_days`)
MOVE_RETRY_S = 1800.0  # how long after a move that failed it is tried again
NEW_DAY_CHECK_S = 30.0  # how often the app looks for a new day to start (`watch_new_day`)


def open_connections(
    connectors: Mapping[str, ConnectorDeclaration], ctx: ConnectorContext
) -> dict[str, Connection]:
    """Every installed connector's connection, by name (no network: each logs in or
    connects only when a session opens it)."""
    return {name: decl.open(ctx) for name, decl in connectors.items()}


def app_clock(
    settings: CoreSettings, modules: list[AppModule], source: DrivenClock | None, days: MarketDays
) -> MarketClock:
    """The app's clock: its first market's hours (NSE's, or MCX's in the bullion app), on
    the replay's driven time when there is one."""
    for m in modules:
        clock = m.clock(settings, source, days)
        if clock is not None:
            return clock
    raise RuntimeError("no market of the app gives it a clock")


def market_clocks(
    settings: CoreSettings, modules: list[AppModule], source: DrivenClock | None, days: MarketDays
) -> dict[str, MarketClock]:
    """Every market's own hours, by its name, in the app's order; a module with none is left
    out (spec §2.4)."""
    clocks = ((m.name, m.clock(settings, source, days)) for m in modules)
    return {name: clock for name, clock in clocks if clock is not None}


def build_state(settings: CoreSettings) -> AppState:
    """Construct every long-lived component. No I/O beyond opening the database. The app
    (`TRADEDISHA_APP`) picks the markets and connectors; an unknown one refuses to start."""
    app = select_app(settings.app)
    modules = app_modules(app)
    configure_day_files(settings.day_files_memory_mb)
    driven: DrivenClock | None = None
    if settings.feed_provider == "replay":
        driven = DrivenClock(datetime.now(tz=IST))
    # the app's own packages' tables alone: a file the bullion app made has no NSE tables
    conn = connect(settings.db_path, installed_schemas(["core", *app.connectors, *app.modules]))
    users = open_users(settings, conn)
    days = MarketDays(conn)
    clock = app_clock(settings, modules, driven, days)
    events = EventBus()
    connectors = app_connectors(app)
    # the hops of the app's markets and connectors alone (spec §12)
    latency = LatencyTracker(
        hops=[
            *(h for m in modules for h in m.latency_hops),
            *(h for d in connectors.values() for h in d.latency_hops),
            *CORE_HOPS,
        ]
    )
    params = parameter_service(conn, settings, modules)
    params.load()  # nothing saved yet and an invalid file -> refuse to start
    connections = open_connections(
        connectors, ConnectorContext(settings=settings, conn=conn, events=events)
    )
    session = Session(
        settings,
        conn,
        clock,
        bus=events,
        latency=latency,
        params=lambda: params.params,
        driven_clock=driven,
        connections=connections,
        modules=modules,
        market_days=days,
    )
    session.config_version = lambda: params.current.version
    return AppState(
        settings=settings,
        conn=conn,
        clock=clock,
        events=events,
        latency=latency,
        connections=connections,
        session=session,
        params=params,
        news=build_news(settings, connections, events, params),
        disclaimer=Disclaimer(conn, settings.app),
        users=users,
        signal_parts=[p for m in modules if (p := m.signal_part()) is not None],
        app=app,
        market_clocks=market_clocks(settings, modules, driven, days),
    )


def open_users(settings: CoreSettings, conn: sqlite3.Connection) -> Users | None:
    """Who may sign in, with those the settings add (spec §9.6); None with `sign_in` off. On
    with nobody to sign in, the app does not start: it must never come up open instead."""
    if not settings.sign_in:
        return None
    users = Users(conn)
    try:
        users.seed({name: key.get_secret_value() for name, key in settings.users.items()})
        if not users.all():
            raise UserError(
                "TRADEDISHA_SIGN_IN is on and there is no user: add one with"
                " `make user-add NAME=...` (in a bundle, `./run.sh user add NAME`)"
            )
    except UserError as exc:
        log.critical("not started: %s", exc)
        conn.close()
        raise
    return users


def app_connectors(app: AppDeclaration) -> dict[str, ConnectorDeclaration]:
    """The installed connectors the app is made of."""
    return {n: d for n, d in installed_connectors().items() if n in app.connectors}


def build_news(
    settings: CoreSettings,
    connections: Mapping[str, Connection],
    events: EventBus,
    params: ParameterService,
) -> NewsService:
    """The headlines poller (spec §11), on the exchange feed's connection. A bad stock
    list is shown in the panel, not raised."""
    config_error = None
    try:
        stocks = load_news_stocks(settings.news_stocks_file)
    except ValueError as exc:
        log.error("headlines off: %s: %s", settings.news_stocks_file.name, exc)
        stocks, config_error = (), f"{settings.news_stocks_file.name}: {exc}"
    source = connections.get(settings.exchange_feed)
    return NewsService(
        source=cast("NewsFeed", source) if source is not None else None,
        events=events,
        stocks=stocks,
        poll_seconds=lambda: params.params.core.news.poll_seconds,
        config_error=config_error,
    )


def lapse_left_waiting(state: AppState) -> None:
    """End the signals an earlier run left waiting (spec §20.1), whether or not the feed can
    start: the page lists the day's signals without it too."""
    left = SignalStore(state.conn).lapse_left_waiting(state.clock.now_ms())
    if left:
        log.info("signals left waiting by an earlier run, now lapsed: %d", left)


async def start_feed(state: AppState) -> None:
    """Start the feed now if we can; a live feed without a login waits for the callback. The
    signals an earlier run left are ended first, either way."""
    lapse_left_waiting(state)
    cfg = state.settings
    if state.exchange_auth() in ("missing", "expired"):
        how = "save an Analytics Token in Admin -> Upstox"
        if state.exchange_login() == "daily":
            how = "open the app and press Login"
        log.warning("feed=upstox waiting for login: %s", how)
        return
    try:
        await state.session.start()
    except Exception:
        if cfg.feed_provider != "upstox":
            raise
        # Keep the app up so the trader can see the problem and log in again to retry.
        log.exception("the live feed did not start")
        return
    names = ",".join(state.session.markets)
    log.info("app=%s feed=%s markets=%s", cfg.app, cfg.feed_provider, names)


async def stop_all(state: AppState, hub: WsHub, tap: RawTap) -> None:
    """Shutdown: what reads the session, the session, then the connections it used."""
    await state.news.stop()
    await hub.stop()
    await tap.stop()
    await state.session.stop()
    for c in state.connections.values():
        with contextlib.suppress(Exception):
            await c.close()


@contextlib.asynccontextmanager
async def beside(work: Coroutine[None, None, None], name: str) -> AsyncIterator[None]:
    """Run `work` as a task for as long as the block lasts."""
    task = asyncio.create_task(work, name=name)
    try:
        yield
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


def back_up_books(state: AppState) -> Coroutine[None, None, None]:
    """The books' daily backup for as long as the app runs (spec §8.3), named by the IST day
    of the wall clock, in a replay too: it is this machine's safeguard, not the market's. One that
    fails is an alert in the Ops pane until one is good."""
    cfg = state.settings
    db, folder, every_s = cfg.db_path, cfg.backup_dir, cfg.backup_minutes * 60.0

    async def ended(exc: Exception | None) -> None:
        failed = None
        if exc is not None:
            at_ms = epoch_ms_now()
            retry_ms = at_ms + int(every_s * 1000)
            failed = await asyncio.to_thread(
                backup_failed, exc, db, folder.resolve(), at_ms=at_ms, retry_ms=retry_ms
            )
        if failed != state.backup_failed:
            state.backup_failed = failed
            await state.events.publish(AlertsChanged())

    return keep_backing_up(
        db,
        folder,
        keep=cfg.backup_keep_days,
        every_s=every_s,
        today=lambda: ms_to_ist(epoch_ms_now()).date(),
        ended=ended,
    )


def moves_days(cfg: CoreSettings) -> bool:
    """Whether this app moves finished days to day files: by its setting, and never in a
    replay, which plays another day than the wall clock's and records no ticks."""
    return cfg.move_market_data and cfg.feed_provider != "replay"


def move_time(cfg: CoreSettings, params: ParameterSet) -> time:
    """When the days before today are moved (IST): the configuration's time when it has one
    (`storage.move_time`), else the settings' (spec §8.4)."""
    saved = params.core.storage.move_time
    return cfg.move_market_data_time if saved is None else saved


def next_try(at_ms: int, move_at: time) -> int:
    """When a move that failed at `at_ms` is tried again: `MOVE_RETRY_S` later, or, past
    midnight, not before the new day's move time."""
    retry_ms = at_ms + int(MOVE_RETRY_S * 1000)
    retry = ms_to_ist(retry_ms)
    due = datetime.combine(retry.date(), move_at, tzinfo=IST)
    return max(retry_ms, int(due.timestamp() * 1000))


async def move_once(state: AppState, today: date) -> list[Copied]:
    """One try at moving every day before `today`: each day moved, and what failed (with an
    `error`). Each is logged and in `feed_events`; an event that cannot be written (the
    disk is full) is left at the log."""
    cfg = state.settings
    feed_log = state.session.feed_log
    heard: list[Copied] = []

    def report(done: Copied) -> None:
        heard.append(done)
        what = f"day={done.day} table={done.table}"
        if done.error is None:
            log.info("market data moved: %s rows=%d", what, done.rows)
            kind, detail = "market_data_moved", f"{what} rows={done.rows}"
        else:
            log.error("market data not moved: %s: %s", what, done.error)
            kind, detail = "market_data_move_failed", f"{what} {done.error}"
        try:
            feed_log.write(epoch_ms_now(), kind, detail)
        except sqlite3.Error:
            log.exception("the feed event was not written: %s", detail)

    try:
        await move_days(
            state.conn,
            cfg.db_path.resolve(),
            today,
            memory_mb=cfg.day_files_memory_mb,
            report=report,
        )
    except Exception as exc:
        log.exception("the move of earlier days' market data failed; they stay in SQLite")
        said = f"{type(exc).__name__}: {exc}"
        heard.append(Copied("", today.isoformat(), error=said, reason=reason_of(exc)))
    return heard


async def move_earlier_days(state: AppState) -> None:
    """Move each finished day's market data out of the database into its day file (spec
    §8.4): once an IST day of the wall clock, from `move_time` on, so an app started later
    moves at its start; and only once the session has started, so never beside a start's own
    settlement of the days it missed. The copy runs in a process of its own; a day that fails
    stays where it is, is an alert in the Ops pane, and is tried again `MOVE_RETRY_S` later,
    until a move succeeds. Never in a replay, whose days are another time's."""
    cfg = state.settings
    if not moves_days(cfg):
        return
    done_for: date | None = None
    moved: list[Copied] = []  # by the day's tries so far
    retry_ms = 0  # on the wall clock, which a sleeping computer does not stop
    while True:
        await asyncio.sleep(MOVE_CHECK_S)
        now_ms = epoch_ms_now()
        now = ms_to_ist(now_ms)
        today = now.date()
        move_at = move_time(cfg, state.params.params)
        if (
            not state.session.started
            or done_for == today
            or now.time() < move_at
            or now_ms < retry_ms
        ):
            continue
        heard = await move_once(state, today)
        failures = [c for c in heard if c.error is not None]
        moved += [c for c in heard if c.error is None]
        ended = epoch_ms_now()
        if failures:
            retry_ms = next_try(ended, move_at)
            log.warning("the move is tried again from %s", f"{ms_to_ist(retry_ms):%d/%m %H:%M}")
            state.move_done = None
        else:
            done_for = today
            if moved:  # nothing to move is no news
                state.move_done = move_done(moved, at_ms=ended)
            moved = []
        state.alerts = move_alerts(failures, cfg.db_path.resolve(), at_ms=ended, retry_ms=retry_ms)
        await state.events.publish(AlertsChanged())


def updates_stamp(cfg: CoreSettings) -> tuple[int, ...]:
    """When the deployment's file and the page's requests last changed; 0 for one not there."""
    files = (cfg.updates_file, *(request_file(cfg.requests_dir, k) for k in get_args(Kind)))
    stamps = []
    for f in files:
        try:
            stamps.append(f.stat().st_mtime_ns)
        except OSError:
            stamps.append(0)
    return tuple(stamps)


async def watch_updates(state: AppState) -> None:
    """Tell the pages when what is known of the app's updates changes (spec §2.6)."""
    seen = updates_stamp(state.settings)
    while True:
        await asyncio.sleep(UPDATES_LOOK_S)
        now = updates_stamp(state.settings)
        if now != seen:
            seen = now
            await state.events.publish(UpdatesChanged())


async def watch_new_day(state: AppState) -> None:
    """Keep the holidays current (a changed file's, and the broker's list:
    `AppState.refresh_market_days`) and, on a lasting token, start each new day
    (`AppState.renew_session`), trying again after a failure. The daily login starts its own
    day, so then there is none to start."""
    while True:
        await asyncio.sleep(NEW_DAY_CHECK_S)
        state.session.market_days.look_again()
        await state.refresh_market_days()
        try:
            if await state.renew_session():
                log.info("new day: the feed was started for %s", state.clock.today())
        except Exception:
            log.exception("the new day's feed did not start; trying again")


def _version(dist: str) -> str:
    try:
        return version(dist)
    except PackageNotFoundError:
        return "?"


def startup_summary(state: AppState) -> str:
    """One line at start (spec §12): what this process is: the app, its packages and their
    versions, the connections and the roles they serve, the feed, the home folder, the `.env`
    files read, and the database with each package's schema version."""
    cfg = state.settings
    packages = ["core", *(m.name for m in state.session.modules), *state.connections]
    versions = ",".join(f"{p}={_version(f'tradedisha-{p}')}" for p in packages)
    if cfg.feed_provider == "upstox":
        roles = bindings(cfg, list(state.connections))
    else:  # replay and synthetic: one stand-in stream for every role
        roles = {EXCHANGE_FEED: cfg.feed_provider}
    bound = ",".join(f"{r}:{c}" for r, c in roles.items()) or "none"
    env = ",".join(p.name for p in env_files(cfg.home, cfg.app) if p.is_file()) or "none"
    schema = ",".join(f"{m}:{v}" for m, v in schema_versions(state.conn).items())
    return (
        f"starting app={cfg.app} packages={versions} roles={bound} feed={cfg.feed_provider}"
        f" home={cfg.home} env={env} db={cfg.db_path} schema={schema}"
    )


def report_unread_keys(settings: CoreSettings) -> None:
    """Keys set in the environment or `.env` that the app ignores, once at start: a typo is
    a warning; another app's key (an NSE key in the bullion app) is only noted."""
    typos, others = unread_keys(settings)
    if typos:
        log.warning("settings no package reads (typos?), ignored: %s", ", ".join(typos))
    if others:
        log.info("settings for the other apps, ignored by %s: %s", settings.app, ", ".join(others))


def refuse_open_bind(cfg: CoreSettings) -> None:
    """The app does not start on an address other machines can reach with nobody asked to sign
    in (spec §9.7): there a page is taken for the app's own when its `Origin` agrees with its
    `Host`, and a website that points a name of its own at this machine passes that. Said
    outright with `open_bind`, it starts."""
    if cfg.sign_in or cfg.open_bind or is_loopback(cfg.bind_host):
        return
    why = (
        f"TRADEDISHA_BIND_HOST is {cfg.bind_host}, which other machines can reach, and"
        " TRADEDISHA_SIGN_IN is off: turn the sign-in on, listen on 127.0.0.1 behind a proxy,"
        " or set TRADEDISHA_OPEN_BIND=true where nothing else reaches the port"
    )
    log.critical("not started: %s", why)
    raise ValueError(why)


def put_checks_in_front(
    app: FastAPI, cfg: CoreSettings, connectors: Mapping[str, ConnectorDeclaration]
) -> None:
    """Close every /api route and every socket to other websites' pages (spec §9.7) and, with
    `sign_in` on, to a browser not signed in, but for signing in and what a connector declares
    (spec §9.6). The one added last looks first. An app that neither check would guard, open
    to other machines with no sign-in, is not started."""
    refuse_open_bind(cfg)
    if cfg.sign_in:
        paths = [p for d in connectors.values() for p in d.open_paths]
        app.add_middleware(SignedIn, open_paths=paths)
    local = not cfg.sign_in and is_loopback(cfg.bind_host)
    app.add_middleware(OwnSite, origins=cfg.cors_origins, local=local)


COMPRESS_FROM = 1024
"""bytes: an answer smaller than this is sent as it is (compressing it saves nothing)"""
COMPRESS_LEVEL = 4
"""gzip's effort, of 9: compressing runs on the event loop, and at 4 the page's code takes half
the time of 9 for a twentieth more bytes, which a server's slower core feels and a link does not"""


def answer_browsers(app: FastAPI, cfg: CoreSettings) -> None:
    """The development page's origin may call the API, and the page's files and the larger
    answers go compressed (spec §12.3); a socket's frames are not this one's concern."""
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(GZipMiddleware, minimum_size=COMPRESS_FROM, compresslevel=COMPRESS_LEVEL)


def create_app(settings: CoreSettings | None = None) -> FastAPI:
    """Build the application. CoreSettings can be injected for tests.

    Run for real (no settings: `uvicorn` calls the factory, in the reload worker too), it
    sets up the log: the terminal and the rotating file under `log_dir`. Tests
    inject settings and leave the process's logging as it is.
    """
    own = settings is None
    if settings is None:
        cfg = load_settings()
        _, unknown = setup_logging(cfg.log_dir, cfg.app, level=cfg.log_level, levels=cfg.log_levels)
        if unknown:
            log.warning("log levels for no package or logger, ignored: %s", ", ".join(unknown))
        report_unread_keys(cfg)
    else:
        cfg = settings

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        """Build the state and start the feed (or leave it waiting for a login), the WS hub,
        raw tap and headlines; on shutdown stop them all and close the database last."""
        state = build_state(cfg)
        app.state.td = state
        if own:
            log.info("%s", startup_summary(state))
        hub = WsHub(state)
        app.state.ws_hub = hub
        tap = RawTap(state)  # the Live Feeds drawer's broker ticks
        app.state.raw_tap = tap
        lag_task = asyncio.create_task(sample_loop_lag(state.latency), name="loop-lag")
        await state.refresh_market_days()  # first: the start settles trades by the calendar
        await start_feed(state)
        hub.start()
        tap.start()
        state.news.start()
        try:
            async with (
                beside(watch_new_day(state), "new-day"),  # ends before the rest stops
                beside(back_up_books(state), "backup"),
                beside(move_earlier_days(state), "move-days"),
                beside(watch_updates(state), "updates"),
            ):
                yield
        finally:
            await stop_all(state, hub, tap)
            lag_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await lag_task
            state.conn.close()

    declared = select_app(cfg.app)
    connectors = app_connectors(declared)
    app = FastAPI(
        title="TradeDisha",
        lifespan=lifespan,
        # the API's own description is for the owner's machine, not for strangers
        openapi_url=None if cfg.sign_in else "/openapi.json",
        exception_handlers={RequestValidationError: invalid_request},
    )
    put_checks_in_front(app, cfg, connectors)
    answer_browsers(app, cfg)
    modules = app_modules(declared)
    # each connector's own routes (its login, its settings drawer)
    connector_routers = [r for d in connectors.values() for r in d.routers]
    rest = (
        health_router,
        *connector_routers,
        # each module's, before `signals_router`: a fixed /signals/... path is no id
        *(r for m in modules for r in m.routers()),
        analysis_router,
        signals_router,
        data_router,
        app_info_router,
        logs_router,
        quotes_router,
    )
    for r in rest:  # no change before the day's disclaimer is accepted (spec §9.5)
        app.include_router(r, prefix="/api", dependencies=[Depends(require_disclaimer)])
    # but accepting it, signing in, and the page's own timings, which change nothing of the user's
    for r in (disclaimer_router, session_router, metrics_router):
        app.include_router(r, prefix="/api")
    sockets = (ws_router, raw_router, *(r for m in modules for r in m.ws_routers()))
    for r in sockets:  # at the root
        app.include_router(r)
    if serves_frontend(cfg):
        # Last, so /api and /ws win. The web app uses hash routes, so no fallback is needed.
        app.mount("/", PageFiles(directory=cfg.frontend_dist, html=True), name="web")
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
