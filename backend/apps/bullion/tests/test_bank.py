"""The paper bank under MCX futures (spec §29.1): the margin a trade blocks, the bank's route and
frame, and the statement. When a trade's money moves is
in `test_bank_payments.py`."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tradedisha.testsupport.app import next_frame, read_hello
from tradedisha.testsupport.bullion import (
    GOLD_KEY,
    SILVER_KEY,
    gold_signal,
)
from tradedisha.testsupport.bullion_paper import banked
from tradedisha.trade.paper_trade import PaperError

# a GOLD lot at ₹1,35,000: its 10 % margin, and its charges going in
GOLD_MARGIN = 1_350_000.0
GOLD_CHARGES = 644.06


# -- bullion futures -------------------------------------------------------------------------


def test_a_gold_future_blocks_its_margin(tmp_path: Path) -> None:
    h, bank = banked(tmp_path)
    h.quote(GOLD_KEY, 135_000.0)
    h.evaluate("GOLD", 0.7)
    t = h.paper.open(h.engine.active["GOLD"].id)
    assert t.blocked == GOLD_MARGIN  # 10 % of 135,000 x 100
    assert bank.summary().available == round(2_500_000.0 - GOLD_MARGIN - GOLD_CHARGES, 2)


def test_a_silver_short_blocks_the_silver_margin(tmp_path: Path) -> None:
    h, bank = banked(tmp_path)
    t = h.short_silver()
    assert t.blocked == 612_000.0  # 12 % of 170,000 x 30
    assert bank.summary().blocked == t.blocked


def test_a_futures_loss_beyond_its_margin_takes_the_balance_negative(tmp_path: Path) -> None:
    h, bank = banked(tmp_path, opening=700_000.0)
    h.params = h.params.model_copy(
        update={"bullion": h.params.bullion.model_copy(update={"stop_pct": 10.0})}
    )
    t = h.short_silver()  # blocks about ₹6.13 lakh
    h.now += 5_000
    h.tick(SILVER_KEY, 200_000.0)  # gaps through the stop: +30,000 against 30 kg, -₹9 lakh
    assert t.id not in h.paper.open_trades
    s = bank.summary()
    assert s.balance < 0
    assert s.available == s.balance
    h.now += 60_000
    h.quote(GOLD_KEY, 135_000.0)
    h.evaluate("GOLD", 0.7)
    with pytest.raises(PaperError, match="not enough money"):
        h.paper.open(h.engine.active["GOLD"].id)


def test_index_and_bullion_draw_on_one_account(tmp_path: Path) -> None:
    h, _bank = banked(tmp_path, opening=1_600_000.0)
    t = h.short_silver()  # about ₹6.13 lakh
    h.now += 60_000
    h.quote(GOLD_KEY, 135_000.0)
    h.evaluate("GOLD", 0.7)
    with pytest.raises(PaperError, match="not enough money"):
        h.paper.open(h.engine.active["GOLD"].id)  # ₹13.5 lakh more is not left
    h.tick(SILVER_KEY, 169_990.0)
    h.paper.close_manual(t.id)
    h.paper.open(h.engine.active["GOLD"].id)  # the silver margin is back


# -- API and socket ----------------------------------------------------------------------------


def _save_opening(client: TestClient, amount: float) -> None:
    values = client.get("/api/parameters").json()["params"]
    values["trade"]["bank"]["opening_balance"] = amount
    r = client.put("/api/parameters", json={"tag": f"bank {amount}", "params": values})
    assert r.status_code == 200, r.text


def test_bank_endpoint_refuses_an_open_it_cannot_fund_and_edits_move_cash(
    client: TestClient,
) -> None:
    body = client.get("/api/bank").json()
    assert body["opening_balance"] == 2_500_000
    assert body["available"] == body["balance"] - body["blocked"]
    assert [e["kind"] for e in body["ledger"]] == ["OPEN"]

    _save_opening(client, 100_000.0)
    signal_id = gold_signal(client)
    r = client.post("/api/paper-trades", json={"signal_id": signal_id})
    assert r.status_code == 409
    assert "not enough money in the paper bank" in r.json()["detail"]
    after = client.get("/api/bank").json()
    assert (after["opening_balance"], after["blocked"]) == (100_000.0, 0.0)
    assert (after["withdrawn"], after["ledger"][-1]["kind"]) == (2_400_000.0, "WITHDRAW")

    _save_opening(client, 2_500_000.0)
    r = client.post("/api/paper-trades", json={"signal_id": signal_id})
    assert r.status_code == 201, r.text
    trade = r.json()
    assert trade["blocked"] == GOLD_MARGIN
    final = client.get("/api/bank").json()
    assert final["blocked"] == GOLD_MARGIN
    assert [e["kind"] for e in final["ledger"]] == ["OPEN", "WITHDRAW", "DEPOSIT"]
    assert trade["banked"] is True


def test_hello_carries_the_bank_and_a_trade_pushes_it(client: TestClient) -> None:
    signal_id = gold_signal(client)
    with client.websocket_connect("/ws") as ws:
        hello = read_hello(ws)
        assert hello["payload"]["bank"]["opening_balance"] == 2_500_000
        assert hello["payload"]["bank"]["blocked"] == 0.0
        r = client.post("/api/paper-trades", json={"signal_id": signal_id})
        assert r.status_code == 201, r.text
        frame = next_frame(ws, "bank")
    assert frame["payload"]["blocked"] == GOLD_MARGIN
    assert frame["payload"]["open_trades"] == 1


# -- the statement -----------------------------------------------------------------------


def test_statement_endpoint_lists_and_filters(client: TestClient) -> None:
    signal_id = gold_signal(client)
    r = client.post("/api/paper-trades", json={"signal_id": signal_id})
    assert r.status_code == 201, r.text
    trade = r.json()
    body = client.get("/api/bank/statement").json()
    assert [row["kind"] for row in body["rows"]] == ["OPEN", "MARGIN"]
    margin = body["rows"][1]
    assert (margin["trade_id"], margin["index"], margin["held"], margin["cash"]) == (
        trade["id"],
        "GOLD",
        GOLD_MARGIN,
        -GOLD_CHARGES,
    )
    assert margin["available"] == round(2_500_000.0 - GOLD_MARGIN - GOLD_CHARGES, 2)
    only = client.get("/api/bank/statement", params={"kind": "OPEN"}).json()["rows"]
    assert [row["kind"] for row in only] == ["OPEN"]
    assert client.get("/api/bank/statement", params={"index": "silver"}).json()["rows"] == []
    assert client.get("/api/bank/statement", params={"kind": "NOPE"}).status_code == 422
