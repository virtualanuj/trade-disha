"""Health endpoint: app, market status, auth, feed."""

from __future__ import annotations

from fastapi import APIRouter

from tradedisha.core import __version__
from tradedisha.core.api.deps import State
from tradedisha.core.api.schemas import (
    BannerOut,
    BullionStatusOut,
    ConnectionOut,
    FeedHealthOut,
    HealthResponse,
)
from tradedisha.core.app_state import AppState
from tradedisha.core.config import Settings

router = APIRouter()


def serves_frontend(settings: Settings) -> bool:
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
    """Why the screen is not live, most important reason first. None when all is well."""
    auth = state.exchange_auth()
    if auth == "missing":
        return BannerOut(code="login_missing", level="error")
    if auth == "expired":
        return BannerOut(code="login_expired", level="error")
    session = state.session
    if session.enforce_hours:
        market = state.clock.status()
        if market != "live":
            code = "market_closed" if market == "closed" else market
            return BannerOut(code=code, level="info")
    if not session.started:
        return BannerOut(code="feed_not_started", level="error")
    if not session.feed_live():
        since = session.gap_since or session.last_index_tick_ts
        return BannerOut(code="feed_gap", level="error", since_ms=since)
    return None


def bullion_status_out(state: AppState) -> BullionStatusOut | None:
    st = state.session.bullion_status()
    return None if st is None else BullionStatusOut(status=st[0], since_ms=st[1])


def build_health(state: AppState) -> HealthResponse:
    """`/health`, the `health` frame and `hello`'s health: one body for all three."""
    return HealthResponse(
        status="ok",
        app="tradedisha",
        version=__version__,
        market_status=state.clock.status(),
        now_ms=state.clock.now_ms(),
        auth=state.exchange_auth(),
        ctrader=state.spot_auth(),
        feed=feed_health_out(state),
        connections=connections_out(state),
        replay_day=state.session.replay_day.isoformat() if state.session.replay_day else None,
        feed_live=state.session.feed_live(),
        banner=status_banner(state),
        bullion=bullion_status_out(state),
        serves_frontend=serves_frontend(state.settings),
    )


@router.get("/health", response_model=HealthResponse)
async def health(state: State) -> HealthResponse:
    return build_health(state)
