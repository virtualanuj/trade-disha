"""Paper trades by hand through the API (spec §28.1): the ticket, the trade, its levels and its
close."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tradedisha.testsupport.app import feed_session
from tradedisha.testsupport.nse import fire_index_signal, hold_option_prices, nse_of
from tradedisha.trade.paper_trade import MANUAL_SIGNAL_ID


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


def test_a_trade_keeps_the_stop_it_opened_with_when_its_levels_change(client: TestClient) -> None:
    """The risk taken at the entry is from the fill to that stop (spec §28.3), whatever the stop
    is moved to after."""
    strike = _priced_strike(client)
    body = {"index": "NIFTY", "direction": "BUY_CE", "strike": strike}
    trade = client.post("/api/paper-trades/manual", json=body).json()
    opened_with = trade["stop_price"]
    assert trade["first_stop"] == opened_with

    ltp = trade["entry_price"]
    edit = {"target": float(round(ltp * 3)), "stop": float(round(ltp / 3))}
    edited = client.patch(f"/api/paper-trades/{trade['id']}/levels", json=edit).json()
    assert (edited["stop_price"], edited["first_stop"]) == (edit["stop"], opened_with)
    again = {"target": edit["target"], "stop": float(round(ltp / 4))}
    client.patch(f"/api/paper-trades/{trade['id']}/levels", json=again)

    closed = client.post(f"/api/paper-trades/{trade['id']}/close").json()
    assert (closed["stop_price"], closed["first_stop"]) == (again["stop"], opened_with)
    (listed,) = client.get("/api/paper-trades").json()
    assert listed["first_stop"] == opened_with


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


@pytest.mark.parametrize("number", ["Infinity", "-Infinity", "NaN"])
def test_a_price_that_is_no_number_is_refused_and_the_answer_says_which(
    client: TestClient, number: str
) -> None:
    """The refusal quotes what was sent, and JSON has no word for these: it is still a 422 the
    page can read, not a server error."""
    body = f'{{"index": "NIFTY", "direction": "BUY_CE", "strike": 1, "target": {number}}}'
    r = client.post(
        "/api/paper-trades/manual", content=body, headers={"content-type": "application/json"}
    )
    assert r.status_code == 422, r.text
    (error,) = r.json()["detail"]
    assert error["loc"] == ["body", "target"]
    assert error["input"] in {"inf", "-inf", "nan"}
    assert client.get("/api/paper-trades").json() == []


@pytest.mark.parametrize(
    ("query", "code", "reason"),
    [
        ("index=NIFTY&direction=BUY_CE&strike=1", 404, "no such contract to trade here"),
        ("index=NIFTY&direction=BUY_FUT", 404, "no such contract to trade here"),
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
