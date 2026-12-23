"""Paper trades by hand through the API (spec §8.1): the ticket, the trade, its levels and its
close."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tradedisha.core.clock import epoch_ms_now
from tradedisha.core.feed.provider import Tick
from tradedisha.testsupport.app import feed_session, publish
from tradedisha.testsupport.bullion import GOLD_KEY, attach_desk
from tradedisha.testsupport.nse import fire_index_signal, hold_option_prices, nse_of
from tradedisha.testsupport.trade import manager_of
from tradedisha.trade.trades import MANUAL_SIGNAL_ID


def _priced_strike(client: TestClient) -> float:
    """A strike off the ATM whose call is priced, held there for the test."""
    hold_option_prices(client)
    chains = nse_of(feed_session(client)).chains
    assert chains is not None
    chain = chains.chains["NIFTY"]
    return next(s for s in chain.rows if s != chain.atm)


def test_ticket_open_edit_and_close_by_hand_through_the_api(client: TestClient) -> None:
    strike = _priced_strike(client)
    q = client.get(f"/api/paper-trades/ticket?index=nifty&direction=BUY_CE&strike={strike}")
    assert q.status_code == 200, q.text
    ticket = q.json()
    assert ticket["refusal"] is None  # synthetic: hours are not enforced
    assert ticket["ltp"] > 0
    assert ticket["target"] > ticket["ltp"] > ticket["stop"]
    assert ticket["available"] is not None

    body = {"index": "NIFTY", "direction": "BUY_CE", "strike": strike, "quoted": ticket["ltp"]}
    r = client.post("/api/paper-trades/manual", json=body)
    assert r.status_code == 201, r.text
    trade = r.json()
    assert (trade["manual"], trade["signal_id"], trade["levels_edited"]) == (
        True,
        MANUAL_SIGNAL_ID,
        False,
    )
    assert trade["signal_entry"] == ticket["ltp"]

    ltp = trade["entry_price"]
    edit = {"target": float(round(ltp * 3)), "stop": float(round(ltp / 3))}
    e = client.patch(f"/api/paper-trades/{trade['id']}/levels", json=edit)
    assert e.status_code == 200, e.text
    assert (e.json()["target_price"], e.json()["levels_edited"]) == (edit["target"], True)

    bad = client.patch(
        f"/api/paper-trades/{trade['id']}/levels", json={"target": 0.1, "stop": 0.05}
    )
    assert bad.status_code == 409

    detail = client.get(f"/api/paper-trades/{trade['id']}").json()
    assert detail["signal"] is None
    assert [lv["source"] for lv in detail["levels"]] == ["entry", "edit"]

    closed = client.post(f"/api/paper-trades/{trade['id']}/close")
    assert closed.json()["exit_reason"] == "MANUAL"
    stats = {s["scope"]: s for s in client.get("/api/paper-trades/summary").json()["stats"]}
    assert stats["manual"]["trades"] == 1
    assert stats["overall"]["trades"] == 0


def test_a_signal_trade_detail_lists_its_levels(client: TestClient) -> None:
    hold_option_prices(client)
    sid = fire_index_signal(client)
    trade = client.post("/api/paper-trades", json={"signal_id": sid}).json()
    assert trade["manual"] is False
    detail = client.get(f"/api/paper-trades/{trade['id']}").json()
    assert detail["signal"]["id"] == sid
    assert [lv["source"] for lv in detail["levels"]] == ["entry"]


def test_the_manual_id_is_not_a_signal_to_trade(client: TestClient) -> None:
    r = client.post("/api/paper-trades", json={"signal_id": MANUAL_SIGNAL_ID})
    assert r.status_code == 409
    assert "manual" in r.json()["detail"]


@pytest.mark.parametrize(
    ("query", "code", "reason"),
    [
        ("index=NIFTY&direction=BUY_CE&strike=1", 404, "no such contract to trade here"),
        ("index=NIFTY&direction=BUY_FUT", 404, "no such contract to trade here"),
        # the fixture turns MCX off
        ("index=GOLD&direction=BUY_FUT", 409, "bullion is not loaded"),
    ],
)
def test_a_ticket_for_nothing_tradable_says_why(
    client: TestClient, query: str, code: int, reason: str
) -> None:
    r = client.get(f"/api/paper-trades/ticket?{query}")
    assert (r.status_code, r.json()["detail"]) == (code, reason)


def test_an_unknown_trade_cannot_be_edited(client: TestClient) -> None:
    r = client.patch("/api/paper-trades/nope/levels", json={"target": 2.0, "stop": 1.0})
    assert r.status_code == 404


def test_a_gold_future_by_hand_through_the_api(client: TestClient) -> None:
    _, desk = attach_desk(client)
    publish(client, Tick(key=GOLD_KEY, ts=epoch_ms_now(), ltp=135_000.0))

    q = client.get("/api/paper-trades/ticket?index=GOLD&direction=SELL_FUT").json()
    assert (q["ltp"], q["target"], q["stop"], q["refusal"]) == (
        135_000.0,
        133_650.0,
        136_350.0,
        None,
    )
    r = client.post("/api/paper-trades/manual", json={"index": "GOLD", "direction": "SELL_FUT"})
    assert r.status_code == 201, r.text
    assert r.json()["id"] in manager_of(desk.book).open_trades
    assert r.json()["manual"] is True
