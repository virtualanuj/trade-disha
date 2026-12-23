"""A server with several traders, over HTTP and their live pages (spec §8.11, §14.6): what one
does with their trades and bank is nobody else's to see or touch."""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.testclient import WebSocketTestSession

from tradedisha.core.main import create_app
from tradedisha.testsupport.accounts import owner_of, registered, with_accounts
from tradedisha.testsupport.app import next_frame, read_hello
from tradedisha.testsupport.nse import fire_index_signal, hold_option_prices, nse
from tradedisha.testsupport.settings import FullSettings


@pytest.fixture
def app(settings: FullSettings, tmp_path: Path) -> Iterator[TestClient]:
    with TestClient(create_app(with_accounts(settings, tmp_path))) as c:
        hold_option_prices(c)
        yield c


def _take(b: TestClient, signal_id: str) -> dict[str, Any]:
    r = b.post("/api/paper-trades", json={"signal_id": signal_id})
    assert r.status_code == 201, r.text
    trade: dict[str, Any] = r.json()
    return trade


def _frames(ws: WebSocketTestSession, seconds: int = 3) -> list[dict[str, Any]]:
    """Every frame over about that long: `chart_forming` or not, a `tick` comes several times a
    second, and an open trade's P&L once."""
    ws.send_text('{"type": "ping"}')
    frames, first = [], None
    while True:
        f = json.loads(ws.receive_text())
        frames.append(f)
        first = first or f["t_out"]
        if f["t_out"] - first > seconds * 1000:
            return frames


def test_two_traders_take_one_signal_and_each_sees_their_own(app: TestClient) -> None:
    owner = owner_of(app)
    asha, _ = registered(app, owner, "trader")
    sid = fire_index_signal(app)
    mine = _take(owner, sid)

    assert owner.get(f"/api/signals/{sid}").json()["status"] == "traded"
    assert owner.get("/api/signals/active").json() == []
    assert owner.post("/api/paper-trades", json={"signal_id": sid}).status_code == 409
    assert asha.get(f"/api/signals/{sid}").json()["status"] == "active"
    assert [s["id"] for s in asha.get("/api/signals/active").json()] == [sid]

    hers = _take(asha, sid)
    for b, t in ((owner, mine), (asha, hers)):
        assert [x["id"] for x in b.get("/api/paper-trades").json()] == [t["id"]]
        assert b.get("/api/bank").json()["open_trades"] == 1
        rows = b.get("/api/bank/statement").json()["rows"]
        assert [r["trade_id"] for r in rows] == [None, t["id"]]
        assert b.get("/api/journal/stats").json()["open_trades"] == 1
        detail = b.get(f"/api/paper-trades/{t['id']}").json()
        assert detail["signal"]["status"] == "traded"
        assert detail["trade"]["last_day"] is not None


def test_another_traders_trade_is_not_found(app: TestClient) -> None:
    owner = owner_of(app)
    asha, _ = registered(app, owner, "trader")
    trade = _take(owner, fire_index_signal(app))
    url = f"/api/paper-trades/{trade['id']}"
    answers = [
        asha.get(url),
        asha.get(f"{url}/path"),
        asha.patch(f"{url}/levels", json={"target": 1e4, "stop": 1.0}),
        asha.patch(f"{url}/product", json={"product": "CARRY"}),
        asha.post(f"{url}/close"),
    ]
    assert [r.status_code for r in answers] == [404] * 5
    assert owner.get(url).json()["trade"]["status"] == "open"
    assert asha.get("/api/paper-trades").json() == []
    assert asha.get("/api/bank").json()["realised"] == 0


def test_a_live_page_hears_only_of_its_own_trades(app: TestClient) -> None:
    owner = owner_of(app)
    asha, _ = registered(app, owner, "trader")
    ravi, _ = registered(app, owner, "viewer", name="Ravi", phone="9800000003")
    sid = fire_index_signal(app)
    with (
        owner.websocket_connect("/ws") as mine,
        asha.websocket_connect("/ws") as hers,
        ravi.websocket_connect("/ws") as his,
    ):
        for ws in (mine, hers, his):
            hello = read_hello(ws)["payload"]
            assert [s["id"] for s in hello["signals_active"]] == [sid]
        trade = _take(asha, sid)
        told = next_frame(hers, "signal")["payload"]["signal"]
        assert (told["id"], told["status"]) == (sid, "traded")
        for ws in (mine, his):
            frames = _frames(ws)
            assert trade["id"] not in json.dumps(frames)
            assert not {"signal", "paper_trade", "bank"} & {f["type"] for f in frames}
        kinds = {f["type"] for f in _frames(hers)}
        assert {"paper_trade", "bank"} <= kinds

    with asha.websocket_connect("/ws") as ws:
        hello = read_hello(ws)["payload"]
        assert [t["id"] for t in hello["paper_trades"]] == [trade["id"]]
        assert hello["signals_active"] == []
        assert [s["status"] for s in hello["signals_today"] if s["id"] == sid] == ["traded"]
        assert hello["bank"]["open_trades"] == 1
    with owner.websocket_connect("/ws") as ws:
        hello = read_hello(ws)["payload"]
        assert hello["paper_trades"] == []
        assert [s["status"] for s in hello["signals_today"] if s["id"] == sid] == ["active"]
        assert hello["bank"]["open_trades"] == 0


def test_a_signal_taken_stays_taken_when_it_lapses_for_the_rest(app: TestClient) -> None:
    owner = owner_of(app)
    asha, _ = registered(app, owner, "trader")
    sid = fire_index_signal(app)
    _take(asha, sid)
    signals = nse(app).signals
    assert signals is not None
    assert app.portal is not None
    with owner.websocket_connect("/ws") as mine, asha.websocket_connect("/ws") as hers:
        read_hello(mine)
        read_hello(hers)
        app.portal.call(signals.tick, signals.active["NIFTY"].expires_at)
        told = next_frame(mine, "signal")["payload"]["signal"]
        assert (told["id"], told["status"]) == (sid, "lapsed")
        assert "signal" not in {f["type"] for f in _frames(hers)}
    seen = [b.get(f"/api/signals/{sid}").json()["status"] for b in (owner, asha)]
    assert seen == ["lapsed", "traded"]


def test_a_new_opening_balance_reaches_each_page_as_its_own_bank(app: TestClient) -> None:
    owner = owner_of(app)
    asha, _ = registered(app, owner, "trader")
    _take(asha, fire_index_signal(app))
    params = owner.get("/api/parameters").json()
    params["params"]["trade"]["bank"]["opening_balance"] = 3_000_000
    with owner.websocket_connect("/ws") as mine, asha.websocket_connect("/ws") as hers:
        read_hello(mine)
        read_hello(hers)
        body = {"params": params["params"], "tag": "more"}
        r = owner.put("/api/parameters", json=body)
        assert r.status_code == 200, r.text
        banks = [next_frame(ws, "bank")["payload"] for ws in (mine, hers)]
    assert [b["open_trades"] for b in banks] == [0, 1]
    assert [b["opening_balance"] for b in banks] == [3_000_000] * 2


def test_a_removed_traders_trade_runs_on_and_nobody_sees_it(app: TestClient) -> None:
    owner = owner_of(app)
    asha, user_id = registered(app, owner, "trader")
    trade = _take(asha, fire_index_signal(app))
    assert owner.delete(f"/api/users/{user_id}").status_code == 200
    assert asha.get("/api/paper-trades").status_code == 401
    assert owner.get(f"/api/paper-trades/{trade['id']}").status_code == 404
    # invited again with the same number they are a new person, with nothing of the old
    again, new_id = registered(app, owner, "trader")
    assert new_id != user_id
    assert again.get("/api/paper-trades").json() == []


def test_a_trader_made_a_viewer_loses_the_trades_until_made_one_again(app: TestClient) -> None:
    owner = owner_of(app)
    asha, user_id = registered(app, owner, "trader")
    trade = _take(asha, fire_index_signal(app))
    for role, status in (("viewer", 403), ("trader", 200)):
        r = owner.patch(f"/api/users/{user_id}", json={"role": role})
        assert r.status_code == 200, r.text
        assert asha.get("/api/paper-trades").status_code == status
    assert [t["id"] for t in asha.get("/api/paper-trades").json()] == [trade["id"]]
