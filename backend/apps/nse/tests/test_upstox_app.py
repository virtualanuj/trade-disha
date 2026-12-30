"""The app with the live feed selected but nobody logged in yet."""

import functools
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from tradedisha.core import main
from tradedisha.core.clock import epoch_ms_now
from tradedisha.core.config import CoreSettings
from tradedisha.core.connections.connector import ConnectorContext
from tradedisha.core.engine.signal_common import SignalStore
from tradedisha.core.main import create_app
from tradedisha.core.store.db import connect
from tradedisha.testsupport.app import accept_disclaimer, read_hello
from tradedisha.testsupport.apps import app_settings
from tradedisha.testsupport.outcomes import make_signal


@pytest.fixture
def live_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> CoreSettings:
    # no network: the one call made without a login, for the holidays, is answered here
    nothing = httpx.MockTransport(lambda _req: httpx.Response(200, json={"data": []}))
    context = functools.partial(ConnectorContext, transport=nothing)
    monkeypatch.setattr(main, "ConnectorContext", context)
    return app_settings(
        "nse",
        tmp_path,
        data_dir=tmp_path,
        feed_provider="upstox",
        upstox_api_key="the-key",
        upstox_api_secret="the-secret",
    )


@pytest.fixture
def live_client(live_settings: CoreSettings) -> Iterator[TestClient]:
    with TestClient(create_app(live_settings)) as c:
        accept_disclaimer(c)
        yield c


def _choose_the_daily_login(client: TestClient) -> None:
    assert client.put("/api/upstox/login", json={"method": "daily"}).status_code == 200


def test_a_new_app_serves_and_asks_for_the_analytics_token(live_client: TestClient) -> None:
    body = live_client.get("/api/health").json()
    assert (body["auth"], body["login"]) == ("missing", "token")
    assert body["banner"] == {"code": "token_missing", "level": "error", "since_ms": None}


def test_app_serves_and_asks_for_login(live_client: TestClient) -> None:
    _choose_the_daily_login(live_client)
    body = live_client.get("/api/health").json()
    assert body["auth"] == "missing"
    assert body["feed"]["state"] == "disconnected"
    assert body["feed"]["provider"] == "upstox"
    assert body["banner"] == {"code": "login_missing", "level": "error", "since_ms": None}
    assert body["feed_live"] is False

    assert live_client.get("/api/instruments").json() == []
    assert live_client.get("/api/signals").json() == []
    assert live_client.get("/api/chain/NIFTY").status_code == 404
    with live_client.websocket_connect("/ws") as ws:
        hello = read_hello(ws)
    assert hello["type"] == "hello"
    assert hello["payload"]["instruments"] == []


def test_a_signal_left_waiting_has_lapsed_before_anyone_logs_in(
    live_settings: CoreSettings,
) -> None:
    with closing(connect(live_settings.db_path)) as books:
        SignalStore(books).upsert(make_signal("left", fired=epoch_ms_now()))
    with TestClient(create_app(live_settings)) as c:
        assert c.get("/api/health").json()["auth"] == "missing"
        assert c.get("/api/signals/left").json()["status"] == "lapsed"


def test_login_redirects_to_upstox(live_client: TestClient) -> None:
    _choose_the_daily_login(live_client)
    r = live_client.get("/api/auth/login", follow_redirects=False)
    assert r.status_code == 302
    assert r.headers["location"].startswith("https://api.upstox.com/v2/login/authorization/dialog?")
    assert "client_id=the-key" in r.headers["location"]
    assert "the-secret" not in r.headers["location"]


def test_callback_rejects_a_login_this_app_did_not_start(live_client: TestClient) -> None:
    r = live_client.get("/api/auth/callback?code=x&state=forged", follow_redirects=False)
    assert r.status_code == 400
    assert live_client.get("/api/health").json()["auth"] == "missing"


def test_synthetic_feed_has_no_login(client: TestClient) -> None:
    assert client.get("/api/auth/login", follow_redirects=False).status_code == 400


def test_backend_serves_the_built_web_app_when_asked(
    settings: CoreSettings, tmp_path: Path
) -> None:
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<html><body>TradeDisha</body></html>")
    served = settings.model_copy(update={"frontend_dist": dist, "serve_frontend": True})
    with TestClient(create_app(served)) as c:
        accept_disclaimer(c)
        assert "TradeDisha" in c.get("/").text
        body = c.get("/api/health").json()  # the API still wins over static files
        assert body["status"] == "ok"
        assert body["serves_frontend"] is True


def test_without_a_build_nothing_is_served_at_the_root(
    settings: CoreSettings, tmp_path: Path
) -> None:
    missing = {"frontend_dist": tmp_path / "missing", "serve_frontend": True}
    with TestClient(create_app(settings.model_copy(update=missing))) as c:
        accept_disclaimer(c)
        assert c.get("/").status_code == 404


def test_logout_without_a_login_leaves_it_missing(live_client: TestClient) -> None:
    _choose_the_daily_login(live_client)
    r = live_client.post("/api/auth/logout")
    assert r.status_code == 200
    assert r.json() == {"auth": "missing"}
    assert live_client.get("/api/health").json()["auth"] == "missing"


def test_synthetic_feed_has_no_logout(client: TestClient) -> None:
    assert client.post("/api/auth/logout").status_code == 400
