"""A login on a new day starts a fresh session (enhancement 45); within a day it does not.

Left running overnight, the session would open the next morning on yesterday's
instruments and last evening's candles. The Upstox login (needed every morning: the token
ends at 03:30) is where it is replaced, as a process restart would.
"""

import json
from datetime import timedelta

from fastapi.testclient import TestClient

from tradedisha.app_state import AppState


def _td(client: TestClient) -> AppState:
    td: AppState = client.app.state.td  # type: ignore[attr-defined]
    return td


def _login(client: TestClient) -> None:
    assert client.portal is not None
    client.portal.call(_td(client).start_session)


def test_a_login_on_a_later_day_replaces_the_session(client: TestClient) -> None:
    td = _td(client)
    old = td.session
    assert old.started_day == td.clock.today()
    old.started_day = td.clock.today() - timedelta(days=1)  # as if left running overnight

    _login(client)

    new = td.session
    assert new is not old
    assert new.started
    assert new.started_day == td.clock.today()
    assert all(t.done() for t in old._tasks)  # the old one was stopped
    assert new.config_version is old.config_version

    # the hub follows the new session: its ticks reach a page
    with client.websocket_connect("/ws") as ws:
        assert json.loads(ws.receive_text())["type"] == "hello"
        for _ in range(600):
            if json.loads(ws.receive_text())["type"] == "tick":
                break
        else:
            raise AssertionError("no tick frame from the new session")


def test_an_open_page_is_sent_a_fresh_hello(client: TestClient) -> None:
    td = _td(client)
    with client.websocket_connect("/ws") as ws:
        assert json.loads(ws.receive_text())["type"] == "hello"
        td.session.started_day = td.clock.today() - timedelta(days=1)
        _login(client)
        for _ in range(2000):
            if json.loads(ws.receive_text())["type"] == "hello":
                break
        else:
            raise AssertionError("the page was not sent a new hello")


def test_a_second_login_the_same_day_keeps_the_session(client: TestClient) -> None:
    td = _td(client)
    old = td.session
    _login(client)
    assert td.session is old
    assert not any(t.done() for t in old._tasks)
