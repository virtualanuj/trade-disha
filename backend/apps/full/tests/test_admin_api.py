"""Admin's lock over the API: which routes it covers, the cookie, and the raw socket."""

import re
import time

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from starlette.routing import WebSocketRoute
from starlette.testclient import WebSocketTestSession
from starlette.websockets import WebSocketDisconnect

from tradedisha.core.clock import epoch_ms_now
from tradedisha.core.codes import STEP_MS, totp
from tradedisha.core.main import create_app
from tradedisha.core.store.admin_keys import AdminKeyError, new_secret
from tradedisha.testsupport.app import app_state
from tradedisha.testsupport.settings import FullSettings

LOCKED = {
    "PUT /api/parameters",
    "GET /api/parameters/schema",
    "GET /api/parameters/versions",
    "POST /api/parameters/versions/{version}/revert",
    "PUT /api/parameters/factors/{scope}/{name}",
    "GET /api/data/usage",
    "POST /api/data/prune-ticks",
    "GET /api/logs",
    "GET /api/logs/feed-events",
    "GET /api/admin/keys",
    "PUT /api/admin/switch",
    "DELETE /api/admin/keys/{key_id}",
    "GET /api/auth/login",
    "POST /api/auth/logout",
    "GET /api/upstox",
    "PUT /api/upstox/login",
    "POST /api/upstox/test",
    "DELETE /api/upstox/token",
    "GET /api/ctrader",
    "PUT /api/ctrader/credentials",
    "POST /api/ctrader/refresh",
    "DELETE /api/ctrader/credentials",
    "GET /api/users",
    "POST /api/users",
    "PATCH /api/users/{user_id}",
    "DELETE /api/users/{user_id}",
    "POST /api/users/{user_id}/link",
    "DELETE /api/users/{user_id}/phones/{phone_id}",
    "PUT /api/sharing",
    "DELETE /api/sharing",
}
OPEN = {
    "GET /api/admin/lock",
    "POST /api/admin/lock",
    "POST /api/admin/unlock",
    "POST /api/admin/touch",
    "GET /api/auth/callback",  # Upstox's redirect: its one-time `state` guards it
    "GET /api/parameters",
    "GET /api/parameters/versions/{version}",
    "GET /api/health",
    # signing in (spec §14.6); test_accounts_api.py has what each type of user may call
    "GET /api/session",
    "POST /api/session",
    "DELETE /api/session",
    "POST /api/session/terms",
    "GET /api/terms",
    "POST /api/register/open",
    "POST /api/register/accept",
    "POST /api/register/confirm",
    "GET /api/metrics",
    "POST /api/metrics/client",
    "GET /api/chart/{name}",
    "GET /api/signals",
    "GET /api/signals/active",
    "GET /api/signals/gates",
    "GET /api/signals/scorecard",
    "GET /api/signals/{signal_id}",
    "GET /api/quotes",
    "GET /api/bullion",
    "GET /api/bullion/{metal}/candles",
    "GET /api/chain/{index}",
    "GET /api/flow",
    "GET /api/instruments",
    "GET /api/candles/{index}",
    "GET /api/bias/{index}",
    "GET /api/bias/{index}/history",
    "GET /api/option-chart/{index}",
    "POST /api/option-chart/{index}/refresh",
    "GET /api/stats/{index}",
    "POST /api/paper-trades",
    "GET /api/paper-trades",
    "GET /api/paper-trades/ticket",
    "POST /api/paper-trades/manual",
    "PATCH /api/paper-trades/{trade_id}/levels",
    "PATCH /api/paper-trades/{trade_id}/product",
    "POST /api/paper-trades/{trade_id}/close",
    "GET /api/paper-trades/{trade_id}",
    "GET /api/paper-trades/{trade_id}/path",
    "GET /api/bank",
    "GET /api/bank/statement",
    "GET /api/journal/stats",
}
COOKIE = "tradedisha_admin_8000"


def _add_key(client: TestClient, name: str = "Phone") -> str:
    return app_state(client).admin.keys.add(name, epoch_ms_now()).secret


def _unlock(client: TestClient, secret: str, steps: int = 0) -> None:
    code = totp(secret, epoch_ms_now() // STEP_MS + steps)
    r = client.post("/api/admin/unlock", json={"code": code})
    assert r.status_code == 200, r.text
    assert r.json()["unlocked"]


def _call(client: TestClient, route: str) -> int:
    method, path = route.split(" ")
    path = re.sub(r"\{\w+\}", "1", path)
    return int(client.request(method, path, follow_redirects=False).status_code)


def _read_on(ws: WebSocketTestSession) -> None:
    for _ in range(100):
        ws.receive_text()


def test_every_route_is_classed_as_locked_or_open(settings: FullSettings) -> None:
    """A new route fails here until it is put in one list or the other."""
    paths = create_app(settings).openapi()["paths"]
    http = {f"{m.upper()} {path}" for path, methods in paths.items() for m in methods}
    assert http == LOCKED | OPEN


def test_every_socket_is_known(settings: FullSettings) -> None:
    """`/ws/raw` is the locked one. A new socket fails here until someone decides."""
    app = create_app(settings)
    routers = [getattr(r, "original_router", None) for r in app.routes]
    routes = [*app.routes, *(r for router in routers if router for r in router.routes)]
    sockets = {r.path for r in routes if isinstance(r, WebSocketRoute)}
    assert sockets == {"/ws", "/ws/next-chain/{index}", "/ws/raw"}


def test_no_keys_locks_nothing(client: TestClient) -> None:
    lock = client.get("/api/admin/lock").json()
    assert lock == {"enabled": False, "unlocked": True, "expires_at": None}
    assert client.get("/api/logs").status_code == 200


def test_a_key_locks_every_admin_route_and_no_other(client: TestClient) -> None:
    _add_key(client)
    for route in sorted(LOCKED):
        assert _call(client, route) == 401, route
    for route in sorted(r for r in OPEN if r.startswith("GET")):
        assert _call(client, route) != 401, route
    assert client.get("/api/logs").json() == {"detail": "admin_locked"}


def test_unlock_and_lock(client: TestClient) -> None:
    secret = _add_key(client)
    assert client.post("/api/admin/unlock", json={"code": "12"}).status_code == 401
    code = totp(secret, epoch_ms_now() // STEP_MS)
    r = client.post("/api/admin/unlock", json={"code": code})
    cookie = r.headers["set-cookie"]
    assert cookie.startswith(f"{COOKIE}=")
    assert "HttpOnly" in cookie
    assert "SameSite=strict" in cookie
    assert "Secure" not in cookie  # plain http on the Mac
    assert client.get("/api/logs").status_code == 200
    client.post("/api/admin/lock")
    assert client.get("/api/logs").status_code == 401


def test_the_cookie_is_secure_over_https(client: TestClient) -> None:
    code = totp(_add_key(client), epoch_ms_now() // STEP_MS)
    r = client.post("https://testserver/api/admin/unlock", json={"code": code})
    assert "Secure" in r.headers["set-cookie"]


def test_too_many_wrong_codes_say_when_to_try_again(client: TestClient) -> None:
    _add_key(client)
    codes = [client.post("/api/admin/unlock", json={"code": "x"}) for _ in range(5)]
    assert [r.status_code for r in codes] == [401, 401, 401, 401, 429]
    assert 290 <= int(codes[-1].headers["retry-after"]) <= 300


def test_the_keys_are_listed_by_name_and_removed(client: TestClient) -> None:
    old, new = _add_key(client, "Old"), _add_key(client, "New")
    _unlock(client, new)
    r = client.get("/api/admin/keys")
    assert [k["name"] for k in r.json()] == ["Old", "New"]
    assert old not in r.text
    assert new not in r.text
    first, last = (k["id"] for k in r.json())
    assert client.delete(f"/api/admin/keys/{first}").status_code == 200
    assert client.delete(f"/api/admin/keys/{first}").status_code == 404
    assert client.delete(f"/api/admin/keys/{last}").status_code == 409
    assert [k["name"] for k in client.get("/api/admin/keys").json()] == ["New"]


def test_reading_does_not_keep_admin_open_but_a_touch_does(client: TestClient) -> None:
    _unlock(client, _add_key(client))
    before = client.get("/api/admin/lock").json()["expires_at"]
    time.sleep(0.01)
    client.get("/api/logs")
    assert client.get("/api/admin/lock").json()["expires_at"] == before
    assert client.post("/api/admin/touch").json()["expires_at"] > before


def test_the_raw_socket_is_refused_while_locked_and_closed_on_lock(client: TestClient) -> None:
    secret = _add_key(client)
    with pytest.raises(WebSocketDisconnect), client.websocket_connect("/ws/raw"):
        pass
    _unlock(client, secret)
    with client.websocket_connect("/ws/raw") as ws:
        assert ws.receive_json()["type"] == "raw_hello"
        client.post("/api/admin/lock")
        with pytest.raises(WebSocketDisconnect) as e:
            _read_on(ws)
        assert e.value.code == 4401


def test_the_lock_can_be_switched_off_with_the_keys_kept(client: TestClient) -> None:
    assert client.put("/api/admin/switch", json={"on": True}).status_code == 409  # no key yet
    secret = _add_key(client)
    assert client.put("/api/admin/switch", json={"on": False}).status_code == 401
    _unlock(client, secret)
    off = client.put("/api/admin/switch", json={"on": False}).json()
    assert off == {"enabled": False, "unlocked": True, "expires_at": None}
    client.cookies.clear()
    assert [k["name"] for k in client.get("/api/admin/keys").json()] == ["Phone"]
    assert client.put("/api/admin/switch", json={"on": True}).json()["unlocked"] is False
    assert client.get("/api/logs").status_code == 401


def test_a_server_deployed_with_keys_starts_locked(settings: FullSettings) -> None:
    keys = {"Phone": SecretStr(new_secret())}
    with TestClient(create_app(settings.model_copy(update={"admin_keys": keys}))) as c:
        assert c.get("/api/logs").status_code == 401
        _unlock(c, keys["Phone"].get_secret_value())
        assert c.get("/api/logs").status_code == 200


def test_a_bad_key_in_the_settings_stops_the_start(settings: FullSettings) -> None:
    app = create_app(settings.model_copy(update={"admin_keys": {"Phone": SecretStr("oops!")}}))
    with pytest.raises(AdminKeyError, match="Phone") as e, TestClient(app):
        pass
    assert "oops!" not in str(e.value)
