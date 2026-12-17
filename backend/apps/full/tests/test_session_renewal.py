"""A login on a new day starts a fresh session (enhancement 45); within a day it does not.

Left running overnight, the session would open the next morning on yesterday's
instruments and last evening's candles. The Upstox login (needed every morning: the token
ends at 03:30) is where it is replaced, as a process restart would.
"""

import asyncio
import json
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from tradedisha.core.api.ws import WsHub
from tradedisha.core.app_state import AppState
from tradedisha.core.feed.provider import MarketDataProvider
from tradedisha.core.market.session import Session
from tradedisha.testsupport.app import app_state
from tradedisha.testsupport.nse import nse_frames, nse_of


def _login(client: TestClient) -> None:
    assert client.portal is not None
    client.portal.call(app_state(client).start_session)


def _hub(client: TestClient) -> WsHub:
    hub: WsHub = client.app.state.ws_hub  # type: ignore[attr-defined]
    return hub


def _left_running_overnight(td: AppState) -> None:
    td.session.started_day = td.clock.today() - timedelta(days=1)


def test_a_login_on_a_later_day_replaces_the_session(client: TestClient) -> None:
    td = app_state(client)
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
    td = app_state(client)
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
    td = app_state(client)
    old = td.session
    _login(client)
    assert td.session is old
    assert not any(t.done() for t in old._tasks)


# -- review fixes (10/12/2026) -----------------------------------------------------------


def test_a_failed_fresh_start_still_moves_the_hub_so_a_retry_works(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The fresh session fails to start (a network blip at the morning login): the hub must
    follow it anyway, or the retry's feed never reaches a page."""
    td, hub = app_state(client), _hub(client)
    _left_running_overnight(td)
    real_start = Session._start
    calls = 0

    async def flaky(self: Session) -> None:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("instrument file not ready")
        await real_start(self)

    monkeypatch.setattr(Session, "_start", flaky)
    with pytest.raises(RuntimeError):
        _login(client)
    assert not td.session.started
    assert (
        nse_frames(hub)._on_candle in nse_of(td.session).candle_listeners
    )  # already on the new session

    _login(client)  # the trader tries again
    retried = td.session
    assert retried.started
    assert nse_of(retried).candle_listeners.count(nse_frames(hub)._on_candle) == 1
    with client.websocket_connect("/ws") as ws:
        assert json.loads(ws.receive_text())["type"] == "hello"
        for _ in range(600):
            if json.loads(ws.receive_text())["type"] == "tick":
                break
        else:
            raise AssertionError("no tick frame after the retry")


def test_two_logins_at_once_on_a_new_day_replace_the_session_once(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two tabs, or a double click, finish the login together: one fresh session, one hub."""
    td, hub = app_state(client), _hub(client)
    _left_running_overnight(td)
    made: list[Session] = []
    real_fresh = Session.fresh

    def counted(self: Session) -> Session:
        s = real_fresh(self)
        made.append(s)
        return s

    monkeypatch.setattr(Session, "fresh", counted)

    async def both() -> None:
        await asyncio.gather(td.start_session(), td.start_session())

    assert client.portal is not None
    client.portal.call(both)
    assert len(made) == 1
    assert td.session is made[0]
    assert td.session.started
    assert nse_of(td.session).candle_listeners.count(nse_frames(hub)._on_candle) == 1


def test_a_start_that_runs_past_midnight_keeps_the_day_it_began(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The instruments are resolved for the day the start began; a start that ends after
    midnight must not be taken for the next day's, or that morning's login keeps it."""
    td = app_state(client)
    _left_running_overnight(td)
    day = td.clock.today()
    real_start = Session._start

    async def past_midnight(self: Session) -> None:
        await real_start(self)
        monkeypatch.setattr(td.clock, "today", lambda: day + timedelta(days=1))

    monkeypatch.setattr(Session, "_start", past_midnight)
    _login(client)
    assert td.session.started_day == day


def test_a_start_that_fails_after_wiring_is_undone_so_a_retry_wires_once(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The feed's subscribe fails after the engines are on the bus: the retry must not put
    them on it twice, or every tick would reach the candles, chain and trades twice."""
    td = app_state(client)
    _left_running_overnight(td)
    real_start = Session._start
    calls = 0

    async def fails_late(self: Session) -> None:
        nonlocal calls
        calls += 1
        if calls == 1:
            real_subscribe = self._stand_in_stream

            def broken() -> MarketDataProvider:
                provider = real_subscribe()

                async def refuse(keys: list[str]) -> None:
                    raise RuntimeError("subscribe refused")

                provider.subscribe = refuse  # type: ignore[method-assign]
                return provider

            self._stand_in_stream = broken  # type: ignore[method-assign]
        await real_start(self)

    monkeypatch.setattr(Session, "_start", fails_late)
    with pytest.raises(RuntimeError):
        _login(client)
    failed = td.session
    assert not failed.started
    assert failed.provider is None  # the half-started feed is closed, not left open
    assert nse_of(failed).signals is None  # reads as not started
    assert nse_of(failed).paper is None

    del failed._stand_in_stream  # the trader tries again, and the feed takes the keys
    _login(client)
    assert td.session is failed
    assert td.session.started  # (not `failed.started`: narrowed to False above)
    consumers = failed.tick_bus._consumers
    assert len(consumers) == len(set(consumers))
    assert len(failed.bias_listeners) == len(set(failed.bias_listeners))
    assert failed.chart.names.count("NIFTY") == 1
