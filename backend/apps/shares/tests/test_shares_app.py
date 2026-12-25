"""The shares-only app on the synthetic feed: the list, the search, adding a share, and one
share's own socket (spec §32)."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.testclient import WebSocketTestSession

from tradedisha.core.main import create_app
from tradedisha.testsupport.app import (
    accept_disclaimer,
    feed_session,
    next_frame,
    read_hello,
    wait_until,
)
from tradedisha.testsupport.apps import app_settings
from tradedisha.testsupport.shares import shares_of

FNO = ["HDFCBANK", "ICICIBANK", "RELIANCE"]


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    with TestClient(create_app(app_settings("shares", tmp_path, synthetic_shares=3))) as c:
        accept_disclaimer(c)
        yield c


def _symbols(body: dict[str, Any]) -> list[str]:
    return [r["symbol"] for r in body["shares"]]


def test_the_shares_app_runs_on_its_own(client: TestClient) -> None:
    s = feed_session(client)
    assert [m.name for m in s.modules] == ["shares", "trade"]
    assert list(s.connections) == ["upstox"]
    wait_until(s.feed_live)
    health = client.get("/api/health").json()
    assert (health["app"], health["shares"]["status"]) == ("shares", "live")
    assert health["banner"] is None
    assert client.get("/api/chain/NIFTY").status_code == 404


def test_the_list_names_each_share_and_its_price(client: TestClient) -> None:
    part = shares_of(feed_session(client))
    wait_until(
        lambda: part.tracker is not None and all(x.ltp for x in part.tracker.states.values())
    )
    body = client.get("/api/shares").json()
    assert _symbols(body) == FNO
    assert body["reason"] is None
    r = body["shares"][-1]
    assert (r["name"], r["series"], r["fno"], r["added"]) == (
        "Reliance Industries",
        "EQ",
        True,
        False,
    )
    assert (r["tick_size"], r["lot_size"]) == (0.1, 1)
    assert r["live"]["prev_close"] == 2950.0
    assert abs(r["live"]["ltp"] - 2950.0) < 300


def test_a_share_is_searched_added_and_removed(client: TestClient) -> None:
    found = client.get("/api/shares/search", params={"q": "reliance"}).json()
    assert [(f["symbol"], f["listed"]) for f in found] == [("RELIANCE", True), ("RELINFRA", False)]

    with client.websocket_connect("/ws") as ws:
        assert _symbols(read_hello(ws)["payload"]["shares"]) == FNO
        assert _symbols(client.post("/api/shares/RELINFRA").json()) == ["RELINFRA", *FNO]
        # every page learns of it, and its prices follow at once
        assert _symbols(next_frame(ws, "share_list")["payload"]) == ["RELINFRA", *FNO]
        live = next_frame(ws, "shares", lambda p: any(x["symbol"] == "RELINFRA" for x in p))
        assert live["payload"]

    assert _symbols(client.delete("/api/shares/RELINFRA").json()) == FNO


def test_a_made_up_share_has_circuit_limits_an_added_one_too(client: TestClient) -> None:
    client.post("/api/shares/CDSL")

    def limits() -> dict[str, tuple[Any, Any]]:
        rows = client.get("/api/shares").json()["shares"]
        return {r["symbol"]: (r["live"]["lower_circuit"], r["live"]["upper_circuit"]) for r in rows}

    wait_until(lambda: None not in {v for pair in limits().values() for v in pair})
    assert limits()["RELIANCE"] == (2655.0, 3245.0)  # a tenth either side of 2,950


def test_a_refusal_says_why(client: TestClient) -> None:
    r = client.post("/api/shares/NOPE")
    assert (r.status_code, r.json()["detail"]) == (409, "NOPE is not a share listed on NSE")
    assert client.delete("/api/shares/RELIANCE").status_code == 409


def _next(ws: WebSocketTestSession, kind: str) -> dict[str, Any]:
    while True:
        frame: dict[str, Any] = json.loads(ws.receive_text())
        if frame["type"] == kind:
            return frame


def test_one_shares_socket_has_its_day_then_every_move_with_its_book(client: TestClient) -> None:
    with client.websocket_connect("/ws/share/reliance") as ws:
        day = _next(ws, "share_day")
        assert day["payload"]["symbol"] == "RELIANCE"
        first = _next(ws, "share")
        second = _next(ws, "share")
        while second["t_in"] is None:  # until its next tick
            second = _next(ws, "share")
    p = second["payload"]
    assert len(p["depth"]) == 5
    assert p["live"]["ts"] >= (first["payload"]["live"]["ts"] or 0)
    assert p["bars"][-1]["c"] == p["live"]["ltp"]  # the minute in progress
    assert second["lat"] == "shares"
    assert second["t_in"] <= second["t_out"]
    part = shares_of(feed_session(client))
    wait_until(lambda: not part._watches)  # the page is gone, and so is its watch


def test_the_tick_before_the_page_came_is_not_timed(client: TestClient) -> None:
    """Its age is how long the share was quiet, not a delay on the way to the page."""
    tracker = shares_of(feed_session(client)).tracker
    assert tracker is not None
    wait_until(lambda: tracker.states["NSE_EQ|RELIANCE"].t_in is not None)
    with client.websocket_connect("/ws/share/RELIANCE") as ws:
        first = _next(ws, "share")
    assert first["payload"]["live"]["ltp"] is not None
    assert first["t_in"] is None
    assert "lat" not in first


def test_the_socket_of_a_share_not_on_the_list_says_so(client: TestClient) -> None:
    with client.websocket_connect("/ws/share/TATAINVEST") as ws:
        frame = json.loads(ws.receive_text())
    assert frame["type"] == "unavailable"
    assert frame["reason"] == "TATAINVEST is not on the list"
    assert frame["retry"] is False


def test_a_share_taken_off_the_list_ends_its_socket(client: TestClient) -> None:
    client.post("/api/shares/M&M")
    client.post("/api/shares/TATAINVEST")
    with client.websocket_connect("/ws/share/TATAINVEST") as ws:
        _next(ws, "share_day")
        client.delete("/api/shares/TATAINVEST")
        assert _next(ws, "unavailable")["reason"] == "TATAINVEST is not on the list"


def test_a_year_of_days_comes_for_the_daily_chart(client: TestClient) -> None:
    days = client.get("/api/shares/RELIANCE/days").json()
    assert len(days) == 250
    assert days == sorted(days, key=lambda c: c["t"])
    assert days[-1]["c"] == 2950.0  # the previous close
    assert client.get("/api/shares/NOPE/days").status_code == 404


def test_its_prices_are_timed_as_the_shares_own(client: TestClient) -> None:
    with client.websocket_connect("/ws/share/RELIANCE") as ws:
        _next(ws, "share")
        wait_until(lambda: feed_session(client).feed_live())
        _next(ws, "share")
        _next(ws, "share")
    hops = {h["hop"]: h["n"] for h in client.get("/api/metrics").json()["last_15m"]}
    assert hops["src_to_in_shares"] > 0
    assert hops["in_to_out_shares"] > 0
    assert "src_to_in" not in hops
