"""The next expiry's option chain: named on the current chain, watched over a socket
of its own, its strikes on the feed only while some page shows it."""

from __future__ import annotations

import json
import time
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from starlette.testclient import WebSocketTestSession
from starlette.websockets import WebSocketDisconnect

from tradedisha.core.connections.connector import EXCHANGE_FEED
from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.feed.provider import SubscriptionChange, Tick
from tradedisha.core.feed.synthetic import SyntheticProvider
from tradedisha.nse.instruments.resolve import option_expiries
from tradedisha.nse.market.next_expiry import NextChainUnavailableError
from tradedisha.testsupport.app import app_state, wait_until
from tradedisha.testsupport.nse import nse_of


def _expiries(client: TestClient) -> list[date]:
    s = app_state(client).session
    return option_expiries(nse_of(s).master, "NIFTY", s.clock.today())


def test_the_current_chain_names_the_next_expiry(client: TestClient) -> None:
    body = client.get("/api/chain/NIFTY").json()
    first, second = _expiries(client)[:2]
    assert body["expiry"] == first.isoformat()
    assert body["next_expiry"] == second.isoformat()


def _sub(client: TestClient) -> set[str]:
    """What the (synthetic) feed is subscribed to now."""
    p = app_state(client).session.provider
    assert isinstance(p, SyntheticProvider)
    return set(p._subscribed)


def _next_keys(client: TestClient) -> set[str]:
    """Every option key listed at the next expiry."""
    s = app_state(client).session
    nxt = _expiries(client)[1]
    return {
        i.instrument_key
        for i in nse_of(s).master
        if i.name == "NIFTY" and i.instrument_type in ("CE", "PE") and i.expiry == nxt
    }


def test_watchers_share_the_subscription_and_the_last_one_drops_it(client: TestClient) -> None:
    """Review focus 2 and 5: a second page keeps it; the count goes back to nothing."""
    s = app_state(client).session
    assert client.portal is not None
    assert not _sub(client) & _next_keys(client)
    chain = client.portal.call(nse_of(s).watch_next_chain, "NIFTY")
    assert chain.expiry == _expiries(client)[1]
    keys = set(chain.keys())
    assert keys <= _next_keys(client)
    wait_until(lambda: keys <= _sub(client))
    again = client.portal.call(nse_of(s).watch_next_chain, "NIFTY")
    assert again is chain  # one chain, two watchers
    client.portal.call(nse_of(s).unwatch_next_chain, "NIFTY")
    assert nse_of(s).next_expiry.chains["NIFTY"] is not None
    time.sleep(0.1)
    assert keys <= _sub(client)  # the other page still shows it
    client.portal.call(nse_of(s).unwatch_next_chain, "NIFTY")
    assert "NIFTY" not in nse_of(s).next_expiry.chains
    wait_until(lambda: not _sub(client) & _next_keys(client))
    client.portal.call(nse_of(s).unwatch_next_chain, "NIFTY")  # one too many: nothing happens
    assert "NIFTY" not in nse_of(s).next_expiry.chains


def test_a_recentre_while_watched_leaves_nothing_subscribed(client: TestClient) -> None:
    """Review focus 1: the strikes a re-centre added go when the last page leaves."""
    s = app_state(client).session
    assert client.portal is not None
    chain = client.portal.call(nse_of(s).watch_next_chain, "NIFTY")
    before = set(chain.keys())
    spot = nse_of(s).resolved["NIFTY"].spot.instrument_key
    now = s.clock.now_ms()
    far = chain.atm + 6 * chain.step

    def move() -> tuple[float, set[str]]:
        """On the loop, so no synthetic tick comes between the move and the read."""
        s.tick_bus.publish(StampedTick(Tick(spot, now, far), now))
        return chain.atm, set(chain.keys())

    atm, after = client.portal.call(move)
    assert atm == far
    assert after - before  # strikes added, queued behind the first subscribe
    # (the synthetic spot walks back at once and re-centres again: only the end state counts)
    client.portal.call(nse_of(s).unwatch_next_chain, "NIFTY")
    wait_until(lambda: not _sub(client) & _next_keys(client))


def test_why_the_next_chain_cannot_be_shown(client: TestClient) -> None:
    s = app_state(client).session
    assert client.portal is not None
    with pytest.raises(NextChainUnavailableError, match="Unknown index"):
        client.portal.call(nse_of(s).watch_next_chain, "FINNIFTY")
    live = s.settings
    s.settings = live.model_copy(update={"feed_provider": "replay"})
    try:
        with pytest.raises(NextChainUnavailableError, match="Live feed only"):
            nse_of(s).watch_next_chain("NIFTY")
    finally:
        s.settings = live
    assert "NIFTY" not in nse_of(s).next_expiry.chains


def test_the_socket_sends_the_next_chain_and_closing_it_unwatches(client: TestClient) -> None:
    s = app_state(client).session
    with client.websocket_connect("/ws/next-chain/nifty") as ws:
        frame = json.loads(ws.receive_text())
        assert frame["type"] == "chain"
        assert frame["payload"]["index"] == "NIFTY"
        assert frame["payload"]["expiry"] == _expiries(client)[1].isoformat()
        assert frame["payload"]["next_expiry"] is None
        assert isinstance(frame["t_out"], int)
        assert nse_of(s).next_expiry.watchers == {"NIFTY": 1}
    wait_until(lambda: "NIFTY" not in nse_of(s).next_expiry.chains)
    wait_until(lambda: not _sub(client) & _next_keys(client))


def test_the_socket_says_why_it_cannot_and_closes(client: TestClient) -> None:
    with client.websocket_connect("/ws/next-chain/FINNIFTY") as ws:
        frame = json.loads(ws.receive_text())
        assert frame == {"type": "unavailable", "reason": "Unknown index", "retry": False}
        with pytest.raises(WebSocketDisconnect):
            ws.receive_text()
    assert nse_of(app_state(client).session).next_expiry.chains == {}


def _drain(ws: WebSocketTestSession) -> None:
    """Read until the server closes the socket."""
    while True:
        ws.receive_text()


def test_a_new_days_session_closes_the_socket(client: TestClient) -> None:
    """Review focus 3: the page reconnects, to the new session's chain."""
    td = app_state(client)
    old = td.session
    with client.websocket_connect("/ws/next-chain/NIFTY") as ws:
        assert json.loads(ws.receive_text())["type"] == "chain"
        td.session = old.fresh()  # what a login on a later day does
        try:
            with pytest.raises(WebSocketDisconnect) as closed:
                _drain(ws)
            assert closed.value.code == 1012
        finally:
            td.session = old
    wait_until(lambda: "NIFTY" not in nse_of(old).next_expiry.chains)


def test_watching_before_the_start_has_finished_is_not_started(client: TestClient) -> None:
    """Review: the provider exists before `_start` ends; a watch then must wait for it."""
    s = app_state(client).session
    assert client.portal is not None

    def mid_start() -> str:
        s.started = False
        try:
            nse_of(s).watch_next_chain("NIFTY")
        except NextChainUnavailableError as exc:
            return str(exc)
        finally:
            s.started = True
        return "watched"

    assert client.portal.call(mid_start) == "Feed not started"
    assert nse_of(s).next_expiry.chains == {}


def test_a_session_still_starting_says_so_and_the_page_tries_again(client: TestClient) -> None:
    """Review: a new day's session takes seconds to start; that is not a final answer."""
    td = app_state(client)
    old = td.session
    td.session = old.fresh()
    try:
        with client.websocket_connect("/ws/next-chain/NIFTY") as ws:
            frame = json.loads(ws.receive_text())
            assert frame == {"type": "unavailable", "reason": "Feed not started", "retry": True}
            with pytest.raises(WebSocketDisconnect) as closed:
                _drain(ws)
            assert closed.value.code == 1013  # try again later
    finally:
        td.session = old
    with client.websocket_connect("/ws/next-chain/FINNIFTY") as ws:
        assert json.loads(ws.receive_text())["retry"] is False


def test_a_failed_start_drops_the_queued_subscription_changes(client: TestClient) -> None:
    """Review: a watch queued during a start that then fails must not subscribe on retry."""
    s = app_state(client).session.fresh()
    s._sub_changes.put_nowait(("nse_next", SubscriptionChange("NIFTY next", ["K"], [])))
    assert client.portal is not None
    client.portal.call(s._undo_start, len(s.tick_bus), 0)
    assert s._sub_changes.empty()


def test_the_next_chain_is_the_one_the_dropdown_names_on_a_later_day(
    client: TestClient,
) -> None:
    """Review: a session runs past midnight until the next login; the next chain is still
    the one after the current chain's expiry, as the dropdown says."""
    s = app_state(client).session
    assert client.portal is not None
    mgr = nse_of(s).chains
    assert mgr is not None
    named = mgr.chains["NIFTY"].next_expiry
    later = _expiries(client)[0]  # the current expiry's day: the day after it, nothing changes

    def next_day() -> date:
        real = s.clock.today
        s.clock.today = lambda: later + timedelta(days=1)  # type: ignore[method-assign]
        try:
            return nse_of(s).watch_next_chain("NIFTY").expiry
        finally:
            s.clock.today = real  # type: ignore[method-assign]
            nse_of(s).unwatch_next_chain("NIFTY")

    assert client.portal.call(next_day) == named


def test_the_next_expirys_ticks_are_not_recorded(client: TestClient) -> None:
    """View only: its ticks never reach `ticks`, even one that arrives after the last page
    closed (before the unsubscribe is applied); the current chain's still do."""
    s = app_state(client).session
    assert client.portal is not None
    mgr = nse_of(s).chains
    assert mgr is not None
    chain = client.portal.call(nse_of(s).watch_next_chain, "NIFTY")
    nxt = next(iter(chain.keys()))
    cur = next(iter(mgr.chains["NIFTY"].keys()))
    later = s.clock.now_ms() + 120_000  # apart from the synthetic ticks

    def send(key: str, ts: int) -> None:
        s.tick_bus.publish(StampedTick(Tick(key, ts, 101.0, oi=5_000), ts))

    client.portal.call(send, nxt, later)
    client.portal.call(send, cur, later)
    strike, side = chain.key_set[nxt]
    assert getattr(chain.rows[strike], side).ltp == 101.0  # the page still sees it
    client.portal.call(nse_of(s).unwatch_next_chain, "NIFTY")
    client.portal.call(send, nxt, later + 1)  # a straggler
    client.portal.call(s.tick_store.flush)

    def rows(key: str) -> int:
        q = "SELECT COUNT(*) FROM ticks WHERE key = ? AND ts >= ?"
        n: int = s._conn.execute(q, (key, later)).fetchone()[0]
        return n

    assert rows(cur) == 1
    assert rows(nxt) == 0


def test_a_subscription_change_that_fails_does_not_stop_those_after_it(client: TestClient) -> None:
    """One worker applies every re-centre and held contract: were it to end at the first
    failure, the chain would stop following the index for the rest of the day."""
    s = app_state(client).session
    hub = s.hub
    assert hub is not None
    assert client.portal is not None
    known = hub.wanted(hub.roles[EXCHANGE_FEED])[0]
    put = s.queue("probe")
    client.portal.call(put, SubscriptionChange("NIFTY", ["NO|SUCH|KEY"], []))  # the feed refuses it
    client.portal.call(put, SubscriptionChange("NIFTY", [known], []))
    wait_until(lambda: "probe" in hub.owners(known), what="the change after the failed one")
