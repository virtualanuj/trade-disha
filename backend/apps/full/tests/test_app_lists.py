"""Apps run together from a list (`TRADEDISHA_APP=nse,shares`, spec §2.2) on the real
declarations: a list of every app is the full app under another name."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tradedisha.core.apps import installed_apps
from tradedisha.core.appsettings import env_files, load_settings, settings_class, unread_keys
from tradedisha.core.logs import log_apps, log_file, log_files
from tradedisha.core.main import create_app, startup_summary
from tradedisha.core.modules import select_app
from tradedisha.core.tools.app_name import main as app_name
from tradedisha.core.tools.config_files import config_files
from tradedisha.testsupport.app import app_state, feed_session, read_hello
from tradedisha.testsupport.apps import app_settings, depends_on, left_out, route_packages

EVERY = "nse,shares,bullion"


def test_a_list_of_every_app_is_what_the_full_app_is() -> None:
    full, listed = select_app("full"), select_app("bullion,shares,nse")
    assert listed.name == EVERY
    assert listed.modules == full.modules
    assert listed.connectors == full.connectors
    assert listed.bindings == full.bindings


def test_every_app_but_full_has_a_place_of_its_own_in_a_list() -> None:
    places = {name: app.position for name, app in installed_apps().items()}
    assert places.pop("full") is None
    assert None not in places.values()
    assert len(set(places.values())) == len(places)


def test_a_list_has_the_keys_and_files_of_all_its_apps() -> None:
    assert settings_class(EVERY).model_fields.keys() == settings_class("full").model_fields.keys()
    assert config_files(EVERY) == config_files("full")
    assert depends_on(EVERY) == depends_on("full")
    assert left_out(EVERY) == set()


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("TRADEDISHA_HOME", str(tmp_path))
    return tmp_path


def test_the_name_is_put_in_order_and_has_an_env_file_of_its_own(home: Path) -> None:
    (home / ".env").write_text("TRADEDISHA_APP=bullion,shares,nse\nTRADEDISHA_BIND_PORT=8100\n")
    (home / ".env.nse-shares-bullion").write_text("TRADEDISHA_BIND_PORT=8200\n")
    s = load_settings()
    assert (s.app, s.bind_port) == (EVERY, 8200)
    assert env_files(home, EVERY)[1].name == ".env.nse-shares-bullion"
    assert unread_keys(s) == ([], [])


def test_its_log_is_a_file_of_its_own(tmp_path: Path) -> None:
    assert log_file(EVERY) == "tradedisha-nse-shares-bullion.log"
    (tmp_path / log_file(EVERY)).write_text("")
    # the drawer finds the app by its file, and the file by the app
    (found,) = log_apps(tmp_path)
    assert log_files(tmp_path, found) == log_files(tmp_path, EVERY) != []


def test_the_scripts_get_the_name_and_its_file_name(capsys: pytest.CaptureFixture[str]) -> None:
    assert app_name(["bullion, nse,shares"]) == 0
    assert capsys.readouterr().out == "nse,shares,bullion nse-shares-bullion\n"
    assert app_name(["full,nse"]) == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert "'full' has every app in it already" in err


@pytest.fixture
def list_client(tmp_path: Path) -> Iterator[TestClient]:
    with TestClient(create_app(app_settings(EVERY, tmp_path, synthetic_mcx=True))) as c:
        yield c


def test_the_list_runs_as_one_app(list_client: TestClient, mcx_client: TestClient) -> None:
    names = ["nse", "shares", "bullion", "macro", "trade"]
    assert [m.name for m in feed_session(list_client).modules] == names
    health = list_client.get("/api/health").json()
    assert (health["app"], health["modules"]) == (EVERY, names)
    assert route_packages(list_client) == route_packages(mcx_client)
    assert app_state(list_client).connections.keys() == app_state(mcx_client).connections.keys()
    assert startup_summary(app_state(list_client)).startswith(f"starting app={EVERY} packages=")
    with list_client.websocket_connect("/ws") as ws, mcx_client.websocket_connect("/ws") as full:
        assert read_hello(ws)["payload"].keys() == read_hello(full)["payload"].keys()
