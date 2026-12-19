"""Lots typed on a signal's paper trade (E73): the signal card's Lots box."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tradedisha.bullion.market.tracker import BullionTracker
from tradedisha.testsupport.bullion import GOLDM_KEY, at, bullion_contracts
from tradedisha.testsupport.bullion_paper import PaperHarness
from tradedisha.testsupport.nse import fire_index_signal, hold_option_prices
from tradedisha.testsupport.paper import BankHarness, IndexPaperHarness
from tradedisha.trade.trades import PaperError

# -- index options ---------------------------------------------------------------------------


@pytest.mark.parametrize(("lots", "expected"), [(None, 1), (1, 1), (3, 3), (100, 100)])
def test_a_signal_trade_takes_the_lots_typed(lots: int | None, expected: int) -> None:
    h = BankHarness(opening=100_000_000.0)
    signal = h.fire()
    h.tick(signal.instrument_key, 101.0)
    trade = h.paper.open(signal.id, lots=lots)

    assert trade.lots == expected
    assert trade.qty == expected * h.r.lot_size
    assert trade.cost == 60.0 * expected  # cost_per_trade per lot
    assert trade.blocked == pytest.approx(101.0 * trade.qty + trade.cost)


def test_no_lots_typed_takes_the_default_in_config() -> None:
    h = IndexPaperHarness()
    h.params = h.params.model_copy(update={"paper": h.params.paper.model_copy(update={"lots": 4})})
    signal = h.fire()
    h.tick(signal.instrument_key, 101.0)
    assert h.paper.open(signal.id).lots == 4


@pytest.mark.parametrize("lots", [0, -1, 101])
def test_lots_outside_one_to_a_hundred_refuse_and_leave_the_signal(lots: int) -> None:
    h = IndexPaperHarness()
    signal = h.fire()
    h.tick(signal.instrument_key, 101.0)
    with pytest.raises(PaperError, match="lots must be 1 to 100"):
        h.paper.open(signal.id, lots=lots)
    assert h.signals.active["NIFTY"].id == signal.id  # not marked traded
    assert h.paper.open_trades == {}


def test_lots_the_bank_cannot_fund_are_refused() -> None:
    h = BankHarness(opening=100_000.0)
    signal = h.fire()
    h.tick(signal.instrument_key, 101.0)
    with pytest.raises(PaperError, match="not enough money in the paper bank"):
        h.paper.open(signal.id, lots=100)
    assert h.paper.open(signal.id, lots=1).lots == 1


# -- bullion ---------------------------------------------------------------------------------


def test_a_mini_signal_takes_the_lots_typed_over_its_default(tmp_path: Path) -> None:
    h = PaperHarness(
        tmp_path, now=at(20, 1, 20), tracker=BullionTracker(bullion_contracts(minis=True))
    )
    h.bullion(goldm_lots=3)
    h.quote(GOLDM_KEY, 135_010.0)
    h.evaluate("GOLDM", 0.7)
    s = h.engine.active["GOLDM"]
    t = h.paper.open(s.id, lots=7)
    assert (t.instrument_key, t.lots, t.qty) == (GOLDM_KEY, 7, 70)
    b = h.params.bullion
    assert t.cost == pytest.approx(
        round(b.cost_fixed_per_lot * 7 + b.cost_pct_of_value / 100 * 135_010.0 * 70 * 2, 2)
    )


# -- through the API -------------------------------------------------------------------------


def test_the_api_takes_lots_with_the_signal(client: TestClient) -> None:
    hold_option_prices(client)
    sid = fire_index_signal(client)

    bad = client.post("/api/paper-trades", json={"signal_id": sid, "lots": 0})
    assert bad.status_code == 409
    assert bad.json()["detail"] == "lots must be 1 to 100"

    r = client.post("/api/paper-trades", json={"signal_id": sid, "lots": 2})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["lots"] == 2
    assert body["qty"] % 2 == 0
