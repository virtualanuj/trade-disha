"""Health endpoint: app, market status, auth, feed."""

from __future__ import annotations

from dataclasses import asdict

from fastapi import APIRouter

from tradedisha.core import __version__
from tradedisha.core.api.deps import State
from tradedisha.core.api.schemas import (
    BannerOut,
    ConnectionOut,
    FeedHealthOut,
    HealthResponse,
)
from tradedisha.core.app_state import AppState
from tradedisha.core.config import CoreSettings
from tradedisha.core.updates import pending, read_updates

router = APIRouter()


def serves_frontend(settings: CoreSettings) -> bool:
    """True when this backend also serves the built web app (`make start`)."""
    return settings.serve_frontend and (settings.frontend_dist / "index.html").is_file()


def feed_health_out(state: AppState) -> FeedHealthOut:
    """The exchange feed's socket state; the tick age is against the market clock, so in a
    replay it reads as it did live."""
    h = state.session.health()
    age = None if h.last_tick_ts is None else max(0, state.clock.now_ms() - h.last_tick_ts)
    return FeedHealthOut(
        state=h.state,
        last_tick_ts=h.last_tick_ts,
        tick_age_ms=age,
        reconnects=h.reconnects,
        subscribed=h.subscribed,
        provider=h.provider,
        limited=h.limited,
    )


def connections_out(state: AppState) -> list[ConnectionOut]:
    """Each connection the session opened its roles on, with the roles bound to it."""
    hub = state.session.hub
    if hub is None:
        return []
    roles: dict[str, list[str]] = {}
    for role, name in hub.roles.items():
        roles.setdefault(name, []).append(role)
    return [
        ConnectionOut(
            name=name,
            roles=roles[name],
            state=h.state,
            auth=h.auth,
            subscribed=h.subscribed,
            reconnects=h.reconnects,
            limited=h.limited,
        )
        for name, h in hub.health().items()
    ]


def status_banner(state: AppState) -> BannerOut | None:
    """Why the screen is not live, most important reason first: the login, then the app's
    first market (its hours, a start not yet made, a gap). None when all is well."""
    auth = state.exchange_auth()
    if auth in ("missing", "expired"):
        what = "token" if state.exchange_login() == "token" else "login"
        return BannerOut(code=f"{what}_{auth}", level="error")
    session = state.session
    primary = session.primary()
    if primary is None:
        return None if session.started else BannerOut(code="feed_not_started", level="error")
    b = primary.banner(session.started)
    return None if b is None else BannerOut(code=b.code, level=b.level, since_ms=b.since_ms)


def market_parts(state: AppState) -> dict[str, object]:
    """What each loaded market adds to the health body (bullion: its MCX status)."""
    out: dict[str, object] = {}
    for part in state.session.parts:
        out.update(part.health_part())
    return out


def update_state(settings: CoreSettings) -> str:
    """What the Admin button says of the app's updates (spec §2.6)."""
    if pending(settings.requests_dir) is not None:
        return "upgrading"
    updates = read_updates(settings.updates_file)
    return "none" if updates is None else updates.state()


def build_health(state: AppState) -> HealthResponse:
    """`/health`, the `health` frame and `hello`'s health: one body for all three."""
    s = state.session
    body: dict[str, object] = {
        "status": "ok",
        "app": state.settings.app,
        "version": __version__,
        "market_status": state.clock.status(),
        "now_ms": state.clock.now_ms(),
        "auth": state.exchange_auth(),
        "login": state.exchange_login(),
        "ctrader": state.spot_auth(),
        "feed": feed_health_out(state),
        "connections": connections_out(state),
        "replay_day": s.replay_day.isoformat() if s.replay_day else None,
        "feed_live": s.feed_live(),
        "banner": status_banner(state),
        "serves_frontend": serves_frontend(state.settings),
        "build": state.settings.build,
        "update": update_state(state.settings),
        "modules": [m.name for m in s.modules],
        "alerts": [asdict(a) for a in state.alerts],
        "backup_failed": asdict(state.backup_failed) if state.backup_failed else None,
        "move_done": asdict(state.move_done) if state.move_done else None,
    }
    return HealthResponse.model_validate(body | market_parts(state))


@router.get("/health", response_model=HealthResponse)
async def health(state: State) -> HealthResponse:
    return build_health(state)
