"""An app with accounts over HTTP and its sockets: closed by default, and what each type of
user is given. The accounts' own rules are in core's test_accounts.py."""

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from starlette.testclient import WebSocketTestSession
from starlette.websockets import WebSocketDisconnect

from tradedisha.core.accounts import AccountError
from tradedisha.core.api.signed_in import OPEN_PATHS
from tradedisha.core.clock import epoch_ms_now
from tradedisha.core.codes import STEP_MS, totp
from tradedisha.core.config import OwnerSeed
from tradedisha.core.main import create_app
from tradedisha.core.store.admin_keys import new_secret
from tradedisha.testsupport.app import next_frame, read_hello
from tradedisha.testsupport.settings import FullSettings

OWNER_PHONE = "9800000001"
ASHA = "9800000002"
OWNER_KEY = new_secret()
TRADE_ROUTES = {
    "GET /api/bank",
    "GET /api/bank/statement",
    "GET /api/journal/stats",
    "GET /api/paper-trades",
    "GET /api/paper-trades/ticket",
    "GET /api/paper-trades/{trade_id}",
    "GET /api/paper-trades/{trade_id}/path",
    "PATCH /api/paper-trades/{trade_id}/levels",
    "PATCH /api/paper-trades/{trade_id}/product",
    "POST /api/paper-trades",
    "POST /api/paper-trades/manual",
    "POST /api/paper-trades/{trade_id}/close",
}
OPEN_ROUTES = {
    "GET /api/health",
    "GET /api/session",
    "POST /api/session",
    "DELETE /api/session",
    "POST /api/session/terms",
    "GET /api/terms",
    "POST /api/register/open",
    "POST /api/register/accept",
    "POST /api/register/confirm",
    "GET /api/auth/callback",
}
OWNER_ROUTES = {
    "GET /api/admin/lock",
    "POST /api/admin/lock",
    "POST /api/admin/unlock",
    "POST /api/admin/touch",
    "GET /api/admin/keys",
    "PUT /api/admin/switch",
    "DELETE /api/admin/keys/{key_id}",
    "GET /api/users",
    "POST /api/users",
    "PATCH /api/users/{user_id}",
    "DELETE /api/users/{user_id}",
    "POST /api/users/{user_id}/link",
    "DELETE /api/users/{user_id}/phones/{phone_id}",
    "PUT /api/sharing",
    "DELETE /api/sharing",
    "PUT /api/parameters",
    "GET /api/parameters/schema",
    "GET /api/parameters/versions",
    "POST /api/parameters/versions/{version}/revert",
    "PUT /api/parameters/factors/{scope}/{name}",
    "GET /api/data/usage",
    "POST /api/data/prune-ticks",
    "GET /api/logs",
    "GET /api/logs/feed-events",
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
}


@pytest.fixture
def shared(settings: FullSettings, tmp_path: Path) -> FullSettings:
    terms = tmp_path / "terms.md"
    terms.write_text("Version: 1\nDate: 22/12/2026\n\nFor education only.\n")
    owner = OwnerSeed(name="Anu", phone=OWNER_PHONE, key=SecretStr(OWNER_KEY))
    change = {"accounts": True, "owner": owner, "terms_file": terms}
    return settings.model_copy(update=change)


@pytest.fixture
def app(shared: FullSettings) -> Iterator[TestClient]:
    with TestClient(create_app(shared)) as c:
        yield c


def _browser(app: TestClient) -> TestClient:
    """Another browser on the same running app."""
    other = TestClient(app.app)
    other.portal = app.portal
    return other


def _code(secret: str, steps: int = 0) -> str:
    return totp(secret, epoch_ms_now() // STEP_MS + steps)


def _owner(app: TestClient) -> TestClient:
    b = _browser(app)
    r = b.post("/api/session", json={"phone": OWNER_PHONE, "code": _code(OWNER_KEY)})
    assert r.status_code == 204, r.text
    return b


def _viewer(app: TestClient, owner: TestClient) -> tuple[TestClient, int]:
    """A registered viewer's browser, and their id."""
    asha = {"name": "Asha", "phone": ASHA, "role": "viewer"}
    invited = owner.post("/api/users", json=asha).json()
    b, token = _browser(app), invited["token"]
    said = b.post("/api/register/open", json={"token": token}).json()
    assert said == {"name": "Asha", "role": "viewer", "terms_needed": True}
    assert b.post("/api/register/accept", json={"token": token}).status_code == 409
    pair = b.post("/api/register/accept", json={"token": token, "version": "1"}).json()
    assert pair["qr"].startswith("data:image/png;base64,")
    r = b.post("/api/register/confirm", json={"token": token, "code": _code(pair["secret"])})
    assert r.status_code == 204, r.text
    assert b.post("/api/register/open", json={"token": token}).status_code == 410
    return b, invited["user_id"]


def _read_on(ws: WebSocketTestSession) -> None:
    for _ in range(5_000):
        ws.receive_text()


def _routes(settings: FullSettings) -> set[str]:
    paths = create_app(settings.model_copy(update={"accounts": False})).openapi()["paths"]
    return {f"{m.upper()} {path}" for path, methods in paths.items() for m in methods}


def _call(b: TestClient, route: str) -> int:
    method, path = route.split(" ")
    path = path.replace("{", "").replace("}", "")
    return int(b.request(method, path, follow_redirects=False).status_code)


def test_a_stranger_reaches_only_the_open_routes(app: TestClient, shared: FullSettings) -> None:
    routes = _routes(shared)
    assert routes >= OPEN_ROUTES | OWNER_ROUTES | TRADE_ROUTES
    assert {r.split(" ")[1] for r in OPEN_ROUTES} == OPEN_PATHS | {"/api/auth/callback"}
    for route in sorted(routes - OPEN_ROUTES):
        assert _call(app, route) == 401, route
    assert app.get("/api/quotes").json() == {"detail": "sign_in"}
    assert app.get("/api/nothing-here").status_code == 401
    assert app.get("/openapi.json").status_code == 404
    assert app.get("/api/health").json() == {"status": "ok", "app": "full"}
    said = app.get("/api/session").json()
    assert said == {"accounts": True, "user": None, "terms_needed": False}


@pytest.mark.parametrize("path", ["/ws", "/ws/raw", "/ws/next-chain/NIFTY"])
def test_a_stranger_opens_no_socket(app: TestClient, path: str) -> None:
    with pytest.raises(WebSocketDisconnect), app.websocket_connect(path):
        pass


def test_a_viewer_sees_the_market_and_nothing_of_trades_or_admin(
    app: TestClient, shared: FullSettings
) -> None:
    """Every route is classed: a new one must be put in a list above, or be fit for a viewer."""
    viewer, _ = _viewer(app, _owner(app))
    for route in sorted(OWNER_ROUTES | TRADE_ROUTES):
        assert _call(viewer, route) == 403, route
    seen = _routes(shared) - OWNER_ROUTES - TRADE_ROUTES - OPEN_ROUTES
    assert seen == {
        "GET /api/bias/{index}",
        "GET /api/bias/{index}/history",
        "GET /api/bullion",
        "GET /api/bullion/{metal}/candles",
        "GET /api/candles/{index}",
        "GET /api/chain/{index}",
        "GET /api/chart/{name}",
        "GET /api/flow",
        "GET /api/instruments",
        "GET /api/metrics",
        "GET /api/option-chart/{index}",
        "GET /api/parameters",
        "GET /api/parameters/versions/{version}",
        "GET /api/quotes",
        "GET /api/signals",
        "GET /api/signals/active",
        "GET /api/signals/gates",
        "GET /api/signals/scorecard",
        "GET /api/signals/{signal_id}",
        "GET /api/stats/{index}",
        "POST /api/metrics/client",
        "POST /api/option-chart/{index}/refresh",
    }
    for route in sorted(seen):
        assert _call(viewer, route) not in (401, 403), route
    assert viewer.get("/api/health").json()["market_status"]
    for path in ("/api/parameters", "/api/parameters/versions/1"):
        body = viewer.get(path).json()
        assert "nse" in body["params"], path
        assert "trade" not in json.dumps(list(body["params"])), path


def test_a_viewers_live_page_has_no_trades(app: TestClient) -> None:
    owner = _owner(app)
    viewer, _ = _viewer(app, owner)
    with owner.websocket_connect("/ws") as ws:
        mine = read_hello(ws)["payload"]
    with viewer.websocket_connect("/ws") as ws:
        theirs = read_hello(ws)["payload"]
        assert set(mine) - set(theirs) == {"paper_trades", "bank"}
        assert "trade" in mine["parameters"]["params"]
        assert "trade" not in theirs["parameters"]["params"]
        saved = owner.put("/api/parameters/factors/NIFTY/pcr", json={"enabled": False})
        assert saved.status_code == 200, saved.text
        frame = next_frame(ws, "parameters")  # the bank's frame would have followed it
        assert "trade" not in frame["payload"]["params"]
        kinds = {json.loads(ws.receive_text())["type"] for _ in range(200)}
        assert not {"bank", "paper_trade"} & kinds


def test_a_removed_viewers_page_is_closed_at_once(app: TestClient) -> None:
    owner = _owner(app)
    viewer, user_id = _viewer(app, owner)
    with viewer.websocket_connect("/ws") as ws:
        read_hello(ws)
        assert owner.delete(f"/api/users/{user_id}").status_code == 200
        with pytest.raises(WebSocketDisconnect) as e:
            _read_on(ws)
        assert e.value.code == 4401
    assert viewer.get("/api/quotes").status_code == 401


def test_admin_asks_the_owner_for_a_code_again_once_locked(app: TestClient) -> None:
    owner = _owner(app)
    assert owner.get("/api/logs").status_code == 200
    assert owner.post("/api/admin/lock").json()["unlocked"] is False
    assert owner.get("/api/logs").json() == {"detail": "admin_locked"}
    assert owner.get("/api/quotes").status_code == 200  # still signed in
    r = owner.post("/api/admin/unlock", json={"code": _code(OWNER_KEY, 1)})
    assert r.json()["unlocked"], r.text
    assert owner.get("/api/logs").status_code == 200


def test_the_cookie_and_signing_out(app: TestClient) -> None:
    b = _browser(app)
    r = b.post(
        "https://testserver/api/session", json={"phone": OWNER_PHONE, "code": _code(OWNER_KEY)}
    )
    cookie = r.headers["set-cookie"]
    for part in ("HttpOnly", "SameSite=strict", "Secure", "Max-Age=604800"):
        assert part in cookie
    owner = _browser(app)
    owner.post("/api/session", json={"phone": OWNER_PHONE, "code": _code(OWNER_KEY, 1)})
    assert owner.get("/api/session").json()["user"] == {"name": "Anu", "role": "admin"}
    assert owner.delete("/api/session").status_code == 204
    assert owner.get("/api/session").json()["user"] is None


def test_wrong_codes_say_when_to_try_again(app: TestClient) -> None:
    wrong = {"phone": "9811111111", "code": "123456"}
    codes = [app.post("/api/session", json=wrong) for _ in range(5)]
    assert [r.status_code for r in codes] == [401, 401, 401, 401, 429]
    assert 290 <= int(codes[-1].headers["retry-after"]) <= 300


def test_another_sites_page_is_refused(app: TestClient) -> None:
    owner = _owner(app)
    evil = {"origin": "https://evil.example"}
    assert owner.get("/api/quotes", headers=evil).status_code == 403
    assert owner.get("/api/quotes", headers={"origin": "http://testserver"}).status_code == 200
    with pytest.raises(WebSocketDisconnect), owner.websocket_connect("/ws", headers=evil):
        pass


def test_the_users_list_shows_no_key(app: TestClient) -> None:
    owner = _owner(app)
    _viewer(app, owner)
    r = owner.get("/api/users")
    anu, asha = r.json()["users"]
    assert (anu["role"], anu["phone"], len(anu["phones"])) == ("admin", "+919800000001", 1)
    assert (asha["registered"], asha["terms_version"], asha["link_ends_at"]) == (True, "1", None)
    assert OWNER_KEY not in r.text
    assert r.json()["sharing"]["needed"] is False
    trader = {"name": "B", "phone": "9800000003", "role": "trader"}
    assert owner.post("/api/users", json=trader).status_code == 409


def test_the_consents_are_recorded_and_withdrawn(app: TestClient) -> None:
    owner = _owner(app)
    held = {"given_by": "Someone", "given_on": "2026-12-01", "reference": "letter 7"}
    blank = held | {"reference": "  "}
    ahead = held | {"given_on": "2099-01-01"}
    for bad in (blank, ahead):
        assert owner.put("/api/sharing", json={"market_data": held, "sebi": bad}).status_code == 422
    r = owner.put("/api/sharing", json={"market_data": held, "sebi": held})
    assert r.json()["sharing"]["sebi"] == held
    assert owner.delete("/api/sharing").json()["sharing"]["sebi"] is None


def test_new_terms_shut_the_page_until_accepted(shared: FullSettings) -> None:
    with TestClient(create_app(shared)) as c:
        viewer, _ = _viewer(c, _owner(c))
        cookies = dict(viewer.cookies)
    shared.terms_file.write_text("Version: 2\nDate: 23/12/2026\n\nNew.\n")
    with TestClient(create_app(shared), cookies=cookies) as c:
        assert c.get("/api/session").json()["terms_needed"] is True
        assert c.get("/api/quotes").json() == {"detail": "terms_needed"}
        with pytest.raises(WebSocketDisconnect), c.websocket_connect("/ws"):
            pass
        version = c.get("/api/terms").json()["version"]
        assert c.post("/api/session/terms", json={"version": version}).status_code == 204
        assert c.get("/api/quotes").status_code == 200


def test_accounts_without_an_owner_do_not_start(shared: FullSettings) -> None:
    app = create_app(shared.model_copy(update={"owner": None}))
    with pytest.raises(AccountError, match="owner-new"), TestClient(app):
        pass


def test_without_accounts_the_page_is_the_owners(client: TestClient) -> None:
    said = client.get("/api/session").json()
    user = {"name": "Owner", "role": "admin"}
    assert said == {"accounts": False, "user": user, "terms_needed": False}
    assert client.get("/api/users").status_code == 404
    assert client.post("/api/session", json={"phone": ASHA, "code": "1"}).status_code == 404
