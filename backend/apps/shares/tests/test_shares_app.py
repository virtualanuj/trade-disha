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
from tradedisha.core.market.candles import Candle
from tradedisha.testsupport.app import (
    accept_disclaimer,
    feed_session,
    next_frame,
    on_loop,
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
        # the list is also told as the shares' years come: the frame with the new share
        told = next_frame(ws, "share_list", lambda p: len(p["shares"]) > len(FNO))["payload"]
        assert _symbols(told) == ["RELINFRA", *FNO]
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
    body = client.get("/api/shares/RELIANCE/days").json()
    days, lines = body["candles"], body["lines"]
    assert len(days) == 250
    assert days == sorted(days, key=lambda c: c["t"])
    assert days[-1]["c"] == 2950.0  # the previous close
    # the daily chart's two averages, of 20 and 50 days, a point a day
    assert [x["t"] for x in lines] == [c["t"] for c in days]
    assert [x["ema_fast"] is None for x in lines[18:20]] == [True, False]
    assert [x["ema_slow"] is None for x in lines[48:50]] == [True, False]
    last20 = sum(c["c"] for c in days[-20:]) / 20
    assert abs(lines[-1]["ema_fast"] - last20) < 1e-6
    assert {x["vwap"] for x in lines} == {None}
    assert client.get("/api/shares/NOPE/days").status_code == 404


def test_the_open_shares_minutes_come_with_the_charts_lines(client: TestClient) -> None:
    session = feed_session(client)
    part = shares_of(session)
    key = "NSE_EQ|RELIANCE"
    tracker = part.tracker
    assert tracker is not None
    minute = session.clock.now_ms() // 60_000 * 60_000
    closed = [
        Candle(key, minute - (30 - n) * 60_000, 2_900.0, 2_960.0, 2_890.0, 2_900.0 + n, 100)
        for n in range(29)
    ]
    on_loop(client, tracker.candles.seed, key, closed)
    with client.websocket_connect("/ws/share/RELIANCE") as ws:
        day = _next(ws, "share_day")["payload"]
        now = _next(ws, "share")["payload"]
    assert len(day["candles"]) >= 29
    assert [x["t"] for x in day["lines"]] == [c["t"] for c in day["candles"]]
    at = {x["t"]: x for x in day["lines"]}
    eighth, ninth, last = (at[closed[n].minute_ts] for n in (7, 8, 28))
    assert (eighth["ema_fast"], eighth["vwap"]) == (None, 2_903.5)  # nine minutes in the fast
    assert ninth["ema_fast"] == 2_904.0
    assert last["ema_slow"] is not None  # 21 in the slow
    assert last["supertrend"] is None
    # each move brings the lines of the closed minutes among its bars: not of the one in progress
    closed_bars = [b["t"] for b in now["bars"][:-1]]
    assert [x["t"] for x in now["lines"]] == closed_bars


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


def test_the_list_carries_each_shares_year_and_the_days_session(client: TestClient) -> None:
    part = shares_of(feed_session(client))
    wait_until(lambda: len(part.years) == len(part.keys) > 0)
    body = client.get("/api/shares").json()
    assert body["session_start"] < body["session_end"]
    r = body["shares"][-1]
    year = r["year"]
    assert (
        year["low"] <= year["prev_low"] <= year["prev_close"] <= year["prev_high"] <= year["high"]
    )
    assert year["prev_close"] == 2950.0
    assert year["avg_volume"] > 0
    assert {"day_open", "day_high", "day_low"} <= set(r["live"])


def test_watchlists_are_made_filled_and_deleted_from_the_page(client: TestClient) -> None:
    body = client.post("/api/share-lists", json={"name": "Swing"}).json()
    (swing,) = body["lists"]
    assert (swing["name"], swing["symbols"]) == ("Swing", [])
    path = f"/api/share-lists/{swing['id']}"
    with client.websocket_connect("/ws") as ws:
        assert read_hello(ws)["payload"]["shares"]["lists"] == [swing]
        body = client.post(f"{path}/shares/relinfra").json()
        assert body["lists"][0]["symbols"] == ["RELINFRA"]
        assert _symbols(body) == ["RELINFRA", *FNO]
        told = next_frame(ws, "share_list", lambda p: bool(p["lists"][0]["symbols"]))["payload"]
        assert told["lists"][0]["symbols"] == ["RELINFRA"]
    client.post(f"{path}/shares/RELIANCE")
    body = client.put(path, json={"name": "Swing trades"}).json()
    assert body["lists"][0] == {
        "id": swing["id"],
        "name": "Swing trades",
        "symbols": ["RELINFRA", "RELIANCE"],
    }
    other = client.post("/api/share-lists", json={"name": "Other"}).json()["lists"][1]
    moved = client.post(f"/api/share-lists/{other['id']}/move", json={"to": 0}).json()
    assert [w["name"] for w in moved["lists"]] == ["Other", "Swing trades"]

    assert client.post("/api/share-lists", json={"name": "other"}).status_code == 409
    assert client.post("/api/share-lists/999/shares/TCS").status_code == 404
    refused = client.post(f"{path}/shares/NOPE")
    assert (refused.status_code, refused.json()["detail"]) == (
        409,
        "NOPE is not a share listed on NSE",
    )

    assert client.delete(f"{path}/shares/RELIANCE").json()["lists"][1]["symbols"] == ["RELINFRA"]
    body = client.delete(path).json()
    assert [w["name"] for w in body["lists"]] == ["Other"]
    assert _symbols(body) == FNO  # off its last watchlist, RELINFRA left the list


def test_the_open_shares_headlines_and_company_events(client: TestClient) -> None:
    """Spec §32.9: both are asked for by symbol, for any share listed on NSE."""
    news = client.get("/api/shares/HDFCBANK/news").json()
    assert [n["symbols"] for n in news] == [["HDFCBANK"], ["HDFCBANK"]]
    assert news[0]["published_ts"] > news[1]["published_ts"]  # the newest first

    events = client.get("/api/shares/HDFCBANK/events").json()
    assert [e["kind"] for e in events] == ["DIVIDEND", "DIVIDEND"]
    assert events[0]["ex_day"] > events[1]["ex_day"]  # the latest first
    assert events[0]["amount"] == 19.5
    assert client.get("/api/shares/RELIANCE/events").json() == []  # it pays none

    assert client.get("/api/shares/NOPE/news").status_code == 404
    assert client.get("/api/shares/NOPE/events").status_code == 404
