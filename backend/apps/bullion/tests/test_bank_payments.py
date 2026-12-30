"""Money moves as at a broker (spec §29.3): paid at once, received the next
working day, and option sale money free for other options the same day."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from tradedisha.testsupport.bullion import SILVER_KEY, attach_desk, gold_minute
from tradedisha.testsupport.bullion_paper import banked
from tradedisha.trade.paper_trade import PaperError, PaperTrade

if TYPE_CHECKING:
    from fastapi.testclient import TestClient


def _entry_charges(t: PaperTrade) -> float:
    return t.charge_terms()[0]


# -- options ----------------------------------------------------------------------------


def test_option_sale_money_does_not_buy_a_future_until_it_arrives(tmp_path: Path) -> None:
    h, bank = banked(tmp_path, opening=700_000.0)
    t = h.short_silver()
    h.now += 5_000
    h.tick(SILVER_KEY, 169_990.0)
    closed = h.paper.close_manual(t.id)
    # the same money, as if an option had been sold: it counts for options only
    as_option = replace(closed, direction="BUY_CE", arriving=900_000.0)
    h.paper.store.upsert(as_option)
    s = bank.summary()
    assert s.available_options == round(s.available + 900_000.0, 2)
    bank.reserve(s.available + 800_000.0, option=True)
    with pytest.raises(PaperError, match="not enough money in the paper bank"):
        bank.reserve(s.available + 800_000.0, option=False)


# -- futures ----------------------------------------------------------------------------


def test_a_future_holds_its_margin_and_pays_its_entry_charges(tmp_path: Path) -> None:
    h, bank = banked(tmp_path)
    t = h.short_silver()
    assert t.blocked == 612_000.0  # 12 % of 170,000 x 30
    s = bank.summary()
    assert s.balance == round(2_500_000.0 - _entry_charges(t), 2)
    assert (s.blocked, s.available) == (612_000.0, round(s.balance - 612_000.0, 2))


def test_a_futures_profit_arrives_the_next_day_and_is_not_free_before(tmp_path: Path) -> None:
    h, bank = banked(tmp_path)
    t = h.short_silver()
    h.now += 5_000
    h.tick(SILVER_KEY, 169_900.0)
    closed = h.paper.close_manual(t.id)
    s = bank.summary()
    assert (closed.arriving, s.arriving, s.blocked) == (3_000.0, 3_000.0, 0.0)
    assert s.balance == s.available == s.available_options == round(2_500_000.0 - closed.cost, 2)


def test_a_futures_loss_is_paid_at_once(tmp_path: Path) -> None:
    h, bank = banked(tmp_path)
    t = h.short_silver()
    h.now += 5_000
    h.tick(SILVER_KEY, 170_100.0)
    closed = h.paper.close_manual(t.id)
    assert (closed.arriving, closed.arrives_on) == (0.0, None)
    s = bank.summary()
    assert s.balance == s.available == round(2_500_000.0 - 3_000.0 - closed.cost, 2)


def test_a_refusal_says_when_money_is_on_its_way(tmp_path: Path) -> None:
    h, bank = banked(tmp_path)
    t = h.short_silver()
    h.now += 5_000
    h.tick(SILVER_KEY, 169_900.0)
    closed = h.paper.close_manual(t.id)
    assert closed.arrives_on is not None
    day = date.fromisoformat(closed.arrives_on)
    with pytest.raises(PaperError) as refused:
        bank.reserve(9_000_000.0, option=False)
    assert refused.value.reason.endswith(f"; ₹3,000 more arrives by {day:%d/%m/%Y}")


# -- the statement ----------------------------------------------------------------------


def test_a_futures_statement_margin_then_freed_with_its_loss(tmp_path: Path) -> None:
    h, bank = banked(tmp_path)
    t = h.short_silver()
    h.now += 5_000
    h.tick(SILVER_KEY, 170_100.0)
    closed = h.paper.close_manual(t.id)
    margin, release = bank.statement()[1:]
    assert (margin.kind, margin.held, margin.cash) == ("MARGIN", 612_000.0, -_entry_charges(t))
    assert (release.kind, release.held, release.due) == ("RELEASE", -612_000.0, 0.0)
    assert release.cash == round(-3_000.0 - release.charges, 2)
    assert release.balance == round(2_500_000.0 + (closed.net or 0.0), 2)


# -- the API and the socket -------------------------------------------------------------


def _open_gold(client: TestClient) -> dict[str, object]:
    attach_desk(client)
    gold_minute(client)
    signal_id = client.get("/api/signals/active").json()[0]["id"]
    r = client.post("/api/paper-trades", json={"signal_id": signal_id})
    assert r.status_code == 201, r.text
    return dict(r.json())


def test_the_bank_and_a_closed_trade_say_what_arrives_when(client: TestClient) -> None:
    trade = _open_gold(client)
    closed = client.post(f"/api/paper-trades/{trade['id']}/close").json()
    bank = client.get("/api/bank").json()
    assert bank["blocked"] == 0.0
    assert bank["arriving"] == closed["arriving"]
    assert [a["amount"] for a in bank["arrivals"]] == (
        [closed["arriving"]] * bool(bank["arriving"])
    )
    rows = client.get("/api/bank/statement").json()["rows"]
    assert [r["kind"] for r in rows] == ["OPEN", "MARGIN", "RELEASE"]
